"""Traversal hydration, pagination, and bounding tests against a real store."""

from __future__ import annotations

import gc
import time
from collections import Counter
from pathlib import Path

from api.graphql_schema import schema
from domain.models import (
    GraphEntity,
    GraphExpansion,
    GraphRelationship,
    PathOptions,
    PathStatus,
    TraversalDirection,
    TraversalOptions,
)
from domain.traversal import paginate_relationships
from services.graph_service import GraphService
from tests.real_store import (
    COMP_A_IRI,
    COMP_B_IRI,
    COUNTED_CLASS_IRI,
    HUB_IRI,
    NODE_A_IRI,
    NODE_Z_IRI,
    SHARED_NEIGHBOR_IRIS,
    TAIL_HUB_IRI,
    WINE,
    load_wine_profile,
    open_graph_repository,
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


def _reference_expand_pages(
    center: GraphEntity,
    relationships: list[GraphRelationship],
    options: TraversalOptions,
) -> list[GraphExpansion]:
    pages: list[GraphExpansion] = []
    cursor: str | None = None
    while True:
        page_options = TraversalOptions(
            direction=options.direction,
            relations=options.relations,
            max_depth=options.max_depth,
            node_limit=options.node_limit,
            edge_limit=options.edge_limit,
            cursor=cursor,
            include_inferred=options.include_inferred,
        )
        page = paginate_relationships(center, relationships, page_options)
        pages.append(page)
        if not page.page_info.truncated:
            break
        cursor = page.page_info.next_cursor
        assert cursor is not None
    return pages


async def test_expand_graph_hydrates_lazily_and_caches_predicate_labels(
    real_graph_repository,
    monkeypatch,
) -> None:
    original_get_entity = real_graph_repository._get_entity
    original_label_for = real_graph_repository._label_for
    entity_calls: list[str] = []
    hydrated_calls: list[str] = []
    label_calls: list[str] = []

    def counting_get_entity(entity_id: str):
        entity_calls.append(entity_id)
        entity = original_get_entity(entity_id)
        if entity is not None:
            hydrated_calls.append(entity_id)
        return entity

    def counting_label_for(node):
        label_calls.append(node.value)
        return original_label_for(node)

    monkeypatch.setattr(real_graph_repository, "_get_entity", counting_get_entity)
    monkeypatch.setattr(real_graph_repository, "_label_for", counting_label_for)

    expansion = await real_graph_repository.expand_graph(
        HUB_IRI,
        TraversalOptions(node_limit=5, edge_limit=5),
    )

    assert len(expansion.nodes) == 5
    assert len(expansion.relationships) == 5
    # Hub + 5 returned neighbors + 1 lookahead (leading unhydratable probes excluded).
    assert len(hydrated_calls) <= 7
    assert len(entity_calls) == len(set(entity_calls))
    per_predicate = Counter(label_calls)
    assert all(count <= 1 for count in per_predicate.values()), per_predicate


async def test_expand_graph_pages_match_eager_reference(real_graph_repository) -> None:
    for center_iri in (HUB_IRI, COMP_A_IRI, COMP_B_IRI):
        options = TraversalOptions(node_limit=4, edge_limit=4)
        center = await real_graph_repository.get_entity(center_iri)
        assert center is not None
        all_relationships = real_graph_repository._get_relationships(
            center_iri,
            options,
            apply_limit=False,
        )
        expected_pages = _reference_expand_pages(center, all_relationships, options)

        actual_pages: list[GraphExpansion] = []
        cursor: str | None = None
        while True:
            page = await real_graph_repository.expand_graph(
                center_iri,
                TraversalOptions(
                    node_limit=options.node_limit,
                    edge_limit=options.edge_limit,
                    cursor=cursor,
                ),
            )
            actual_pages.append(page)
            if not page.page_info.truncated:
                break
            cursor = page.page_info.next_cursor
            assert cursor is not None

        assert len(actual_pages) == len(expected_pages)
        for actual, expected in zip(actual_pages, expected_pages, strict=True):
            assert [n.id for n in actual.nodes] == [n.id for n in expected.nodes]
            assert [
                (r.source.id, r.target.id, r.relation) for r in actual.relationships
            ] == [
                (r.source.id, r.target.id, r.relation) for r in expected.relationships
            ]
            assert actual.page_info.truncated == expected.page_info.truncated


async def test_expand_graph_skips_trailing_unhydratable_neighbors(
    real_graph_repository,
) -> None:
    pages: list[GraphExpansion] = []
    cursor: str | None = None
    while True:
        page = await real_graph_repository.expand_graph(
            TAIL_HUB_IRI,
            TraversalOptions(
                direction=TraversalDirection.OUTGOING,
                relations=("adjacentRegion",),
                node_limit=5,
                edge_limit=5,
                cursor=cursor,
            ),
        )
        assert page.relationships, "expansion returned an empty page"
        pages.append(page)
        if not page.page_info.truncated:
            break
        cursor = page.page_info.next_cursor
        assert cursor is not None

    assert pages[-1].page_info.truncated is False
    assert pages[-1].page_info.next_cursor is None


async def test_find_shortest_path_enforces_visited_node_limit(
    real_graph_repository,
) -> None:
    result = await real_graph_repository.find_shortest_path(
        NODE_A_IRI,
        NODE_Z_IRI,
        PathOptions(visited_node_limit=5),
    )

    assert result.status is PathStatus.BUDGET_EXHAUSTED
    assert result.visited_nodes <= 5


async def test_find_shortest_path_honors_expired_deadline(
    real_graph_repository,
) -> None:
    result = await real_graph_repository.find_shortest_path(
        NODE_A_IRI,
        NODE_Z_IRI,
        PathOptions(),
        deadline=time.monotonic() - 1.0,
    )

    assert result.status is PathStatus.TIMEOUT


async def test_graphql_find_path_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredPath($source: ID!, $target: ID!) {
          find_path(source_id: $source, target_id: $target) {
            status
            visited_nodes
          }
        }
        """,
        variable_values={"source": NODE_A_IRI, "target": NODE_Z_IRI},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert result.errors is None
    assert result.data is not None
    assert result.data["find_path"]["status"] == "TIMEOUT"


async def test_graphql_compare_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredCompare($a: ID!, $b: ID!) {
          compare(id_a: $a, id_b: $b) {
            shared_neighbors { id }
          }
        }
        """,
        variable_values={"a": COMP_A_IRI, "b": COMP_B_IRI},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert _error_code(result) == "TIMEOUT"


async def test_graphql_legacy_expand_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredExpand($id: ID!, $relation: String!) {
          expand(id: $id, relation: $relation) {
            id
          }
        }
        """,
        variable_values={"id": HUB_IRI, "relation": "adjacentRegion"},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert _error_code(result) == "TIMEOUT"


async def test_graphql_legacy_search_entities_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredSearchEntities($q: String!) {
          search_entities(query: $q) {
            id
          }
        }
        """,
        variable_values={"q": "leaf"},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert _error_code(result) == "TIMEOUT"


async def test_graphql_legacy_missing_entity_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    context = {
        "graph_service": service,
        "semantic_repository": real_semantic_repository,
        "role": "operator",
        "deadline": time.monotonic() - 1.0,
    }
    neighbors = await schema.execute(
        """
        query ExpiredMissingNeighbors($id: ID!) {
          get_neighbors(id: $id) { id }
        }
        """,
        variable_values={"id": "http://example.org/missing"},
        context_value=context,
    )
    relationships = await schema.execute(
        """
        query ExpiredMissingRelationships($id: ID!) {
          get_relationships(id: $id) { relation }
        }
        """,
        variable_values={"id": "http://example.org/missing"},
        context_value=context,
    )

    assert _error_code(neighbors) == "TIMEOUT"
    assert _error_code(relationships) == "TIMEOUT"


async def test_graphql_legacy_get_neighbors_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredNeighbors($id: ID!) {
          get_neighbors(id: $id) {
            id
          }
        }
        """,
        variable_values={"id": HUB_IRI},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert _error_code(result) == "TIMEOUT"


async def test_graphql_legacy_get_relationships_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredRelationships($id: ID!) {
          get_relationships(id: $id) {
            relation
          }
        }
        """,
        variable_values={"id": HUB_IRI},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert _error_code(result) == "TIMEOUT"


async def test_graphql_get_class_instances_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredClassInstances($classIri: String!) {
          get_class_instances(class_iri: $classIri, limit: 10) {
            id
          }
        }
        """,
        variable_values={"classIri": COUNTED_CLASS_IRI},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert _error_code(result) == "TIMEOUT"


async def test_graphql_list_classes_honors_expired_deadline(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query ExpiredListClasses {
          list_classes(limit: 10, offset: 0) {
            iri
          }
        }
        """,
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
            "deadline": time.monotonic() - 1.0,
        },
    )

    assert _error_code(result) == "TIMEOUT"


