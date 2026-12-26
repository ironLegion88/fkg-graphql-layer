import asyncio
import time
from collections.abc import Callable
from typing import Any, TypeVar

from pyoxigraph import Literal, NamedNode, Store

from adapters.oxigraph.repository import (
    OxigraphSettings,
    _iri_local_name,
    _parse_named_node,
)
from domain.ontology_profile import OntologyPackage
from domain.semantic_models import (
    ClassInfo,
    CompactIRI,
    MultilingualLabel,
    PropertyInfo,
    ResourceMetadata,
)
from services.exceptions import GraphBackendError, GraphServiceError, GraphTimeoutError

_T = TypeVar("_T")

RDF_TYPE = NamedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")
RDFS_LABEL = NamedNode("http://www.w3.org/2000/01/rdf-schema#label")
RDFS_SUBCLASS_OF = NamedNode("http://www.w3.org/2000/01/rdf-schema#subClassOf")
RDFS_DOMAIN = NamedNode("http://www.w3.org/2000/01/rdf-schema#domain")
RDFS_RANGE = NamedNode("http://www.w3.org/2000/01/rdf-schema#range")
RDFS_SUBPROPERTY_OF = NamedNode("http://www.w3.org/2000/01/rdf-schema#subPropertyOf")
OWL_EQUIVALENT_CLASS = NamedNode("http://www.w3.org/2002/07/owl#equivalentClass")
OWL_DISJOINT_WITH = NamedNode("http://www.w3.org/2002/07/owl#disjointWith")
OWL_INVERSE_OF = NamedNode("http://www.w3.org/2002/07/owl#inverseOf")
OWL_EQUIVALENT_PROPERTY = NamedNode("http://www.w3.org/2002/07/owl#equivalentProperty")

