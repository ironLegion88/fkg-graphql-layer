"""Tests for GraphQLErrorCode completeness, build_id propagation, readiness consistency, and auth error codes."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import strawberry

from api.graphql_schema import schema
from api.security import GraphQLSafetyExtension
from domain.ontology_profile import load_ontology_profile
from ingestion.build_store import build_store
from main import app
from services.exceptions import GraphBackendError, GraphQLErrorCode
from services.graph_service import GraphService
from tests.fakes import FakeGraphRepository
from tests.shared.graphql_fixtures import GQ_115_ERROR_CODES

EXPECTED_ERROR_CODES = set(GQ_115_ERROR_CODES) | {"BUDGET_EXHAUSTED", "INTERNAL_ERROR"}
VALID_WINE_IRI = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#DemoWine"
VALID_WINERY_IRI = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#DemoWinery"


@pytest.fixture
def fake_service() -> GraphService:
    repo = FakeGraphRepository([], [])
    return GraphService(repo, load_ontology_profile())


@pytest.fixture(autouse=True)
def reset_app_state():
    yield
    for attr in ("store_open", "graph_service", "semantic_repository", "active_build_id"):
        if hasattr(app.state, attr):
            delattr(app.state, attr)


def test_all_error_codes_are_valid_enum_members() -> None:
    """Verify GraphQLErrorCode enum contains all 16 GQ-115 codes plus operational codes."""
    actual_codes = {member.value for member in GraphQLErrorCode}
    assert GQ_115_ERROR_CODES.issubset(actual_codes)
    assert len(GraphQLErrorCode) == 18, f"Expected 18 error codes, got {len(GraphQLErrorCode)}"
    for code_str in EXPECTED_ERROR_CODES:
        enum_member = GraphQLErrorCode(code_str)
        assert enum_member.value == code_str
        assert getattr(GraphQLErrorCode, code_str) == enum_member
    assert actual_codes == EXPECTED_ERROR_CODES


@pytest.mark.asyncio
async def test_build_id_populated_in_get_active_profile(fake_service: GraphService) -> None:
    """Verify get_active_profile populates build_id from GraphQL context."""
    query = """
    query {
        get_active_profile {
            build_id
            metadata {
                package_id
            }
        }
    }
    """
    result = await schema.execute(
        query,
        context_value={
            "graph_service": fake_service,
            "active_build_id": "build-20260921-prod-01",
            "role": "operator",
        },
    )
    assert not result.errors
    assert result.data is not None
    assert result.data["get_active_profile"]["build_id"] == "build-20260921-prod-01"


@pytest.mark.asyncio
async def test_build_id_none_when_omitted_in_context(fake_service: GraphService) -> None:
    """Verify get_active_profile gracefully returns None if active_build_id is absent from context."""
    query = """
    query {
        get_active_profile {
            build_id
            metadata {
                package_id
            }
        }
    }
    """
    result = await schema.execute(
        query,
        context_value={
            "graph_service": fake_service,
            "role": "operator",
        },
    )
    assert not result.errors
    assert result.data is not None
    assert result.data["get_active_profile"]["build_id"] is None


@pytest.mark.asyncio
async def test_build_id_populated_end_to_end_from_active_store(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """End-to-end verification that get_active_profile returns active build_id from promoted store."""
    (tmp_path / "source.ttl").write_text(
        """
        @prefix wine: <http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        wine:Wine a owl:Class .
        """,
        encoding="utf-8",
    )
    (tmp_path / "sources.yaml").write_text(
        """
        version: 1
        sources:
          - path: source.ttl
            format: turtle
            graph: urn:test:asserted
        reasoning_profile: rdfs-wine-parity
        """,
        encoding="utf-8",
    )
    store_root = tmp_path / "output"
    build_store(tmp_path / "sources.yaml", store_root)
    build_id = json.loads((store_root / "current.json").read_text())["build_id"]

    monkeypatch.setenv("GRAPH_BACKEND", "oxigraph")
    monkeypatch.setenv("RDF_STORE_PATH", str(store_root))

    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.post(
            "/graphql",
            json={
                "query": """
                        query {
                            get_active_profile {
                                build_id
                                metadata {
                                    package_id
                                }
                            }
                        }
                    """
            },
        )

    assert response.status_code == 200
    res_data = response.json()
    assert "errors" not in res_data
    assert res_data["data"]["get_active_profile"]["build_id"] == build_id
    assert res_data["data"]["get_active_profile"]["build_id"] is not None


@pytest.mark.asyncio
async def test_readiness_returns_consistency_from_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify /health/readiness reads consistency and validation_summary from store-manifest.json."""
    build_id = "build-manifest-consistent"
    build_dir = tmp_path / "builds" / build_id
    build_dir.mkdir(parents=True)

    current_data = {"build_id": build_id, "triple_count": 120}
    (tmp_path / "current.json").write_text(json.dumps(current_data), encoding="utf-8")

    manifest_data = {
        "triple_count": 120,
        "inferred_triple_count": 45,
        "consistency": "consistent",
        "validation_summary": "Passed all OWL 2 DL checks",
    }
    (build_dir / "store-manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")

    monkeypatch.setenv("RDF_STORE_PATH", str(tmp_path))
    profile = load_ontology_profile()
    service = GraphService(FakeGraphRepository([], []), profile)

    app.state.store_open = True
    app.state.graph_service = service

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/health/readiness")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["active_build_id"] == build_id
    assert data["consistency"] == "consistent"
    assert data["validation_summary"] == "Passed all OWL 2 DL checks"
    assert data["inferred_count"] == 45


