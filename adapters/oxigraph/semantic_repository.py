from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from typing import Any, TypeVar

from pyoxigraph import Literal, NamedNode, Store

from adapters.oxigraph.repository import (
    INFERRED_GRAPH,
    OxigraphSettings,
    _iri_local_name,
    _parse_named_node,
    _select_preferred_label,
)
from domain.ontology_profile import OntologyPackage
from domain.semantic_models import (
    Annotation,
    ClassInfo,
    CompactIRI,
    MultilingualLabel,
    PropertyInfo,
    ResourceMetadata,
    SemanticKind,
    TypedValue,
)
from services.exceptions import GraphBackendError, GraphServiceError, GraphTimeoutError

_T = TypeVar("_T")

RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS_NS = "http://www.w3.org/2000/01/rdf-schema#"
OWL_NS = "http://www.w3.org/2002/07/owl#"
XSD_NS = "http://www.w3.org/2001/XMLSchema#"

RDF_TYPE = NamedNode(f"{RDF_NS}type")
RDFS_LABEL = NamedNode(f"{RDFS_NS}label")
RDFS_COMMENT = NamedNode(f"{RDFS_NS}comment")
RDFS_SUBCLASS_OF = NamedNode(f"{RDFS_NS}subClassOf")
RDFS_DOMAIN = NamedNode(f"{RDFS_NS}domain")
RDFS_RANGE = NamedNode(f"{RDFS_NS}range")
RDFS_SUBPROPERTY_OF = NamedNode(f"{RDFS_NS}subPropertyOf")
OWL_EQUIVALENT_CLASS = NamedNode(f"{OWL_NS}equivalentClass")
OWL_DISJOINT_WITH = NamedNode(f"{OWL_NS}disjointWith")
OWL_INVERSE_OF = NamedNode(f"{OWL_NS}inverseOf")
OWL_EQUIVALENT_PROPERTY = NamedNode(f"{OWL_NS}equivalentProperty")

RDF_LANG_STRING = f"{RDF_NS}langString"
_VOCAB_NAMESPACES = (OWL_NS, RDF_NS, RDFS_NS)
_CLASS_TYPE_IRIS = frozenset({f"{OWL_NS}Class", f"{RDFS_NS}Class"})
_OBJECT_PROPERTY_IRI = f"{OWL_NS}ObjectProperty"
_DATATYPE_PROPERTY_IRI = f"{OWL_NS}DatatypeProperty"
_ANNOTATION_PROPERTY_IRI = f"{OWL_NS}AnnotationProperty"
_OBJECT_CHARACTERISTIC_IRIS = frozenset(
    {
        f"{OWL_NS}TransitiveProperty",
        f"{OWL_NS}SymmetricProperty",
        f"{OWL_NS}AsymmetricProperty",
        f"{OWL_NS}ReflexiveProperty",
        f"{OWL_NS}IrreflexiveProperty",
        f"{OWL_NS}InverseFunctionalProperty",
    }
)
_RDF_PROPERTY_IRIS = frozenset({f"{RDF_NS}Property", f"{OWL_NS}FunctionalProperty"})
_ONTOLOGY_IRI = f"{OWL_NS}Ontology"
_DATATYPE_IRI = f"{RDFS_NS}Datatype"

_INTEGER_BOUNDS: dict[str, tuple[int | None, int | None]] = {
    f"{XSD_NS}integer": (None, None),
    f"{XSD_NS}int": (-2_147_483_648, 2_147_483_647),
    f"{XSD_NS}long": (-9_223_372_036_854_775_808, 9_223_372_036_854_775_807),
    f"{XSD_NS}short": (-32_768, 32_767),
    f"{XSD_NS}byte": (-128, 127),
    f"{XSD_NS}positiveInteger": (1, None),
    f"{XSD_NS}negativeInteger": (None, -1),
    f"{XSD_NS}nonPositiveInteger": (None, 0),
    f"{XSD_NS}nonNegativeInteger": (0, None),
    f"{XSD_NS}unsignedLong": (0, 18_446_744_073_709_551_615),
    f"{XSD_NS}unsignedInt": (0, 4_294_967_295),
    f"{XSD_NS}unsignedShort": (0, 65_535),
    f"{XSD_NS}unsignedByte": (0, 255),
}
_FLOAT32_DATATYPE_IRI = f"{XSD_NS}float"
_FLOAT32_MAX = 3.4028234663852886e38
_FLOAT_DATATYPE_IRIS = frozenset({_FLOAT32_DATATYPE_IRI, f"{XSD_NS}double"})
_DECIMAL_DATATYPE_IRI = f"{XSD_NS}decimal"
_BOOLEAN_DATATYPE_IRI = f"{XSD_NS}boolean"
_STRING_DATATYPE_IRIS = frozenset({f"{XSD_NS}string", RDF_LANG_STRING})