async def test_compare_entities_returns_exact_sorted_results(
    real_graph_repository,
) -> None:
    rdf_type = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    rdfs_label = "http://www.w3.org/2000/01/rdf-schema#label"
    rdfs_comment = "http://www.w3.org/2000/01/rdf-schema#comment"

    result = await real_graph_repository.compare_entities(COMP_A_IRI, COMP_B_IRI)

    assert result.common_types == (f"{WINE}Wine",)
    assert result.unique_types_a == (f"{WINE}RedWine",)
    assert result.unique_types_b == (f"{WINE}WhiteWine",)
    assert result.common_properties == tuple(
        sorted((rdf_type, rdfs_label, f"{WINE}locatedIn"))
    )
    assert result.unique_properties_a == (rdfs_comment,)
    assert result.unique_properties_b == (f"{WINE}hasMaker",)
    assert [entity.id for entity in result.shared_neighbors] == sorted(
        SHARED_NEIGHBOR_IRIS
    )


async def test_get_expansion_preview_honors_expired_deadline(
    real_graph_repository,
) -> None:
    import pytest

    from services.exceptions import GraphTimeoutError

    with pytest.raises(GraphTimeoutError):
        await real_graph_repository.get_expansion_preview(
            HUB_IRI,
            deadline=time.monotonic() - 1.0,
        )


