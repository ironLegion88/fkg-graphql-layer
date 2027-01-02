"""Tests for semantic kind derivation, type provenance, literals, and metadata API."""

from __future__ import annotations

import gc
import json
import shutil
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, RdfFormat, Store

from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings
from adapters.oxigraph.semantic_repository import (
    OxigraphSemanticRepository,
    _normalize_literal_value,
)
from api.graphql_schema import schema
from domain.ontology_profile import load_ontology_profile
from domain.semantic_models import TypedValue
from ingestion.build_store import build_store
from scripts.convert_fkg_recipes import _build_schema_store
from services.graph_service import GraphService
from services.ontology_service import OntologyService

EX = "http://example.org/test#"
VIN = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#"
FOOD = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/food#"
FKG = "https://fkg-india.org/ontology/recipes#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
OWL = "http://www.w3.org/2002/07/owl#"
XSD = "http://www.w3.org/2001/XMLSchema#"
SKOS = "http://www.w3.org/2004/02/skos/core#"

ASSERTED_GRAPH = NamedNode("urn:fkg:graph:asserted")
LABELS_GRAPH = NamedNode("urn:fkg:graph:labels")
INFERRED_GRAPH = NamedNode("urn:fkg:graph:inferred")

FIXTURE_RECIPE_TTL = Path(__file__).parent / "fixtures" / "recipe_sample.ttl"


@pytest.fixture(scope="module")
def wine_build_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("wine_metadata_store")
    build_store(Path("config/rdf-sources.yaml"), root)
    return root


@pytest.fixture(scope="module")
def wine_semantic_repo(
    wine_build_root: Path,
) -> Iterator[OxigraphSemanticRepository]:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(wine_build_root, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings)
    try:
        yield repo
    finally:
        del repo
        gc.collect()


