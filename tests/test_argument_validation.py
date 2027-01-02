"""Argument validation and deterministic class listing tests through GraphQL."""

from __future__ import annotations

import pytest

from api.graphql_schema import schema
from services.graph_service import GraphService
from tests.real_store import (
    COUNTED_CLASS_IRI,
    FIXTURE_CLASS_IRIS,
    HUB_IRI,
    load_wine_profile,
    real_graph_repository,
    real_semantic_repository,
    real_store_root,
)

__all__ = ["real_graph_repository", "real_semantic_repository", "real_store_root"]


def _error_code(result) -> str | None:
    if not result.errors:
        return None
    extensions = result.errors[0].extensions or {}
    code = extensions.get("code")
    return str(code) if code is not None else None


INVALID_ARGUMENT_CASES = [
    pytest.param(
        "query { search(options: { query: \"leaf\", limit: -1 }) { total_matches } }",
        None,
        id="search-negative-limit",
    ),
    pytest.param(
        "query { search(options: { query: \"leaf\", limit: 0 }) { total_matches } }",
        None,
        id="search-zero-limit",
    ),
    pytest.param(
        "query { search(options: { query: \"leaf\", limit: 251 }) { total_matches } }",
        None,
        id="search-over-max-limit",
    ),
    pytest.param(
        "query { search(options: { query: \"leaf\", offset: -1 }) { total_matches } }",
        None,
        id="search-negative-offset",
    ),
    pytest.param(
        "query($kinds: [String!]) { search(options: { query: \"leaf\", kinds: $kinds }) { total_matches } }",
        {"kinds": ["Region"] * 21},
        id="search-too-many-kinds",
    ),
    pytest.param(
        "query($q: String!) { search(options: { query: $q }) { total_matches } }",
        {"q": "a" * 201},
        id="search-query-too-long",
    ),
    pytest.param(
        "query { list_classes(limit: -5, offset: 0) { iri } }",
        None,
        id="list-classes-negative-limit",
    ),
    pytest.param(
        "query { list_classes(limit: 1000000, offset: 0) { iri } }",
        None,
        id="list-classes-huge-limit",
    ),
    pytest.param(
        "query { list_classes(limit: 10, offset: -1) { iri } }",
        None,
        id="list-classes-negative-offset",
    ),
    pytest.param(
        "query { list_properties(limit: 251, offset: 0) { iri } }",
        None,
        id="list-properties-over-max-limit",
    ),
    pytest.param(
        "query($classIri: String!) { get_class_instances(class_iri: $classIri, limit: 0) { id } }",
        {"classIri": COUNTED_CLASS_IRI},
        id="get-class-instances-zero-limit",
    ),
    pytest.param(
        "query($classIri: String!) { get_class_instances(class_iri: $classIri, limit: 251) { id } }",
        {"classIri": COUNTED_CLASS_IRI},
        id="get-class-instances-over-max-limit",
    ),
    pytest.param(
        "query($id: ID!, $rels: [String!]) { expand_graph(id: $id, options: { relations: $rels }) { center { id } } }",
        {"id": HUB_IRI, "rels": ["adjacentRegion"] * 21},
        id="expand-graph-too-many-relations",
    ),
    pytest.param(
        "query($id: ID!) { expand_graph(id: $id, options: { node_limit: 2001 }) { center { id } } }",
        {"id": HUB_IRI},
        id="expand-graph-over-max-nodes",
    ),
    pytest.param(
        "query($id: ID!) { expand_graph(id: $id, options: { edge_limit: 4001 }) { center { id } } }",
        {"id": HUB_IRI},
        id="expand-graph-over-max-edges",
    ),
    pytest.param(
        "query($id: ID!, $rels: [String!]) { get_expansion_preview(id: $id, relations: $rels) { total_count } }",
        {"id": HUB_IRI, "rels": ["adjacentRegion"] * 21},
        id="expansion-preview-too-many-relations",
    ),
]


@pytest.mark.parametrize(("query", "variables"), INVALID_ARGUMENT_CASES)
async def test_graphql_rejects_invalid_arguments(
    real_graph_repository,
    real_semantic_repository,
    query: str,
    variables: dict[str, object] | None,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        query,
        variable_values=variables,
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
        },
    )

    assert _error_code(result) == "INVALID_ARGUMENT"


async def test_graphql_accepts_valid_page_limits(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ValidLimits {
          list_properties(limit: 250, offset: 0) { iri }
          list_classes(limit: 200, offset: 0) { iri }
          search(options: { query: "leaf", limit: 25 }) { total_matches }
        }
        """,
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
        },
    )

    assert result.errors is None, result.errors
    assert result.data is not None
    assert result.data["search"]["total_matches"] == 30


async def test_list_classes_returns_iris_in_sorted_order(
    real_semantic_repository,
) -> None:
    classes = await real_semantic_repository.list_classes(limit=50, offset=0)

    iris = [class_info.iri for class_info in classes]
    assert set(iris) == set(FIXTURE_CLASS_IRIS)
    assert iris == sorted(FIXTURE_CLASS_IRIS)


async def test_list_properties_returns_iris_in_sorted_order(
    real_semantic_repository,
) -> None:
    properties = await real_semantic_repository.list_properties(limit=50, offset=0)

    iris = [prop_info.iri for prop_info in properties]
    assert len(iris) >= 4
    assert iris == sorted(iris)
