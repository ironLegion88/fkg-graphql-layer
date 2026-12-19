"""Unit and integration tests for scripts/convert_fkg_recipes.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from pyoxigraph import NamedNode, RdfFormat, Store

from adapters.oxigraph.repository import OxigraphGraphRepository, OxigraphSettings
from adapters.oxigraph.semantic_repository import OxigraphSemanticRepository
from domain.models import SearchOptions, TraversalOptions
from domain.ontology_profile import load_ontology_profile
from ingestion.build_store import build_store
from scripts.convert_fkg_recipes import (
    FKG_NS,
    ONTOLOGY_IRI,
    RDF_TYPE,
    RDFS_COMMENT,
    RDFS_LABEL,
    SKOS_ALT_LABEL,
    convert_dataset,
    main,
    mint_iri,
)


def _write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    lines = [json.dumps(row, ensure_ascii=False) for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _load_ttl_files(directory: Path) -> Store:
    store = Store()
    for ttl_path in sorted(directory.glob("*.ttl")):
        store.load(path=str(ttl_path), format=RdfFormat.TURTLE)
    return store


def test_mint_iri_is_deterministic_and_normalizes_slug() -> None:
    first = mint_iri("recipe", "http://example.org/r#1", "French Gâteaux & Chai!! " + "x" * 60)
    second = mint_iri("recipe", "http://example.org/r#1", "French Gâteaux & Chai!! " + "x" * 60)
    hindi = mint_iri("ing", "दूध", "दूध")

    assert first == second
    local = first.value.removeprefix(FKG_NS)
    assert local.startswith("recipe_french_g_teaux_chai_")
    slug_part = local.removeprefix("recipe_").rsplit("_", 1)[0]
    assert len(slug_part) <= 48
    assert hindi.value.startswith(f"{FKG_NS}ing_item_")


def test_converter_rules_streaming_labels_synonyms_and_dangling_guard(tmp_path: Path) -> None:
    ingredients_path = tmp_path / "ingredients.jsonl"
    recipes_path = tmp_path / "recipes.jsonl"
    out_dir = tmp_path / "rdf"

    _write_jsonl(
        ingredients_path,
        [
            {
                "ingredient": "Vanilla Extract",
                "synonym": ["vanilla essence", "ambig_alias"],
                "replacements": ["â0. vanilla essence", "nonexistent_sub", "Cream"],
            },
            {
                "ingredient": "vanilla extract",
                "synonym": ["Liquid Vanilla", "Vanilla Extract"],
                "replacements": ["whole milk"],
            },
            {
                "ingredient": "Milk",
                "synonym": ["whole milk", "दूध", "ambig_alias"],
                "replacements": ["coconut milk"],
            },
            {
                "ingredient": "Coconut Milk",
                "synonym": [],
                "replacements": ["milk"],
            },
            {
                "ingredient": "''",
                "synonym": ["to taste"],
                "replacements": ["salt"],
            },
        ],
    )

    # Include \u2028 inside instructions and description to verify line-by-line streaming
    # (str.splitlines would split on \u2028) and verify prose fields are ignored.
    _write_jsonl(
        recipes_path,
        [
            {
                "uri": "http://example.org/food#r1",
                "name": "French Gâteaux\u2028Special",
                "id": ["ID-1", "ID-2"],
                "url": ["https://example.org/1", "NA"],
                "prep_time": 10,
                "cook_time": 25,
                "ferment_time": None,
                "total_time": 35,
                "cuisine": ["Indo Chinese", "World, NA"],
                "course": "Dessert, Snack",
                "difficulty": ["NA", "Moderate"],
                "diet": ["Non Vegeterian", "Vegetarian, Non Vegeterian"],
                "servings": ["4", "3"],
                "ingredients": [
                    "liquid vanilla",
                    "ambig_alias",
                    "Cream",
                    "optional",
                    "to taste",
                    "(adjust",
                    "only optional)",
                    "a",
                    "''",
                ],
                "instructions": "SECRET_PROSE_DO_NOT_EMIT\u2028Line2",
                "ingredient_description": "SECRET_ING_DESC",
                "hasNotes": "SECRET_NOTES",
                "description": "SECRET_UPDATED_DESC\u2029Line2",
                "cook_time_str": "25 minutes",
            },
            {
                "uri": "http://example.org/food#r2",
                "name": "लौकी खीर",
                "id": "NA",
                "url": "NA",
                "prep_time": None,
                "cook_time": None,
                "ferment_time": None,
                "total_time": None,
                "cuisine": "NA",
                "course": "NA",
                "difficulty": "NA",
                "diet": "NA",
                "servings": "NA",
                "ingredients": ["दूध"],
            },
            {
                "uri": "http://example.org/food#r3",
                "name": "दूध खीर - Milk Kheer",
                "id": "ID-3",
                "url": "https://example.org/3",
                "prep_time": 5,
                "cook_time": 15,
                "ferment_time": 0,
                "total_time": 20,
                "cuisine": "Indian",
                "course": "Dessert",
                "difficulty": "Easy",
                "diet": "Vegetarian",
                "servings": "2",
                "ingredients": ["Milk"],
            },
        ],
    )

    stats = convert_dataset(recipes_path, ingredients_path, out_dir)
    assert stats.recipe_count == 3
    assert stats.catalog_ingredient_count == 3
    assert stats.recipe_only_ingredient_count == 2  # "ambig_alias" + "Cream"
    assert stats.resolved_replacement_count == 3  # Vanilla->Milk (via "whole milk"), Milk->Coconut Milk, Coconut Milk->Milk
    assert stats.dropped_replacement_count == 2  # nonexistent_sub, Cream (not in catalog); â0 rejected earlier as mojibake

    for fname in (
        "01-schema.ttl",
        "02-taxonomy-and-ingredients.ttl",
        "03-recipes-part-01.ttl",
        "04-recipes-part-02.ttl",
    ):
        assert (out_dir / fname).is_file()

    # Check prose exclusion across raw Turtle text
    all_ttl_text = "\n".join((out_dir / f).read_text(encoding="utf-8") for f in stats.file_sizes)
    assert "SECRET_PROSE_DO_NOT_EMIT" not in all_ttl_text
    assert "SECRET_ING_DESC" not in all_ttl_text
    assert "SECRET_NOTES" not in all_ttl_text
    assert "SECRET_UPDATED_DESC" not in all_ttl_text
    assert "25 minutes" not in all_ttl_text
    assert "Non Vegeterian" not in all_ttl_text
    assert "Non Vegetarian" in all_ttl_text

    store = _load_ttl_files(out_dir)

    # Schema counts: 1 ontology, 5 classes, 5 object properties, 8 datatype properties
    assert len(list(store.quads_for_pattern(NamedNode(ONTOLOGY_IRI), RDF_TYPE, None, None))) == 1
    owl_cls = NamedNode("http://www.w3.org/2002/07/owl#Class")
    owl_obj = NamedNode("http://www.w3.org/2002/07/owl#ObjectProperty")
    owl_dt = NamedNode("http://www.w3.org/2002/07/owl#DatatypeProperty")
    assert len(list(store.quads_for_pattern(None, RDF_TYPE, owl_cls, None))) == 5
    assert len(list(store.quads_for_pattern(None, RDF_TYPE, owl_obj, None))) == 5
    assert len(list(store.quads_for_pattern(None, RDF_TYPE, owl_dt, None))) == 8

    # Exactly one rdfs:label per typed instance + language tagging checks
    for cls_name in ("Recipe", "Ingredient", "Cuisine", "Diet", "Course"):
        cls_node = NamedNode(f"{FKG_NS}{cls_name}")
        instances = [q.subject for q in store.quads_for_pattern(None, RDF_TYPE, cls_node, None)]
        assert len(instances) >= 1
        for inst in instances:
            labels = list(store.quads_for_pattern(inst, RDFS_LABEL, None, None))
            assert len(labels) == 1

    # Language tags on r2 (Devanagari -> @hi) and r3 (mixed -> untagged)
    r2_node = mint_iri("recipe", "http://example.org/food#r2", "लौकी खीर")
    r2_label = next(store.quads_for_pattern(r2_node, RDFS_LABEL, None, None)).object
    assert r2_label.language == "hi"
    assert list(store.quads_for_pattern(r2_node, RDFS_COMMENT, None, None)) == []

    r3_node = mint_iri("recipe", "http://example.org/food#r3", "दूध खीर - Milk Kheer")
    r3_label = next(store.quads_for_pattern(r3_node, RDFS_LABEL, None, None)).object
    assert r3_label.language is None

    r1_node = mint_iri("recipe", "http://example.org/food#r1", "French Gâteaux\u2028Special")
    r1_comment = next(store.quads_for_pattern(r1_node, RDFS_COMMENT, None, None)).object
    assert len(r1_comment.value) <= 120

    # Ambiguous synonym "ambig_alias" gets skos:altLabel on both Vanilla Extract and Milk,
    # AND links r1 to a dedicated recipe-discovered Ingredient instead of guessing.
    vanilla_node = mint_iri("ing", "vanilla extract", "vanilla extract")
    milk_node = mint_iri("ing", "milk", "milk")
    ambig_node = mint_iri("ing", "ambig_alias", "ambig_alias")
    vanilla_alts = {q.object.value for q in store.quads_for_pattern(vanilla_node, SKOS_ALT_LABEL, None, None)}
    milk_alts = {q.object.value for q in store.quads_for_pattern(milk_node, SKOS_ALT_LABEL, None, None)}
    assert "ambig_alias" in vanilla_alts
    assert "ambig_alias" in milk_alts
    assert "Liquid Vanilla" in vanilla_alts

    has_ing = NamedNode(f"{FKG_NS}hasIngredient")
    r1_ings = {q.object for q in store.quads_for_pattern(r1_node, has_ing, None, None)}
    cream_node = mint_iri("ing", "cream", "cream")
    assert r1_ings == {vanilla_node, ambig_node, cream_node}

    # Unambiguous synonym "दूध" on r2 resolves directly to catalog "milk"
    r2_ings = {q.object for q in store.quads_for_pattern(r2_node, has_ing, None, None)}
    assert r2_ings == {milk_node}

    # Every hasReplacement target must be typed and labeled Ingredient
    has_rep = NamedNode(f"{FKG_NS}hasReplacement")
    ing_cls = NamedNode(f"{FKG_NS}Ingredient")
    rep_quads = list(store.quads_for_pattern(None, has_rep, None, None))
    assert len(rep_quads) == 3
    for quad in rep_quads:
        assert any(store.quads_for_pattern(quad.object, RDF_TYPE, ing_cls, None))
        assert any(store.quads_for_pattern(quad.object, RDFS_LABEL, None, None))


async def test_converter_enforces_max_file_bytes_and_builds_store_with_manifest(tmp_path: Path) -> None:
    ingredients_path = tmp_path / "ingredients.jsonl"
    recipes_path = tmp_path / "recipes.jsonl"
    out_dir = tmp_path / "rdf"

    _write_jsonl(
        ingredients_path,
        [{"ingredient": "Paneer", "synonym": ["cottage cheese"], "replacements": ["Tofu"]},
         {"ingredient": "Tofu", "synonym": [], "replacements": []}],
    )
    _write_jsonl(
        recipes_path,
        [{
            "uri": "http://example.org/food#paneer_tikka",
            "name": "Paneer Tikka",
            "id": "R1",
            "url": "https://example.org/paneer-tikka",
            "prep_time": 15,
            "cook_time": 20,
            "ferment_time": None,
            "total_time": 35,
            "cuisine": "North Indian",
            "course": "Appetizer",
            "difficulty": "Easy",
            "diet": "Vegetarian",
            "servings": "4",
            "ingredients": ["cottage cheese"],
        }],
    )

    with pytest.raises(ValueError, match="limit"):
        convert_dataset(recipes_path, ingredients_path, out_dir, max_file_bytes=64)

    convert_dataset(recipes_path, ingredients_path, out_dir)
    manifest_path = tmp_path / "sources.yaml"
    manifest_path.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "sources": [
                    {"path": "rdf/01-schema.ttl", "format": "turtle", "graph": "urn:fkg:graph:asserted"},
                    {"path": "rdf/02-taxonomy-and-ingredients.ttl", "format": "turtle", "graph": "urn:fkg:graph:asserted"},
                    {"path": "rdf/03-recipes-part-01.ttl", "format": "turtle", "graph": "urn:fkg:graph:asserted"},
                    {"path": "rdf/04-recipes-part-02.ttl", "format": "turtle", "graph": "urn:fkg:graph:asserted"},
                ],
                "imports": {"mode": "disabled"},
                "reasoning_profile": "none",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    build_result = build_store(manifest_path, tmp_path / "store")
    assert build_result.triple_count > 0
    assert build_result.inferred_triple_count == 0
    profile = load_ontology_profile(Path("config/fkg-spike-profile.yaml"))
    assert profile.package_id == "fkg-recipes-spike"

    settings = OxigraphSettings(store_root=tmp_path / "store")
    repo = OxigraphGraphRepository(profile, settings=settings)
    semantic_repo = OxigraphSemanticRepository(profile, settings=settings)
    search_result = await repo.search(SearchOptions(query="Paneer", limit=10))
    assert search_result.total_matches >= 2
    recipe_hit = next(e for e in search_result.entities if e.kind == "Recipe")
    expansion = await repo.expand_graph(recipe_hit.id, TraversalOptions(node_limit=20, edge_limit=20))
    assert {r.relation for r in expansion.relationships} == {
        "hasIngredient",
        "hasCuisine",
        "belongsToDiet",
        "hasCourse",
    }
    classes = await semantic_repo.list_classes()
    assert len(classes) == 5
    props = await semantic_repo.list_properties()
    assert len(props) == 13


def test_converter_requires_input_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["convert"])

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 2
    assert "the following arguments are required: --recipes, --ingredients" in capsys.readouterr().err


def test_converter_rejects_a_missing_input_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nope.jsonl"
    monkeypatch.setattr(
        "sys.argv",
        [
            "convert",
            "--recipes",
            str(missing),
            "--ingredients",
            str(missing),
            "--output-dir",
            str(tmp_path / "out"),
        ],
    )

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 2
    assert str(missing) in capsys.readouterr().err
