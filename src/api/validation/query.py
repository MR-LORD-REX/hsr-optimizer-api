"""Reject unsupported public query parameters."""
from __future__ import annotations

from .errors import ContractError


def validate_query(query: dict[str, str], allowed: set[str]) -> None:
    """FastAPI ignores extra query keys by default; routes must reject stale flags."""
    if unknown := set(query) - allowed:
        name = sorted(unknown)[0]
        raise ContractError("UNKNOWN_QUERY_PARAMETER", "query." + name, "Query parameter is not supported by this endpoint.")
