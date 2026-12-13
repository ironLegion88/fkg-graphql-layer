"""Tests for parser hardening and path security."""


import hashlib
from pathlib import Path

import pytest
from pyoxigraph import NamedNode, RdfFormat, Store

from ingestion.build_store import build_store
from ingestion.manifest import load_source_manifest
from ingestion.security import (
    FileSizeLimitError,
    ParserSecurityError,
    PathTraversalError,
    safe_parse_rdf,
    validate_file_size,
    validate_source_path,
)


def test_validate_source_path_success(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    valid_file = root / "file.rdf"
    valid_file.write_text("<rdf/>")
    
    resolved = validate_source_path(valid_file, [root])
    assert resolved == valid_file.resolve()


def test_validate_source_path_traversal(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    
    outside = tmp_path / "outside.rdf"
    outside.write_text("<rdf/>")
    
    with pytest.raises(PathTraversalError):
        validate_source_path(root / ".." / "outside.rdf", [root])


def test_validate_source_path_absolute_outside(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    
    outside = tmp_path / "outside.rdf"
    outside.write_text("<rdf/>")
    
    with pytest.raises(PathTraversalError):
        validate_source_path(outside, [root])


def test_validate_file_size(tmp_path):
    f = tmp_path / "file.txt"
    f.write_text("12345")
    
    validate_file_size(f, max_bytes=10)  # success
    
    with pytest.raises(FileSizeLimitError):
        validate_file_size(f, max_bytes=4)


def test_safe_parse_rdf_success(tmp_path):
    f = tmp_path / "simple.ttl"
    f.write_text("<http://ex.org/s> <http://ex.org/p> <http://ex.org/o> .")
    
    store = Store()
    count = safe_parse_rdf(f, RdfFormat.TURTLE, store, NamedNode("urn:test"))
    
    assert count == 1
    assert len(store) == 1


def test_safe_parse_rdf_xxe(tmp_path):
    xxe = tmp_path / "xxe.rdf"
    xxe.write_text("""<?xml version="1.0"?>
    <!DOCTYPE rdf:RDF [
      <!ENTITY xxe SYSTEM "file:///etc/passwd">
    ]>
    <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
      <rdf:Description rdf:about="http://example.org/test">
        <rdf:value>&xxe;</rdf:value>
      </rdf:Description>
    </rdf:RDF>
    """)

    store = Store()
    with pytest.raises(ParserSecurityError):
        safe_parse_rdf(xxe, RdfFormat.RDF_XML, store, NamedNode("urn:test"))
    assert len(store) == 0

    fixture_xxe = Path(__file__).parent / "fixtures" / "xxe_attack.rdf"
    fixture_store = Store()
    with pytest.raises(ParserSecurityError):
        safe_parse_rdf(fixture_xxe, RdfFormat.RDF_XML, fixture_store, NamedNode("urn:test"))
    assert len(fixture_store) == 0


def test_safe_parse_rdf_billion_laughs(tmp_path):
    bl = tmp_path / "bl.rdf"
    bl.write_text("""<?xml version="1.0"?>
    <!DOCTYPE rdf:RDF [
      <!ENTITY lol "lol">
      <!ENTITY lol1 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">
      <!ENTITY lol2 "&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;&lol1;">
      <!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">
    ]>
    <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
      <rdf:Description rdf:about="http://example.org/test">
        <rdf:value>&lol3;</rdf:value>
      </rdf:Description>
    </rdf:RDF>
    """)

    store = Store()
    with pytest.raises(ParserSecurityError):
        safe_parse_rdf(bl, RdfFormat.RDF_XML, store, NamedNode("urn:test"))
    assert len(store) == 0


def test_safe_parse_rdf_flat_entity_expansion_bomb(tmp_path):
    chunk = "A" * 3500
    refs = "&chunk;" * 350
    flat_bomb = tmp_path / "flat_bomb.rdf"
    flat_bomb.write_text(f"""<?xml version="1.0"?>
    <!DOCTYPE rdf:RDF [
      <!ENTITY chunk "{chunk}">
    ]>
    <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
      <rdf:Description rdf:about="http://example.org/test">
        <rdf:value>{refs}</rdf:value>
      </rdf:Description>
    </rdf:RDF>
    """)

    store = Store()
    with pytest.raises(ParserSecurityError):
        safe_parse_rdf(flat_bomb, RdfFormat.RDF_XML, store, NamedNode("urn:test"))
    assert len(store) == 0


def test_safe_parse_rdf_billion_laughs_fixture():
    fixture_bl = Path(__file__).parent / "fixtures" / "billion_laughs.rdf"
    store = Store()
    with pytest.raises(ParserSecurityError):
        safe_parse_rdf(fixture_bl, RdfFormat.RDF_XML, store, NamedNode("urn:test"))
    assert len(store) == 0


def test_safe_parse_rdf_allows_wine_and_food_entities(tmp_path: Path):
    repo_root = Path(__file__).resolve().parent.parent
    wine_store = Store()
    wine_count = safe_parse_rdf(
        repo_root / "wine.rdf",
        RdfFormat.RDF_XML,
        wine_store,
        NamedNode("urn:test:wine"),
    )
    assert wine_count > 0

    food_store = Store()
    food_count = safe_parse_rdf(
        repo_root / "vendor" / "food.rdf",
        RdfFormat.RDF_XML,
        food_store,
        NamedNode("urn:test:food"),
    )
    assert food_count > 0

    result = build_store(repo_root / "config" / "rdf-sources.yaml", tmp_path / "wine-out")
    assert result.triple_count == 3648


def test_rdf_eol_attributes_and_food_import_checksum() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    gitattributes = (repo_root / ".gitattributes").read_text(encoding="utf-8")
    rules = {
        " ".join(line.split())
        for line in gitattributes.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert "*.rdf text eol=lf" in rules
    assert "*.ttl text eol=lf" in rules
    assert "*.owl text eol=lf" in rules

    food_bytes = (repo_root / "vendor" / "food.rdf").read_bytes()
    assert b"\r" not in food_bytes, (
        "vendor/food.rdf must use LF line endings (re-checkout with .gitattributes eol=lf)"
    )
    manifest = load_source_manifest(repo_root / "config" / "rdf-sources.yaml")
    food_iri = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/food"
    assert manifest.imports.checksums[food_iri] == hashlib.sha256(food_bytes).hexdigest()