_INT_LEXICAL_RE = re.compile(r"[+-]?[0-9]+")
_DECIMAL_LEXICAL_RE = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_FLOAT_LEXICAL_RE = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
)
_BOOLEAN_VALUES: dict[str, bool] = {
    "true": True,
    "1": True,
    "false": False,
    "0": False,
}


def _semantic_kind_for(
    type_iris: set[str],
    *,
    iri: str = "",
    is_used_as_type: bool = False,
) -> SemanticKind:
    if type_iris & _CLASS_TYPE_IRIS:
        return "OWL_CLASS"
    if _OBJECT_PROPERTY_IRI in type_iris:
        return "OBJECT_PROPERTY"
    if _DATATYPE_PROPERTY_IRI in type_iris:
        return "DATATYPE_PROPERTY"
    if _ANNOTATION_PROPERTY_IRI in type_iris:
        return "ANNOTATION_PROPERTY"
    if type_iris & _OBJECT_CHARACTERISTIC_IRIS:
        return "OBJECT_PROPERTY"
    if type_iris & _RDF_PROPERTY_IRIS:
        return "RDF_PROPERTY"
    if _ONTOLOGY_IRI in type_iris:
        return "ONTOLOGY"
    if _DATATYPE_IRI in type_iris:
        return "DATATYPE"
    if is_used_as_type and not iri.startswith(_VOCAB_NAMESPACES):
        return "OWL_CLASS"
    if type_iris:
        return "NAMED_INDIVIDUAL"
    return "UNKNOWN"


