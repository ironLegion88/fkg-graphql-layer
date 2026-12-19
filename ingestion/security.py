"""Security checks and hardening for RDF ingestion."""

from __future__ import annotations

import re
import xml.parsers.expat
from pathlib import Path

from pyoxigraph import NamedNode, Quad, RdfFormat, Store, parse

MAX_XML_ENTITY_DECLARATIONS = 64
MAX_XML_ENTITY_EXPANSION_DEPTH = 2
MAX_XML_ENTITY_VALUE_BYTES = 4_096
MAX_XML_TOTAL_EXPANSION_BYTES = 1_048_576
_XML_BUILTIN_ENTITIES = frozenset({"amp", "lt", "gt", "quot", "apos"})
_ENTITY_REF_PATTERN = re.compile(r"&([A-Za-z_:][A-Za-z0-9._:-]*);")


class PathTraversalError(Exception):
    """Raised when a path resolves outside allowed root directories."""

class FileSizeLimitError(Exception):
    """Raised when a file exceeds the allowed size limit."""

class ParserSecurityError(Exception):
    """Raised when a parser security violation occurs."""

def validate_source_path(path: Path, allowed_roots: list[Path]) -> Path:
    """
    Resolve the path and verify it falls within one of the allowed root directories.
    Reject paths containing .., symlinks escaping the root, or absolute paths outside roots.
    """
    try:
        resolved = path.resolve(strict=True)
    except Exception as e:
        raise PathTraversalError(f"Path cannot be resolved: {path}") from e

    for root in allowed_roots:
        root_resolved = root.resolve()
        # Ensure the resolved path is relative to the resolved root
        try:
            resolved.relative_to(root_resolved)
            return resolved
        except ValueError:
            continue

    raise PathTraversalError("Path resolves outside of allowed root directories.")

def validate_file_size(path: Path, max_bytes: int = 50 * 1024 * 1024) -> None:
    """
    Check file size before reading.
    Raise FileSizeLimitError if exceeded. Default limit: 50MB.
    """
    size = path.stat().st_size
    if size > max_bytes:
        raise FileSizeLimitError(f"File size {size} exceeds limit of {max_bytes} bytes.")