@pytest.fixture(scope="module")
def recipe_build(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    root = tmp_path_factory.mktemp("recipe_metadata_store")
    source_copy = root / "recipe_sample.ttl"
    shutil.copyfile(FIXTURE_RECIPE_TTL, source_copy)
    manifest = root / "recipe-sources.yaml"
    manifest.write_text(
        """version: 1
sources:
  - path: recipe_sample.ttl
    format: turtle
    graph: urn:fkg:graph:asserted
imports:
  mode: disabled
reasoning_profile: none
""",
        encoding="utf-8",
    )
    store_root = root / "oxigraph"
    build_store(manifest, store_root)
    pointer = json.loads((store_root / "current.json").read_text(encoding="utf-8"))
    return store_root, str(pointer["build_id"])


@pytest.fixture(scope="module")
def recipe_repos(
    recipe_build: tuple[Path, str],
) -> Iterator[tuple[OxigraphGraphRepository, OxigraphSemanticRepository, OntologyService, str]]:
    store_root, build_id = recipe_build
    profile = load_ontology_profile(Path("config/fkg-spike-profile.yaml"))
    settings = OxigraphSettings(store_root, ("en", "ANY"))
    graph_repo = OxigraphGraphRepository(profile, settings)
    semantic_repo = OxigraphSemanticRepository(profile, settings, graph_repo._store)
    ontology_service = OntologyService(semantic_repo, profile, build_id=build_id)
    try:
        yield graph_repo, semantic_repo, ontology_service, build_id
    finally:
        del ontology_service
        del semantic_repo
        del graph_repo
        gc.collect()


def _make_kind_store() -> Store:
    store = Store()
    store.load(
        input=f"""
            @prefix ex: <{EX}> .
            @prefix owl: <{OWL}> .
            @prefix rdf: <{RDF}> .
            @prefix rdfs: <{RDFS}> .

            ex:Ont a owl:Ontology .
            ex:OwlCls a owl:Class .
            ex:RdfsCls a rdfs:Class .
            ex:ObjProp a owl:ObjectProperty .
            ex:SymOnly a owl:SymmetricProperty .
            ex:DataProp a owl:DatatypeProperty .
            ex:AnnProp a owl:AnnotationProperty .
            ex:RdfProp a rdf:Property .
            ex:FuncOnly a owl:FunctionalProperty .
            ex:Dt a rdfs:Datatype .
            ex:Punned a owl:Class, owl:NamedIndividual .
            ex:DataInvFunc a owl:DatatypeProperty, owl:InverseFunctionalProperty .
            ex:ObjAndData a owl:ObjectProperty, owl:DatatypeProperty .
            ex:Species a owl:Class .
            ex:Dog a ex:Species .
            ex:Fido a ex:Dog .
            ex:Thing a ex:OwlCls .
            ex:Anchor ex:rel ex:ObjOnly .
            ex:BlankTyped a [ a owl:Class ; owl:unionOf ( ex:OwlCls ) ] .
        """,
        format=RdfFormat.TURTLE,
        to_graph=ASSERTED_GRAPH,
    )
    return store


@pytest.mark.parametrize(
    ("iri", "expected_kind"),
    [
        (f"{EX}OwlCls", "OWL_CLASS"),
        (f"{EX}RdfsCls", "OWL_CLASS"),
        (f"{EX}ObjProp", "OBJECT_PROPERTY"),
        (f"{EX}SymOnly", "OBJECT_PROPERTY"),
        (f"{EX}DataProp", "DATATYPE_PROPERTY"),
        (f"{EX}AnnProp", "ANNOTATION_PROPERTY"),
        (f"{EX}RdfProp", "RDF_PROPERTY"),
        (f"{EX}FuncOnly", "RDF_PROPERTY"),
        (f"{EX}Ont", "ONTOLOGY"),
        (f"{EX}Dt", "DATATYPE"),
        (f"{EX}Punned", "OWL_CLASS"),
        (f"{EX}DataInvFunc", "DATATYPE_PROPERTY"),
        (f"{EX}ObjAndData", "OBJECT_PROPERTY"),
        (f"{EX}Dog", "OWL_CLASS"),
        (f"{OWL}Class", "UNKNOWN"),
        (f"{EX}Thing", "NAMED_INDIVIDUAL"),
        (f"{EX}ObjOnly", "UNKNOWN"),
        (f"{EX}BlankTyped", "UNKNOWN"),
    ],
)
async def test_semantic_kind_derivation(
    tmp_path: Path,
    iri: str,
    expected_kind: str,
) -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, _make_kind_store())

    meta = await repo.get_resource_metadata(iri)

    assert meta is not None
    assert meta.semantic_kind == expected_kind


async def test_punned_and_blank_typed_metadata_details(tmp_path: Path) -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, _make_kind_store())

    punned = await repo.get_resource_metadata(f"{EX}Punned")
    assert punned is not None
    assert punned.semantic_kind == "OWL_CLASS"
    assert set(punned.asserted_types) == {f"{OWL}Class", f"{OWL}NamedIndividual"}

    blank_typed = await repo.get_resource_metadata(f"{EX}BlankTyped")
    assert blank_typed is not None
    assert blank_typed.semantic_kind == "UNKNOWN"
    assert blank_typed.asserted_types == ()
    assert blank_typed.inferred_types == ()

    obj_only = await repo.get_resource_metadata(f"{EX}ObjOnly")
    assert obj_only is not None
    assert obj_only.source_graphs == ()


async def test_get_class_info_ignores_undeclared_vocabulary_terms(tmp_path: Path) -> None:
    store = _make_kind_store()
    # Explicitly declare rdfs:Class as owl:Class to confirm declared vocab terms still resolve.
    store.add(Quad(NamedNode(f"{RDFS}Class"), NamedNode(f"{RDF}type"), NamedNode(f"{OWL}Class"), ASSERTED_GRAPH))

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, store)

    assert await repo.get_class_info(f"{OWL}Class") is None
    assert await repo.get_class_info(f"{OWL}ObjectProperty") is None
    assert await repo.get_class_info(f"{RDFS}Class") is not None
    assert await repo.get_class_info(f"{EX}Dog") is not None


