"""Shared temporary on-disk Oxigraph store fixture for integration tests."""

from __future__ import annotations

import gc
from collections.abc import Iterator
from pathlib import Path

import pytest
from pyoxigraph import Store

from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings
from adapters.oxigraph.semantic_repository import OxigraphSemanticRepository
from domain.ontology_profile import OntologyPackage, load_ontology_profile
from ingestion.build_store import build_store

WINE = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#"
SKOS = "http://www.w3.org/2004/02/skos/core#"

HUB_IRI = f"{WINE}Hub"
TAIL_HUB_IRI = f"{WINE}TailHub"
NODE_A_IRI = f"{WINE}NodeA"
NODE_Z_IRI = f"{WINE}NodeZ"
ALT_REGION_IRI = f"{WINE}AltRegion"
COMP_A_IRI = f"{WINE}CompA"
COMP_B_IRI = f"{WINE}CompB"
COUNTED_CLASS_IRI = f"{WINE}CountedClass"
COUNTED_PROPERTY_IRI = f"{WINE}adjacentRegion"

LEAF_IRIS: tuple[str, ...] = tuple(f"{WINE}Leaf{index}" for index in range(30))
OBJECT_ONLY_FIRST_IRIS: tuple[str, ...] = tuple(
    f"{WINE}AAA_ObjOnly{index}" for index in range(3)
)
OBJECT_ONLY_LAST_IRIS: tuple[str, ...] = tuple(
    f"{WINE}zzObjOnly{index}" for index in range(3)
)
TAIL_ITEM_IRIS: tuple[str, ...] = tuple(f"{WINE}TailItem{index}" for index in range(5))
SHARED_NEIGHBOR_IRIS: tuple[str, ...] = (
    f"{WINE}Wine",
    *(f"{WINE}Shared{index}" for index in range(9)),
)
FIXTURE_CLASS_IRIS: tuple[str, ...] = (
    f"{WINE}Wine",
    f"{WINE}Winery",
    f"{WINE}Region",
    f"{WINE}WineGrape",
    f"{WINE}RedWine",
    f"{WINE}WhiteWine",
    COUNTED_CLASS_IRI,
    *(f"{WINE}Class{index:02d}" for index in range(8, 13)),
)


