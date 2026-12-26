"""PostgreSQL access (schema devboard). Writers end with pg_notify('devboard', …) through notify()."""
from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

try:
    from psycopg_pool import ConnectionPool
except ImportError:  # pragma: no cover — graceful fallback if psycopg_pool is absent
    ConnectionPool = None

from .config import DEFAULT_DSN

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
_conn: psycopg.Connection | None = None
_pool: ConnectionPool | None = None
_pool_dsn: str | None = None
_pool_lock = threading.Lock()


def dsn() -> str:
    return os.environ.get("WALTER_DEVBOARD_DATABASE_URL", DEFAULT_DSN)


def _shared() -> psycopg.Connection:
    global _conn
    if _conn is None or _conn.closed:
        _conn = psycopg.connect(dsn(), row_factory=dict_row, application_name="walter-devboard")
    return _conn


def pool() -> ConnectionPool | None:
    """Shared lightweight connection pool for the web server; automatically resets if dsn() changes."""
    global _pool, _pool_dsn
    if ConnectionPool is None:
        return None
    current = dsn()
    with _pool_lock:
        if _pool is not None and (_pool_dsn != current or _pool.closed):
            try:
                _pool.close()
            except Exception:
                pass
            _pool = None
            _pool_dsn = None
        if _pool is None:
            _pool = ConnectionPool(
                conninfo=current,
                min_size=1,
                max_size=8,
                open=True,
                kwargs={"row_factory": dict_row, "autocommit": True, "application_name": "walter-devboard-web"},
            )
            _pool_dsn = current
        return _pool


@contextmanager
def pooled():
    """Borrow an autocommit dict_row connection from the pool (or open a temporary one if pool is unavailable)."""
    p = pool()
    if p is not None:
        with p.connection() as c:
            yield c
        return
    c = psycopg.connect(dsn(), row_factory=dict_row, autocommit=True, application_name="walter-devboard-web")
    try:
        yield c
    finally:
        c.close()


@contextmanager
def connection():
    """One transaction: commit on success, rollback on error."""
    c = _shared()
    with c.transaction():
        yield c


@contextmanager
def autocommit():
    """A connection of its own for long passes: each `with conn.transaction()` block commits on its own."""
    c = psycopg.connect(dsn(), row_factory=dict_row, autocommit=True, application_name="walter-devboard")
    try:
        yield c
    finally:
        c.close()


def try_lock(conn) -> bool:
    """Session lock of the reading passes (due, backfill, read-session): one at a time, released with the connection."""
    return conn.execute("select pg_try_advisory_lock(hashtext('walter-devboard.reading')) ok").fetchone()["ok"]


def close() -> None:
    global _conn, _pool, _pool_dsn
    if _conn is not None:
        _conn.close()
        _conn = None
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None
            _pool_dsn = None


def migrate() -> list[str]:
    applied = []
    with psycopg.connect(dsn(), autocommit=True) as c:
        done = set()
        if c.execute("select to_regclass('devboard.migrations')").fetchone()[0]:
            done = {r[0] for r in c.execute("select version from devboard.migrations")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.stem not in done:
                c.execute(f.read_text())
                applied.append(f.stem)
    return applied


def notify(conn, what: str, **data) -> None:
    conn.execute("select pg_notify('devboard', %s)", (json.dumps({"what": what, **data}, default=str)[:7000],))