async def test_wine_bancroft_chardonnay_splits_asserted_and_inferred_types(
    wine_semantic_repo: OxigraphSemanticRepository,
) -> None:
    meta = await wine_semantic_repo.get_resource_metadata(f"{VIN}BancroftChardonnay")

    assert meta is not None
    assert meta.semantic_kind == "NAMED_INDIVIDUAL"
    assert meta.asserted_types == (f"{VIN}Chardonnay",)
    assert meta.inferred_types == (
        f"{FOOD}ConsumableThing",
        f"{FOOD}PotableLiquid",
        f"{VIN}Wine",
    )
    assert meta.source_graphs == (
        ASSERTED_GRAPH.value,
        INFERRED_GRAPH.value,
        LABELS_GRAPH.value,
    )


@pytest.mark.parametrize(
    ("local_name", "expected_kind", "expected_label"),
    [
        ("Wine", "OWL_CLASS", "wine"),
        ("locatedIn", "OBJECT_PROPERTY", None),
        ("yearValue", "DATATYPE_PROPERTY", None),
        ("hasMaker", "OBJECT_PROPERTY", None),
    ],
)
async def test_wine_schema_resources_kinds_and_preferred_label(
    wine_semantic_repo: OxigraphSemanticRepository,
    local_name: str,
    expected_kind: str,
    expected_label: str | None,
) -> None:
    meta = await wine_semantic_repo.get_resource_metadata(f"{VIN}{local_name}")

    assert meta is not None
    assert meta.semantic_kind == expected_kind
    if expected_label is not None:
        assert meta.preferred_label == expected_label


async def test_overlap_between_asserted_and_inferred_graphs_is_preserved(
    tmp_path: Path,
) -> None:
    store = Store()
    item = NamedNode(f"{EX}Item")
    rdf_type = NamedNode(f"{RDF}type")
    alpha = NamedNode(f"{EX}Alpha")
    beta = NamedNode(f"{EX}Beta")
    store.add(Quad(item, rdf_type, alpha, ASSERTED_GRAPH))
    store.add(Quad(item, rdf_type, alpha, INFERRED_GRAPH))
    store.add(Quad(item, rdf_type, beta, INFERRED_GRAPH))

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, store)

    meta = await repo.get_resource_metadata(f"{EX}Item")

    assert meta is not None
    assert meta.asserted_types == (f"{EX}Alpha",)
    assert meta.inferred_types == (f"{EX}Alpha", f"{EX}Beta")
    assert meta.source_graphs == (ASSERTED_GRAPH.value, INFERRED_GRAPH.value)


def test_recipe_fixture_tbox_matches_converter_schema() -> None:
    converter_store = _build_schema_store()
    fixture_store = Store()
    fixture_store.load(path=FIXTURE_RECIPE_TTL, format=RdfFormat.TURTLE)

    tbox_predicates = {f"{RDF}type", f"{RDFS}domain", f"{RDFS}range"}
    tbox_types = {
        f"{OWL}Ontology",
        f"{OWL}Class",
        f"{OWL}ObjectProperty",
        f"{OWL}DatatypeProperty",
    }

    def extract_tbox(store: Store) -> set[tuple[str, str, str]]:
        return {
            (quad.subject.value, quad.predicate.value, quad.object.value)
            for quad in store.quads_for_pattern(None, None, None, None)
            if quad.predicate.value in tbox_predicates
            and isinstance(quad.subject, NamedNode)
            and isinstance(quad.object, NamedNode)
            and (quad.predicate.value != f"{RDF}type" or quad.object.value in tbox_types)
        }

    assert extract_tbox(fixture_store) == extract_tbox(converter_store)


