"""Search matching and lazy hydration tests against a real Oxigraph store."""

from __future__ import annotations

import gc
from pathlib import Path

from domain.models import SearchOptions
from tests.real_store import (
    ALT_REGION_IRI,
    LEAF_IRIS,
    SKOS,
    WINE,
    load_wine_profile,
    open_graph_repository,
    real_graph_repository,
    real_store_root,
)

__all__ = ["real_graph_repository", "real_store_root"]


class _RecordingQueryStore:
    def __init__(self, store) -> None:
        self._store = store
        self.queries: list[str] = []

    def query(self, sparql: str, **kwargs):
        self.queries.append(sparql)
        return self._store.query(sparql, **kwargs)

    def __getattr__(self, name: str):
        return getattr(self._store, name)


def _profile_with_alt_labels(alt_predicates: tuple[str, ...] = ("skos:altLabel",)):
    base_profile = load_wine_profile()
    prefixes = base_profile.prefixes.model_copy(
        update={"prefixes": {**base_profile.prefixes.prefixes, "skos": SKOS}}
    )
    labels = base_profile.labels.model_copy(
        update={"alternate_label_predicates": alt_predicates}
    )
    return base_profile.model_copy(update={"prefixes": prefixes, "labels": labels})


async def test_search_does_not_match_namespace_substring(real_graph_repository) -> None:
    result = await real_graph_repository.search(SearchOptions(query="guide", limit=100))

    assert result.total_matches == 0


async def test_search_matches_alternate_label_predicates(real_store_root: Path) -> None:
    base_profile = load_wine_profile()
    prefixes = base_profile.prefixes.model_copy(
        update={"prefixes": {**base_profile.prefixes.prefixes, "skos": SKOS}}
    )
    labels = base_profile.labels.model_copy(
        update={"alternate_label_predicates": ("skos:altLabel",)}
    )
    profile = base_profile.model_copy(update={"prefixes": prefixes, "labels": labels})

    repository = open_graph_repository(real_store_root, profile)
    try:
        result = await repository.search(SearchOptions(query="Hidden Alias", limit=20))
    finally:
        del repository
        gc.collect()

    assert result.total_matches == 1
    assert [entity.id for entity in result.entities] == [ALT_REGION_IRI]


async def test_search_matches_compact_iri_exactly(real_graph_repository) -> None:
    result = await real_graph_repository.search(SearchOptions(query="vin:Leaf1", limit=50))

    assert result.total_matches == 1
    assert [entity.id for entity in result.entities] == [f"{WINE}Leaf1"]


async def test_search_matches_full_iri_exactly(real_graph_repository) -> None:
    target = f"{WINE}Leaf1"
    result = await real_graph_repository.search(SearchOptions(query=target, limit=50))

    assert result.total_matches == 1
    assert [entity.id for entity in result.entities] == [target]


async def test_search_hydrates_only_the_requested_page(
    real_graph_repository,
    monkeypatch,
) -> None:
    original_get_entity = real_graph_repository._get_entity
    calls: list[str] = []

    def counting_get_entity(entity_id: str):
        calls.append(entity_id)
        return original_get_entity(entity_id)

    monkeypatch.setattr(real_graph_repository, "_get_entity", counting_get_entity)

    result = await real_graph_repository.search(SearchOptions(query="leaf", limit=2))

    assert len(result.entities) == 2
    assert len(calls) <= 2


async def test_search_pagination_is_deterministic_and_complete(real_store_root: Path) -> None:
    first_repo = open_graph_repository(real_store_root)
    second_repo = open_graph_repository(real_store_root)
    try:
        first_pages = await _collect_pages(first_repo, "leaf", 7)
        second_pages = await _collect_pages(second_repo, "leaf", 7)
    finally:
        del first_repo
        del second_repo
        gc.collect()

    assert len(first_pages) == len(set(first_pages))
    assert set(first_pages) == set(LEAF_IRIS)
    assert first_pages == second_pages


async def test_search_splits_alternate_label_queries_and_prefilters_iri(
    real_store_root: Path,
) -> None:
    profile = _profile_with_alt_labels(("skos:altLabel", "skos:hiddenLabel"))
    repository = open_graph_repository(real_store_root, profile)
    proxy = _RecordingQueryStore(repository._store)
    repository._store = proxy  # type: ignore[assignment]
    try:
        result = await repository.search(SearchOptions(query="Hidden Alias", limit=20))
    finally:
        del repository
        gc.collect()

    assert [entity.id for entity in result.entities] == [ALT_REGION_IRI]
    assert len(proxy.queries) == 3
    primary = proxy.queries[0]
    assert "VALUES ?labelPredicate" not in primary
    assert "CONTAINS(LCASE(STR(?entity)), LCASE(STR(?needle))) &&" in primary
    for extra in proxy.queries[1:]:
        assert "FILTER EXISTS" in extra
        assert "isLiteral(?label)" in extra


