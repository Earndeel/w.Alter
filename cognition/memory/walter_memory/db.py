"""Connection handling. Credentials come from ~/.pgpass (never from code or DSNs)."""
from __future__ import annotations

import os
import re
import sys
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Walter's PostgreSQL address: the variable above, else the host's one declaration (/etc/walter/database.url, no
# password: credentials come from ~/.pgpass), else the default. Renamed hindsight → walter on 2026-11-21.
def _host_dsn() -> str | None:
    try:
        return open(os.environ.get("WALTER_DATABASE_URL_FILE", "/etc/walter/database.url")).read().strip() or None
    except OSError:
        return None


DSN = os.environ.get("WALTER_MEMORY_DATABASE_URL") or _host_dsn() or "postgresql://walter@127.0.0.1:5433/walter"
_pool: ConnectionPool | None = None


class ProductionGuard(RuntimeError):
    """A test process tried to reach the production database (06/12/2026: six test messages had reached it)."""


def _test_process() -> str | None:
    """Why this process is a test: pytest loaded, or a test module (tests/test_*.py, conftest.py) imported by a script.
    numpy's own `_pytesttester` is not pytest."""
    if os.environ.get("PYTEST_CURRENT_TEST") or "pytest" in sys.modules or "_pytest" in sys.modules:
        return "pytest"
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None) or ""
        base = os.path.basename(f)
        if f"{os.sep}tests{os.sep}" in f and (base.startswith("test_") or base == "conftest.py"):
            return f
    return None


def production(dsn: str) -> bool:
    host = _host_dsn()
    return bool(re.search(r"[:@/]5433\b", dsn or "")) or "walter-pg" in (dsn or "") or bool(host and dsn == host)


def guarded(dsn: str | None = None) -> str:
    """The DSN, refused when a test process would reach production (Monsieur, 06/12/2026: « une protection technique,
    et non seulement une consigne écrite »). Tests use the throwaway database of tests/testdb.sh (conftest)."""
    dsn = dsn or DSN
    why = production(dsn) and _test_process()
    if why:
        raise ProductionGuard(f"production database refused to a test process ({why}): use tests/testdb.sh "
                              "(WALTER_MEMORY_DATABASE_URL on port 5440)")
    return dsn


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(guarded(DSN), min_size=1, max_size=int(os.environ.get("WALTER_MEMORY_POOL_MAX", "8")),
                               kwargs={"row_factory": dict_row, "application_name": "walter-memory"}, open=True)
    return _pool


@contextmanager
def connection():
    """A pooled connection inside a transaction (commit on success, rollback on error)."""
    with pool().connection() as conn:
        with conn.transaction():
            yield conn


def connect() -> psycopg.Connection:
    """A standalone connection (scripts, migrations)."""
    return psycopg.connect(guarded(DSN), row_factory=dict_row, application_name="walter-memory")