async def test_recipe_metadata_literals_descriptions_alt_labels_and_build_id(
    recipe_repos: tuple[OxigraphGraphRepository, OxigraphSemanticRepository, OntologyService, str],
) -> None:
    _, _, ontology_service, build_id = recipe_repos

    bowl = await ontology_service.get_resource_metadata(
        f"{FKG}recipe_test_sprout_bowl_0000000001"
    )
    assert bowl is not None
    assert bowl.semantic_kind == "NAMED_INDIVIDUAL"
    assert bowl.build_id == build_id
    assert bowl.preferred_label == "Test Sprout Bowl"
    assert [d.value for d in bowl.descriptions] == [
        "Test Regional; Breakfast; Vegetarian; 35 min; Serves 4; Easy"
    ]

    bowl_anns = {ann.predicate_iri: ann for ann in bowl.annotations}
    assert f"{RDFS}comment" not in bowl_anns
    assert f"{RDFS}label" not in bowl_anns

    for pred, expected_int in [
        (f"{FKG}prepTimeMinutes", 15),
        (f"{FKG}cookTimeMinutes", 20),
        (f"{FKG}totalTimeMinutes", 35),
    ]:
        val = bowl_anns[pred].value
        assert isinstance(val, TypedValue)
        assert val.datatype_iri == f"{XSD}integer"
        assert val.lexical_form == str(expected_int)
        assert val.normalized_value == expected_int
        assert type(val.normalized_value) is int

    for pred, expected_str in [
        (f"{FKG}servings", "4"),
        (f"{FKG}difficulty", "Easy"),
        (f"{FKG}sourceUrl", "https://example.org/recipes/test-sprout-bowl"),
        (f"{FKG}externalId", "EX-REC-001"),
    ]:
        val = bowl_anns[pred].value
        assert isinstance(val, TypedValue)
        assert val.datatype_iri == f"{XSD}string"
        assert val.lexical_form == expected_str
        assert val.normalized_value == expected_str

    idli = await ontology_service.get_resource_metadata(
        f"{FKG}recipe_test_oat_idli_0000000002"
    )
    assert idli is not None
    idli_anns = {ann.predicate_iri: ann for ann in idli.annotations}
    ferment = idli_anns[f"{FKG}fermentTimeMinutes"].value
    assert isinstance(ferment, TypedValue)
    assert ferment.datatype_iri == f"{XSD}integer"
    assert ferment.lexical_form == "480"
    assert ferment.normalized_value == 480

    beans = await ontology_service.get_resource_metadata(
        f"{FKG}ing_sprouted_beans_0000000001"
    )
    assert beans is not None
    alt_anns = [ann for ann in beans.annotations if ann.predicate_iri == f"{SKOS}altLabel"]
    assert len(alt_anns) == 1
    alt_val = alt_anns[0].value
    assert isinstance(alt_val, TypedValue)
    assert alt_val.lexical_form == "अंकुरित दाल"
    assert alt_val.language == "hi"
    assert alt_anns[0].language == "hi"
    assert alt_val.datatype_iri == f"{RDF}langString"