async def test_search_applies_description_filter_to_alternate_label_queries(
    tmp_path: Path,
) -> None:
    from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, Store

    from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings

    store = Store()
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    region_cls = NamedNode(f"{WINE}Region")
    rdfs_label = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
    rdfs_comment = NamedNode("http://www.w3.org/2000/01/rdf-schema#comment")
    skos_alt = NamedNode(f"{SKOS}altLabel")
    graph = DefaultGraph()

    with_desc = NamedNode(f"{WINE}AltWithDesc")
    without_desc = NamedNode(f"{WINE}AltWithoutDesc")
    store.add(Quad(with_desc, rdf_type, region_cls, graph))
    store.add(Quad(with_desc, rdfs_label, Literal("Primary A"), graph))
    store.add(Quad(with_desc, skos_alt, Literal("Secret Term"), graph))
    store.add(Quad(with_desc, rdfs_comment, Literal("Has description"), graph))

    store.add(Quad(without_desc, rdf_type, region_cls, graph))
    store.add(Quad(without_desc, rdfs_label, Literal("Primary B"), graph))
    store.add(Quad(without_desc, skos_alt, Literal("Secret Term"), graph))

    profile = _profile_with_alt_labels(("skos:altLabel",))
    repo = OxigraphGraphRepository(profile, OxigraphSettings(tmp_path), store=store)
    result = await repo.search(
        SearchOptions(query="secret term", limit=10, require_description=True)
    )

    assert result.total_matches == 1
    assert [entity.id for entity in result.entities] == [with_desc.value]


async def test_search_entities_merges_and_orders_across_label_queries(
    tmp_path: Path,
) -> None:
    from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, Store

    from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings

    store = Store()
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    region_cls = NamedNode(f"{WINE}Region")
    rdfs_label = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
    skos_alt = NamedNode(f"{SKOS}altLabel")
    graph = DefaultGraph()

    aaa = NamedNode(f"{WINE}AaaAlt")
    bbb = NamedNode(f"{WINE}BbbPrimary")
    ccc = NamedNode(f"{WINE}CccBoth")
    store.add(Quad(aaa, rdf_type, region_cls, graph))
    store.add(Quad(aaa, skos_alt, Literal("Match Token"), graph))

    store.add(Quad(bbb, rdf_type, region_cls, graph))
    store.add(Quad(bbb, rdfs_label, Literal("Match Token"), graph))

    store.add(Quad(ccc, rdf_type, region_cls, graph))
    store.add(Quad(ccc, rdfs_label, Literal("Match Token"), graph))
    store.add(Quad(ccc, skos_alt, Literal("Match Token"), graph))

    profile = _profile_with_alt_labels(("skos:altLabel",))
    repo = OxigraphGraphRepository(profile, OxigraphSettings(tmp_path), store=store)

    limited = await repo.search_entities("match token", limit=2)
    full = await repo.search_entities("match token", limit=10)

    assert [entity.id for entity in limited] == [aaa.value, bbb.value]
    assert [entity.id for entity in full] == [aaa.value, bbb.value, ccc.value]


async def test_exact_iri_query_binds_subject_position(real_store_root: Path) -> None:
    repository = open_graph_repository(real_store_root)
    proxy = _RecordingQueryStore(repository._store)
    repository._store = proxy  # type: ignore[assignment]
    target = f"{WINE}Leaf1"
    try:
        result = await repository.search(SearchOptions(query=target, limit=10))
    finally:
        del repository
        gc.collect()

    assert [entity.id for entity in result.entities] == [target]
    assert len(proxy.queries) == 1
    assert f"<{target}> a ?entityType" in proxy.queries[0]
    assert "FILTER(?entity = ?exactIri)" not in proxy.queries[0]


async def test_urn_and_scheme_exact_iri_and_local_name_rules(tmp_path: Path) -> None:
    from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, Store

    from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings

    store = Store()
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    region_cls = NamedNode(f"{WINE}Region")
    rdfs_label = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
    graph = DefaultGraph()

    urn_node = NamedNode("urn:example:item42")
    colon_label_node = NamedNode(f"{WINE}ColonLabel")
    store.add(Quad(urn_node, rdf_type, region_cls, graph))
    store.add(Quad(urn_node, rdfs_label, Literal("URN Entity"), graph))
    store.add(Quad(colon_label_node, rdf_type, region_cls, graph))
    store.add(Quad(colon_label_node, rdfs_label, Literal("Has foo:bar inside"), graph))

    repo = OxigraphGraphRepository(load_wine_profile(), OxigraphSettings(tmp_path), store=store)

    # Exact URN matches itself, never its namespace prefix.
    exact_urn = await repo.search(SearchOptions(query="urn:example:item42", limit=10))
    assert [e.id for e in exact_urn.entities] == ["urn:example:item42"]

    upper_urn = await repo.search(SearchOptions(query="URN:example", limit=10))
    assert upper_urn.total_matches == 0

    ns_urn = await repo.search(SearchOptions(query="urn:example", limit=10))
    assert ns_urn.total_matches == 0

    # Local name of urn: IRI is after the last colon.
    ns_part = await repo.search(SearchOptions(query="example", limit=10))
    assert ns_part.total_matches == 0

    local_part = await repo.search(SearchOptions(query="item42", limit=10))
    assert [e.id for e in local_part.entities] == ["urn:example:item42"]

    # Uppercase HTTP scheme is treated as exact IRI, not text search.
    upper_http_node = NamedNode("HTTP://example.org/item")
    store.add(Quad(upper_http_node, rdf_type, region_cls, graph))
    store.add(Quad(upper_http_node, rdfs_label, Literal("Upper HTTP"), graph))
    upper_http = await repo.search(SearchOptions(query="HTTP://example.org/item", limit=10))
    assert [e.id for e in upper_http.entities] == ["HTTP://example.org/item"]

    # Unknown non-IRI prefix stays a text search.
    colon_text = await repo.search(SearchOptions(query="foo:bar", limit=10))
    assert [e.id for e in colon_text.entities] == [colon_label_node.value]


