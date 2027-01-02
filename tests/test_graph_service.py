"""Baseline behavior tests for the database-neutral GraphService."""

from __future__ import annotations

from dataclasses import replace

import pytest
from pyoxigraph import DefaultGraph, NamedNode

from adapters.oxigraph.repository import OxigraphGraphRepository
from domain.models import TraversalOptions
from domain.ontology_profile import load_ontology_profile
from services.exceptions import (
    EntityNotFoundError,
    GraphQLErrorCode,
    InvalidCursorError,
    InvalidTraversalError,
)
from services.graph_service import GraphService, GraphServiceLimits
from tests.fakes import FakeGraphRepository, wine_graph_fixture


@pytest.fixture
def profile():
    return load_ontology_profile()

@pytest.fixture
def repository() -> FakeGraphRepository:
    entities, relationships, _ = wine_graph_fixture()
    return FakeGraphRepository(entities, relationships)


@pytest.fixture
def service(repository: FakeGraphRepository, profile) -> GraphService:
    return GraphService(repository, profile)


async def test_get_entity_and_wine_preserve_domain_type(service: GraphService) -> None:
    entity = await service.get_entity("wine:demo")

    assert entity.label == "Demo Wine"
    assert entity.kind == "Wine"
    assert await service.get_wine("wine:demo") == entity


async def test_missing_and_non_wine_entities_raise_not_found(service: GraphService) -> None:
    with pytest.raises(EntityNotFoundError, match="No graph entity"):
        await service.get_entity("wine:missing")

    with pytest.raises(EntityNotFoundError, match="No wine"):
        await service.get_wine("winery:demo")


async def test_search_normalizes_input_and_skips_empty_queries(
    service: GraphService,
    repository: FakeGraphRepository,
) -> None:
    assert await service.search_entities("  wine:demo  ") == [
        repository.entities["wine:demo"]
    ]
    assert repository.search_queries == ["wine:demo"]

    assert await service.search_entities("   ") == []
    assert repository.search_queries == ["wine:demo"]


async def test_relationships_are_available_from_either_endpoint(
    service: GraphService,
) -> None:
    wine_relationships = await service.get_relationships("wine:demo")
    winery_relationships = await service.get_relationships("winery:demo")

    assert {relationship.relation for relationship in wine_relationships} == {
        "hasMaker",
        "madeFromGrape",
        "locatedIn",
    }
    assert winery_relationships == [wine_relationships[0]]
    assert winery_relationships[0].source.id == "wine:demo"
    assert winery_relationships[0].target.id == "winery:demo"


async def test_expand_filters_by_relation(service: GraphService) -> None:
    neighbors = await service.expand("wine:demo", "madeFromGrape")

    assert [neighbor.id for neighbor in neighbors] == ["grape:demo"]
    assert await service.expand("wine:demo", "  ") == []


from domain.models import PathOptions


async def test_path_uses_real_predicates_and_honors_depth(service: GraphService) -> None:
    result = await service.find_path("grape:demo", "winery:demo", PathOptions(max_depth=2))

    assert result.path is not None
    assert [entity.id for entity in result.path.entities] == [
        "grape:demo",
        "wine:demo",
        "winery:demo",
    ]
    assert result.path.relations == ("madeFromGrape", "hasMaker")
    
    result2 = await service.find_path("grape:demo", "winery:demo", PathOptions(max_depth=1))
    assert result2.path is None

async def test_domain_helpers_delegate_to_relationship_data(service: GraphService) -> None:
    assert [entity.id for entity in await service.get_wines_by_region("region:demo")] == [
        "wine:demo"
    ]
    assert [entity.id for entity in await service.get_wines_by_grape("grape:demo")] == [
        "wine:demo"
    ]


async def test_bounded_expansion_rejects_over_limit_and_continues_with_cursor(
    repository: FakeGraphRepository,
    profile,
) -> None:
    service = GraphService(repository, profile)
    service._limits = GraphServiceLimits(max_nodes=1, max_edges=2)

    with pytest.raises(InvalidTraversalError, match="node_limit"):
        await service.expand_graph(
            "wine:demo",
            TraversalOptions(node_limit=100, edge_limit=2),
        )
    with pytest.raises(InvalidTraversalError, match="edge_limit"):
        await service.expand_graph(
            "wine:demo",
            TraversalOptions(node_limit=1, edge_limit=100),
        )

    requested = TraversalOptions(node_limit=1, edge_limit=2)
    first = await service.expand_graph("wine:demo", requested)
    second = await service.expand_graph(
        "wine:demo",
        replace(requested, cursor=first.page_info.next_cursor),
    )

    assert len(first.nodes) == 1
    assert len(first.relationships) == 1
    assert first.page_info.truncated is True
    assert first.page_info.next_cursor is not None
    assert len(second.nodes) == 1
    assert first.nodes[0].id != second.nodes[0].id


async def test_invalid_traversal_is_rejected_by_service(service: GraphService) -> None:
    with pytest.raises(InvalidTraversalError, match="max_depth"):
        await service.expand_graph("wine:demo", TraversalOptions(max_depth=2))

    with pytest.raises(InvalidTraversalError, match="Invalid graph cursor"):
        await service.expand_graph("wine:demo", TraversalOptions(cursor="invalid"))


async def test_value_error_mentioning_cursor_is_not_an_invalid_cursor(
    repository: FakeGraphRepository,
    profile,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fail(*args, **kwargs):
        raise ValueError("relation 'cursor_x' is not allowed")

    monkeypatch.setattr(repository, "expand_graph", fail)
    service = GraphService(repository, profile)

    with pytest.raises(InvalidTraversalError) as exc_info:
        await service.expand_graph("wine:demo", TraversalOptions())

    assert exc_info.value.code == GraphQLErrorCode.INVALID_ARGUMENT


async def test_tampered_cursor_on_the_real_store_is_an_invalid_cursor(profile) -> None:
    from pyoxigraph import Quad, Store

    store = Store()
    ns = "http://www.w3.org/TR/2003/PR-owl-guide-20031209/wine#"
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    for name in ("A", "B", "C"):
        store.add(Quad(NamedNode(ns + name), rdf_type, NamedNode(ns + "Winery"), DefaultGraph()))
    for target in ("B", "C"):
        store.add(
            Quad(NamedNode(ns + "A"), NamedNode(ns + "locatedIn"), NamedNode(ns + target), DefaultGraph())
        )
    repo = OxigraphGraphRepository(profile, store=store)
    service = GraphService(repo, profile)

    with pytest.raises(InvalidCursorError) as exc_info:
        await service.expand_graph(ns + "A", TraversalOptions(cursor="invalid"))

    assert exc_info.value.code == GraphQLErrorCode.INVALID_CURSOR
