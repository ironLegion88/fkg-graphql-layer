"""Operational API baseline tests that do not require GraphDB."""

from __future__ import annotations

from pathlib import Path

import httpx

from ingestion.build_store import build_store
from main import app


async def test_health_endpoint() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_endpoint_not_ready() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # Without running lifespan, store_open will be False
        response = await client.get("/health/readiness")

    assert response.status_code == 503
    assert response.json() == {"status": "not ready", "store_open": False}


async def test_frontend_cors_preflight() -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        response = await client.options(
            "/graphql",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "POST",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


async def test_graphql_runs_without_graphdb_using_promoted_oxigraph_store(
    monkeypatch,
    tmp_path: Path,
) -> None:
    wine_iri = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#DemoWine"
    (tmp_path / "source.ttl").write_text(
        """
        @prefix wine: <http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#> .
        @prefix owl: <http://www.w3.org/2002/07/owl#> .
        @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
        wine:Wine a owl:Class .
                wine:Winery a owl:Class .
                wine:DemoWine a wine:Wine ;
                    rdfs:label "GraphDB-free Wine"@en ;
                    wine:hasMaker wine:DemoWinery .
                wine:DemoWinery a wine:Winery ; rdfs:label "GraphDB-free Winery"@en .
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
            response = await client.post(
                "/graphql",
                json={
                                        "query": """
                                                query($id: ID!) {
                                                    get_wine(id: $id) { id label }
                                                    expand_graph(
                                                        id: $id
                                                        options: {node_limit: 10, edge_limit: 10}
                                                    ) {
                                                        nodes { id label }
                                                        relationships { relation }
                                                        page_info { truncated next_cursor }
                                                    }
                                                }
                                        """,
                    "variables": {"id": wine_iri},
                },
            )
            
            readiness_response = await client.get("/health/readiness")

    assert response.status_code == 200
    assert response.json() == {
        "data": {
            "get_wine": {
                "id": wine_iri,
                "label": "GraphDB-free Wine",
            },
            "expand_graph": {
                "nodes": [
                    {
                        "id": (
                            "http://www.w3.org/TR/2003/PR-owl-guide-20031209/"
                            "wine#DemoWinery"
                        ),
                        "label": "GraphDB-free Winery",
                    }
                ],
                "relationships": [{"relation": "hasMaker"}],
                "page_info": {"truncated": False, "next_cursor": None},
            },
        }
    }
    
    assert readiness_response.status_code == 200
    readiness_data = readiness_response.json()
    assert readiness_data["status"] == "ok"
    assert readiness_data["store_open"] is True
    assert readiness_data["triple_count"] > 0


async def test_lifespan_closes_ontology_service_on_shutdown(
    monkeypatch,
    tmp_path: Path,
) -> None:
    import asyncio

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
        reasoning_profile: none
        """,
        encoding="utf-8",
    )
    store_root = tmp_path / "output"
    build_store(tmp_path / "sources.yaml", store_root)
    monkeypatch.setenv("GRAPH_BACKEND", "oxigraph")
    monkeypatch.setenv("RDF_STORE_PATH", str(store_root))

    closed = False
    async with app.router.lifespan_context(app):
        service = app.state.ontology_service
        original_close = service.close

        async def _spy_close(timeout: float = 5.0) -> None:
            nonlocal closed
            closed = True
            await original_close(timeout=timeout)

        service.close = _spy_close
        pending_task = asyncio.create_task(asyncio.sleep(10.0))
        service._in_flight_fills.add(pending_task)

    assert closed is True
    assert pending_task.cancelled()