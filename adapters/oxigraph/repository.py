"""Database-neutral graph retrieval backed by an embedded PyOxigraph store."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from pyoxigraph import Literal, NamedNode, Store, Variable

from domain.models import (
    UNKNOWN_KIND,
    ComparisonResult,
    ExpansionPreview,
    GraphEntity,
    GraphExpansion,
    GraphPath,
    GraphPathStep,
    GraphRelationship,
    PageInfo,
    PathOptions,
    PathResult,
    PathStatus,
    PreviewGroup,
    SearchOptions,
    SearchResult,
    SemanticResourceKind,
    TraversalDirection,
    TraversalOptions,
)
from domain.ontology_profile import OntologyPackage
from domain.traversal import (
    InvalidCursorValue,
    decode_cursor_offset,
    encode_cursor,
)
from services.exceptions import (
    GraphBackendError,
    GraphServiceError,
    GraphTimeoutError,
    InvalidArgumentError,
)

_T = TypeVar("_T")


def _parse_named_node(iri: str) -> NamedNode:
    try:
        return NamedNode(iri)
    except ValueError as error:
        raise InvalidArgumentError("Invalid IRI supplied") from error

RDF_TYPE = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
RDFS_LABEL = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
RDFS_COMMENT = NamedNode("http://www.w3.org/2000/01/rdf-schema#comment")
INFERRED_GRAPH = NamedNode("urn:fkg:graph:inferred")


@dataclass(frozen=True, slots=True)
class OxigraphSettings:
    """Location and language preferences for a promoted embedded store."""

    store_root: Path
    label_languages: tuple[str, ...] = ("en", "ANY")

    @classmethod
    def from_environment(cls) -> OxigraphSettings:
        root = Path(os.getenv("RDF_STORE_PATH", ".data/oxigraph"))
        languages = tuple(
            language.strip()
            for language in os.getenv("RDF_LABEL_LANGUAGES", "en,ANY").split(",")
            if language.strip()
        )
        return cls(root, languages or ("ANY",))

    def active_store_path(self) -> Path:
        pointer_path = self.store_root / "current.json"
        if not pointer_path.is_file():
            raise GraphBackendError(f"Embedded graph store is not ready: {pointer_path}")
        pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        relative_build_path = pointer.get("path")
        if not isinstance(relative_build_path, str):
            raise GraphBackendError("Embedded graph store pointer is invalid")
        store_path = self.store_root / relative_build_path / "store"
        if not store_path.is_dir():
            raise GraphBackendError(f"Embedded graph store does not exist: {store_path}")
        return store_path


class OxigraphGraphRepository:
    """Execute bounded graph operations against a persistent RDF store."""

    def __init__(
        self,
        profile: OntologyPackage,
        settings: OxigraphSettings | None = None,
        store: Store | None = None,
    ) -> None:
        self._profile = profile
        self._settings = settings or OxigraphSettings.from_environment()
        self._store = (
            store
            if store is not None
            else Store.read_only(str(self._settings.active_store_path()))
        )

    def _resolve_iri(self, term: str) -> str:
        """Resolve a compact IRI or local name to a full IRI."""
        if ":" in term and not term.startswith("http"):
            prefix, local = term.split(":", 1)
            if prefix in self._profile.prefixes.prefixes:
                return self._profile.prefixes.prefixes[prefix] + local
        # If no prefix and not http, assume base_iri
        if not term.startswith("http"):
            return self._profile.prefixes.base_iri + term
        return term

    async def _run_store_call(
        self,
        fn: Callable[..., _T],
        *args: Any,
        **kwargs: Any,
    ) -> _T:
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except GraphServiceError:
            raise
        except TimeoutError as error:
            raise GraphTimeoutError("The graph operation timed out") from error
        except (OSError, SyntaxError, RuntimeError) as error:
            raise GraphBackendError("The graph backend could not complete the request") from error

    async def get_entity(self, entity_id: str) -> GraphEntity | None:
        return await self._run_store_call(self._get_entity, entity_id)

    async def search_entities(
        self,
        query: str,
        limit: int = 250,
        deadline: float | None = None,
    ) -> list[GraphEntity]:
        if limit <= 0:
            if deadline is not None and time.monotonic() > deadline:
                raise GraphTimeoutError("The graph operation timed out")
            return []
        return await self._run_store_call(self._search_entities, query, limit, deadline)

    async def search(self, options: SearchOptions, deadline: float | None = None) -> SearchResult:
        if options.limit <= 0:
            if deadline is not None and time.monotonic() > deadline:
                raise GraphTimeoutError("The graph operation timed out")
            return SearchResult(entities=(), total_matches=0)
        return await self._run_store_call(self._search, options, deadline)

    async def get_neighbors(
        self,
        entity_id: str,
        deadline: float | None = None,
    ) -> list[GraphEntity]:
        relationships = await self.get_relationships(entity_id, deadline=deadline)
        unique: dict[str, GraphEntity] = {}
        for relationship in relationships:
            if deadline is not None and time.monotonic() > deadline:
                raise GraphTimeoutError("The graph operation timed out")
            neighbor = (
                relationship.target
                if relationship.source.id == entity_id
                else relationship.source
            )
            unique.setdefault(neighbor.id, neighbor)
        return list(unique.values())

    async def get_expansion_preview(
        self,
        entity_id: str,
        direction: TraversalDirection = TraversalDirection.BOTH,
        relations: tuple[str, ...] = (),
        include_inferred: bool = True,
        deadline: float | None = None,
    ) -> ExpansionPreview:
        return await self._run_store_call(
            self._get_expansion_preview,
            entity_id,
            direction,
            relations,
            include_inferred,
            deadline,
        )

    async def get_relationships(
        self,
        entity_id: str,
        options: TraversalOptions | None = None,
        deadline: float | None = None,
    ) -> list[GraphRelationship]:
        return await self._run_store_call(
            self._get_relationships,
            entity_id,
            options or TraversalOptions(),
            deadline=deadline,
        )

    async def expand_graph(
        self,
        entity_id: str,
        options: TraversalOptions,
        deadline: float | None = None,
    ) -> GraphExpansion:
        return await self._run_store_call(self._expand_graph, entity_id, options, deadline)

    async def expand(self, entity_id: str, relation: str, deadline: float | None = None) -> list[GraphEntity]:
        traversable = self._profile.predicates.traversable_predicates
        if relation not in traversable:
            allowed = ", ".join(sorted(traversable))
            raise GraphBackendError(
                f"Unsupported graph relation '{relation}'. Allowed: {allowed}"
            )
        relationships = await self.get_relationships(
            entity_id,
            TraversalOptions(relations=(relation,)),
            deadline=deadline,
        )
        return [
            relationship.target
            if relationship.source.id == entity_id
            else relationship.source
            for relationship in relationships
        ]

    async def find_shortest_path(self, source_id: str, target_id: str, options: PathOptions, deadline: float | None = None) -> PathResult:
        return await self._run_store_call(self._find_shortest_path, source_id, target_id, options, deadline)

    async def compare_entities(self, id_a: str, id_b: str, deadline: float | None = None) -> ComparisonResult:
        return await self._run_store_call(self._compare_entities, id_a, id_b, deadline)

    def _get_entity(
self, entity_id: str) -> GraphEntity | None:
        entity_node = _parse_named_node(entity_id)
        if not any(self._store.quads_for_pattern(entity_node, None, None, None)):
            return None
        return GraphEntity(
            id=entity_id,
            label=self._label_for(entity_node),
            kind=self._kind_for(entity_node),
            description=self._description_for(entity_node),
        )

    def _exact_search_iri(self, query: str) -> str | None:
        trimmed = query.strip()
        if not trimmed or any(ch.isspace() for ch in trimmed):
            return None
        if ":" in trimmed:
            prefix, local = trimmed.split(":", 1)
            if prefix in self._profile.prefixes.prefixes and local:
                return self._profile.prefixes.prefixes[prefix] + local
        if trimmed.lower().startswith(("http://", "https://", "urn:")):
            return trimmed
        return None

    def _search_label_predicates(self) -> list[str]:
        configured = self._profile.labels.label_predicates or ("rdfs:label",)
        terms = dict.fromkeys(
            (*configured, *self._profile.labels.alternate_label_predicates)
        )
        return [
            f"<{_parse_named_node(self._resolve_iri(term)).value}>"
            for term in terms
        ]

    def _build_search_queries(
        self,
        query: str,
        searchable_types: list[str],
        *,
        desc_filter: str = "",
    ) -> list[tuple[str, dict[Variable, Literal | NamedNode]]]:
        trimmed = query.strip()
        if not trimmed:
            return []

        type_values = " ".join(searchable_types)
        exact_iri = self._exact_search_iri(trimmed)
        if exact_iri is not None:
            try:
                exact_node = NamedNode(exact_iri)
            except ValueError:
                return []
            sparql = f"""
            SELECT DISTINCT ?entity
            WHERE {{
              VALUES ?entityType {{ {type_values} }}
              <{exact_node.value}> a ?entityType .
              BIND(<{exact_node.value}> AS ?entity)
              {desc_filter}
            }}
            """
            return [(sparql, {})]

        label_predicates = self._search_label_predicates()
        first_label, *extra_labels = label_predicates
        substitutions: dict[Variable, Literal | NamedNode] = {
            Variable("needle"): Literal(trimmed)
        }
        primary_sparql = f"""
            SELECT DISTINCT ?entity ?needle
            WHERE {{
              VALUES ?entityType {{ {type_values} }}
              ?entity a ?entityType .
              {desc_filter}
              OPTIONAL {{
                ?entity {first_label} ?label .
              }}
              FILTER(
                (CONTAINS(LCASE(STR(?entity)), LCASE(STR(?needle))) && CONTAINS(LCASE(IF(STRSTARTS(LCASE(STR(?entity)), "urn:"), REPLACE(STR(?entity), "^.*:", ""), REPLACE(STR(?entity), "^.*[#/]", ""))), LCASE(STR(?needle)))) ||
                (BOUND(?label) && isLiteral(?label) && CONTAINS(LCASE(STR(?label)), LCASE(STR(?needle))))
              )
            }}
        """
        queries: list[tuple[str, dict[Variable, Literal | NamedNode]]] = [
            (primary_sparql, substitutions)
        ]
        for pred in extra_labels:
            extra_sparql = f"""
            SELECT DISTINCT ?entity ?needle
            WHERE {{
              ?entity {pred} ?label .
              {desc_filter}
              FILTER(isLiteral(?label) && CONTAINS(LCASE(STR(?label)), LCASE(STR(?needle))))
              FILTER EXISTS {{
                VALUES ?entityType {{ {type_values} }}
                ?entity a ?entityType .
              }}
            }}
            """
            queries.append((extra_sparql, substitutions))
        return queries

    def _query_matching_iris(
        self,
        queries: list[tuple[str, dict[Variable, Literal | NamedNode]]],
        *,
        deadline: float | None = None,
    ) -> list[str]:
        matched: set[str] = set()
        for sparql, substitutions in queries:
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Search timed out")
            for solution in self._store.query(
                sparql,
                use_default_graph_as_union=True,
                substitutions=substitutions,
            ):
                if deadline is not None and time.monotonic() > deadline:
                    raise TimeoutError("Search timed out")
                entity_node = solution["entity"]
                if isinstance(entity_node, NamedNode):
                    matched.add(entity_node.value)
        return sorted(matched, key=lambda iri: (iri.lower(), iri))

    def _search_entities(
        self,
        query: str,
        limit: int,
        deadline: float | None = None,
    ) -> list[GraphEntity]:
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("Search timed out")
        if limit <= 0:
            return []
        searchable_types = [
            f"<{_parse_named_node(self._resolve_iri(term)).value}>"
            for term in dict.fromkeys(self._profile.search.searchable_classes)
        ]
        if not searchable_types:
            return []

        queries = self._build_search_queries(query, searchable_types)
        if not queries:
            return []

        matched_iris = self._query_matching_iris(queries, deadline=deadline)
        results: list[GraphEntity] = []
        for entity_iri in matched_iris:
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Search timed out")
            entity = self._get_entity(entity_iri)
            if entity is not None and entity.kind != UNKNOWN_KIND:
                results.append(entity)
                if len(results) >= limit:
                    break
        return results

    def _search(self, options: SearchOptions, deadline: float | None = None) -> SearchResult:
        searchable_terms: list[str] = []
        if options.kinds:
            for kind in options.kinds:
                for cat_name, cat_config in self._profile.categories.items():
                    if cat_name.lower() == kind.lower():
                        searchable_terms.extend(cat_config.class_iris)
        else:
            searchable_terms.extend(self._profile.search.searchable_classes)

        searchable_types = [
            f"<{_parse_named_node(self._resolve_iri(term)).value}>"
            for term in dict.fromkeys(searchable_terms)
        ]
        if not searchable_types:
            return SearchResult(entities=(), total_matches=0)

        desc_filter = ""
        if options.require_description:
            desc_predicates = self._profile.labels.description_predicates or (
                "http://www.w3.org/2000/01/rdf-schema#comment",
            )
            desc_iris = " ".join(
                f"<{_parse_named_node(self._resolve_iri(p)).value}>"
                for p in dict.fromkeys(desc_predicates)
            )
            desc_filter = f"""
              VALUES ?descPredicate {{ {desc_iris} }}
              ?entity ?descPredicate ?desc .
            """

        queries = self._build_search_queries(
            options.query,
            searchable_types,
            desc_filter=desc_filter,
        )
        if not queries:
            return SearchResult(entities=(), total_matches=0)

        # total_matches counts distinct matching IRIs before page hydration;
        # the page still filters Unknown entities, so totals can differ slightly
        # if a searchable class falls outside the configured categories.
        matched_iris = self._query_matching_iris(queries, deadline=deadline)

        total_matches = len(matched_iris)
        page_iris = matched_iris[options.offset : options.offset + options.limit]
        page: list[GraphEntity] = []
        for entity_iri in page_iris:
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Search timed out")
            entity = self._get_entity(entity_iri)
            if entity is not None and entity.kind != UNKNOWN_KIND:
                page.append(entity)
        return SearchResult(entities=tuple(page), total_matches=total_matches)

    def _get_expansion_preview(
        self,
        entity_id: str,
        direction: TraversalDirection = TraversalDirection.BOTH,
        relations: tuple[str, ...] = (),
        include_inferred: bool = True,
        deadline: float | None = None,
    ) -> ExpansionPreview:
        entity_node = _parse_named_node(entity_id)
        from collections import defaultdict

        counts: dict[tuple[str, TraversalDirection], int] = defaultdict(int)

        if direction in (TraversalDirection.OUTGOING, TraversalDirection.BOTH):
            for quad in self._store.quads_for_pattern(entity_node, None, None, None):
                if deadline is not None and time.monotonic() > deadline:
                    raise TimeoutError("Expansion preview timed out")
                if not include_inferred and quad.graph_name == INFERRED_GRAPH:
                    continue
                if isinstance(quad.object, NamedNode) and isinstance(quad.predicate, NamedNode):
                    # only count traversable predicates
                    pred_name = _iri_local_name(quad.predicate.value)
                    counts[(pred_name, TraversalDirection.OUTGOING)] += 1

        if direction in (TraversalDirection.INCOMING, TraversalDirection.BOTH):
            for quad in self._store.quads_for_pattern(None, None, entity_node, None):
                if deadline is not None and time.monotonic() > deadline:
                    raise TimeoutError("Expansion preview timed out")
                if not include_inferred and quad.graph_name == INFERRED_GRAPH:
                    continue
                if isinstance(quad.subject, NamedNode) and isinstance(quad.predicate, NamedNode):
                    pred_name = _iri_local_name(quad.predicate.value)
                    counts[(pred_name, TraversalDirection.INCOMING)] += 1

        groups = []
        total = 0
        traversable_set = set(self._profile.predicates.traversable_predicates)
        allowed_relations = (
            traversable_set & set(relations) if relations else traversable_set
        )

        for (rel, dir_), count in sorted(
            counts.items(),
            key=lambda item: (item[0][0], item[0][1].value),
        ):
            if rel in allowed_relations:
                groups.append(PreviewGroup(relation=rel, direction=dir_, count=count))
                total += count

        return ExpansionPreview(
            entity_id=entity_id,
            total_count=total,
            groups=tuple(groups),
        )

    def _iter_relationship_keys(
        self,
        entity_id: str,
        options: TraversalOptions,
        *,
        deadline: float | None = None,
    ) -> Iterator[tuple[str, str, str, str, str, bool]]:
        entity_node = _parse_named_node(entity_id)
        relation_names = options.relations or self._profile.predicates.traversable_predicates
        seen: set[tuple[str, str, str, str]] = set()

        for relation_name in relation_names:
            predicate_iri = self._resolve_iri(relation_name)
            predicate = _parse_named_node(predicate_iri)
            if options.direction in (TraversalDirection.OUTGOING, TraversalDirection.BOTH):
                for quad in self._store.quads_for_pattern(entity_node, predicate, None, None):
                    if deadline is not None and time.monotonic() > deadline:
                        raise TimeoutError("Traversal timed out")
                    if not options.include_inferred and quad.graph_name == INFERRED_GRAPH:
                        continue
                    if not isinstance(quad.object, NamedNode):
                        continue
                    graph_name = (
                        quad.graph_name.value
                        if hasattr(quad.graph_name, "value")
                        else "default"
                    )
                    is_inferred = quad.graph_name == INFERRED_GRAPH
                    key = (entity_id, quad.object.value, relation_name, graph_name)
                    if key in seen:
                        continue
                    seen.add(key)
                    yield (entity_id, quad.object.value, relation_name, graph_name, predicate_iri, is_inferred)
            if options.direction in (TraversalDirection.INCOMING, TraversalDirection.BOTH):
                for quad in self._store.quads_for_pattern(None, predicate, entity_node, None):
                    if deadline is not None and time.monotonic() > deadline:
                        raise TimeoutError("Traversal timed out")
                    if not options.include_inferred and quad.graph_name == INFERRED_GRAPH:
                        continue
                    if not isinstance(quad.subject, NamedNode):
                        continue
                    graph_name = (
                        quad.graph_name.value
                        if hasattr(quad.graph_name, "value")
                        else "default"
                    )
                    is_inferred = quad.graph_name == INFERRED_GRAPH
                    key = (quad.subject.value, entity_id, relation_name, graph_name)
                    if key in seen:
                        continue
                    seen.add(key)
                    yield (quad.subject.value, entity_id, relation_name, graph_name, predicate_iri, is_inferred)

    def _collect_relationship_keys(
        self,
        entity_id: str,
        options: TraversalOptions,
        *,
        apply_limit: bool = True,
        deadline: float | None = None,
    ) -> list[tuple[str, str, str, str, str, bool]]:
        raw_keys: list[tuple[str, str, str, str, str, bool]] = []
        for entry in self._iter_relationship_keys(entity_id, options, deadline=deadline):
            raw_keys.append(entry)
            if apply_limit and len(raw_keys) >= options.edge_limit:
                break
        return raw_keys

    def _build_relationship(
        self,
        source: GraphEntity,
        target: GraphEntity,
        relation_name: str,
        predicate_iri: str,
        source_graph: str,
        is_inferred: bool,
        predicate_label_cache: dict[str, str],
    ) -> GraphRelationship:
        hasher = hashlib.sha256()
        hasher.update(source.id.encode("utf-8"))
        hasher.update(predicate_iri.encode("utf-8"))
        hasher.update(target.id.encode("utf-8"))
        hasher.update(source_graph.encode("utf-8"))
        rel_id = hasher.hexdigest()[:16]

        compact = None
        for prefix, uri in self._profile.prefixes.prefixes.items():
            if predicate_iri.startswith(uri):
                compact = f"{prefix}:{predicate_iri[len(uri):]}"
                break
        if not compact and predicate_iri.startswith(self._profile.prefixes.base_iri):
            compact = predicate_iri[len(self._profile.prefixes.base_iri):]

        if predicate_iri not in predicate_label_cache:
            predicate_label_cache[predicate_iri] = self._label_for(NamedNode(predicate_iri))

        return GraphRelationship(
            source=source,
            target=target,
            relation=relation_name,
            relationship_id=rel_id,
            predicate_iri=predicate_iri,
            predicate_compact_iri=compact,
            predicate_label=predicate_label_cache[predicate_iri],
            is_inferred=is_inferred,
            source_graph=source_graph,
            explanation_handle=None,
        )

    def _get_relationships(
        self,
        entity_id: str,
        options: TraversalOptions,
        *,
        apply_limit: bool = True,
        deadline: float | None = None,
    ) -> list[GraphRelationship]:
        entity_cache: dict[str, GraphEntity | None] = {}
        predicate_label_cache: dict[str, str] = {}
        relationships: list[GraphRelationship] = []

        def entity(iri: str) -> GraphEntity | None:
            if iri not in entity_cache:
                entity_cache[iri] = self._get_entity(iri)
            return entity_cache[iri]

        for (
            source_iri,
            target_iri,
            relation_name,
            source_graph,
            predicate_iri,
            is_inferred,
        ) in self._iter_relationship_keys(
            entity_id,
            options,
            deadline=deadline,
        ):
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Traversal timed out")
            source = entity(source_iri)
            target = entity(target_iri)
            if source is None or target is None:
                continue
            relationships.append(
                self._build_relationship(
                    source,
                    target,
                    relation_name,
                    predicate_iri,
                    source_graph,
                    is_inferred,
                    predicate_label_cache,
                )
            )
            if apply_limit and len(relationships) >= options.edge_limit:
                break
        return relationships

    def _expand_graph(
        self,
        entity_id: str,
        options: TraversalOptions,
        deadline: float | None = None,
    ) -> GraphExpansion:
        if options.node_limit <= 0 or options.edge_limit <= 0:
            raise ValueError("Traversal node and edge limits must be positive")
        center = self._get_entity(entity_id)
        if center is None:
            raise ValueError(f"No graph entity exists with id '{entity_id}'")

        raw_keys = self._collect_relationship_keys(
            entity_id,
            options,
            apply_limit=False,
            deadline=deadline,
        )
        # Match paginate_relationships deduplication (last graph wins for a triple)
        # and ordering by (relation, source_id, target_id) without hydrating first.
        deduped = {
            (source_iri, target_iri, relation_name): (
                source_iri,
                target_iri,
                relation_name,
                source_graph,
                predicate_iri,
                is_inferred,
            )
            for source_iri, target_iri, relation_name, source_graph, predicate_iri, is_inferred in raw_keys
            if source_iri == entity_id or target_iri == entity_id
        }
        ordered = sorted(
            deduped.values(),
            key=lambda item: (item[2], item[0], item[1]),
        )

        offset = decode_cursor_offset(entity_id, options)
        if offset > len(ordered):
            raise InvalidCursorValue("Graph cursor points beyond the available relationships")

        entity_cache: dict[str, GraphEntity | None] = {entity_id: center}
        predicate_label_cache: dict[str, str] = {}

        def resolve_entity(iri: str) -> GraphEntity | None:
            if iri not in entity_cache:
                entity_cache[iri] = self._get_entity(iri)
            return entity_cache[iri]

        def hydrate(
            item: tuple[str, str, str, str, str, bool],
        ) -> GraphRelationship | None:
            source_iri, target_iri, relation_name, source_graph, predicate_iri, is_inferred = item
            source = resolve_entity(source_iri)
            target = resolve_entity(target_iri)
            if source is None or target is None:
                return None
            return self._build_relationship(
                source,
                target,
                relation_name,
                predicate_iri,
                source_graph,
                is_inferred,
                predicate_label_cache,
            )

        page_relationships: list[GraphRelationship] = []
        page_nodes: dict[str, GraphEntity] = {}
        next_offset = offset
        while next_offset < len(ordered) and len(page_relationships) < options.edge_limit:
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Traversal timed out")
            item = ordered[next_offset]
            source_iri, target_iri = item[0], item[1]
            neighbor_iri = target_iri if source_iri == entity_id else source_iri
            if (
                neighbor_iri != entity_id
                and neighbor_iri not in page_nodes
                and len(page_nodes) >= options.node_limit
            ):
                break
            relationship = hydrate(item)
            next_offset += 1
            if relationship is None:
                continue
            if neighbor_iri != entity_id and neighbor_iri not in page_nodes:
                page_nodes[neighbor_iri] = (
                    relationship.target if source_iri == entity_id else relationship.source
                )
            page_relationships.append(relationship)

        # Confirm a hydratable row actually remains before reporting truncation,
        # and point the cursor straight at that row so trailing unhydratable
        # neighbors never produce an empty follow-up page.
        lookahead = next_offset
        truncated = False
        while lookahead < len(ordered):
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Traversal timed out")
            if hydrate(ordered[lookahead]) is not None:
                truncated = True
                break
            lookahead += 1

        return GraphExpansion(
            center=center,
            nodes=tuple(page_nodes.values()),
            relationships=tuple(page_relationships),
            page_info=PageInfo(
                truncated=truncated,
                next_cursor=(
                    encode_cursor(entity_id, options, lookahead) if truncated else None
                ),
            ),
        )


    def _find_shortest_path(
        self,
        source_id: str,
        target_id: str,
        options: PathOptions,
        deadline: float | None = None,
    ) -> PathResult:
        if deadline is not None and time.monotonic() > deadline:
            return PathResult(status=PathStatus.TIMEOUT, visited_nodes=0)

        if source_id == target_id:
            entity = self._get_entity(source_id)
            if entity is None:
                return PathResult(status=PathStatus.NO_PATH)
            return PathResult(
                status=PathStatus.SUCCESS,
                path=GraphPath(entities=(entity,), relations=(), steps=()),
                visited_nodes=1,
            )

        source_node = _parse_named_node(source_id)
        target_node = _parse_named_node(target_id)

        if not any(self._store.quads_for_pattern(source_node, None, None, None)):
            return PathResult(status=PathStatus.NO_PATH)
        if not any(self._store.quads_for_pattern(target_node, None, None, None)):
            return PathResult(status=PathStatus.NO_PATH)

        relation_names = options.relations or self._profile.predicates.traversable_predicates
        allowed_predicates = {self._resolve_iri(r): r for r in relation_names}

        HopRecord = tuple[str, str, str, str, TraversalDirection, bool, str]
        queue: list[tuple[str, list[str], list[HopRecord]]] = [(source_id, [source_id], [])]
        visited = {source_id}

        while queue:
            if deadline is not None and time.monotonic() > deadline:
                return PathResult(status=PathStatus.TIMEOUT, visited_nodes=len(visited))

            current_id, path_ids, path_hops = queue.pop(0)

            if len(path_ids) - 1 >= options.max_depth:
                continue

            if len(visited) >= options.visited_node_limit:
                return PathResult(status=PathStatus.BUDGET_EXHAUSTED, visited_nodes=len(visited))

            current_node = NamedNode(current_id)
            neighbors: list[tuple[str, HopRecord]] = []

            if options.direction in (TraversalDirection.OUTGOING, TraversalDirection.BOTH):
                for quad in self._store.quads_for_pattern(current_node, None, None, None):
                    if deadline is not None and time.monotonic() > deadline:
                        return PathResult(status=PathStatus.TIMEOUT, visited_nodes=len(visited))
                    if (
                        not options.include_inferred
                        and getattr(quad.graph_name, "value", None) == INFERRED_GRAPH.value
                    ):
                        continue
                    if isinstance(quad.object, NamedNode) and isinstance(quad.predicate, NamedNode):
                        pred_iri = quad.predicate.value
                        if pred_iri in allowed_predicates:
                            source_graph = (
                                quad.graph_name.value
                                if hasattr(quad.graph_name, "value")
                                else "default"
                            )
                            is_inferred = quad.graph_name == INFERRED_GRAPH
                            neighbors.append(
                                (
                                    quad.object.value,
                                    (
                                        current_id,
                                        quad.object.value,
                                        allowed_predicates[pred_iri],
                                        pred_iri,
                                        TraversalDirection.OUTGOING,
                                        is_inferred,
                                        source_graph,
                                    ),
                                )
                            )

            if options.direction in (TraversalDirection.INCOMING, TraversalDirection.BOTH):
                for quad in self._store.quads_for_pattern(None, None, current_node, None):
                    if deadline is not None and time.monotonic() > deadline:
                        return PathResult(status=PathStatus.TIMEOUT, visited_nodes=len(visited))
                    if (
                        not options.include_inferred
                        and getattr(quad.graph_name, "value", None) == INFERRED_GRAPH.value
                    ):
                        continue
                    if isinstance(quad.subject, NamedNode) and isinstance(quad.predicate, NamedNode):
                        pred_iri = quad.predicate.value
                        if pred_iri in allowed_predicates:
                            source_graph = (
                                quad.graph_name.value
                                if hasattr(quad.graph_name, "value")
                                else "default"
                            )
                            is_inferred = quad.graph_name == INFERRED_GRAPH
                            neighbors.append(
                                (
                                    quad.subject.value,
                                    (
                                        quad.subject.value,
                                        current_id,
                                        allowed_predicates[pred_iri],
                                        pred_iri,
                                        TraversalDirection.INCOMING,
                                        is_inferred,
                                        source_graph,
                                    ),
                                )
                            )

            for next_id, hop_record in neighbors:
                if deadline is not None and time.monotonic() > deadline:
                    return PathResult(status=PathStatus.TIMEOUT, visited_nodes=len(visited))
                if next_id == target_id:
                    try:
                        path = self._build_graph_path(
                            [*path_ids, next_id],
                            [*path_hops, hop_record],
                            deadline=deadline,
                        )
                    except TimeoutError:
                        return PathResult(status=PathStatus.TIMEOUT, visited_nodes=len(visited))
                    return PathResult(
                        status=PathStatus.SUCCESS,
                        path=path,
                        visited_nodes=len(visited) + 1,
                    )

                if next_id not in visited:
                    if len(visited) >= options.visited_node_limit:
                        return PathResult(
                            status=PathStatus.BUDGET_EXHAUSTED,
                            visited_nodes=len(visited),
                        )
                    visited.add(next_id)
                    queue.append((next_id, path_ids + [next_id], path_hops + [hop_record]))

        return PathResult(status=PathStatus.NO_PATH, visited_nodes=len(visited))

    def _build_graph_path(
        self,
        path_ids: list[str],
        hops: list[tuple[str, str, str, str, TraversalDirection, bool, str]],
        deadline: float | None = None,
    ) -> GraphPath:
        entity_cache: dict[str, GraphEntity] = {}
        pred_labels: dict[str, str] = {}

        def check_deadline() -> None:
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Path construction timed out")

        def resolve_entity(eid: str) -> GraphEntity:
            check_deadline()
            if eid not in entity_cache:
                entity_cache[eid] = self._get_entity(eid) or GraphEntity(
                    id=eid,
                    label=_iri_local_name(eid),
                    kind=UNKNOWN_KIND,
                )
            return entity_cache[eid]

        def resolve_pred_label(iri: str) -> str:
            check_deadline()
            if iri not in pred_labels:
                pred_labels[iri] = self._label_for(NamedNode(iri))
            return pred_labels[iri]

        entities = tuple(resolve_entity(eid) for eid in path_ids)
        relations = tuple(hop[2] for hop in hops)
        steps = tuple(
            GraphPathStep(
                source=resolve_entity(hop_src),
                target=resolve_entity(hop_tgt),
                relation=hop_rel,
                direction=hop_dir,
                predicate_iri=hop_pred_iri,
                predicate_label=resolve_pred_label(hop_pred_iri),
                is_inferred=hop_inferred,
                source_graph=hop_graph,
                explanation_handle=None,
            )
            for (
                hop_src,
                hop_tgt,
                hop_rel,
                hop_pred_iri,
                hop_dir,
                hop_inferred,
                hop_graph,
            ) in hops
        )
        return GraphPath(entities=entities, relations=relations, steps=steps)

    def _compare_entities(self, id_a: str, id_b: str, deadline: float | None = None) -> ComparisonResult:
        node_a = _parse_named_node(id_a)
        node_b = _parse_named_node(id_b)
        
        def check_deadline():
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError("Compare timed out")

        check_deadline()
        
        def get_types(node):
            types = set()
            for quad in self._store.quads_for_pattern(node, RDF_TYPE, None, None):
                check_deadline()
                if isinstance(quad.object, NamedNode):
                    types.add(quad.object.value)
            return types
            
        def get_properties(node):
            props = set()
            for quad in self._store.quads_for_pattern(node, None, None, None):
                check_deadline()
                if isinstance(quad.predicate, NamedNode):
                    props.add(quad.predicate.value)
            return props
            
        def get_neighbors(node):
            neighbors = set()
            for quad in self._store.quads_for_pattern(node, None, None, None):
                check_deadline()
                if isinstance(quad.object, NamedNode):
                    neighbors.add(quad.object.value)
            for quad in self._store.quads_for_pattern(None, None, node, None):
                check_deadline()
                if isinstance(quad.subject, NamedNode):
                    neighbors.add(quad.subject.value)
            return neighbors
            
        types_a = get_types(node_a)
        types_b = get_types(node_b)
        
        props_a = get_properties(node_a)
        props_b = get_properties(node_b)
        
        neighbors_a = get_neighbors(node_a)
        neighbors_b = get_neighbors(node_b)
        
        shared_neighbor_ids = sorted(neighbors_a.intersection(neighbors_b))
        sample_limit = self._profile.limits.compare_sample
        shared_neighbors_total = len(shared_neighbor_ids)
        shared_neighbors_truncated = shared_neighbors_total > sample_limit
        shared_neighbors = []
        for n_id in shared_neighbor_ids[:sample_limit]:
            check_deadline()
            ent = self._get_entity(n_id)
            if ent:
                shared_neighbors.append(ent)

        return ComparisonResult(
            common_types=tuple(sorted(types_a.intersection(types_b))),
            unique_types_a=tuple(sorted(types_a - types_b)),
            unique_types_b=tuple(sorted(types_b - types_a)),
            common_properties=tuple(sorted(props_a.intersection(props_b))),
            unique_properties_a=tuple(sorted(props_a - props_b)),
            unique_properties_b=tuple(sorted(props_b - props_a)),
            shared_neighbors=tuple(shared_neighbors),
            shared_neighbors_total=shared_neighbors_total,
            shared_neighbors_truncated=shared_neighbors_truncated,
        )

    def _kind_for(self, entity: NamedNode) -> SemanticResourceKind:
        for cat_name, cat_config in self._profile.categories.items():
            for class_term in cat_config.class_iris:
                class_iri = self._resolve_iri(class_term)
                type_node = NamedNode(class_iri)
                if any(self._store.quads_for_pattern(entity, RDF_TYPE, type_node, None)):
                    return cat_name
        return UNKNOWN_KIND

    def _label_for(self, entity: NamedNode) -> str:
        label_predicates = self._profile.labels.label_predicates
        predicate_nodes = [
            NamedNode(self._resolve_iri(p)) for p in label_predicates
        ] if label_predicates else [RDFS_LABEL]

        labels = []
        for predicate in predicate_nodes:
            for quad in self._store.quads_for_pattern(entity, predicate, None, None):
                if isinstance(quad.object, Literal):
                    labels.append(quad.object)

        return _select_preferred_label(
            [(label.value, label.language) for label in labels],
            self._settings.label_languages,
            _iri_local_name(entity.value),
        )

    def _description_for(self, entity: NamedNode) -> str | None:
        desc_predicates = self._profile.labels.description_predicates
        predicate_nodes = [
            NamedNode(self._resolve_iri(p)) for p in desc_predicates
        ] if desc_predicates else [RDFS_COMMENT]

        for predicate in predicate_nodes:
            for quad in self._store.quads_for_pattern(entity, predicate, None, None):
                if isinstance(quad.object, Literal):
                    return quad.object.value
        return None


def _select_preferred_label(
    labels: Sequence[tuple[str, str | None]],
    preferred_languages: Sequence[str],
    fallback: str,
) -> str:
    for preferred_language in preferred_languages:
        for value, language in labels:
            if preferred_language == "ANY" or language == preferred_language:
                return value
    if labels:
        return labels[0][0]
    return fallback


def _iri_local_name(iri: str) -> str:
    if iri.lower().startswith("urn:"):
        return iri.rsplit(":", maxsplit=1)[-1]
    local_name = iri.rsplit("#", maxsplit=1)[-1]
    return local_name if local_name != iri else iri.rstrip("/").rsplit("/", maxsplit=1)[-1]