@pytest.mark.asyncio
async def test_readiness_falls_back_to_unknown_when_manifest_omits_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify /health/readiness falls back to 'unknown' when consistency is absent from manifest."""
    build_id = "build-without-consistency"
    build_dir = tmp_path / "builds" / build_id
    build_dir.mkdir(parents=True)

    current_data = {"build_id": build_id, "triple_count": 50}
    (tmp_path / "current.json").write_text(json.dumps(current_data), encoding="utf-8")

    manifest_data = {
        "triple_count": 50,
    }
    (build_dir / "store-manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")

    monkeypatch.setenv("RDF_STORE_PATH", str(tmp_path))
    profile = load_ontology_profile()
    service = GraphService(FakeGraphRepository([], []), profile)

    app.state.store_open = True
    app.state.graph_service = service

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/health/readiness")

    assert response.status_code == 200
    data = response.json()
    assert data["consistency"] == "unknown"
    assert data["validation_summary"] == "unknown"


@pytest.mark.asyncio
async def test_auth_rejection_uses_forbidden_code_graph_service(fake_service: GraphService) -> None:
    """Verify auth rejection for graph_service uses GraphQLErrorCode.FORBIDDEN."""
    query = """
    query {
        get_entity(id: "node:1") {
            id
        }
    }
    """
    result = await schema.execute(
        query,
        context_value={"graph_service": fake_service, "role": "unauthorized_role"},
    )
    assert result.errors
    assert result.errors[0].extensions["code"] == GraphQLErrorCode.FORBIDDEN.value
    assert "Unauthorized access" in str(result.errors[0])


@pytest.mark.asyncio
async def test_auth_rejection_uses_forbidden_code_semantic_repository() -> None:
    """Verify auth rejection for semantic_repository uses GraphQLErrorCode.FORBIDDEN."""
    query = """
    query {
        list_classes(limit: 10) {
            iri
        }
    }
    """
    result = await schema.execute(
        query,
        context_value={"semantic_repository": None, "role": "unauthorized_role"},
    )
    assert result.errors
    assert result.errors[0].extensions["code"] == GraphQLErrorCode.FORBIDDEN.value
    assert "Unauthorized access" in str(result.errors[0])


@pytest.mark.asyncio
async def test_safety_extension_timeout_emits_timeout_code() -> None:
    """Verify safety extension timeout handler emits GraphQLErrorCode.TIMEOUT."""
    class FastTimeoutExtension(GraphQLSafetyExtension):
        timeout_seconds = 0.02

    @strawberry.type
    class Query:
        @strawberry.field
        async def slow_operation(self) -> str:
            await asyncio.sleep(0.1)
            return "done"

    from strawberry.schema.config import StrawberryConfig
    test_schema = strawberry.Schema(
        query=Query,
        extensions=[FastTimeoutExtension],
        config=StrawberryConfig(auto_camel_case=False),
    )
    result = await test_schema.execute("query { slow_operation }")
    assert result.errors
    assert result.errors[0].extensions["code"] == GraphQLErrorCode.TIMEOUT.value
    assert "GraphQL execution timed out" in str(result.errors[0])


@asynccontextmanager
async def _real_store_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[httpx.AsyncClient]:
    (tmp_path / "source.ttl").write_text(
        """
        @prefix wine: <http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

        wine:Wine a owl:Class ;
            rdfs:label "Wine"@en .
        wine:Winery a owl:Class ;
            rdfs:label "Winery"@en .
        wine:DemoWine a wine:Wine ;
            rdfs:label "Demo Wine"@en ;
            wine:hasMaker wine:DemoWinery .
        wine:DemoWinery a wine:Winery ;
            rdfs:label "Demo Winery"@en .
        """,
        encoding="utf-8",
    )
    (tmp_path / "sources.yaml").write_text(
        """
        version: 1
        sources:
          - path: source.ttl
            format: turtle
            graph: urn:test:asserted
        reasoning_profile: rdfs-wine-parity
        """,
        encoding="utf-8",
    )
    store_root = tmp_path / "output"
    build_store(tmp_path / "sources.yaml", store_root)
    monkeypatch.setenv("GRAPH_BACKEND", "oxigraph")
    monkeypatch.setenv("RDF_STORE_PATH", str(store_root))

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client,
    ):
        yield client


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_iri", ["bad iri", ""])
async def test_http_malformed_iri_returns_invalid_argument_without_leak(
    bad_iri: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify malformed IRIs across all IRI-taking queries return INVALID_ARGUMENT safely."""
    queries: list[tuple[str, str, dict[str, object]]] = [
        (
            "get_entity",
            "query($iri: ID!) { get_entity(id: $iri) { id } }",
            {"iri": bad_iri},
        ),
        (
            "get_resource_metadata",
            "query($iri: String!) { get_resource_metadata(iri: $iri) { iri } }",
            {"iri": bad_iri},
        ),
        (
            "get_class_info",
            "query($iri: String!) { get_class_info(iri: $iri) { iri } }",
            {"iri": bad_iri},
        ),
        (
            "get_property_info",
            "query($iri: String!) { get_property_info(iri: $iri) { iri } }",
            {"iri": bad_iri},
        ),
        (
            "get_class_instances",
            "query($iri: String!) { get_class_instances(class_iri: $iri) { id } }",
            {"iri": bad_iri},
        ),
        (
            "find_path(source_id)",
            "query($iri: ID!, $valid: ID!) { find_path(source_id: $iri, target_id: $valid) { status } }",
            {"iri": bad_iri, "valid": VALID_WINERY_IRI},
        ),
        (
            "find_path(target_id)",
            "query($iri: ID!, $valid: ID!) { find_path(source_id: $valid, target_id: $iri) { status } }",
            {"iri": bad_iri, "valid": VALID_WINE_IRI},
        ),
        (
            "compare(id_a)",
            "query($iri: ID!, $valid: ID!) { compare(id_a: $iri, id_b: $valid) { common_types } }",
            {"iri": bad_iri, "valid": VALID_WINERY_IRI},
        ),
        (
            "compare(id_b)",
            "query($iri: ID!, $valid: ID!) { compare(id_a: $valid, id_b: $iri) { common_types } }",
            {"iri": bad_iri, "valid": VALID_WINE_IRI},
        ),
        (
            "expand_graph",
            "query($iri: ID!) { expand_graph(id: $iri) { center { id } } }",
            {"iri": bad_iri},
        ),
        (
            "get_expansion_preview",
            "query($iri: ID!) { get_expansion_preview(id: $iri) { entity_id } }",
            {"iri": bad_iri},
        ),
    ]

    async with _real_store_client(tmp_path, monkeypatch) as client:
        for query_name, query, variables in queries:
            response = await client.post("/graphql", json={"query": query, "variables": variables})
            assert response.status_code == 200, query_name
            payload = response.json()
            assert payload.get("errors"), f"{query_name} did not return GraphQL errors"
            err = payload["errors"][0]
            assert err.get("extensions", {}).get("code") == "INVALID_ARGUMENT", (
                f"{query_name} returned {err}"
            )
            assert "Invalid IRI code point" not in err["message"], query_name
            assert "No scheme found" not in err["message"], query_name


