"""memory_events counts (06/12/2026): same filters as a read, numbers only, computed in SQL — no live PostgreSQL."""
import pytest

from walter_memory import events as E


class FakeConn:
    def __init__(self):
        self.sql = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, args=()):
        self.sql.append((sql, list(args)))
        rows = [{"n": 24, "first": None, "last": None}] if "select count(*) n, min" in sql else \
            [{"direction": "received", "n": 18}, {"direction": "sent", "n": 6}]
        return type("R", (), {"fetchone": lambda s: rows[0], "fetchall": lambda s: rows})()


@pytest.fixture
def conn(monkeypatch):
    c = FakeConn()
    monkeypatch.setattr(E, "connection", lambda: c)
    monkeypatch.setattr(E, "resolve_types", lambda t: (["email.received"], ["email"]) if t else ([], []))
    return c


def test_count_groups_hashes_retractions_and_leaves_changes_out(conn):
    out = E.count_events(event_types=["email.*"], since="2015-03-01", until="2015-04-01", group_by=["direction"],
                         max_privacy="cloud_allowed")
    assert out["count"] == 24 and out["groups"][0] == {"direction": "received", "n": 18}
    assert list(out)[-1] == "rules" and any("retracted" in r for r in out["rules"])
    sql = " ".join(s for s, _ in conn.sql)
    assert "with gone as materialized" in sql and "not exists (select 1 from core.events r" not in sql
    assert any(E.CHANGES == tuple(a) for _, args in conn.sql for a in args if isinstance(a, list))
    assert "content" not in sql.split("from core.events e")[0]          # numbers only: no content selected


def test_exact_change_type_is_counted_when_asked(conn):
    E.count_events(event_types=["message.edited"])
    assert not any(E.CHANGES == tuple(a) for _, args in conn.sql for a in args if isinstance(a, list))


def test_unknown_group_and_direction_are_refused_with_the_valid_names(conn):
    with pytest.raises(E.UnknownFilter) as err:
        E.count_events(group_by=["nope"])
    assert "month" in err.value.valid
    with pytest.raises(E.UnknownFilter) as err:
        E._filters(direction="both")
    assert err.value.valid == ["received", "sent"]


def test_person_filter_is_their_messages_and_the_owner_in_direct_conversations(conn):
    who = {"entity_id": "e", "name": "X", "identities": ["i1"], "direct_threads": ["t1"]}
    where, args = E._filters(person=who, direction="sent")
    assert "coalesce(i.is_self, false)" in where
    assert ["i1"] in args and ["t1"] in args