def _fixture_turtle() -> str:
    lines = [
        f"@prefix vin: <{WINE}> .",
        f"@prefix skos: <{SKOS}> .",
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        "",
        "vin:Wine a owl:Class .",
        "vin:Winery a owl:Class .",
        "vin:Region a owl:Class .",
        "vin:WineGrape a owl:Class .",
        "vin:RedWine a owl:Class ; rdfs:subClassOf vin:Wine .",
        "vin:WhiteWine a owl:Class ; rdfs:subClassOf vin:Wine .",
        "vin:CountedClass a owl:Class .",
        *(f"vin:Class{index:02d} a owl:Class ." for index in range(8, 13)),
        "",
        "vin:adjacentRegion a owl:ObjectProperty ; rdfs:label \"adjacent region\"@en .",
        "vin:hasMaker a owl:ObjectProperty ; rdfs:label \"has maker\"@en .",
        "vin:locatedIn a owl:ObjectProperty ; rdfs:label \"located in\"@en .",
        "vin:madeFromGrape a owl:ObjectProperty ; rdfs:label \"made from grape\"@en .",
        "",
        'vin:Hub a vin:Region ; rdfs:label "Hub"@en .',
        *(f'vin:Hub vin:adjacentRegion vin:Leaf{index} .' for index in range(30)),
        *(
            f'vin:Leaf{index} a vin:Region ; rdfs:label "Leaf {index}"@en .'
            for index in range(30)
        ),
        *(f"vin:Hub vin:adjacentRegion vin:AAA_ObjOnly{index} ." for index in range(3)),
        "",
        'vin:TailHub a vin:Region ; rdfs:label "Tail Hub"@en .',
        *(f"vin:TailHub vin:adjacentRegion vin:TailItem{index} ." for index in range(5)),
        *(
            f'vin:TailItem{index} a vin:Region ; rdfs:label "Tail Item {index}"@en .'
            for index in range(5)
        ),
        *(f"vin:TailHub vin:adjacentRegion vin:zzObjOnly{index} ." for index in range(3)),
        "",
        'vin:NodeA a vin:Region ; rdfs:label "Node A"@en ; vin:adjacentRegion vin:Hub .',
        'vin:NodeZ a vin:Region ; rdfs:label "Node Z"@en .',
        "",
        'vin:AltRegion a vin:Region ; rdfs:label "Primary Region"@en ; skos:altLabel "Hidden Alias"@en .',
        "",
        'vin:SampleMaker a vin:Winery ; rdfs:label "Sample Maker"@en .',
        'vin:SampleGrape a vin:WineGrape ; rdfs:label "Sample Grape"@en .',
        *(
            f'vin:Shared{index} a vin:Region ; rdfs:label "Shared {index}"@en .'
            for index in range(9)
        ),
        'vin:CompA a vin:Wine, vin:RedWine ; rdfs:label "Compare A"@en ; rdfs:comment "Only A"@en .',
        'vin:CompB a vin:Wine, vin:WhiteWine ; rdfs:label "Compare B"@en ; vin:hasMaker vin:SampleMaker .',
        *(f"vin:CompA vin:locatedIn vin:Shared{index} ." for index in range(9)),
        *(f"vin:CompB vin:locatedIn vin:Shared{index} ." for index in range(9)),
        "",
        *(
            f'vin:CountedInst{index} a vin:CountedClass ; rdfs:label "Counted {index}"@en .'
            for index in range(12)
        ),
        *(
            f'vin:Inst{index:02d} a vin:Class{index:02d} ; rdfs:label "Inst {index:02d}"@en .'
            for index in range(8, 13)
        ),
    ]
    return "\n".join(lines) + "\n"


def build_real_store(root: Path) -> Path:
    """Build and promote a temporary on-disk store with deterministic fixture data."""
    source_path = root / "fixture.ttl"
    source_path.write_text(_fixture_turtle(), encoding="utf-8")
    manifest_path = root / "sources.yaml"
    manifest_path.write_text(
        """version: 1
sources:
  - path: fixture.ttl
    format: turtle
    graph: urn:fkg:graph:asserted
reasoning_profile: none
""",
        encoding="utf-8",
    )
    store_root = root / "oxigraph"
    build_store(manifest_path, store_root)
    return store_root


def load_wine_profile() -> OntologyPackage:
    return load_ontology_profile(Path("config/wine-profile.yaml"))


def open_graph_repository(
    store_root: Path,
    profile: OntologyPackage | None = None,
) -> OxigraphGraphRepository:
    settings = OxigraphSettings(store_root, ("en", "ANY"))
    return OxigraphGraphRepository(profile or load_wine_profile(), settings)


def open_semantic_repository(
    store_root: Path,
    profile: OntologyPackage | None = None,
    store: Store | None = None,
) -> OxigraphSemanticRepository:
    settings = OxigraphSettings(store_root, ("en", "ANY"))
    return OxigraphSemanticRepository(profile or load_wine_profile(), settings, store)


@pytest.fixture(scope="module")
def real_store_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build_real_store(tmp_path_factory.mktemp("real_store"))


@pytest.fixture(scope="module")
def real_graph_repository(
    real_store_root: Path,
) -> Iterator[OxigraphGraphRepository]:
    repository = open_graph_repository(real_store_root)
    try:
        yield repository
    finally:
        del repository
        gc.collect()


@pytest.fixture(scope="module")
def real_semantic_repository(
    real_store_root: Path,
) -> Iterator[OxigraphSemanticRepository]:
    repository = open_semantic_repository(real_store_root)
    try:
        yield repository
    finally:
        del repository
        gc.collect()