async def test_literal_normalization_strict_xsd_rules(tmp_path: Path) -> None:
    store = Store()
    subj = NamedNode(f"{EX}Literals")
    int_types = [
        "integer",
        "int",
        "long",
        "short",
        "byte",
        "positiveInteger",
        "negativeInteger",
        "nonPositiveInteger",
        "nonNegativeInteger",
        "unsignedLong",
        "unsignedInt",
        "unsignedShort",
        "unsignedByte",
    ]
    for idx, xsd_type in enumerate(int_types):
        store.add(
            Quad(
                subj,
                NamedNode(f"{EX}int_{xsd_type}"),
                Literal(str(idx + 1) if xsd_type != "negativeInteger" else "-1", datatype=NamedNode(f"{XSD}{xsd_type}")),
                ASSERTED_GRAPH,
            )
        )

    cases = [
        ("bad_underscore", "1_000", f"{XSD}integer"),
        ("bad_spaces", " 15 ", f"{XSD}integer"),
        ("bad_newline", "15\n", f"{XSD}integer"),
        ("bad_alpha", "abc", f"{XSD}integer"),
        ("dec_ok", "12.50", f"{XSD}decimal"),
        ("dec_exp_bad", "1e5", f"{XSD}decimal"),
        ("dec_precision_loss", "12345678901234567890.01", f"{XSD}decimal"),
        ("dec_non_dyadic", "0.1", f"{XSD}decimal"),
        ("dec_price", "19.99", f"{XSD}decimal"),
        ("dec_trailing_zero", "1.50", f"{XSD}decimal"),
        ("flt_ok", "1.5", f"{XSD}float"),
        ("flt_out_of_range", "1e40", f"{XSD}float"),
        ("dbl_ok", "2.5e2", f"{XSD}double"),
        ("dbl_nan", "NaN", f"{XSD}double"),
        ("dbl_inf", "INF", f"{XSD}double"),
        ("bool_true", "true", f"{XSD}boolean"),
        ("bool_one", "1", f"{XSD}boolean"),
        ("bool_false", "false", f"{XSD}boolean"),
        ("bool_zero", "0", f"{XSD}boolean"),
        ("bool_bad", "TRUE", f"{XSD}boolean"),
        ("unknown_dt", "2026-01-01", f"{XSD}date"),
    ]
    for name, lex, dt in cases:
        store.add(
            Quad(subj, NamedNode(f"{EX}{name}"), Literal(lex, datatype=NamedNode(dt)), ASSERTED_GRAPH)
        )

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, store)

    meta = await repo.get_resource_metadata(f"{EX}Literals")
    assert meta is not None
    by_pred = {ann.predicate_iri: ann.value for ann in meta.annotations}

    for idx, xsd_type in enumerate(int_types):
        val = by_pred[f"{EX}int_{xsd_type}"]
        assert isinstance(val, TypedValue)
        expected = -1 if xsd_type == "negativeInteger" else idx + 1
        assert val.normalized_value == expected
        assert type(val.normalized_value) is int

    assert by_pred[f"{EX}bad_underscore"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}bad_underscore"].lexical_form == "1_000"  # type: ignore[union-attr]
    assert by_pred[f"{EX}bad_spaces"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}bad_newline"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}bad_alpha"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_ok"].normalized_value == 12.5  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_exp_bad"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_precision_loss"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_precision_loss"].lexical_form == "12345678901234567890.01"  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_non_dyadic"].normalized_value == 0.1  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_non_dyadic"].lexical_form == "0.1"  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_price"].normalized_value == 19.99  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_price"].lexical_form == "19.99"  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_trailing_zero"].normalized_value == 1.5  # type: ignore[union-attr]
    assert by_pred[f"{EX}dec_trailing_zero"].lexical_form == "1.5"  # type: ignore[union-attr]
    assert by_pred[f"{EX}flt_ok"].normalized_value == 1.5  # type: ignore[union-attr]
    assert by_pred[f"{EX}flt_out_of_range"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}dbl_ok"].normalized_value == 250.0  # type: ignore[union-attr]
    assert by_pred[f"{EX}dbl_nan"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}dbl_inf"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}bool_true"].normalized_value is True  # type: ignore[union-attr]
    assert by_pred[f"{EX}bool_one"].normalized_value is True  # type: ignore[union-attr]
    assert by_pred[f"{EX}bool_false"].normalized_value is False  # type: ignore[union-attr]
    assert by_pred[f"{EX}bool_zero"].normalized_value is False  # type: ignore[union-attr]
    assert by_pred[f"{EX}bool_bad"].normalized_value is None  # type: ignore[union-attr]
    assert by_pred[f"{EX}unknown_dt"].normalized_value is None  # type: ignore[union-attr]


