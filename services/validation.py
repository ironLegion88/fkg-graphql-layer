"""Shared argument validation helpers for graph and ontology services."""

from __future__ import annotations

from collections.abc import Sequence

from services.exceptions import InvalidArgumentError


def validate_page(
    limit: int,
    offset: int = 0,
    *,
    maximum: int,
    name: str,
) -> None:
    """Reject non-positive limits, over-maximum limits, and negative offsets."""
    if limit <= 0 or limit > maximum:
        raise InvalidArgumentError(
            f"{name} limit must be between 1 and {maximum}"
        )
    if offset < 0:
        raise InvalidArgumentError(f"{name} offset must be non-negative")


def validate_list_length(
    values: Sequence[object],
    *,
    maximum: int,
    name: str,
) -> None:
    """Reject list arguments longer than the configured maximum."""
    if len(values) > maximum:
        raise InvalidArgumentError(
            f"{name} may contain at most {maximum} items"
        )


def validate_text_length(
    text: str,
    *,
    maximum: int,
    name: str,
) -> None:
    """Reject text arguments longer than the configured maximum."""
    if len(text) > maximum:
        raise InvalidArgumentError(
            f"{name} must be at most {maximum} characters"
        )
