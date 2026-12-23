"""Stable public Python facade of Walter Memory (consolidation interface).

Downstream modules (`context`, `secrets`, `skills`, `router`, `core`) should prefer HTTP (:8890) or
import exclusively through `walter_memory.public` instead of reaching into internal modules such as
`walter_memory.db.connection`.
"""
from __future__ import annotations

from . import bus, client, context, entities, llm, logs, organic, privacy, runs, search, views, working

__all__ = [
    "bus",
    "client",
    "context",
    "entities",
    "llm",
    "logs",
    "organic",
    "privacy",
    "runs",
    "search",
    "views",
    "working",
]
