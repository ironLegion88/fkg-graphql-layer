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