def test_normalize_literal_value_enforces_xsd_bounds_and_exact_decimal() -> None:
    out_of_range_cases = [
        ("2147483648", f"{XSD}int"),
        ("-2147483649", f"{XSD}int"),
        ("9223372036854775808", f"{XSD}long"),
        ("-9223372036854775809", f"{XSD}long"),
        ("32768", f"{XSD}short"),
        ("-32769", f"{XSD}short"),
        ("999", f"{XSD}byte"),
        ("-129", f"{XSD}byte"),
        ("0", f"{XSD}positiveInteger"),
        ("5", f"{XSD}negativeInteger"),
        ("1", f"{XSD}nonPositiveInteger"),
        ("-1", f"{XSD}nonNegativeInteger"),
        ("-1", f"{XSD}unsignedLong"),
        ("18446744073709551616", f"{XSD}unsignedLong"),
        ("4294967296", f"{XSD}unsignedInt"),
        ("-1", f"{XSD}unsignedInt"),
        ("65536", f"{XSD}unsignedShort"),
        ("-1", f"{XSD}unsignedShort"),
        ("256", f"{XSD}unsignedByte"),
        ("-1", f"{XSD}unsignedByte"),
        ("1e40", f"{XSD}float"),
        ("-1e40", f"{XSD}float"),
        ("12345678901234567890.01", f"{XSD}decimal"),
    ]
    for lexical, datatype_iri in out_of_range_cases:
        assert _normalize_literal_value(lexical, datatype_iri) is None

    in_range_cases = [
        ("2147483647", f"{XSD}int", 2_147_483_647),
        ("-2147483648", f"{XSD}int", -2_147_483_648),
        ("127", f"{XSD}byte", 127),
        ("-128", f"{XSD}byte", -128),
        ("255", f"{XSD}unsignedByte", 255),
        ("0", f"{XSD}unsignedByte", 0),
        ("1", f"{XSD}positiveInteger", 1),
        ("-1", f"{XSD}negativeInteger", -1),
        ("0", f"{XSD}nonPositiveInteger", 0),
        ("0", f"{XSD}nonNegativeInteger", 0),
        ("12.50", f"{XSD}decimal", 12.5),
        ("0.1", f"{XSD}decimal", 0.1),
        ("19.99", f"{XSD}decimal", 19.99),
        ("1.50", f"{XSD}decimal", 1.5),
        ("3.4028234663852886e38", f"{XSD}float", 3.4028234663852886e38),
        ("1e40", f"{XSD}double", 1e40),
    ]
    for lexical, datatype_iri, expected in in_range_cases:
        assert _normalize_literal_value(lexical, datatype_iri) == expected

    assert _normalize_literal_value("1", f"{XSD}boolean") is True
    assert _normalize_literal_value("0", f"{XSD}boolean") is False