async def test_compare_entities_samples_and_reports_truncation(
    real_store_root: Path,
) -> None:
    base_profile = load_wine_profile()
    limits = base_profile.limits.model_copy(update={"compare_sample": 3})
    profile = base_profile.model_copy(update={"limits": limits})
    repository = open_graph_repository(real_store_root, profile)
    try:
        result = await repository.compare_entities(COMP_A_IRI, COMP_B_IRI)
    finally:
        del repository
        gc.collect()

    assert len(result.shared_neighbors) == 3
    assert [entity.id for entity in result.shared_neighbors] == sorted(
        SHARED_NEIGHBOR_IRIS
    )[:3]
    assert result.shared_neighbors_total == 10
    assert result.shared_neighbors_truncated is True


async def test_compare_entities_exact_sample_limit_is_not_truncated(
    real_store_root: Path,
) -> None:
    base_profile = load_wine_profile()
    limits = base_profile.limits.model_copy(update={"compare_sample": 10})
    profile = base_profile.model_copy(update={"limits": limits})
    repository = open_graph_repository(real_store_root, profile)
    try:
        result = await repository.compare_entities(COMP_A_IRI, COMP_B_IRI)
    finally:
        del repository
        gc.collect()

    assert len(result.shared_neighbors) == 10
    assert result.shared_neighbors_total == 10
    assert result.shared_neighbors_truncated is False


async def test_expand_graph_reads_each_neighbor_once(
    real_store_root: Path,
) -> None:
    repository = open_graph_repository(real_store_root)
    original_store = repository._store
    neighbor_scans: Counter[str] = Counter()

    class _ScanSpy:
        def quads_for_pattern(self, s=None, p=None, o=None, g=None):
            if s is not None and p is None and o is None and g is None and hasattr(s, "value"):
                neighbor_scans[s.value] += 1
            return original_store.quads_for_pattern(s, p, o, g)

        def __getattr__(self, name: str):
            return getattr(original_store, name)

    repository._store = _ScanSpy()  # type: ignore[assignment]
    try:
        expansion = await repository.expand_graph(
            HUB_IRI,
            TraversalOptions(node_limit=3, edge_limit=3),
        )
    finally:
        del repository
        gc.collect()

    assert len(expansion.nodes) == 3
    for node in expansion.nodes:
        assert neighbor_scans[node.id] == 1, (node.id, neighbor_scans[node.id])


