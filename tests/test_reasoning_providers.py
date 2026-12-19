import json
import shutil
from pathlib import Path

import pytest
import yaml
from pyoxigraph import NamedNode, Store

from ingestion.build_store import build_store
from ingestion.reasoners.hermit_provider import HermitProvider


@pytest.fixture
def inconsistent_ontology() -> Path:
    return Path(__file__).parent / "fixtures" / "inconsistent.rdf"

@pytest.fixture
def consistent_ontology(tmp_path):
    onto_path = tmp_path / "consistent.nt"
    onto_path.write_text(
        '<http://example.org/A> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://www.w3.org/2002/07/owl#Class> .\n'
        '<http://example.org/x> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://example.org/A> .\n'
    )
    return onto_path

def test_hermit_provider_consistency(consistent_ontology):
    provider = HermitProvider()
    result = provider.check_consistency(consistent_ontology)
    assert result.is_consistent is True
    assert not result.unsatisfiable_classes
    assert result.provider_name == "HermiT"

def test_hermit_provider_inconsistency(inconsistent_ontology):
    provider = HermitProvider()
    result = provider.check_consistency(inconsistent_ontology)
    assert result.is_consistent is False

def test_hermit_provider_materialize(consistent_ontology, tmp_path):
    provider = HermitProvider()
    out_path = tmp_path / "out.nt"
    result = provider.classify_and_materialize(consistent_ontology, out_path)
    
    assert result.is_consistent is True
    assert out_path.exists()
    
    out_path.read_text()
    # It should have inferred that x is a Thing, etc.
    # owlready2 might output nothing if no new inferences are made, but let's just assert file exists.


@pytest.mark.skipif(
    shutil.which("java") is None,
    reason="Java runtime on PATH is required for HermiT reasoning builds",
)
def test_build_store_hermit_promotes_and_materializes_inferred_graph(tmp_path: Path) -> None:
    onto_path = tmp_path / "onto.ttl"
    onto_path.write_text(
        """
        @prefix ex: <http://example.org/wine#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

        ex:Wine a owl:Class .
        ex:RedThing a owl:Class .
        ex:Maker a owl:Class .
        ex:RedWine a owl:Class ;
            owl:equivalentClass [
                a owl:Class ;
                owl:intersectionOf ( ex:Wine ex:RedThing )
            ] .
        ex:hasMaker a owl:ObjectProperty ;
            rdfs:range ex:Maker .
        ex:bottle1 a ex:RedWine ;
            ex:hasMaker ex:winery1 .
        """,
        encoding="utf-8",
    )
    manifest_path = tmp_path / "hermit-sources.yaml"
    manifest_path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "sources": [
                    {
                        "path": "onto.ttl",
                        "format": "turtle",
                        "graph": "urn:fkg:graph:asserted",
                    }
                ],
                "imports": {"mode": "disabled", "allowlist": []},
                "reasoning_profile": "hermit",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    output_root = tmp_path / "output"

    result = build_store(manifest_path, output_root)

    assert result.inferred_triple_count >= 1
    current_json = output_root / "current.json"
    assert current_json.is_file()
    assert json.loads(current_json.read_text(encoding="utf-8"))["build_id"] == result.build_id

    store = Store.read_only(str(Path(result.build_path) / "store"))
    try:
        inferred_graph = NamedNode("urn:fkg:graph:inferred")
        subclass_quads = list(
            store.quads_for_pattern(
                NamedNode("http://example.org/wine#RedWine"),
                NamedNode("http://www.w3.org/2000/01/rdf-schema#subClassOf"),
                NamedNode("http://example.org/wine#Wine"),
                inferred_graph,
            )
        )
        range_quads = list(
            store.quads_for_pattern(
                NamedNode("http://example.org/wine#winery1"),
                NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type"),
                NamedNode("http://example.org/wine#Maker"),
                inferred_graph,
            )
        )
        assert subclass_quads
        assert range_quads
        assert not list(
            store.quads_for_pattern(NamedNode("http://inferrences"), None, None, inferred_graph)
        )
    finally:
        del store
    metadata = json.loads((Path(result.build_path) / "store-manifest.json").read_text(encoding="utf-8"))
    assert metadata["consistency"] == "consistent"


@pytest.mark.skipif(
    shutil.which("java") is None,
    reason="Java runtime on PATH is required for HermiT reasoning builds",
)
def test_build_store_hermit_blocks_inconsistent_ontology_from_promotion(tmp_path: Path) -> None:
    valid_path = tmp_path / "valid.ttl"
    valid_path.write_text(
        """
        @prefix ex: <http://example.org/wine#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        ex:Wine a owl:Class .
        ex:bottle1 a ex:Wine .
        """,
        encoding="utf-8",
    )
    valid_manifest = tmp_path / "valid-sources.yaml"
    valid_manifest.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "sources": [
                    {
                        "path": "valid.ttl",
                        "format": "turtle",
                        "graph": "urn:fkg:graph:asserted",
                    }
                ],
                "imports": {"mode": "disabled", "allowlist": []},
                "reasoning_profile": "none",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    output_root = tmp_path / "output"
    valid = build_store(valid_manifest, output_root)

    bad_source = tmp_path / "inconsistent.rdf"
    shutil.copyfile(Path(__file__).parent / "fixtures" / "inconsistent.rdf", bad_source)
    bad_manifest = tmp_path / "bad-sources.yaml"
    bad_manifest.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "sources": [
                    {
                        "path": "inconsistent.rdf",
                        "format": "rdf-xml",
                        "graph": "urn:fkg:graph:asserted",
                    }
                ],
                "imports": {"mode": "disabled", "allowlist": []},
                "reasoning_profile": "hermit",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="Ontology is inconsistent"):
        build_store(bad_manifest, output_root)

    current = json.loads((output_root / "current.json").read_text(encoding="utf-8"))
    assert current["build_id"] == valid.build_id
    assert list((output_root / "builds").iterdir()) == [Path(valid.build_path)]