async def test_graphql_resource_metadata_exposes_annotation_datatype(
    recipe_repos: tuple[OxigraphGraphRepository, OxigraphSemanticRepository, OntologyService, str],
) -> None:
    graph_repo, semantic_repo, ontology_service, build_id = recipe_repos
    profile = load_ontology_profile(Path("config/fkg-spike-profile.yaml"))
    context = {
        "graph_service": GraphService(graph_repo, profile),
        "semantic_repository": semantic_repo,
        "ontology_service": ontology_service,
        "active_build_id": build_id,
        "role": "operator",
    }
    query = """
        query RecipeMeta($iri: String!) {
          get_resource_metadata(iri: $iri) {
            semantic_kind
            build_id
            descriptions { value language }
            annotations { predicate_iri value language datatype }
          }
        }
    """

    bowl_res = await schema.execute(
        query,
        variable_values={"iri": f"{FKG}recipe_test_sprout_bowl_0000000001"},
        context_value=context,
    )
    assert bowl_res.errors is None
    assert bowl_res.data is not None
    bowl = bowl_res.data["get_resource_metadata"]
    assert bowl["semantic_kind"] == "NAMED_INDIVIDUAL"
    assert bowl["build_id"] == build_id
    assert bowl["descriptions"] == [
        {
            "value": "Test Regional; Breakfast; Vegetarian; 35 min; Serves 4; Easy",
            "language": "en",
        }
    ]
    anns = {a["predicate_iri"]: a for a in bowl["annotations"]}
    assert anns[f"{FKG}prepTimeMinutes"] == {
        "predicate_iri": f"{FKG}prepTimeMinutes",
        "value": "15",
        "language": None,
        "datatype": f"{XSD}integer",
    }
    assert anns[f"{FKG}cookTimeMinutes"]["value"] == "20"
    assert anns[f"{FKG}cookTimeMinutes"]["datatype"] == f"{XSD}integer"
    assert anns[f"{FKG}totalTimeMinutes"]["value"] == "35"
    assert anns[f"{FKG}totalTimeMinutes"]["datatype"] == f"{XSD}integer"
    assert anns[f"{FKG}servings"]["value"] == "4"
    assert anns[f"{FKG}servings"]["datatype"] == f"{XSD}string"
    assert anns[f"{FKG}difficulty"]["value"] == "Easy"
    assert anns[f"{FKG}difficulty"]["datatype"] == f"{XSD}string"
    assert anns[f"{FKG}sourceUrl"]["value"] == "https://example.org/recipes/test-sprout-bowl"
    assert anns[f"{FKG}sourceUrl"]["datatype"] == f"{XSD}string"
    assert anns[f"{FKG}externalId"]["value"] == "EX-REC-001"
    assert anns[f"{FKG}externalId"]["datatype"] == f"{XSD}string"
    assert f"{RDFS}comment" not in anns

    idli_res = await schema.execute(
        query,
        variable_values={"iri": f"{FKG}recipe_test_oat_idli_0000000002"},
        context_value=context,
    )
    assert idli_res.errors is None
    assert idli_res.data is not None
    idli_anns = {a["predicate_iri"]: a for a in idli_res.data["get_resource_metadata"]["annotations"]}
    assert idli_anns[f"{FKG}fermentTimeMinutes"] == {
        "predicate_iri": f"{FKG}fermentTimeMinutes",
        "value": "480",
        "language": None,
        "datatype": f"{XSD}integer",
    }


async def test_preferred_label_and_unknown_build_id_normalization(tmp_path: Path) -> None:
    store = Store()
    node = NamedNode(f"{EX}Multi")
    store.add(Quad(node, NamedNode(f"{RDFS}label"), Literal("Alpha", language="fr"), DefaultGraph()))
    store.add(Quad(node, NamedNode(f"{RDFS}label"), Literal("Zebra", language="en"), DefaultGraph()))
    store.add(Quad(node, NamedNode(f"{RDF}type"), NamedNode(f"{OWL}Class"), DefaultGraph()))

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, store)

    service_unknown = OntologyService(repo, profile, build_id="unknown")
    meta_unknown = await service_unknown.get_resource_metadata(f"{EX}Multi")
    assert meta_unknown is not None
    assert meta_unknown.preferred_label == "Zebra"
    assert meta_unknown.build_id is None
    assert meta_unknown.source_graphs == ("default",)

    service_empty = OntologyService(repo, profile, build_id="")
    meta_empty = await service_empty.get_resource_metadata(f"{EX}Multi")
    assert meta_empty is not None
    assert meta_empty.build_id is None

    service_none = OntologyService(repo, profile, build_id=None)
    meta_none = await service_none.get_resource_metadata(f"{EX}Multi")
    assert meta_none is not None
    assert meta_none.build_id is None

    assert await service_none.get_resource_metadata(f"{EX}DoesNotExist") is None


async def test_graphql_fallback_ontology_service_passes_active_build_id(tmp_path: Path) -> None:
    store = Store()
    node = NamedNode(f"{EX}FallbackNode")
    store.add(Quad(node, NamedNode(f"{RDF}type"), NamedNode(f"{OWL}Class"), ASSERTED_GRAPH))

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    semantic_repo = OxigraphSemanticRepository(profile, settings, store)
    graph_repo = OxigraphGraphRepository(profile, settings, store)

    result = await schema.execute(
        """
        query FallbackBuild($iri: String!) {
          get_resource_metadata(iri: $iri) {
            build_id
          }
        }
        """,
        variable_values={"iri": f"{EX}FallbackNode"},
        context_value={
            "graph_service": GraphService(graph_repo, profile),
            "semantic_repository": semantic_repo,
            "active_build_id": "ctx-build-123",
            "role": "operator",
        },
    )
    assert result.errors is None
    assert result.data is not None
    assert result.data["get_resource_metadata"]["build_id"] == "ctx-build-123"


