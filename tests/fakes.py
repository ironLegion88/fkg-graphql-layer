"""Database-neutral fakes shared by graph contract tests."""

from __future__ import annotations

from domain.models import (
    ComparisonResult,
    ExpansionPreview,
    GraphEntity,
    GraphExpansion,
    GraphPath,
    GraphPathStep,
    GraphRelationship,
    PathOptions,
    PathResult,
    PathStatus,
    SearchOptions,
    SearchResult,
    TraversalDirection,
    TraversalOptions,
)
from domain.traversal import paginate_relationships


class FakeGraphRepository:
    """Small deterministic repository implementing the production port."""

    def __init__(
        self,
        entities: list[GraphEntity],
        relationships: list[GraphRelationship],
    ) -> None:
        self.entities = {entity.id: entity for entity in entities}
        self.relationships = relationships
        self.search_queries: list[str] = []

    async def get_entity(self, entity_id: str) -> GraphEntity | None:
        return self.entities.get(entity_id)

    async def search_entities(
        self,
        query: str,
        limit: int = 250,
        deadline: float | None = None,
    ) -> list[GraphEntity]:
        self.search_queries.append(query)
        normalized = query.casefold()
        return [
            entity
            for entity in self.entities.values()
            if normalized in entity.label.casefold() or normalized in entity.id.casefold()
        ][:limit]

    async def get_neighbors(
        self,
        entity_id: str,
        deadline: float | None = None,
    ) -> list[GraphEntity]:
        neighbors: dict[str, GraphEntity] = {}
        for relationship in await self.get_relationships(entity_id, deadline=deadline):
            neighbor = (
                relationship.target
                if relationship.source.id == entity_id
                else relationship.source
            )
            neighbors.setdefault(neighbor.id, neighbor)
        return list(neighbors.values())

    async def get_relationships(
        self,
        entity_id: str,
        options: TraversalOptions | None = None,
        deadline: float | None = None,
    ) -> list[GraphRelationship]:
        traversal = options or TraversalOptions()
        matches = self._matching_relationships(entity_id, traversal)
        return matches[: traversal.edge_limit]

    async def expand_graph(
        self,
        entity_id: str,
        options: TraversalOptions,
        deadline: float | None = None,
    ) -> GraphExpansion:
        center = self.entities.get(entity_id)
        if center is None:
            raise ValueError(f"No graph entity exists with id '{entity_id}'")
        return paginate_relationships(
            center,
            self._matching_relationships(entity_id, options),
            options,
        )

    def _matching_relationships(
        self,
        entity_id: str,
        traversal: TraversalOptions,
    ) -> list[GraphRelationship]:
        matches: list[GraphRelationship] = []
        for relationship in self.relationships:
            if traversal.relations and relationship.relation not in traversal.relations:
                continue
            if (
                traversal.direction is TraversalDirection.OUTGOING
                and relationship.source.id != entity_id
            ):
                continue
            if (
                traversal.direction is TraversalDirection.INCOMING
                and relationship.target.id != entity_id
            ):
                continue
            if (
                traversal.direction is TraversalDirection.BOTH
                and relationship.source.id != entity_id
                and relationship.target.id != entity_id
            ):
                continue
            matches.append(relationship)
        return matches

    async def search(
        self,
        options: SearchOptions,
        deadline: float | None = None,
    ) -> SearchResult:
        # Dummy implementation
        return SearchResult(entities=(), total_matches=0)

    async def get_expansion_preview(
        self,
        entity_id: str,
        direction: TraversalDirection = TraversalDirection.BOTH,
        relations: tuple[str, ...] = (),
        include_inferred: bool = True,
        deadline: float | None = None,
    ) -> ExpansionPreview:
        matches = [
            rel
            for rel in self._matching_relationships(
                entity_id,
                TraversalOptions(
                    direction=direction,
                    relations=relations,
                    include_inferred=include_inferred,
                ),
            )
            if include_inferred or not rel.is_inferred
        ]
        return ExpansionPreview(entity_id=entity_id, total_count=len(matches), groups=())

    async def find_shortest_path(
        self,
        source_id: str,
        target_id: str,
        options: PathOptions,
        deadline: float | None = None,
    ) -> PathResult:
        if source_id == target_id:
            return PathResult(
                status=PathStatus.SUCCESS,
                path=GraphPath(entities=(self.entities[source_id],), relations=(), steps=()),
                visited_nodes=1,
            )
        queue: list[tuple[str, list[str], list[GraphPathStep]]] = [(source_id, [source_id], [])]
        visited = {source_id}
        while queue:
            current, path_ids, path_steps = queue.pop(0)
            if len(path_ids) - 1 >= options.max_depth:
                continue
            for rel in self.relationships:
                step: GraphPathStep | None = None
                next_id: str | None = None
                if rel.source.id == current and rel.target.id not in visited:
                    next_id = rel.target.id
                    step = GraphPathStep(
                        source=rel.source,
                        target=rel.target,
                        relation=rel.relation,
                        direction=TraversalDirection.OUTGOING,
                        predicate_iri=rel.predicate_iri,
                        predicate_label=rel.predicate_label,
                        is_inferred=rel.is_inferred,
                        source_graph=rel.source_graph,
                        explanation_handle=rel.explanation_handle,
                    )
                elif rel.target.id == current and rel.source.id not in visited:
                    next_id = rel.source.id
                    step = GraphPathStep(
                        source=rel.source,
                        target=rel.target,
                        relation=rel.relation,
                        direction=TraversalDirection.INCOMING,
                        predicate_iri=rel.predicate_iri,
                        predicate_label=rel.predicate_label,
                        is_inferred=rel.is_inferred,
                        source_graph=rel.source_graph,
                        explanation_handle=rel.explanation_handle,
                    )
                if next_id is not None and step is not None:
                    next_steps = [*path_steps, step]
                    if next_id == target_id:
                        entities = [self.entities[i] for i in [*path_ids, next_id]]
                        path = GraphPath(
                            entities=tuple(entities),
                            relations=tuple(s.relation for s in next_steps),
                            steps=tuple(next_steps),
                        )
                        return PathResult(
                            status=PathStatus.SUCCESS,
                            path=path,
                            visited_nodes=len(visited) + 1,
                        )
                    visited.add(next_id)
                    queue.append((next_id, [*path_ids, next_id], next_steps))
        return PathResult(status=PathStatus.NO_PATH)


    async def compare_entities(self, id_a: str, id_b: str, deadline: float | None = None) -> ComparisonResult:
        return ComparisonResult((), (), (), (), (), (), ())

    async def expand(self, entity_id: str, relation: str, deadline: float | None = None) -> list[GraphEntity]:

        relationships = await self.get_relationships(
            entity_id,
            TraversalOptions(relations=(relation,)),
        )
        return [
            relationship.target
            if relationship.source.id == entity_id
            else relationship.source
            for relationship in relationships
        ]


def wine_graph_fixture() -> tuple[
    list[GraphEntity],
    list[GraphRelationship],
    dict[str, GraphEntity],
]:
    wine = GraphEntity("wine:demo", "Demo Wine", "Wine")
    winery = GraphEntity("winery:demo", "Demo Winery", "Winery")
    grape = GraphEntity("grape:demo", "Demo Grape", "Grape")
    region = GraphEntity("region:demo", "Demo Region", "Region")
    entities = {entity.id: entity for entity in (wine, winery, grape, region)}
    relationships = [
        GraphRelationship(wine, winery, "hasMaker"),
        GraphRelationship(wine, grape, "madeFromGrape"),
        GraphRelationship(wine, region, "locatedIn"),
    ]
    return list(entities.values()), relationships, entities