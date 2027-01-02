"""Aggregate count and build-scoped overview cache tests."""

from __future__ import annotations

import gc
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
from pyoxigraph import NamedNode, Store

from adapters.oxigraph.semantic_repository import OxigraphSemanticRepository
from main import app
from tests.real_store import (
    COUNTED_CLASS_IRI,
    COUNTED_PROPERTY_IRI,
    build_real_store,
    open_semantic_repository,
    real_store_root,
)

__all__ = ["real_store_root"]

RDF_TYPE_IRI = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"


def _term_key(term: Any) -> str | None:
    if term is None:
        return None
    value = getattr(term, "value", None)
    return str(value) if value is not None else repr(term)


class _RecordingStoreProxy:
    """Delegate Store access while counting quads yielded per pattern."""

    def __init__(self, store: Store) -> None:
        self._store = store
        self.yielded_counts: Counter[tuple[str | None, str | None, str | None, str | None]] = Counter()

    def quads_for_pattern(
        self,
        subject: Any = None,
        predicate: Any = None,
        obj: Any = None,
        graph_name: Any = None,
    ):
        key = (
            _term_key(subject),
            _term_key(predicate),
            _term_key(obj),
            _term_key(graph_name),
        )
        for quad in self._store.quads_for_pattern(subject, predicate, obj, graph_name):
            self.yielded_counts[key] += 1
            yield quad

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)


async def test_class_counts_avoid_iterating_type_quads(real_store_root: Path) -> None:
    base_repo = open_semantic_repository(real_store_root)
    proxy = _RecordingStoreProxy(base_repo._store)
    repository = open_semantic_repository(real_store_root, store=proxy)  # type: ignore[arg-type]
    try:
        info = await repository.get_class_info(COUNTED_CLASS_IRI)
        assert info is not None
        assert info.instance_count == 12

        type_pattern = (None, RDF_TYPE_IRI, COUNTED_CLASS_IRI, None)
        assert proxy.yielded_counts[type_pattern] <= 1

        proxy.yielded_counts.clear()
        classes = await repository.list_classes(limit=50, offset=0)
        assert any(cls.iri == COUNTED_CLASS_IRI and cls.instance_count == 12 for cls in classes)
        assert proxy.yielded_counts[type_pattern] <= 1
    finally:
        del repository
        del base_repo
        gc.collect()


async def test_property_counts_avoid_iterating_usage_quads(real_store_root: Path) -> None:
    base_repo = open_semantic_repository(real_store_root)
    proxy = _RecordingStoreProxy(base_repo._store)
    repository = open_semantic_repository(real_store_root, store=proxy)  # type: ignore[arg-type]
    try:
        expected_usage = sum(
            1
            for _ in base_repo._store.quads_for_pattern(
                None,
                NamedNode(COUNTED_PROPERTY_IRI),
                None,
                None,
            )
        )
        info = await repository.get_property_info(COUNTED_PROPERTY_IRI)
        assert info is not None
        assert info.usage_count == expected_usage

        usage_pattern = (None, COUNTED_PROPERTY_IRI, None, None)
        assert proxy.yielded_counts[usage_pattern] <= 1
    finally:
        del repository
        del base_repo
        gc.collect()


async def test_get_overview_caches_class_listing_per_build(
    monkeypatch,
    tmp_path: Path,
) -> None:
    store_root = build_real_store(tmp_path)
    monkeypatch.setenv("GRAPH_BACKEND", "oxigraph")
    monkeypatch.setenv("RDF_STORE_PATH", str(store_root))
    monkeypatch.setenv("ONTOLOGY_PROFILE", "config/wine-profile.yaml")

    original_list_classes = OxigraphSemanticRepository._list_classes
    calls = 0

    def counting_list_classes(
        self: OxigraphSemanticRepository,
        limit: int,
        offset: int,
        deadline: float | None = None,
    ):
        nonlocal calls
        calls += 1
        return original_list_classes(self, limit, offset, deadline=deadline)

    monkeypatch.setattr(
        OxigraphSemanticRepository,
        "_list_classes",
        counting_list_classes,
    )

    overview_query = """
        query Overview {
          get_overview {
            clusters { class_iri instance_count }
            edges { source_class target_class predicate count }
            total_instances
            total_relationships
          }
        }
    """

    try:
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client,
        ):
            first = await client.post("/graphql", json={"query": overview_query})
            second = await client.post("/graphql", json={"query": overview_query})
    finally:
        gc.collect()

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json().get("errors") is None
    assert second.json().get("errors") is None
    assert calls == 1


async def test_semantic_info_and_metadata_check_deadline_mid_method(
    real_store_root: Path,
    monkeypatch,
) -> None:
    import pytest

    from adapters.oxigraph import semantic_repository as sem_mod
    from services.exceptions import GraphTimeoutError

    class _Clock:
        def __init__(self) -> None:
            self.now = 0.0

        def monotonic(self) -> float:
            return self.now

    clock = _Clock()
    monkeypatch.setattr(sem_mod.time, "monotonic", clock.monotonic)

    base_repo = open_semantic_repository(real_store_root)
    original_store = base_repo._store
    query_calls = 0

    class _DeadlineAdvancingStore:
        def quads_for_pattern(self, s=None, p=None, o=None, g=None):
            for quad in original_store.quads_for_pattern(s, p, o, g):
                # Advance past deadline=1.0 once the first type/label quad is fetched.
                pred = p if p is not None else quad.predicate
                if hasattr(pred, "value") and pred.value.endswith(("type", "subClassOf", "domain", "label")):
                    clock.now = 2.0
                yield quad

        def query(self, sparql: str, **kwargs):
            nonlocal query_calls
            query_calls += 1
            return original_store.query(sparql, **kwargs)

        def __getattr__(self, name: str):
            return getattr(original_store, name)

    repository = open_semantic_repository(real_store_root, store=_DeadlineAdvancingStore())  # type: ignore[arg-type]
    try:
        clock.now = 0.0
        with pytest.raises(GraphTimeoutError):
            await repository.get_class_info(COUNTED_CLASS_IRI, deadline=1.0)
        assert query_calls == 0

        clock.now = 0.0
        with pytest.raises(GraphTimeoutError):
            await repository.get_property_info(COUNTED_PROPERTY_IRI, deadline=1.0)
        assert query_calls == 0

        clock.now = 0.0
        with pytest.raises(GraphTimeoutError):
            await repository.get_resource_metadata(COUNTED_PROPERTY_IRI, deadline=1.0)
    finally:
        del repository
        del base_repo
        gc.collect()
