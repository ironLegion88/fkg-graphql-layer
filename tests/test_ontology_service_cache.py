"""Concurrency, deadline-interruption, and aggregate-parity tests for OntologyService."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from pyoxigraph import DefaultGraph, NamedNode, Quad, Store

from adapters.oxigraph import OxigraphSettings
from adapters.oxigraph.semantic_repository import OxigraphSemanticRepository
from domain.ontology_profile import load_ontology_profile
from domain.semantic_models import ClassInfo, CompactIRI, PropertyInfo, ResourceMetadata
from services.exceptions import GraphTimeoutError
from services.ontology_service import OntologyService


def _make_class(iri: str, count: int) -> ClassInfo:
    local = iri.rsplit("#", maxsplit=1)[-1]
    return ClassInfo(
        iri=iri,
        compact_iri=CompactIRI(full_iri=iri, prefix="vin", local_name=local, namespace="http://ex/#"),
        label=local,
        direct_parents=(),
        all_ancestors=(),
        direct_children=(),
        all_descendants=(),
        equivalent_classes=(),
        disjoint_classes=(),
        instance_count=count,
        annotations=(),
        restrictions=(),
    )


def _make_property(iri: str, usage: int) -> PropertyInfo:
    local = iri.rsplit("#", maxsplit=1)[-1]
    return PropertyInfo(
        iri=iri,
        compact_iri=CompactIRI(full_iri=iri, prefix="vin", local_name=local, namespace="http://ex/#"),
        label=local,
        property_kind="OBJECT_PROPERTY",
        domains=(),
        ranges=(),
        inverse_of=None,
        equivalent_properties=(),
        sub_properties=(),
        super_properties=(),
        characteristics=(),
        usage_count=usage,
        annotations=(),
    )


class _FakeSemanticRepository:
    def __init__(self) -> None:
        self.class_calls = 0
        self.property_calls = 0
        self.edge_calls = 0
        self.fail_next_classes_timeout = False
        self.fail_next_properties_timeout = False
        self.fail_next_edges_timeout = False
        self.delay_seconds = 0.0
        self.classes = [
            _make_class("http://ex/#B", 3),
            _make_class("http://ex/#A", 5),
        ]
        self.properties = [
            _make_property("http://ex/#p2", 2),
            _make_property("http://ex/#p1", 4),
        ]
        self.edges = [("http://ex/#A", "http://ex/#B", "http://ex/#rel", 2)]

    async def get_resource_metadata(self, iri: str, deadline: float | None = None) -> ResourceMetadata | None:
        return None

    async def get_class_info(self, class_iri: str, deadline: float | None = None) -> ClassInfo | None:
        return None

    async def get_property_info(self, property_iri: str, deadline: float | None = None) -> PropertyInfo | None:
        return None

    async def list_classes(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[ClassInfo]:
        self.class_calls += 1
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.fail_next_classes_timeout:
            self.fail_next_classes_timeout = False
            raise GraphTimeoutError("timed out")
        return list(self.classes[offset : offset + limit])

    async def list_properties(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[PropertyInfo]:
        self.property_calls += 1
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.fail_next_properties_timeout:
            self.fail_next_properties_timeout = False
            raise GraphTimeoutError("timed out")
        return list(self.properties[offset : offset + limit])

    async def get_class_instances(
        self,
        class_iri: str,
        limit: int = 50,
        deadline: float | None = None,
    ) -> list[ResourceMetadata]:
        return []

    async def get_inter_class_edges(
        self,
        class_iris: set[str],
        limit: int = 500,
        deadline: float | None = None,
    ) -> list[tuple[str, str, str, int]]:
        self.edge_calls += 1
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.fail_next_edges_timeout:
            self.fail_next_edges_timeout = False
            raise GraphTimeoutError("timed out")
        return list(self.edges[:limit])


async def test_deadline_interrupted_cache_fill_leaves_cache_empty() -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    fake = _FakeSemanticRepository()
    service = OntologyService(fake, profile, build_id="build-1")

    fake.fail_next_classes_timeout = True
    with pytest.raises(GraphTimeoutError):
        await service.list_classes(limit=10, offset=0)
    assert "build-1" not in service._classes_cache

    fake.fail_next_properties_timeout = True
    with pytest.raises(GraphTimeoutError):
        await service.list_properties(limit=10, offset=0)
    assert "build-1" not in service._properties_cache

    fake.fail_next_edges_timeout = True
    with pytest.raises(GraphTimeoutError):
        await service.get_overview()
    assert "build-1" not in service._overview_cache

    overview = await service.get_overview()
    assert overview.total_instances == 8
    assert overview.total_relationships == 2
    assert "build-1" in service._overview_cache


async def test_concurrent_first_requests_fill_cache_once_and_match() -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    fake = _FakeSemanticRepository()
    fake.delay_seconds = 0.02
    service = OntologyService(fake, profile, build_id="build-concurrent")

    classes_results = await asyncio.gather(
        *(service.list_classes(limit=10, offset=0) for _ in range(8))
    )
    overview_results = await asyncio.gather(
        *(service.get_overview() for _ in range(8))
    )
    properties_results = await asyncio.gather(
        *(service.list_properties(limit=10, offset=0) for _ in range(8))
    )

    assert fake.class_calls == 1
    assert fake.edge_calls == 1
    assert fake.property_calls == 1
    for result in classes_results:
        assert [c.iri for c in result] == ["http://ex/#A", "http://ex/#B"]
    for result in properties_results:
        assert [p.iri for p in result] == ["http://ex/#p1", "http://ex/#p2"]
    for result in overview_results:
        assert result.total_instances == 8
        assert result.total_relationships == 2


async def test_expired_deadline_rejected_even_when_cache_is_warm() -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    fake = _FakeSemanticRepository()
    service = OntologyService(fake, profile, build_id="build-warm")

    await service.get_overview()
    with pytest.raises(GraphTimeoutError):
        await service.get_overview(deadline=time.monotonic() - 1.0)


async def test_aggregate_counts_match_per_quad_counts_across_graphs(tmp_path: Path) -> None:
    store = Store()
    rdf_type = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
    cls = NamedNode("http://ex/#Widget")
    inst1 = NamedNode("http://ex/#w1")
    inst2 = NamedNode("http://ex/#w2")
    prop = NamedNode("http://ex/#linksTo")
    asserted = NamedNode("urn:fkg:graph:asserted")
    inferred = NamedNode("urn:fkg:graph:inferred")

    store.add(Quad(inst1, rdf_type, cls, asserted))
    store.add(Quad(inst1, rdf_type, cls, inferred))
    store.add(Quad(inst2, rdf_type, cls, DefaultGraph()))
    store.add(Quad(inst1, prop, inst2, asserted))
    store.add(Quad(inst1, prop, inst2, inferred))
    store.add(Quad(inst2, prop, inst1, DefaultGraph()))

    expected_class_count = sum(1 for _ in store.quads_for_pattern(None, rdf_type, cls, None))
    expected_prop_count = sum(1 for _ in store.quads_for_pattern(None, prop, None, None))
    assert expected_class_count == 3
    assert expected_prop_count == 3

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    settings = OxigraphSettings(tmp_path, ("en", "ANY"))
    repo = OxigraphSemanticRepository(profile, settings, store)

    class_info = await repo.get_class_info(cls.value)
    prop_info = await repo.get_property_info(prop.value)
    assert class_info is not None
    assert prop_info is not None
    assert class_info.instance_count == expected_class_count
    assert prop_info.usage_count == expected_prop_count


@pytest.mark.parametrize("slot", ["classes", "properties", "overview"])
async def test_cancelled_cache_fill_prevents_overlapping_retry(slot: str) -> None:
    import threading

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    started = threading.Event()
    release = threading.Event()
    counter_lock = threading.Lock()
    in_flight = 0
    max_in_flight = 0
    start_count = 0

    def block_until_released() -> None:
        nonlocal in_flight, max_in_flight, start_count
        with counter_lock:
            in_flight += 1
            start_count += 1
            max_in_flight = max(max_in_flight, in_flight)
            started.set()
        try:
            release.wait(timeout=2.0)
        finally:
            with counter_lock:
                in_flight -= 1

    class _BlockingSemanticRepo(_FakeSemanticRepository):
        async def list_classes(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[ClassInfo]:
            if slot == "classes":
                await asyncio.to_thread(block_until_released)
            return list(self.classes[offset : offset + limit])

        async def list_properties(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[PropertyInfo]:
            if slot == "properties":
                await asyncio.to_thread(block_until_released)
            return list(self.properties[offset : offset + limit])

        async def get_inter_class_edges(
            self,
            class_iris: set[str],
            limit: int = 500,
            deadline: float | None = None,
        ) -> list[tuple[str, str, str, int]]:
            if slot == "overview":
                await asyncio.to_thread(block_until_released)
            return list(self.edges[:limit])

    service = OntologyService(_BlockingSemanticRepo(), profile, build_id=f"build-{slot}")

    async def invoke():
        if slot == "classes":
            return await service.list_classes(limit=10, offset=0)
        if slot == "properties":
            return await service.list_properties(limit=10, offset=0)
        return await service.get_overview()

    first = asyncio.create_task(invoke())
    while not started.is_set():
        await asyncio.sleep(0.005)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first

    second = asyncio.create_task(invoke())
    await asyncio.sleep(0.05)
    try:
        assert max_in_flight == 1
        assert start_count == 1
        assert not second.done()
    finally:
        release.set()
    await second
    assert max_in_flight == 1
    assert start_count == 1


async def test_abandoned_cache_fill_exception_is_retrieved() -> None:
    import threading

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    started = threading.Event()
    release = threading.Event()

    def fail_after_release() -> None:
        started.set()
        release.wait(timeout=2.0)
        raise RuntimeError("background fill failed")

    class _FailingSemanticRepo(_FakeSemanticRepository):
        async def list_classes(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[ClassInfo]:
            await asyncio.to_thread(fail_after_release)
            return []

    service = OntologyService(_FailingSemanticRepo(), profile, build_id="build-err")
    loop = asyncio.get_running_loop()
    unhandled: list[dict[str, object]] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: unhandled.append(context))
    try:
        task = asyncio.create_task(service.list_classes(limit=10, offset=0))
        while not started.is_set():
            await asyncio.sleep(0.005)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        release.set()
        await asyncio.sleep(0.05)
        import gc

        gc.collect()
        await asyncio.sleep(0.01)
    finally:
        loop.set_exception_handler(previous_handler)

    assert "build-err" not in service._classes_cache
    assert not unhandled, unhandled


async def test_overview_resolves_category_colors_without_private_repo_access() -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    wine_iri = profile.prefixes.prefixes["vin"] + "Wine"
    wine_color = profile.categories["Wine"].color
    assert wine_color is not None

    class _NoPrivateAccessRepo(_FakeSemanticRepository):
        async def list_classes(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[ClassInfo]:
            return [_make_class(wine_iri, 7)]

        async def get_inter_class_edges(
            self,
            class_iris: set[str],
            limit: int = 500,
            deadline: float | None = None,
        ) -> list[tuple[str, str, str, int]]:
            return []

        def _resolve_iri(self, term: str) -> str:
            raise AssertionError("service must not call private _resolve_iri")

    service = OntologyService(_NoPrivateAccessRepo(), profile, build_id="build-color")
    overview = await service.get_overview()

    assert len(overview.clusters) == 1
    assert overview.clusters[0].class_iri == wine_iri
    assert overview.clusters[0].color == wine_color


async def test_same_tick_cancel_and_failure_retrieves_exception() -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    ev = asyncio.Event()

    class _SyncBoomRepo(_FakeSemanticRepository):
        async def list_classes(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[ClassInfo]:
            await ev.wait()
            raise RuntimeError("sync boom")

    service = OntologyService(_SyncBoomRepo(), profile, build_id="build-same-tick")
    loop = asyncio.get_running_loop()
    unhandled: list[dict[str, object]] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: unhandled.append(context))
    try:
        task = asyncio.create_task(service.list_classes(limit=10, offset=0))
        await asyncio.sleep(0)
        ev.set()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=2.0)

        await asyncio.sleep(0.05)
        import gc

        gc.collect()
        await asyncio.sleep(0.01)
    finally:
        loop.set_exception_handler(previous_handler)

    assert "build-same-tick" not in service._classes_cache
    assert not unhandled, unhandled


def test_concurrent_calls_across_two_event_loops_do_not_deadlock() -> None:
    import threading

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    started = threading.Event()
    release = threading.Event()

    def slow_load() -> list[ClassInfo]:
        started.set()
        release.wait(timeout=2.0)
        return [_make_class("http://ex/#A", 1)]

    class _SlowRepo(_FakeSemanticRepository):
        async def list_classes(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[ClassInfo]:
            return await asyncio.to_thread(slow_load)

    service = OntologyService(_SlowRepo(), profile, build_id="build-two-loops")
    results: dict[str, object] = {}

    def run_loop(name: str) -> None:
        async def body() -> list[ClassInfo]:
            return await asyncio.wait_for(service.list_classes(limit=10), timeout=2.0)

        try:
            results[name] = asyncio.run(body())
        except TimeoutError as exc:
            results[name] = exc

    t1 = threading.Thread(target=run_loop, args=("loop1",))
    t2 = threading.Thread(target=run_loop, args=("loop2",))
    t1.start()
    assert started.wait(timeout=2.0)
    t2.start()
    try:
        # Let loop2 enter while loop1 still holds its lock.
        threading.Event().wait(0.05)
    finally:
        release.set()
    t1.join(timeout=3.0)
    t2.join(timeout=3.0)

    assert not t1.is_alive()
    assert not t2.is_alive()
    assert isinstance(results["loop1"], list)
    assert isinstance(results["loop2"], list)
    assert [c.iri for c in results["loop1"]] == ["http://ex/#A"]
    assert [c.iri for c in results["loop2"]] == ["http://ex/#A"]


async def test_close_cancels_and_drains_in_flight_fills() -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    started = asyncio.Event()
    never_set = asyncio.Event()

    class _HangingRepo(_FakeSemanticRepository):
        async def list_classes(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[ClassInfo]:
            started.set()
            await never_set.wait()
            return []

    service = OntologyService(_HangingRepo(), profile, build_id="build-close")
    caller = asyncio.create_task(service.list_classes(limit=10))
    await asyncio.wait_for(started.wait(), timeout=2.0)
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(caller, timeout=2.0)

    assert len(service._in_flight_fills) == 1
    await asyncio.wait_for(service.close(timeout=0.5), timeout=2.0)
    assert len(service._in_flight_fills) == 0


async def test_close_bounds_wait_for_shielded_worker() -> None:
    import threading

    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    started = threading.Event()
    release = threading.Event()

    def slow_worker() -> list[ClassInfo]:
        started.set()
        release.wait(timeout=2.0)
        return []

    class _SlowRepo(_FakeSemanticRepository):
        async def list_classes(
            self,
            limit: int = 100,
            offset: int = 0,
            deadline: float | None = None,
        ) -> list[ClassInfo]:
            return await asyncio.to_thread(slow_worker)

    service = OntologyService(_SlowRepo(), profile, build_id="build-close-bound")
    caller = asyncio.create_task(service.list_classes(limit=10))
    while not started.is_set():
        await asyncio.sleep(0.005)
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(caller, timeout=2.0)

    t0 = time.monotonic()
    try:
        await asyncio.wait_for(service.close(timeout=0.05), timeout=2.0)
        elapsed = time.monotonic() - t0
    finally:
        release.set()

    assert elapsed < 0.5


def test_resolve_profile_iri_treats_urn_and_http_schemes_as_absolute() -> None:
    profile = load_ontology_profile(Path("config/wine-profile.yaml"))
    service = OntologyService(_FakeSemanticRepository(), profile, build_id="build-iri")

    assert service._resolve_profile_iri("urn:foo:bar") == "urn:foo:bar"
    assert service._resolve_profile_iri("URN:FOO:BAR") == "URN:FOO:BAR"
    assert service._resolve_profile_iri("http://example.org/x") == "http://example.org/x"
    assert service._resolve_profile_iri("https://example.org/x") == "https://example.org/x"
    assert (
        service._resolve_profile_iri("httpItem")
        == profile.prefixes.base_iri + "httpItem"
    )