@pytest.mark.asyncio
async def test_http_invalid_cursor_and_predicates_return_gq_115_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify invalid cursor and unknown predicates map to INVALID_CURSOR and INVALID_PREDICATE."""
    async with _real_store_client(tmp_path, monkeypatch) as client:
        cursor_resp = await client.post(
            "/graphql",
            json={
                "query": """
                query($id: ID!, $cursor: String!) {
                    expand_graph(id: $id, options: { cursor: $cursor }) {
                        center { id }
                    }
                }
                """,
                "variables": {"id": VALID_WINE_IRI, "cursor": "not-a-valid-cursor"},
            },
        )
        assert cursor_resp.status_code == 200
        cursor_err = cursor_resp.json()["errors"][0]
        assert cursor_err.get("extensions", {}).get("code") == "INVALID_CURSOR"

        expand_resp = await client.post(
            "/graphql",
            json={
                "query": """
                query($id: ID!, $rel: String!) {
                    expand(id: $id, relation: $rel) { id }
                }
                """,
                "variables": {"id": VALID_WINE_IRI, "rel": "nonExistentPredicate"},
            },
        )
        assert expand_resp.status_code == 200
        expand_err = expand_resp.json()["errors"][0]
        assert expand_err.get("extensions", {}).get("code") == "INVALID_PREDICATE"

        expand_graph_resp = await client.post(
            "/graphql",
            json={
                "query": """
                query($id: ID!, $rels: [String!]) {
                    expand_graph(id: $id, options: { relations: $rels }) {
                        center { id }
                    }
                }
                """,
                "variables": {"id": VALID_WINE_IRI, "rels": ["nonExistentPredicate"]},
            },
        )
        assert expand_graph_resp.status_code == 200
        expand_graph_err = expand_graph_resp.json()["errors"][0]
        assert expand_graph_err.get("extensions", {}).get("code") == "INVALID_PREDICATE"


@pytest.mark.asyncio
async def test_http_not_found_and_validation_coercion_error_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify NOT_FOUND and syntax/validation/variable/enum coercion errors carry stable codes."""
    async with _real_store_client(tmp_path, monkeypatch) as client:
        missing_resp = await client.post(
            "/graphql",
            json={
                "query": "query($id: ID!) { get_entity(id: $id) { id } }",
                "variables": {
                    "id": "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#MissingWine",
                },
            },
        )
        assert missing_resp.status_code == 200
        missing_err = missing_resp.json()["errors"][0]
        assert missing_err.get("extensions", {}).get("code") == "NOT_FOUND"

        unknown_field_resp = await client.post(
            "/graphql",
            json={"query": "query { nonexistent_field }"},
        )
        assert unknown_field_resp.status_code == 200
        unknown_field_err = unknown_field_resp.json()["errors"][0]
        assert unknown_field_err.get("extensions", {}).get("code") == "INVALID_ARGUMENT"

        bad_var_resp = await client.post(
            "/graphql",
            json={
                "query": "query($limit: Int!) { list_classes(limit: $limit) { iri } }",
                "variables": {"limit": "not-an-int"},
            },
        )
        assert bad_var_resp.status_code == 200
        bad_var_err = bad_var_resp.json()["errors"][0]
        assert bad_var_err.get("extensions", {}).get("code") == "INVALID_ARGUMENT"

        bad_enum_resp = await client.post(
            "/graphql",
            json={
                "query": """
                query($id: ID!, $dir: TraversalDirection!) {
                    expand_graph(id: $id, options: { direction: $dir }) {
                        center { id }
                    }
                }
                """,
                "variables": {"id": VALID_WINE_IRI, "dir": "SIDEWAYS"},
            },
        )
        assert bad_enum_resp.status_code == 200
        bad_enum_err = bad_enum_resp.json()["errors"][0]
        assert bad_enum_err.get("extensions", {}).get("code") == "INVALID_ARGUMENT"