class OxigraphSemanticRepository:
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
        if ":" in term and not term.startswith("http"):
            prefix, local = term.split(":", 1)
            if prefix in self._profile.prefixes.prefixes:
                return self._profile.prefixes.prefixes[prefix] + local
        if not term.startswith("http"):
            return self._profile.prefixes.base_iri + term
        return term

    def _parse_compact_iri(self, iri: str) -> CompactIRI:
        return CompactIRI.parse(iri, self._profile.prefixes.prefixes)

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

    def _check_deadline(self, deadline: float | None) -> None:
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("The graph operation timed out")

    async def get_resource_metadata(
        self,
        iri: str,
        deadline: float | None = None,
    ) -> ResourceMetadata | None:
        kwargs = {"deadline": deadline} if deadline is not None else {}
        return await self._run_store_call(self._get_resource_metadata, iri, **kwargs)

    async def get_class_info(
        self,
        class_iri: str,
        deadline: float | None = None,
    ) -> ClassInfo | None:
        kwargs = {"deadline": deadline} if deadline is not None else {}
        return await self._run_store_call(self._get_class_info, class_iri, **kwargs)

    async def get_property_info(
        self,
        property_iri: str,
        deadline: float | None = None,
    ) -> PropertyInfo | None:
        kwargs = {"deadline": deadline} if deadline is not None else {}
        return await self._run_store_call(self._get_property_info, property_iri, **kwargs)

    async def list_classes(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[ClassInfo]:
        kwargs = {"deadline": deadline} if deadline is not None else {}
        return await self._run_store_call(self._list_classes, limit, offset, **kwargs)

    async def list_properties(
        self,
        limit: int = 100,
        offset: int = 0,
        deadline: float | None = None,
    ) -> list[PropertyInfo]:
        kwargs = {"deadline": deadline} if deadline is not None else {}
        return await self._run_store_call(self._list_properties, limit, offset, **kwargs)

    async def get_class_instances(
        self,
        class_iri: str,
        limit: int = 50,
        deadline: float | None = None,
    ) -> list[ResourceMetadata]:
        kwargs = {"deadline": deadline} if deadline is not None else {}
        return await self._run_store_call(
            self._get_class_instances,
            class_iri,
            limit,
            **kwargs,
        )

    async def get_inter_class_edges(
        self,
        class_iris: set[str],
        limit: int = 500,
        deadline: float | None = None,
    ) -> list[tuple[str, str, str, int]]:
        kwargs = {"deadline": deadline} if deadline is not None else {}
        return await self._run_store_call(
            self._get_inter_class_edges,
            class_iris,
            limit,
            **kwargs,
        )

    def _get_resource_metadata(
        self,
        iri: str,
        deadline: float | None = None,
    ) -> ResourceMetadata | None:
        self._check_deadline(deadline)
        node = _parse_named_node(iri)
        if not any(self._store.quads_for_pattern(node, None, None, None)) and \
           not any(self._store.quads_for_pattern(None, None, node, None)):
            return None

        labels = []
        for quad in self._store.quads_for_pattern(node, RDFS_LABEL, None, None):
            self._check_deadline(deadline)
            if isinstance(quad.object, Literal):
                labels.append(MultilingualLabel(quad.object.value, quad.object.language, quad.object.datatype.value if quad.object.datatype else None, RDFS_LABEL.value))

        preferred_label = labels[0].value if labels else _iri_local_name(iri)
        
        self._check_deadline(deadline)
        types = []
        for quad in self._store.quads_for_pattern(node, RDF_TYPE, None, None):
            self._check_deadline(deadline)
            if isinstance(quad.object, NamedNode):
                types.append(quad.object.value)

        return ResourceMetadata(
            iri=iri,
            compact_iri=self._parse_compact_iri(iri),
            semantic_kind="NAMED_INDIVIDUAL",
            asserted_types=tuple(types),
            inferred_types=(),
            labels=tuple(labels),
            preferred_label=preferred_label,
            descriptions=(),
            aliases=(),
            annotations=(),
            source_graphs=(),
            build_id=None
        )

    def _count_class_instances(self, node: NamedNode) -> int:
        sparql = f"""
            SELECT (COUNT(*) AS ?n)
            WHERE {{ ?s <{RDF_TYPE.value}> <{node.value}> }}
        """
        for row in self._store.query(sparql, use_default_graph_as_union=True):
            return int(row["n"].value)
        return 0

    def _count_property_usages(self, node: NamedNode) -> int:
        sparql = f"""
            SELECT (COUNT(*) AS ?n)
            WHERE {{ ?s <{node.value}> ?o }}
        """
        for row in self._store.query(sparql, use_default_graph_as_union=True):
            return int(row["n"].value)
        return 0

    def _get_class_info(
        self,
        class_iri: str,
        deadline: float | None = None,
    ) -> ClassInfo | None:
        self._check_deadline(deadline)
        node = _parse_named_node(class_iri)
        # Check if it's a class
        is_class = any(self._store.quads_for_pattern(node, RDF_TYPE, NamedNode("http://www.w3.org/2002/07/owl#Class"), None)) or \
                   any(self._store.quads_for_pattern(node, RDF_TYPE, NamedNode("http://www.w3.org/2000/01/rdf-schema#Class"), None)) or \
                   any(self._store.quads_for_pattern(None, RDF_TYPE, node, None))
        if not is_class:
            return None

        parents: list[str] = []
        for q in self._store.quads_for_pattern(node, RDFS_SUBCLASS_OF, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                parents.append(q.object.value)
        children: list[str] = []
        for q in self._store.quads_for_pattern(None, RDFS_SUBCLASS_OF, node, None):
            self._check_deadline(deadline)
            if isinstance(q.subject, NamedNode):
                children.append(q.subject.value)
        equivalents: list[str] = []
        for q in self._store.quads_for_pattern(node, OWL_EQUIVALENT_CLASS, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                equivalents.append(q.object.value)
        for q in self._store.quads_for_pattern(None, OWL_EQUIVALENT_CLASS, node, None):
            self._check_deadline(deadline)
            if isinstance(q.subject, NamedNode):
                equivalents.append(q.subject.value)
        disjoints: list[str] = []
        for q in self._store.quads_for_pattern(node, OWL_DISJOINT_WITH, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                disjoints.append(q.object.value)

        self._check_deadline(deadline)
        instances = self._count_class_instances(node)

        label = _iri_local_name(class_iri)
        for q in self._store.quads_for_pattern(node, RDFS_LABEL, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, Literal):
                label = q.object.value
                break
                
        return ClassInfo(
            iri=class_iri,
            compact_iri=self._parse_compact_iri(class_iri),
            label=label,
            direct_parents=tuple(parents),
            all_ancestors=tuple(parents), # simplified for now
            direct_children=tuple(children),
            all_descendants=tuple(children), # simplified for now
            equivalent_classes=tuple(equivalents),
            disjoint_classes=tuple(disjoints),
            instance_count=instances,
            annotations=(),
            restrictions=()
        )

    def _get_property_info(
        self,
        property_iri: str,
        deadline: float | None = None,
    ) -> PropertyInfo | None:
        self._check_deadline(deadline)
        node = _parse_named_node(property_iri)
        # Check if property
        types: list[str] = []
        for q in self._store.quads_for_pattern(node, RDF_TYPE, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                types.append(q.object.value)
        if not any("Property" in t for t in types) and not any(self._store.quads_for_pattern(None, node, None, None)):
            return None

        domains: list[str] = []
        for q in self._store.quads_for_pattern(node, RDFS_DOMAIN, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                domains.append(q.object.value)
        ranges: list[str] = []
        for q in self._store.quads_for_pattern(node, RDFS_RANGE, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                ranges.append(q.object.value)
        self._check_deadline(deadline)
        inverse_of = next((q.object.value for q in self._store.quads_for_pattern(node, OWL_INVERSE_OF, None, None) if isinstance(q.object, NamedNode)), None)
        equivalents: list[str] = []
        for q in self._store.quads_for_pattern(node, OWL_EQUIVALENT_PROPERTY, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                equivalents.append(q.object.value)
        for q in self._store.quads_for_pattern(None, OWL_EQUIVALENT_PROPERTY, node, None):
            self._check_deadline(deadline)
            if isinstance(q.subject, NamedNode):
                equivalents.append(q.subject.value)
        parents: list[str] = []
        for q in self._store.quads_for_pattern(node, RDFS_SUBPROPERTY_OF, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, NamedNode):
                parents.append(q.object.value)
        children: list[str] = []
        for q in self._store.quads_for_pattern(None, RDFS_SUBPROPERTY_OF, node, None):
            self._check_deadline(deadline)
            if isinstance(q.subject, NamedNode):
                children.append(q.subject.value)

        self._check_deadline(deadline)
        usage_count = self._count_property_usages(node)

        label = _iri_local_name(property_iri)
        for q in self._store.quads_for_pattern(node, RDFS_LABEL, None, None):
            self._check_deadline(deadline)
            if isinstance(q.object, Literal):
                label = q.object.value
                break
                
        return PropertyInfo(
            iri=property_iri,
            compact_iri=self._parse_compact_iri(property_iri),
            label=label,
            property_kind="OBJECT_PROPERTY" if "ObjectProperty" in "".join(types) else "DATATYPE_PROPERTY",
            domains=tuple(domains),
            ranges=tuple(ranges),
            inverse_of=inverse_of,
            equivalent_properties=tuple(equivalents),
            sub_properties=tuple(children),
            super_properties=tuple(parents),
            characteristics=tuple(t for t in types if "Property" in t),
            usage_count=usage_count,
            annotations=()
        )

    def _list_classes(
        self,
        limit: int,
        offset: int,
        deadline: float | None = None,
    ) -> list[ClassInfo]:
        self._check_deadline(deadline)
        classes = []
        nodes = {q.subject.value for q in self._store.quads_for_pattern(None, RDF_TYPE, NamedNode("http://www.w3.org/2002/07/owl#Class"), None) if isinstance(q.subject, NamedNode)}
        for c in sorted(nodes)[offset:offset+limit]:
            self._check_deadline(deadline)
            info = self._get_class_info(c, deadline=deadline)
            if info:
                classes.append(info)
        return classes

    def _list_properties(
        self,
        limit: int,
        offset: int,
        deadline: float | None = None,
    ) -> list[PropertyInfo]:
        self._check_deadline(deadline)
        props = []
        nodes = {q.subject.value for q in self._store.quads_for_pattern(None, RDF_TYPE, NamedNode("http://www.w3.org/2002/07/owl#ObjectProperty"), None) if isinstance(q.subject, NamedNode)}
        nodes.update(q.subject.value for q in self._store.quads_for_pattern(None, RDF_TYPE, NamedNode("http://www.w3.org/2002/07/owl#DatatypeProperty"), None) if isinstance(q.subject, NamedNode))
        for p in sorted(nodes)[offset:offset+limit]:
            self._check_deadline(deadline)
            info = self._get_property_info(p, deadline=deadline)
            if info:
                props.append(info)
        return props

    def _get_class_instances(
        self,
        class_iri: str,
        limit: int = 50,
        deadline: float | None = None,
    ) -> list[ResourceMetadata]:
        self._check_deadline(deadline)
        class_node = _parse_named_node(class_iri)
        results: list[ResourceMetadata] = []
        seen_instances: set[str] = set()
        for quad in self._store.quads_for_pattern(None, RDF_TYPE, class_node, None):
            self._check_deadline(deadline)
            if isinstance(quad.subject, NamedNode):
                inst_iri = quad.subject.value
                if inst_iri not in seen_instances:
                    seen_instances.add(inst_iri)
                    meta = self._get_resource_metadata(inst_iri, deadline=deadline)
                    if meta:
                        results.append(meta)
                    if len(results) >= limit:
                        break
        return results

    def _get_inter_class_edges(
        self,
        class_iris: set[str],
        limit: int = 500,
        deadline: float | None = None,
    ) -> list[tuple[str, str, str, int]]:
        self._check_deadline(deadline)
        sparql = """
            SELECT ?sc ?p ?tc (COUNT(*) AS ?cnt)
            WHERE {
              ?s ?p ?o .
              ?s a ?sc .
              ?o a ?tc .
              FILTER(?sc != ?tc)
              FILTER(?p != <http://www.w3.org/1999/02/22-rdf-syntax-ns#type>)
              FILTER(?p != <http://www.w3.org/2000/01/rdf-schema#subClassOf>)
            }
            GROUP BY ?sc ?p ?tc
            ORDER BY DESC(?cnt)
            LIMIT 1000
        """
        edges: list[tuple[str, str, str, int]] = []
        for r in self._store.query(sparql, use_default_graph_as_union=True):
            self._check_deadline(deadline)
            sc = r["sc"].value
            tc = r["tc"].value
            p = r["p"].value
            cnt = int(r["cnt"].value)
            if sc in class_iris and tc in class_iris:
                edges.append((sc, tc, p, cnt))
            if len(edges) >= limit:
                break
        return edges
