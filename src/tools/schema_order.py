"""Canonical key order for tool schemas sent to models.

Same tools must render to the same bytes on every request, or the prompt
cache misses. Every tool array sent to a model goes through
`canonical_schemas`.
"""

import json
from typing import Any, Iterable


def canonical_schema(schema: dict) -> dict:
    """Recursively key-sorted copy of one tool schema."""
    return json.loads(json.dumps(schema, sort_keys=True))


def canonical_schemas(schemas: Iterable[Any] | None) -> list:
    """Key-sorted copies; list order kept."""
    return [canonical_schema(s) if isinstance(s, dict) else s for s in (schemas or [])]
