"""06/12/2026 (Monsieur: « une protection technique, et non seulement une consigne écrite »): a test process never
reaches the production database — pytest itself, or a script that imported a test module."""
import pytest

from walter_memory import db


def test_production_dsn_is_refused_inside_a_test_process():
    for dsn in ("postgresql://walter@127.0.0.1:5433/walter", "postgresql://walter@walter-pg:5432/walter"):
        assert db.production(dsn)
        with pytest.raises(db.ProductionGuard):
            db.guarded(dsn)


def test_the_test_database_is_allowed():
    test = "postgresql://walter:walter-test-only@127.0.0.1:5440/walter"
    assert not db.production(test) and db.guarded(test) == test


def test_a_script_importing_a_test_module_is_a_test_process(monkeypatch):
    import sys
    import types
    for name in ("pytest", "_pytest"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    fake = types.ModuleType("test_helper")
    fake.__file__ = "/walter/cognition/memory/tests/test_helper.py"
    monkeypatch.setitem(sys.modules, "test_helper", fake)
    assert "/tests/" in (db._test_process() or "")      # conftest or the helper: either names a test module


def test_a_test_account_is_never_given_an_entity():
    """06/12/2026: identities flagged test_fixture (the six leaked fixtures) are left out of identity reconciliation,
    so the 6 h run never recreates their entries or links them to the owner."""
    import uuid
    from walter_memory import entities
    from walter_memory.db import connection
    tag = uuid.uuid4().hex[:8]
    with connection() as conn:
        ident = conn.execute("""insert into core.source_identities (source, account, external_id, display_name, attributes)
                                values ('beeper', 'test', %s, 'Ami', '{"test_fixture": "x"}') returning identity_id""",
                             (f"@fixture{tag}:beeper.local",)).fetchone()["identity_id"]
    entities.reconcile_identities()
    with connection() as conn:
        assert conn.execute("select count(*) n from core.identity_links where identity_id = %s", (ident,)).fetchone()["n"] == 0
