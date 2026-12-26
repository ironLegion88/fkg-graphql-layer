"""Database-neutral domain facade used by the public GraphQL API."""

from __future__ import annotations

import time
import warnings
from dataclasses import dataclass, replace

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
from domain.ontology_profile import OntologyPackage
from domain.ports import GraphRepository
from domain.traversal import InvalidCursorValue
from services.exceptions import (
    EntityNotFoundError,
    GraphTimeoutError,
    InvalidCursorError,
    InvalidPredicateError,
    InvalidTraversalError,
)
from services.validation import (
    validate_list_length,
    validate_page,
    validate_text_length,
)


@dataclass(frozen=True, slots=True)
class GraphServiceLimits:
    """Server-owned hard limits for graph traversal operations."""

    max_depth: int = 1
    max_nodes: int = 2_000
    max_edges: int = 4_000

    @classmethod
    def from_profile(cls, profile: OntologyPackage) -> GraphServiceLimits:
        return cls(
            max_depth=profile.limits.max_depth,
            max_nodes=profile.limits.max_nodes,
            max_edges=profile.limits.max_edges,
        )


class GraphService:
    """Apply domain rules while delegating all persistence to the retrieval service."""

    def __init__(
        self,
        repository: GraphRepository,
        profile: OntologyPackage,
    ) -> None:
        self._repository = repository
        self._profile = profile
        self._limits = GraphServiceLimits.from_profile(profile)

    def get_active_profile(self) -> OntologyPackage:
        """Expose the active ontology profile metadata."""
        return self._profile

    async def get_entity(self, entity_id: str) -> GraphEntity:
        entity = await self._repository.get_entity(entity_id)
        if entity is None:
            raise EntityNotFoundError(f"No graph entity exists with id '{entity_id}'")
        return entity

    async def get_wine(self, entity_id: str) -> GraphEntity:
        """Return a Wine only, preserving the public API's concrete type contract."""
        warnings.warn("get_wine() is deprecated", DeprecationWarning, stacklevel=2)
        entity = await self.get_entity(entity_id)
        if entity.kind != "Wine":
            raise EntityNotFoundError(f"No wine exists with id '{entity_id}'")
        return entity

    async def search_entities(
        self,
        query: str,
        deadline: float | None = None,
    ) -> list[GraphEntity]:
        validate_text_length(
            query,
            maximum=self._profile.limits.max_query_length,
            name="search query",
        )
        normalized_query = query.strip()
        if not normalized_query:
            return []
        return await self._repository.search_entities(
            normalized_query,
            deadline=deadline,
        )

    async def search(
        self,
        options: SearchOptions,
        deadline: float | None = None,
    ) -> SearchResult:
        limits = self._profile.limits
        validate_text_length(
            options.query,
            maximum=limits.max_query_length,
            name="search query",
        )
        validate_page(
            options.limit,
            options.offset,
            maximum=limits.page_max,
            name="search",
        )
        validate_list_length(
            options.kinds,
            maximum=limits.max_kinds,
            name="search kinds",
        )
        normalized_query = options.query.strip()
        if not normalized_query:
            return SearchResult(entities=(), total_matches=0)

        validated_options = SearchOptions(
            query=normalized_query,
            limit=options.limit,
            offset=options.offset,
            kinds=options.kinds,
            require_description=options.require_description,
        )
        return await self._repository.search(validated_options, deadline=deadline)

    async def get_neighbors(
        self,
        entity_id: str,
        deadline: float | None = None,
    ) -> list[GraphEntity]:
        if deadline is not None and time.monotonic() > deadline:
            raise GraphTimeoutError("The graph operation timed out")
        await self.get_entity(entity_id)
        return await self._repository.get_neighbors(entity_id, deadline=deadline)

    async def get_expansion_preview(
        self,
        entity_id: str,
        direction: TraversalDirection = TraversalDirection.BOTH,
        relations: tuple[str, ...] = (),
        include_inferred: bool = True,
        deadline: float | None = None,
    ) -> ExpansionPreview:
        validate_list_length(
            relations,
            maximum=self._profile.limits.max_relations,
            name="relations",
        )
        await self.get_entity(entity_id)
        requested = [r.strip() for r in relations if r.strip()]
        traversable = self._profile.predicates.traversable_predicates
        for req in requested:
            if req not in traversable:
                raise InvalidPredicateError(
                    f"Relation '{req}' is not a traversable predicate in the active profile"
                )
        normalized_relations = tuple(dict.fromkeys(requested))
        return await self._repository.get_expansion_preview(
            entity_id,
            direction,
            normalized_relations,
            include_inferred,
            deadline=deadline,
        )

    async def get_relationships(
        self,
        entity_id: str,
        deadline: float | None = None,
    ) -> list[GraphRelationship]:
        """Return labelled edges touching an entity in either graph direction."""
        if deadline is not None and time.monotonic() > deadline:
            raise GraphTimeoutError("The graph operation timed out")
        await self.get_entity(entity_id)
        return await self._repository.get_relationships(entity_id, deadline=deadline)

    async def expand_graph(
        self,
        entity_id: str,
        options: TraversalOptions | None = None,
        deadline: float | None = None,
    ) -> GraphExpansion:
        """Return one server-bounded graph page around an existing entity."""
        await self.get_entity(entity_id)
        traversal = self._normalize_traversal(options or TraversalOptions())
        try:
            return await self._repository.expand_graph(entity_id, traversal, deadline)
        except InvalidCursorValue as error:
            raise InvalidCursorError(str(error)) from error
        except ValueError as error:
            raise InvalidTraversalError(str(error)) from error

    async def expand(self, entity_id: str, relation: str, deadline: float | None = None) -> list[GraphEntity]:
        normalized = relation.strip()
        if not normalized:
            return []
        if normalized not in self._profile.predicates.traversable_predicates:
            raise InvalidPredicateError(
                f"Relation '{normalized}' is not a traversable predicate in the active profile"
            )
        await self.get_entity(entity_id)
        return await self._repository.expand(entity_id, normalized, deadline)

    async def find_path(
        self,
        entity_a: str,
        entity_b: str,
        options: PathOptions | None = None,
        deadline: float | None = None,
    ) -> PathResult:
        await self.get_entity(entity_a)
        await self.get_entity(entity_b)
        if options is None:
            options = PathOptions()
        return await self._repository.find_shortest_path(entity_a, entity_b, options, deadline)

    async def compare_entities(
        self,
        id_a: str,
        id_b: str,
        deadline: float | None = None,
    ) -> ComparisonResult:
        await self.get_entity(id_a)
        await self.get_entity(id_b)
        return await self._repository.compare_entities(id_a, id_b, deadline)

    async def get_wines_by_region(
self, region_id: str) -> list[GraphEntity]:
        warnings.warn("get_wines_by_region is deprecated", DeprecationWarning, stacklevel=2)
        options = TraversalOptions(direction=TraversalDirection.INCOMING, relations=("locatedIn",), node_limit=1000, edge_limit=1000)
        rels = await self._repository.get_relationships(region_id, options)
        wines: list[GraphEntity] = []
        wines.extend(r.source for r in rels if r.source.kind == "Wine")
        return wines

    async def get_wines_by_grape(self, grape_id: str) -> list[GraphEntity]:
        warnings.warn("get_wines_by_grape is deprecated", DeprecationWarning, stacklevel=2)
        options = TraversalOptions(direction=TraversalDirection.INCOMING, relations=("madeFromGrape",), node_limit=1000, edge_limit=1000)
        rels = await self._repository.get_relationships(grape_id, options)
        wines: list[GraphEntity] = []
        wines.extend(r.source for r in rels if r.source.kind == "Wine")
        return wines

    def _normalize_traversal(self, options: TraversalOptions) -> TraversalOptions:
        validate_list_length(
            options.relations,
            maximum=self._profile.limits.max_relations,
            name="relations",
        )
        if options.max_depth <= 0 or options.max_depth > self._limits.max_depth:
            raise InvalidTraversalError(
                f"max_depth must be between 1 and {self._limits.max_depth}"
            )
        if options.node_limit <= 0 or options.node_limit > self._limits.max_nodes:
            raise InvalidTraversalError(
                f"node_limit must be between 1 and {self._limits.max_nodes}"
            )
        if options.edge_limit <= 0 or options.edge_limit > self._limits.max_edges:
            raise InvalidTraversalError(
                f"edge_limit must be between 1 and {self._limits.max_edges}"
            )

        # Validate requested relations against profile's traversable predicates
        requested = [r.strip() for r in options.relations if r.strip()]
        traversable = self._profile.predicates.traversable_predicates
        for req in requested:
            if req not in traversable:
                raise InvalidPredicateError(
                    f"Relation '{req}' is not a traversable predicate in the active profile"
                )

        relations = tuple(dict.fromkeys(requested))
        return replace(
            options,
            relations=relations,
        )