def _normalize_literal_value(
    lexical: str,
    datatype_iri: str | None,
) -> str | int | float | bool | None:
    if datatype_iri is None or datatype_iri in _STRING_DATATYPE_IRIS:
        return lexical
    if datatype_iri in _INTEGER_BOUNDS:
        if not _INT_LEXICAL_RE.fullmatch(lexical):
            return None
        try:
            value = int(lexical)
        except (ValueError, OverflowError):
            return None
        lower, upper = _INTEGER_BOUNDS[datatype_iri]
        if (lower is not None and value < lower) or (upper is not None and value > upper):
            return None
        return value
    if datatype_iri == _DECIMAL_DATATYPE_IRI:
        if not _DECIMAL_LEXICAL_RE.fullmatch(lexical):
            return None
        try:
            dec = Decimal(lexical)
            value = float(dec)
        except (InvalidOperation, ValueError, OverflowError):
            return None
        if not math.isfinite(value) or Decimal(repr(value)) != dec:
            return None
        return value
    if datatype_iri in _FLOAT_DATATYPE_IRIS:
        if not _FLOAT_LEXICAL_RE.fullmatch(lexical):
            return None
        try:
            value = float(lexical)
        except (ValueError, OverflowError):
            return None
        if not math.isfinite(value):
            return None
        if datatype_iri == _FLOAT32_DATATYPE_IRI and abs(value) > _FLOAT32_MAX:
            return None
        return value
    if datatype_iri == _BOOLEAN_DATATYPE_IRI:
        return _BOOLEAN_VALUES.get(lexical)
    return None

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
        label_pred_iris = (
            {self._resolve_iri(p) for p in self._profile.labels.label_predicates}
            if self._profile.labels.label_predicates
            else {RDFS_LABEL.value}
        )
        desc_pred_iris = (
            {self._resolve_iri(p) for p in self._profile.labels.description_predicates}
            if self._profile.labels.description_predicates
            else {RDFS_COMMENT.value}
        )

        has_outgoing = False
        asserted_types: set[str] = set()
        inferred_types: set[str] = set()
        source_graphs: set[str] = set()
        labels_set: set[MultilingualLabel] = set()
        descriptions_set: set[MultilingualLabel] = set()
        annotations_set: set[Annotation] = set()

        for quad in self._store.quads_for_pattern(node, None, None, None):
            self._check_deadline(deadline)
            has_outgoing = True
            graph_name = (
                quad.graph_name.value
                if isinstance(quad.graph_name, NamedNode)
                else "default"
            )
            source_graphs.add(graph_name)

            if quad.predicate == RDF_TYPE and isinstance(quad.object, NamedNode):
                if quad.graph_name == INFERRED_GRAPH:
                    inferred_types.add(quad.object.value)
                else:
                    asserted_types.add(quad.object.value)
            elif isinstance(quad.object, Literal):
                lexical = quad.object.value
                language = quad.object.language
                datatype_iri = quad.object.datatype.value if quad.object.datatype else None
                predicate_iri = quad.predicate.value
                if predicate_iri in label_pred_iris:
                    labels_set.add(
                        MultilingualLabel(
                            value=lexical,
                            language=language,
                            datatype=datatype_iri,
                            predicate_iri=predicate_iri,
                        )
                    )
                elif predicate_iri in desc_pred_iris:
                    descriptions_set.add(
                        MultilingualLabel(
                            value=lexical,
                            language=language,
                            datatype=datatype_iri,
                            predicate_iri=predicate_iri,
                        )
                    )
                else:
                    annotations_set.add(
                        Annotation(
                            predicate_iri=predicate_iri,
                            value=TypedValue(
                                lexical_form=lexical,
                                datatype_iri=datatype_iri,
                                language=language,
                                normalized_value=_normalize_literal_value(
                                    lexical,
                                    datatype_iri,
                                ),
                            ),
                            language=language,
                        )
                    )

        if not has_outgoing and not any(self._store.quads_for_pattern(None, None, node, None)):
            return None

        all_types = asserted_types | inferred_types
        semantic_kind = _semantic_kind_for(all_types, iri=iri)
        if semantic_kind in ("NAMED_INDIVIDUAL", "UNKNOWN") and not iri.startswith(
            _VOCAB_NAMESPACES
        ):
            self._check_deadline(deadline)
            if any(self._store.quads_for_pattern(None, RDF_TYPE, node, None)):
                semantic_kind = "OWL_CLASS"

        labels = tuple(
            sorted(
                labels_set,
                key=lambda lbl: (
                    lbl.predicate_iri,
                    lbl.language or "",
                    lbl.datatype or "",
                    lbl.value,
                ),
            )
        )
        descriptions = tuple(
            sorted(
                descriptions_set,
                key=lambda desc: (
                    desc.predicate_iri,
                    desc.language or "",
                    desc.datatype or "",
                    desc.value,
                ),
            )
        )
        annotations = tuple(
            sorted(
                annotations_set,
                key=lambda ann: (
                    ann.predicate_iri,
                    ann.language or "",
                    (
                        ann.value.datatype_iri or ""
                        if isinstance(ann.value, TypedValue)
                        else ""
                    ),
                    (
                        ann.value.lexical_form
                        if isinstance(ann.value, TypedValue)
                        else str(ann.value)
                    ),
                ),
            )
        )
        preferred_label = _select_preferred_label(
            [(lbl.value, lbl.language) for lbl in labels],
            self._settings.label_languages,
            _iri_local_name(iri),
        )

        return ResourceMetadata(
            iri=iri,
            compact_iri=self._parse_compact_iri(iri),
            semantic_kind=semantic_kind,
            asserted_types=tuple(sorted(asserted_types)),
            inferred_types=tuple(sorted(inferred_types)),
            labels=labels,
            preferred_label=preferred_label,
            descriptions=descriptions,
            aliases=(),
            annotations=annotations,
            source_graphs=tuple(sorted(source_graphs)),
            build_id=None,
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
        is_class = (
            any(self._store.quads_for_pattern(node, RDF_TYPE, NamedNode(f"{OWL_NS}Class"), None))
            or any(self._store.quads_for_pattern(node, RDF_TYPE, NamedNode(f"{RDFS_NS}Class"), None))
            or (
                not class_iri.startswith(_VOCAB_NAMESPACES)
                and any(self._store.quads_for_pattern(None, RDF_TYPE, node, None))
            )
        )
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