async def test_get_relationships_stops_collecting_at_edge_limit(
    real_store_root: Path,
) -> None:
    repository = open_graph_repository(real_store_root)
    original_store = repository._store
    queried_predicates: list[str] = []

    class _PredicateSpy:
        def quads_for_pattern(self, s=None, p=None, o=None, g=None):
            if p is not None and hasattr(p, "value"):
                queried_predicates.append(p.value)
            return original_store.quads_for_pattern(s, p, o, g)

        def __getattr__(self, name: str):
            return getattr(original_store, name)

    repository._store = _PredicateSpy()  # type: ignore[assignment]
    try:
        rels = repository._get_relationships(
            HUB_IRI,
            TraversalOptions(
                relations=("adjacentRegion", "locatedIn"),
                edge_limit=5,
            ),
            apply_limit=True,
        )
    finally:
        del repository
        gc.collect()

    assert len(rels) == 5
    assert f"{WINE}adjacentRegion" in queried_predicates
    assert f"{WINE}locatedIn" not in queried_predicates


async def test_get_relationships_skips_unhydratable_before_edge_limit(
    tmp_path: Path,
) -> None:
    from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, Store

    from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings

    store = Store()
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    rdfs_label = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
    region_cls = NamedNode(f"{WINE}Region")
    adj_pred = NamedNode(f"{WINE}adjacentRegion")
    loc_pred = NamedNode(f"{WINE}locatedIn")
    prod_pred = NamedNode(f"{WINE}producesWine")
    graph = DefaultGraph()

    hub = NamedNode(f"{WINE}Hub")
    store.add(Quad(hub, rdf_type, region_cls, graph))
    store.add(Quad(hub, rdfs_label, Literal("Hub"), graph))
    for i in range(5):
        untyped = NamedNode(f"{WINE}Untyped{i}")
        store.add(Quad(hub, adj_pred, untyped, graph))
    for i in range(5):
        target = NamedNode(f"{WINE}Valid{i}")
        store.add(Quad(target, rdf_type, region_cls, graph))
        store.add(Quad(target, rdfs_label, Literal(f"Valid {i}"), graph))
        store.add(Quad(hub, loc_pred, target, graph))
    extra = NamedNode(f"{WINE}Extra")
    store.add(Quad(extra, rdf_type, region_cls, graph))
    store.add(Quad(hub, prod_pred, extra, graph))

    queried_predicates: list[str] = []

    class _PredicateSpy:
        def quads_for_pattern(self, s=None, p=None, o=None, g=None):
            if p is not None and hasattr(p, "value"):
                queried_predicates.append(p.value)
            return store.quads_for_pattern(s, p, o, g)

        def __getattr__(self, name: str):
            return getattr(store, name)

    repo = OxigraphGraphRepository(
        load_wine_profile(),
        OxigraphSettings(tmp_path),
        store=_PredicateSpy(),  # type: ignore[arg-type]
    )
    rels = repo._get_relationships(
        hub.value,
        TraversalOptions(
            relations=("adjacentRegion", "locatedIn", "producesWine"),
            edge_limit=5,
        ),
        apply_limit=True,
    )

    assert len(rels) == 5
    assert all(rel.relation == "locatedIn" for rel in rels)
    assert f"{WINE}adjacentRegion" in queried_predicates
    assert f"{WINE}locatedIn" in queried_predicates
    assert f"{WINE}producesWine" not in queried_predicates


async def test_graphql_compare_exposes_shared_neighbor_totals(
    real_graph_repository,
    real_semantic_repository,
) -> None:
    service = GraphService(real_graph_repository, load_wine_profile())
    result = await schema.execute(
        """
        query BoundedCompare($a: ID!, $b: ID!) {
          compare(id_a: $a, id_b: $b) {
            shared_neighbors { id }
            shared_neighbors_total
            shared_neighbors_truncated
          }
        }
        """,
        variable_values={"a": COMP_A_IRI, "b": COMP_B_IRI},
        context_value={
            "graph_service": service,
            "semantic_repository": real_semantic_repository,
            "role": "operator",
        },
    )

    assert result.errors is None, result.errors
    assert result.data is not None
    compare_data = result.data["compare"]
    assert compare_data["shared_neighbors_total"] == 10
    assert compare_data["shared_neighbors_truncated"] is False