async def test_duplicate_literal_across_named_graphs_is_deduplicated(tmp_path: Path) -> None:
    store = Store()
    node = NamedNode(f"{EX}DupLit")
    lbl = Literal("Shared", language="en")
    note = Literal("42", datatype=NamedNode(f"{XSD}integer"))
    for graph in (ASSERTED_GRAPH, INFERRED_GRAPH, LABELS_GRAPH):
        store.add(Quad(node, NamedNode(f"{RDFS}label"), lbl, graph))
        store.add(Quad(node, NamedNode(f"{EX}score"), note, graph))

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, store)

    meta = await repo.get_resource_metadata(f"{EX}DupLit")
    assert meta is not None
    assert len(meta.labels) == 1
    assert meta.labels[0].value == "Shared"
    assert len(meta.annotations) == 1
    assert meta.annotations[0].predicate_iri == f"{EX}score"
    assert meta.source_graphs == (
        ASSERTED_GRAPH.value,
        INFERRED_GRAPH.value,
        LABELS_GRAPH.value,
    )


async def test_types_only_in_labels_or_imports_graph_are_asserted(tmp_path: Path) -> None:
    store = Store()
    rdf_type = NamedNode(f"{RDF}type")
    imports_graph = NamedNode("urn:fkg:graph:imports:abc123")
    lbl_only = NamedNode(f"{EX}LblOnly")
    imp_only = NamedNode(f"{EX}ImpOnly")
    kind_a = NamedNode(f"{EX}KindA")
    kind_b = NamedNode(f"{EX}KindB")
    store.add(Quad(lbl_only, rdf_type, kind_a, LABELS_GRAPH))
    store.add(Quad(imp_only, rdf_type, kind_b, imports_graph))

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, store)

    lbl_meta = await repo.get_resource_metadata(lbl_only.value)
    assert lbl_meta is not None
    assert lbl_meta.asserted_types == (kind_a.value,)
    assert lbl_meta.inferred_types == ()

    imp_meta = await repo.get_resource_metadata(imp_only.value)
    assert imp_meta is not None
    assert imp_meta.asserted_types == (kind_b.value,)
    assert imp_meta.inferred_types == ()


def test_resource_metadata_honors_expired_deadline_and_stops_usage_probe(tmp_path: Path) -> None:
    store = Store()
    rdf_type = NamedNode(f"{RDF}type")
    hub_cls = NamedNode(f"{EX}HubClass")
    store.add(Quad(hub_cls, NamedNode(f"{RDFS}label"), Literal("Hub"), ASSERTED_GRAPH))
    for idx in range(50):
        store.add(Quad(NamedNode(f"{EX}inst_{idx}"), rdf_type, hub_cls, ASSERTED_GRAPH))

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))

    class SpyStore:
        def __init__(self, inner: Store) -> None:
            self._inner = inner
            self.usage_probe_yielded = 0

        def quads_for_pattern(
            self,
            subject: Any,
            predicate: Any,
            obj: Any,
            graph: Any,
        ) -> Iterator[Quad]:
            is_usage_probe = subject is None and predicate == rdf_type and obj == hub_cls
            for quad in self._inner.quads_for_pattern(subject, predicate, obj, graph):
                if is_usage_probe:
                    self.usage_probe_yielded += 1
                yield quad

    spy = SpyStore(store)
    repo = OxigraphSemanticRepository(profile, settings, spy)  # type: ignore[arg-type]

    with pytest.raises(TimeoutError):
        repo._get_resource_metadata(hub_cls.value, deadline=time.monotonic() - 1.0)

    meta = repo._get_resource_metadata(hub_cls.value)
    assert meta is not None
    assert meta.semantic_kind == "OWL_CLASS"
    assert spy.usage_probe_yielded == 1
