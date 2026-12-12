"""Pre-fix failing tests and regression coverage for C5 build status and path steps."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from pyoxigraph import NamedNode, RdfFormat, Store

from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings
from api.graphql_schema import schema
from domain.ontology_profile import load_ontology_profile
from ingestion.reasoning import materialize_semantics
from main import app
from services.graph_service import GraphService
from tests.fakes import FakeGraphRepository

WINE = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#"


@pytest.fixture(autouse=True)
def reset_app_state():
    yield
    for attr in ("store_open", "graph_service", "semantic_repository", "active_build_id"):
        if hasattr(app.state, attr):
            delattr(app.state, attr)


@pytest.mark.asyncio
async def test_get_build_status_does_not_invent_consistency_from_inferred_triples(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build_id = "bld_wine_test"
    build_dir = tmp_path / "builds" / build_id
    build_dir.mkdir(parents=True)
    (build_dir / "store-manifest.json").write_text(
        json.dumps(
            {
                "build_id": build_id,
                "reasoning_profile": "rdfs-wine-parity",
                "triple_count": 3648,
                "inferred_triple_count": 791,
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("RDF_STORE_PATH", str(tmp_path))
    profile = load_ontology_profile()
    service = GraphService(FakeGraphRepository([], []), profile)

    result = await schema.execute(
        """
        query {
          get_build_status {
            build_id
            status
            consistency
            triple_count
            inferred_count
            semantic_profile
            reasoner_status
            reasoner_name
            validation_summary
          }
        }
        """,
        context_value={
            "graph_service": service,
            "role": "operator",
            "active_build_id": build_id,
        },
    )

    assert result.errors is None
    assert result.data is not None
    status = result.data["get_build_status"]
    assert status["build_id"] == build_id
    assert status["triple_count"] == 3648
    assert status["inferred_count"] == 791
    assert status["consistency"] == "unknown"
    assert status["validation_summary"] == "unknown"
    assert status["reasoner_name"] == "rdfs-wine-parity"
    assert status["status"] == "unknown"
    assert status["reasoner_status"] == "unknown"


@pytest.mark.asyncio
async def test_get_build_status_without_manifest_returns_unknown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RDF_STORE_PATH", str(tmp_path))
    profile = load_ontology_profile()
    service = GraphService(FakeGraphRepository([], []), profile)

    result = await schema.execute(
        """
        query {
          get_build_status {
            build_id
            status
            consistency
            reasoner_status
            reasoner_name
            validation_summary
          }
        }
        """,
        context_value={
            "graph_service": service,
            "role": "operator",
            "active_build_id": "missing_bld",
        },
    )

    assert result.errors is None
    assert result.data is not None
    status = result.data["get_build_status"]
    assert status["status"] == "unknown"
    assert status["consistency"] == "unknown"
    assert status["validation_summary"] == "unknown"
    assert status["reasoner_status"] == "unknown"
    assert status["reasoner_name"] is None


@pytest.mark.asyncio
async def test_readiness_does_not_guess_reasoner_status_from_inferred_count(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build_id = "bld_unrecorded_reasoner"
    build_dir = tmp_path / "builds" / build_id
    build_dir.mkdir(parents=True)
    (tmp_path / "current.json").write_text(
        json.dumps({"build_id": build_id, "triple_count": 100}),
        encoding="utf-8",
    )
    (build_dir / "store-manifest.json").write_text(
        json.dumps({"triple_count": 100, "inferred_triple_count": 25}),
        encoding="utf-8",
    )

    monkeypatch.setenv("RDF_STORE_PATH", str(tmp_path))
    profile = load_ontology_profile()
    app.state.store_open = True
    app.state.graph_service = GraphService(FakeGraphRepository([], []), profile)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/health/readiness")

    assert response.status_code == 200
    data = response.json()
    assert data["reasoner_status"] == "unknown"
    assert data["consistency"] == "unknown"
    assert data["validation_summary"] == "unknown"


@pytest.mark.asyncio
async def test_find_path_returns_hop_direction_and_provenance_on_real_store(
    tmp_path: Path,
) -> None:
    store = Store()
    store.load(
        input=f"""
            @prefix wine: <{WINE}> .
            @prefix owl: <http://www.w3.org/2002/07/owl#> .
            @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

            wine:Region a owl:Class .
            wine:Wine a owl:Class .
            wine:locatedIn a owl:ObjectProperty ; rdfs:label "locatedIn"@en .
            wine:adjacentRegion a owl:SymmetricProperty ; rdfs:label "adjacentRegion"@en .

            wine:USRegion a wine:Region ; rdfs:label "USRegion"@en .
            wine:CaliforniaRegion a wine:Region ;
                rdfs:label "California Region"@en ;
                wine:locatedIn wine:USRegion .
            wine:BancroftChardonnay a wine:Wine ;
                rdfs:label "Bancroft Chardonnay"@en ;
                wine:locatedIn wine:CaliforniaRegion .

            wine:MendocinoRegion a wine:Region ;
                rdfs:label "Mendocino Region"@en ;
                wine:adjacentRegion wine:SonomaRegion .
            wine:SonomaRegion a wine:Region ; rdfs:label "Sonoma Region"@en .
        """,
        format=RdfFormat.TURTLE,
        to_graph=NamedNode("urn:fkg:graph:asserted"),
    )
    materialize_semantics(store, "rdfs-wine-parity")

    profile = load_ontology_profile()
    repo = OxigraphGraphRepository(profile, OxigraphSettings(tmp_path, ("en", "ANY")), store)
    service = GraphService(repo, profile)

    query = """
        query FindPath($sourceId: ID!, $targetId: ID!) {
          find_path(source_id: $sourceId, target_id: $targetId) {
            status
            path {
              entities { id }
              relations
              steps {
                source { id }
                target { id }
                relation
                direction
                predicate_iri
                predicate_label
                is_inferred
                source_graph
                explanation_handle
              }
            }
          }
        }
    """

    incoming_result = await schema.execute(
        query,
        variable_values={
            "sourceId": f"{WINE}USRegion",
            "targetId": f"{WINE}BancroftChardonnay",
        },
        context_value={"graph_service": service, "role": "operator"},
    )
    assert incoming_result.errors is None
    assert incoming_result.data is not None
    incoming_path = incoming_result.data["find_path"]["path"]
    assert len(incoming_path["steps"]) == 2
    assert incoming_path["steps"][0]["direction"] == "INCOMING"
    assert incoming_path["steps"][0]["source"]["id"] == f"{WINE}CaliforniaRegion"
    assert incoming_path["steps"][0]["target"]["id"] == f"{WINE}USRegion"
    assert incoming_path["steps"][0]["relation"] == "locatedIn"
    assert incoming_path["steps"][0]["predicate_iri"] == f"{WINE}locatedIn"
    assert incoming_path["steps"][0]["predicate_label"] == "locatedIn"
    assert incoming_path["steps"][0]["is_inferred"] is False
    assert incoming_path["steps"][0]["source_graph"] == "urn:fkg:graph:asserted"
    assert incoming_path["steps"][0]["explanation_handle"] is None

    assert incoming_path["steps"][1]["direction"] == "INCOMING"
    assert incoming_path["steps"][1]["source"]["id"] == f"{WINE}BancroftChardonnay"
    assert incoming_path["steps"][1]["target"]["id"] == f"{WINE}CaliforniaRegion"
    assert incoming_path["steps"][1]["is_inferred"] is False
    assert incoming_path["steps"][1]["source_graph"] == "urn:fkg:graph:asserted"

    inferred_result = await schema.execute(
        query,
        variable_values={
            "sourceId": f"{WINE}SonomaRegion",
            "targetId": f"{WINE}MendocinoRegion",
        },
        context_value={"graph_service": service, "role": "operator"},
    )
    assert inferred_result.errors is None
    assert inferred_result.data is not None
    inferred_path = inferred_result.data["find_path"]["path"]
    assert len(inferred_path["steps"]) == 1
    inferred_step = inferred_path["steps"][0]
    assert inferred_step["direction"] == "OUTGOING"
    assert inferred_step["source"]["id"] == f"{WINE}SonomaRegion"
    assert inferred_step["target"]["id"] == f"{WINE}MendocinoRegion"
    assert inferred_step["relation"] == "adjacentRegion"
    assert inferred_step["is_inferred"] is True
    assert inferred_step["source_graph"] == "urn:fkg:graph:inferred"
