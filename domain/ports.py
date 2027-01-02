"""Database-neutral ports implemented by graph storage adapters."""

from __future__ import annotations

from typing import Protocol

from domain.models import (
    ComparisonResult,
    ExpansionPreview,
    GraphEntity,
    GraphExpansion,
    GraphRelationship,
    PathOptions,
    PathResult,
    SearchOptions,
    SearchResult,
    TraversalDirection,
    TraversalOptions,
)
from domain.semantic_models import ClassInfo, PropertyInfo, ResourceMetadata


class GraphRepository(Protocol):
    """Storage-agnostic operations required by the graph application service."""

    async def get_entity(self, entity_id: str) -> GraphEntity | None: ...

    async def search_entities(
        self,
        query: str,
        limit: int = 250,
        deadline: float | None = None,
    ) -> list[GraphEntity]: ...

    async def search(
        self,
        options: SearchOptions,
        deadline: float | None = None,
    ) -> SearchResult: ...

    async def get_neighbors(
        self,
        entity_id: str,
        deadline: float | None = None,
    ) -> list[GraphEntity]: ...

    async def get_expansion_preview(
        self,
        entity_id: str,
        direction: TraversalDirection = TraversalDirection.BOTH,
        relations: tuple[str, ...] = (),
        include_inferred: bool = True,
        deadline: float | None = None,
    ) -> ExpansionPreview: ...

    async def get_relationships(
        self,
        entity_id: str,
        options: TraversalOptions | None = None,
        deadline: float | None = None,
    ) -> list[GraphRelationship]: ...

    async def expand_graph(
        self,
        entity_id: str,
        options: TraversalOptions,
        deadline: float | None = None,
    ) -> GraphExpansion: ...

    async def expand(self, entity_id: str, relation: str, deadline: float | None = None) -> list[GraphEntity]:
        """Expand a single generic relation. Deprecated: use expand_graph instead."""

    async def find_shortest_path(
        self,
        source_id: str,
        target_id: str,
        options: PathOptions,
        deadline: float | None = None,
    ) -> PathResult: ...

    async def compare_entities(
        self,
        id_a: str,
        id_b: str,
        deadline: float | None = None,
    ) -> ComparisonResult: ...


class SemanticRepository(Protocol):
    async def get_resource_metadata(
        self,
        iri: str,
        deadline: float | None = None,
    ) -> ResourceMetadata | None: ...
    async def get_class_info(
        self,
        class_iri: str,
        deadline: float | None = None,
    ) -> ClassInfo | None: ...
    async def get_property_info(
        self,
        property_iri: str,
        deadline: float | None = None,
    ) -> PropertyInfo | None: ...
    async def list_classes(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[ClassInfo]: ...
    async def list_properties(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[PropertyInfo]: ...
    async def get_class_instances(
        self,
        class_iri: str,
        limit: int = 50,
        deadline: float | None = None,
    ) -> list[ResourceMetadata]: ...
    async def get_inter_class_edges(
        self,
        class_iris: set[str],
        limit: int = 500,
        deadline: float | None = None,
    ) -> list[tuple[str, str, str, int]]: ...