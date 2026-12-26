"""The committed SDL snapshot must match the schema the code defines."""

from __future__ import annotations

from pathlib import Path

from api.graphql_schema import schema

SNAPSHOT_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema.graphql"
REGENERATE = (
    'python -c "from api.graphql_schema import schema; print(schema.as_str())"'
    " and replace everything below the header of docs/schema.graphql"
)


def _snapshot_body() -> str:
    lines = SNAPSHOT_PATH.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    while lines and (not lines[0].strip() or lines[0].startswith("#")):
        lines.pop(0)
    return "\n".join(lines).strip()


def test_schema_snapshot_matches_the_code() -> None:
    expected = _snapshot_body()
    actual = schema.as_str().replace("\r\n", "\n").strip()

    assert actual == expected, f"docs/schema.graphql is out of date. Regenerate with: {REGENERATE}"