def _validate_rdf_xml_entities(raw_bytes: bytes) -> None:
    """Enforce entity-declaration, nesting-depth, and total-expansion limits for RDF/XML."""
    parser = xml.parsers.expat.ParserCreate()
    parser.SetParamEntityParsing(xml.parsers.expat.XML_PARAM_ENTITY_PARSING_NEVER)
    if hasattr(parser, "SetBillionLaughsAttackProtectionActivationThreshold"):
        parser.SetBillionLaughsAttackProtectionActivationThreshold(65_536)
    if hasattr(parser, "SetBillionLaughsAttackProtectionMaximumAmplification"):
        parser.SetBillionLaughsAttackProtectionMaximumAmplification(10.0)

    entity_values: dict[str, str] = {}
    decl_count = 0
    expanded_bytes = 0
    max_expanded_bytes = len(raw_bytes) + MAX_XML_TOTAL_EXPANSION_BYTES

    def _resolve_entity_metrics(
        name: str,
        resolved: dict[str, tuple[int, int]],
        visiting: set[str],
    ) -> tuple[int, int]:
        if name in resolved:
            return resolved[name]
        if name in visiting:
            raise ParserSecurityError(
                f"Cyclic XML entity reference '{name}' is disallowed."
            )
        visiting.add(name)
        raw_val = entity_values[name]
        max_child_depth = 0
        total_bytes = 0
        last_index = 0
        for match in _ENTITY_REF_PATTERN.finditer(raw_val):
            total_bytes += len(raw_val[last_index : match.start()].encode("utf-8"))
            last_index = match.end()
            ref_name = match.group(1)
            if ref_name in _XML_BUILTIN_ENTITIES:
                total_bytes += 1
            elif ref_name in entity_values:
                child_depth, child_bytes = _resolve_entity_metrics(
                    ref_name, resolved, visiting
                )
                max_child_depth = max(max_child_depth, 1 + child_depth)
                total_bytes += child_bytes
            else:
                # Forward/undeclared reference: count conservatively without KeyError.
                max_child_depth = max(max_child_depth, 1)
                total_bytes += len(match.group(0).encode("utf-8"))
        total_bytes += len(raw_val[last_index:].encode("utf-8"))
        visiting.remove(name)

        if max_child_depth > MAX_XML_ENTITY_EXPANSION_DEPTH:
            raise ParserSecurityError(
                f"XML entity '{name}' exceeds maximum expansion depth {MAX_XML_ENTITY_EXPANSION_DEPTH}."
            )
        if total_bytes > MAX_XML_ENTITY_VALUE_BYTES:
            raise ParserSecurityError(
                f"XML entity '{name}' exceeds maximum expanded size of {MAX_XML_ENTITY_VALUE_BYTES} bytes."
            )
        resolved[name] = (max_child_depth, total_bytes)
        return resolved[name]

    def _record_expanded_bytes(byte_count: int) -> None:
        nonlocal expanded_bytes
        expanded_bytes += byte_count
        if expanded_bytes > max_expanded_bytes:
            raise ParserSecurityError(
                f"Expanded XML content exceeds limit of {MAX_XML_TOTAL_EXPANSION_BYTES} bytes."
            )

    def _on_external_entity_ref(
        _context: object,
        _base: object,
        _system_id: object,
        _public_id: object,
    ) -> int:
        raise ParserSecurityError("External XML entity references are disallowed.")

    def _on_entity_decl(
        entity_name: str,
        is_parameter_entity: int,
        value: str | None,
        _base: str | None,
        system_id: str | None,
        public_id: str | None,
        notation_name: str | None,
    ) -> None:
        nonlocal decl_count
        if (
            is_parameter_entity
            or system_id is not None
            or public_id is not None
            or notation_name is not None
            or value is None
        ):
            raise ParserSecurityError(
                f"Disallowed external or parameter XML entity '{entity_name}'."
            )
        decl_count += 1
        if decl_count > MAX_XML_ENTITY_DECLARATIONS:
            raise ParserSecurityError(
                f"XML entity declaration count exceeds limit of {MAX_XML_ENTITY_DECLARATIONS}."
            )
        if len(value.encode("utf-8")) > MAX_XML_ENTITY_VALUE_BYTES:
            raise ParserSecurityError(
                f"XML entity '{entity_name}' exceeds maximum size of {MAX_XML_ENTITY_VALUE_BYTES} bytes."
            )
        entity_values[entity_name] = value

    def _on_end_doctype_decl() -> None:
        resolved: dict[str, tuple[int, int]] = {}
        for name in entity_values:
            _resolve_entity_metrics(name, resolved, set())

    def _on_char_data(data: str) -> None:
        _record_expanded_bytes(len(data.encode("utf-8")))

    def _on_start_element(_name: str, attrs: dict[str, str]) -> None:
        for attr_value in attrs.values():
            _record_expanded_bytes(len(attr_value.encode("utf-8")))

    parser.ExternalEntityRefHandler = _on_external_entity_ref
    parser.EntityDeclHandler = _on_entity_decl
    parser.EndDoctypeDeclHandler = _on_end_doctype_decl
    parser.CharacterDataHandler = _on_char_data
    parser.StartElementHandler = _on_start_element

    try:
        parser.Parse(raw_bytes, True)
    except ParserSecurityError:
        raise
    except xml.parsers.expat.ExpatError as e:
        raise ParserSecurityError(f"Error parsing XML: {e}") from e


def safe_parse_rdf(path: Path, format: RdfFormat, store: Store, graph: NamedNode) -> int:
    """
    Parse RDF into the store with protections against XXE and entity expansion attacks.
    Validates RDF/XML entity bounds with Expat before passing bytes to PyOxigraph.
    Returns the number of triples loaded.
    """
    validate_file_size(path)
    raw_bytes = path.read_bytes()
    if format == RdfFormat.RDF_XML:
        _validate_rdf_xml_entities(raw_bytes)

    count = 0
    try:
        for triple in parse(raw_bytes, format):
            store.add(Quad(triple.subject, triple.predicate, triple.object, graph))
            count += 1
    except Exception as e:
        raise ParserSecurityError(f"Error parsing RDF file: {e}") from e

    return count