async def test_search_ignores_non_literal_label_objects(tmp_path: Path) -> None:
    from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, Store

    from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings

    store = Store()
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    region_cls = NamedNode(f"{WINE}Region")
    rdfs_label = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
    skos_alt = NamedNode(f"{SKOS}altLabel")
    graph = DefaultGraph()

    iri_label_primary = NamedNode(f"{WINE}PlainNodeOne")
    iri_label_alt = NamedNode(f"{WINE}PlainNodeTwo")
    literal_label_node = NamedNode(f"{WINE}PlainNodeThree")
    token_node = NamedNode("http://example.org/MagicTokenValue")

    store.add(Quad(iri_label_primary, rdf_type, region_cls, graph))
    store.add(Quad(iri_label_primary, rdfs_label, token_node, graph))

    store.add(Quad(iri_label_alt, rdf_type, region_cls, graph))
    store.add(Quad(iri_label_alt, skos_alt, token_node, graph))

    store.add(Quad(literal_label_node, rdf_type, region_cls, graph))
    store.add(Quad(literal_label_node, rdfs_label, Literal("MagicTokenValue"), graph))

    repo = OxigraphGraphRepository(
        _profile_with_alt_labels(("skos:altLabel",)),
        OxigraphSettings(tmp_path),
        store=store,
    )
    result = await repo.search(SearchOptions(query="magictokenvalue", limit=10))

    assert result.total_matches == 1
    assert [entity.id for entity in result.entities] == [literal_label_node.value]


async def test_search_breaks_case_insensitive_iri_ties_by_exact_iri(tmp_path: Path) -> None:
    from pyoxigraph import DefaultGraph, Literal, NamedNode, Quad, Store

    from adapters.oxigraph import OxigraphGraphRepository, OxigraphSettings

    store = Store()
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    region_cls = NamedNode(f"{WINE}Region")
    rdfs_label = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
    graph = DefaultGraph()

    expected_ids: list[str] = []
    for index in range(16):
        upper_node = NamedNode(f"{WINE}CaseTie{index:02d}")
        lower_node = NamedNode(f"{WINE}casetie{index:02d}")
        store.add(Quad(lower_node, rdf_type, region_cls, graph))
        store.add(Quad(lower_node, rdfs_label, Literal("Shared Tie"), graph))
        store.add(Quad(upper_node, rdf_type, region_cls, graph))
        store.add(Quad(upper_node, rdfs_label, Literal("Shared Tie"), graph))
        expected_ids.extend((upper_node.value, lower_node.value))

    repo = OxigraphGraphRepository(load_wine_profile(), OxigraphSettings(tmp_path), store=store)
    result = await repo.search(SearchOptions(query="shared tie", limit=40))

    assert [entity.id for entity in result.entities] == expected_ids


async def test_search_honors_expired_deadline(real_graph_repository) -> None:
    import time

    import pytest

    from services.exceptions import GraphTimeoutError

    with pytest.raises(GraphTimeoutError):
        await real_graph_repository.search(
            SearchOptions(query="leaf", limit=10),
            deadline=time.monotonic() - 1.0,
        )


async def test_search_limit_zero_honors_expired_deadline_and_sync_helper(
    real_graph_repository,
) -> None:
    import time

    import pytest

    from services.exceptions import GraphTimeoutError

    with pytest.raises(GraphTimeoutError):
        await real_graph_repository.search(
            SearchOptions(query="leaf", limit=0),
            deadline=time.monotonic() - 1.0,
        )
    assert real_graph_repository._search_entities("leaf", limit=0) == []


async def _collect_pages(repository, query: str, page_size: int) -> list[str]:
    seen: list[str] = []
    offset = 0
    total: int | None = None
    while total is None or offset < total:
        page = await repository.search(
            SearchOptions(query=query, limit=page_size, offset=offset)
        )
        total = page.total_matches
        if not page.entities:
            break
        seen.extend(entity.id for entity in page.entities)
        offset += page_size
    return seen
