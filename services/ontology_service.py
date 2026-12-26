"""Build-scoped caching and validation facade for semantic browsing operations."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, replace

from domain.ontology_profile import OntologyPackage
from domain.ports import SemanticRepository
from domain.semantic_models import ClassInfo, PropertyInfo, ResourceMetadata
from services.exceptions import GraphTimeoutError
from services.validation import validate_page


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

        self._classes_lock = asyncio.Lock()
        self._properties_lock = asyncio.Lock()
        self._overview_lock = asyncio.Lock()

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

    async def get_overview(
        self,
        deadline: float | None = None,
    ) -> OverviewResult:
        _check_deadline(deadline)
        if not self._enable_cache or self._build_id is None:
            return await self._build_overview(deadline=deadline)

        cache_key = self._build_id
        cached = self._overview_cache.get(cache_key)
        if cached is not None:
            return cached

        async with self._overview_lock:
            _check_deadline(deadline)
            cached = self._overview_cache.get(cache_key)
            if cached is not None:
                return cached
            result = await self._build_overview(deadline=deadline)
            self._overview_cache[cache_key] = result
            return result

    async def _get_all_classes(
        self,
        deadline: float | None = None,
    ) -> tuple[ClassInfo, ...]:
        assert self._build_id is not None
        cache_key = self._build_id
        cached = self._classes_cache.get(cache_key)
        if cached is not None:
            return cached

        async with self._classes_lock:
            _check_deadline(deadline)
            cached = self._classes_cache.get(cache_key)
            if cached is not None:
                return cached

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
            result = tuple(sorted(collected, key=lambda cls: cls.iri))
            self._classes_cache[cache_key] = result
            return result

    async def _get_all_properties(
        self,
        deadline: float | None = None,
    ) -> tuple[PropertyInfo, ...]:
        assert self._build_id is not None
        cache_key = self._build_id
        cached = self._properties_cache.get(cache_key)
        if cached is not None:
            return cached

        async with self._properties_lock:
            _check_deadline(deadline)
            cached = self._properties_cache.get(cache_key)
            if cached is not None:
                return cached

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
            result = tuple(sorted(collected, key=lambda prop: prop.iri))
            self._properties_cache[cache_key] = result
            return result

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
                    resolved = (
                        self._semantic_repository._resolve_iri(term)
                        if hasattr(self._semantic_repository, "_resolve_iri")
                        else term
                    )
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