class _RaisingRepository(FakeGraphRepository):
    def __init__(self, error: Exception) -> None:
        super().__init__([], [])
        self._error = error

    async def get_entity(self, entity_id: str):
        raise self._error


async def _execute_get_entity(error: Exception):
    service = GraphService(_RaisingRepository(error), load_ontology_profile())
    return await schema.execute(
        '{ get_entity(id: "x") { id } }',
        context_value={"graph_service": service, "role": "operator"},
    )


@pytest.mark.asyncio
async def test_unexpected_error_logs_its_cause(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        result = await _execute_get_entity(RuntimeError("boom"))

    assert result.errors is not None
    assert result.errors[0].extensions["code"] == "INTERNAL_ERROR"
    assert any(
        record.exc_info is not None and record.exc_info[0] is RuntimeError
        for record in caplog.records
    )


@pytest.mark.asyncio
async def test_backend_error_logs_the_store_failure(caplog: pytest.LogCaptureFixture) -> None:
    try:
        try:
            raise RuntimeError("store failed")
        except RuntimeError as cause:
            raise GraphBackendError("The graph backend could not complete the request") from cause
    except GraphBackendError as backend_error:
        error = backend_error

    with caplog.at_level(logging.ERROR):
        result = await _execute_get_entity(error)

    assert result.errors is not None
    assert result.errors[0].extensions["code"] == "INTERNAL_ERROR"
    assert any(
        record.exc_info is not None
        and record.exc_info[1] is error
        and isinstance(record.exc_info[1].__cause__, RuntimeError)
        for record in caplog.records
    )
