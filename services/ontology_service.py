"""Build-scoped caching and validation facade for semantic browsing operations."""

from __future__ import annotations

import asyncio
import time
import weakref
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import TypeVar

from domain.ontology_profile import OntologyPackage
from domain.ports import SemanticRepository
from domain.semantic_models import ClassInfo, PropertyInfo, ResourceMetadata
from services.exceptions import GraphTimeoutError
from services.validation import validate_page

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class OverviewClusterData:
    """Immutable overview cluster entry for one ontology class."""

    class_iri: str
    label: str
    instance_count: int
    color: str | None = None


@dataclass(frozen=True, slots=True)
class OverviewEdgeData:
    """Immutable aggregated edge between two overview class clusters."""

    source_class: str
    target_class: str
    predicate: str
    count: int


@dataclass(frozen=True, slots=True)
class OverviewResult:
    """Immutable assembled class-cluster overview for a single build."""

    clusters: tuple[OverviewClusterData, ...]
    edges: tuple[OverviewEdgeData, ...]
    total_instances: int
    total_relationships: int


def _check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() > deadline:
        raise GraphTimeoutError("The graph operation timed out")


class OntologyService:
    """Validate arguments and cache build-immutable ontology listings and overview."""

    def __init__(
        self,
        semantic_repository: SemanticRepository,
        profile: OntologyPackage,
        build_id: str | None = None,
        *,
        enable_cache: bool = True,
    ) -> None:
        self._semantic_repository = semantic_repository
        self._profile = profile
        self._build_id = build_id
        self._enable_cache = enable_cache and build_id is not None

        self._classes_cache: dict[str, tuple[ClassInfo, ...]] = {}
        self._properties_cache: dict[str, tuple[PropertyInfo, ...]] = {}
        self._overview_cache: dict[str, OverviewResult] = {}

        self._loop_locks: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop,
            dict[str, asyncio.Lock],
        ] = weakref.WeakKeyDictionary()
        self._in_flight_fills: set[asyncio.Task[object]] = set()

    async def close(self, timeout: float = 5.0) -> None:
        """Cancel in-flight cache fills on the current loop with a bounded wait."""
        loop = asyncio.get_running_loop()
        pending = [
            task
            for task in list(self._in_flight_fills)
            if not task.done() and task.get_loop() is loop
        ]
        if not pending:
            return
        for task in pending:
            task.cancel()
        _, still_pending = await asyncio.wait(pending, timeout=timeout)
        for task in still_pending:
            task.add_done_callback(
                lambda done: None if done.cancelled() else done.exception()
            )

    def _lock_for(self, slot: str) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        locks = self._loop_locks.get(loop)
        if locks is None:
            locks = {}
            self._loop_locks[loop] = locks
        lock = locks.get(slot)
        if lock is None:
            lock = asyncio.Lock()
            locks[slot] = lock
        return lock

    async def get_resource_metadata(
        self,
        iri: str,
        deadline: float | None = None,
    ) -> ResourceMetadata | None:
        _check_deadline(deadline)
        meta = await self._semantic_repository.get_resource_metadata(
            iri,
            deadline=deadline,
        )
        if meta is None:
            return None
        normalized_build_id = (
            self._build_id
            if self._build_id and self._build_id != "unknown"
            else None
        )
        return replace(meta, build_id=normalized_build_id)

    async def get_class_info(
        self,
        class_iri: str,
        deadline: float | None = None,
    ) -> ClassInfo | None:
        _check_deadline(deadline)
        return await self._semantic_repository.get_class_info(
            class_iri,
            deadline=deadline,
        )

    async def get_property_info(
        self,
        property_iri: str,
        deadline: float | None = None,
    ) -> PropertyInfo | None:
        _check_deadline(deadline)
        return await self._semantic_repository.get_property_info(
            property_iri,
            deadline=deadline,
        )

    async def get_class_instances(
        self,
        class_iri: str,
        limit: int = 50,
        deadline: float | None = None,
    ) -> list[ResourceMetadata]:
        validate_page(
            limit,
            0,
            maximum=self._profile.limits.page_max,
            name="get_class_instances",
        )
        _check_deadline(deadline)
        return await self._semantic_repository.get_class_instances(
            class_iri,
            limit=limit,
            deadline=deadline,
        )

    async def list_classes(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[ClassInfo]:
        validate_page(
            limit,
            offset,
            maximum=self._profile.limits.page_max,
            name="list_classes",
        )
        _check_deadline(deadline)
        if not self._enable_cache:
            return await self._semantic_repository.list_classes(
                limit,
                offset,
                deadline=deadline,
            )
        all_classes = await self._get_all_classes(deadline=deadline)
        return list(all_classes[offset : offset + limit])

    async def list_properties(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[PropertyInfo]:
        validate_page(
            limit,
            offset,
            maximum=self._profile.limits.page_max,
            name="list_properties",
        )
        _check_deadline(deadline)
        if not self._enable_cache:
            return await self._semantic_repository.list_properties(
                limit,
                offset,
                deadline=deadline,
            )
        all_properties = await self._get_all_properties(deadline=deadline)
        return list(all_properties[offset : offset + limit])

    async def _get_cached_or_fill(
        self,
        cache: dict[str, _T],
        slot: str,
        cache_key: str,
        fill: Callable[[], Awaitable[_T]],
        *,
        deadline: float | None = None,
    ) -> _T:
        _check_deadline(deadline)
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        lock = self._lock_for(slot)
        abandoned = False

        async def _locked_fill() -> _T | None:
            try:
                async with lock:
                    _check_deadline(deadline)
                    existing = cache.get(cache_key)
                    if existing is not None:
                        return existing
                    result = await fill()
                    _check_deadline(deadline)
                    # A fill that finishes after caller cancellation may still warm the cache.
                    cache[cache_key] = result
                    return result
            except Exception:
                # Swallow failures after cancellation so shield does not log them.
                if abandoned:
                    return None
                raise

        # Run locking and fill in a shielded task so cancelling a caller does not
        # release the lock while the underlying worker thread is still running.
        task: asyncio.Task[_T | None] = asyncio.create_task(_locked_fill())
        self._in_flight_fills.add(task)
        task.add_done_callback(self._in_flight_fills.discard)
        try:
            result = await asyncio.shield(task)
        except asyncio.CancelledError:
            abandoned = True
            task.add_done_callback(
                lambda done: None if done.cancelled() else done.exception()
            )
            raise
        if result is None:
            raise RuntimeError("Cache fill returned no result")
        return result

    async def get_overview(
        self,
        deadline: float | None = None,
    ) -> OverviewResult:
        _check_deadline(deadline)
        if not self._enable_cache or self._build_id is None:
            return await self._build_overview(deadline=deadline)

        return await self._get_cached_or_fill(
            self._overview_cache,
            "overview",
            self._build_id,
            lambda: self._build_overview(deadline=deadline),
            deadline=deadline,
        )

    async def _get_all_classes(
        self,
        deadline: float | None = None,
    ) -> tuple[ClassInfo, ...]:
        assert self._build_id is not None

        async def _load() -> tuple[ClassInfo, ...]:
            page_size = self._profile.limits.page_max
            collected: list[ClassInfo] = []
            offset = 0
            while True:
                _check_deadline(deadline)
                batch = await self._semantic_repository.list_classes(
                    page_size,
                    offset,
                    deadline=deadline,
                )
                collected.extend(batch)
                if len(batch) < page_size:
                    break
                offset += page_size
            # Only populate the cache once every page completes without error.
            _check_deadline(deadline)
            return tuple(sorted(collected, key=lambda cls: cls.iri))

        return await self._get_cached_or_fill(
            self._classes_cache,
            "classes",
            self._build_id,
            _load,
            deadline=deadline,
        )

    async def _get_all_properties(
        self,
        deadline: float | None = None,
    ) -> tuple[PropertyInfo, ...]:
        assert self._build_id is not None

        async def _load() -> tuple[PropertyInfo, ...]:
            page_size = self._profile.limits.page_max
            collected: list[PropertyInfo] = []
            offset = 0
            while True:
                _check_deadline(deadline)
                batch = await self._semantic_repository.list_properties(
                    page_size,
                    offset,
                    deadline=deadline,
                )
                collected.extend(batch)
                if len(batch) < page_size:
                    break
                offset += page_size
            # Only populate the cache once every page completes without error.
            _check_deadline(deadline)
            return tuple(sorted(collected, key=lambda prop: prop.iri))

        return await self._get_cached_or_fill(
            self._properties_cache,
            "properties",
            self._build_id,
            _load,
            deadline=deadline,
        )

    def _resolve_profile_iri(self, term: str) -> str:
        if term.lower().startswith(("http://", "https://", "urn:")):
            return term
        if ":" in term:
            prefix, local = term.split(":", 1)
            if prefix in self._profile.prefixes.prefixes:
                return self._profile.prefixes.prefixes[prefix] + local
        return self._profile.prefixes.base_iri + term

    async def _build_overview(
        self,
        deadline: float | None = None,
    ) -> OverviewResult:
        _check_deadline(deadline)
        if self._enable_cache and self._build_id is not None:
            all_classes = (await self._get_all_classes(deadline=deadline))[:200]
        else:
            all_classes = await self._semantic_repository.list_classes(
                limit=200,
                offset=0,
                deadline=deadline,
            )
        sorted_classes = sorted(
            all_classes,
            key=lambda c: c.instance_count,
            reverse=True,
        )[:100]

        class_to_color: dict[str, str] = {}
        for cat in self._profile.categories.values():
            if cat.color:
                for term in cat.class_iris:
                    resolved = self._resolve_profile_iri(term)
                    class_to_color[resolved] = cat.color
                    class_to_color[term] = cat.color

        clusters: list[OverviewClusterData] = []
        class_iris: set[str] = set()
        for cls in sorted_classes:
            _check_deadline(deadline)
            class_iris.add(cls.iri)
            color = class_to_color.get(cls.iri)
            if not color:
                for parent in cls.direct_parents:
                    if parent in class_to_color:
                        color = class_to_color[parent]
                        break
            if not color:
                for anc in cls.all_ancestors:
                    if anc in class_to_color:
                        color = class_to_color[anc]
                        break
            if not color:
                for cat_name, cat in self._profile.categories.items():
                    if cat_name.lower() == cls.label.lower() and cat.color:
                        color = cat.color
                        break

            clusters.append(
                OverviewClusterData(
                    class_iri=cls.iri,
                    label=cls.label,
                    instance_count=cls.instance_count,
                    color=color,
                )
            )

        raw_edges = await self._semantic_repository.get_inter_class_edges(
            class_iris,
            limit=500,
            deadline=deadline,
        )
        edges: list[OverviewEdgeData] = []
        for sc, tc, p, cnt in raw_edges:
            _check_deadline(deadline)
            edges.append(
                OverviewEdgeData(
                    source_class=sc,
                    target_class=tc,
                    predicate=p,
                    count=cnt,
                )
            )

        total_instances = sum(cluster.instance_count for cluster in clusters)
        total_relationships = sum(edge.count for edge in edges)
        return OverviewResult(
            clusters=tuple(clusters),
            edges=tuple(edges),
            total_instances=total_instances,
            total_relationships=total_relationships,
        )
