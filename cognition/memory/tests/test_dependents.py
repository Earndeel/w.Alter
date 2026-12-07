"""What rests on a knowledge item is re-examined when it falls (07/12/2026, dependents.py)."""
import json
import uuid

from walter_memory import dependents
from walter_memory.db import connection


def _item(text, ev):
    with connection() as c:
        return c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage,
                              privacy_class, attributes, source_event_ids)
                            values ('fact', %s, 'derived', 'l3.extract', 'g1', 'stated_owner', 'stated', 'cloud_allowed', '{}', %s::uuid[])
                            returning item_id::text id""", (text, ev)).fetchone()["id"]


def _link(target, source, role="enriches"):
    with connection() as c:
        c.execute("""insert into core.provenance (target_table, target_id, source_type, source_id, role)
                     values ('derived_items', %s, 'derived', %s, %s)""", (target, source, role))


def _status(i):
    with connection() as c:
        r = c.execute("select status, attributes from core.derived_items where item_id = %s", (i,)).fetchone()
        return "contested" if (r["attributes"] or {}).get("contested") else r["status"]


def test_a_retracted_premise_contests_only_what_rested_on_it_alone():
    shared = str(uuid.uuid4())
    a = _item("Prémisse " + shared[:6], [shared])
    alone = _item("Déduit de la prémisse seule", [shared])            # same message only: no support of its own
    backed = _item("Déduit aussi d'un autre message", [shared, str(uuid.uuid4())])
    _link(alone, a)
    _link(backed, a)
    with connection() as c:
        c.execute("update core.derived_items set status = 'retracted' where item_id = %s", (a,))
    r = dependents.recheck(a)
    assert r["why"] == "retirée" and r["contested"] == 1 and r["kept"] == 1
    assert _status(alone) == "contested" and _status(backed) == "derived"


def test_a_replaced_version_is_history_not_an_error():
    ev = str(uuid.uuid4())
    old, new, dep = _item("Habite à Lyon", [ev]), _item("Habite à Bangkok", [str(uuid.uuid4())]), _item("Va au marché de Lyon", [ev])
    _link(dep, old)
    _link(new, old, "supersedes")
    with connection() as c:
        c.execute("update core.derived_items set status = 'superseded' where item_id = %s", (old,))
    r = dependents.recheck(old)
    assert r["why"] is None and _status(dep) == "derived"


def test_a_contested_premise_is_doubted_not_false():
    ev = str(uuid.uuid4())
    a, dep = _item("Prémisse discutée", [ev]), _item("Conséquence", [ev])
    _link(dep, a)
    with connection() as c:
        c.execute("update core.derived_items set attributes = attributes || '{\"contested\": true}' where item_id = %s", (a,))
    r = dependents.recheck(a)
    assert r["why"] == "contestée" and r["contested"] == 0 and _status(dep) == "derived"


def test_a_contradiction_mark_is_announced_on_the_bus_and_queues_the_recheck():
    """migration 048: contested is an attribute, the bus says when it is set; the assimilation queues the recheck."""
    from walter_memory import assimilation
    a = _item("Prémisse annoncée", [str(uuid.uuid4())])
    with connection() as c:
        c.execute("update core.derived_items set attributes = attributes || '{\"contested\": true}' where item_id = %s", (a,))
        p = c.execute("""select payload from bus.events where type = 'memory.derived' and subject = %s
                         order by id desc limit 1""", (a,)).fetchone()["payload"]
        assert p["contested"] is True and p["old_contested"] is False
        assimilation._route_derived(c, a, p)
        q = c.execute("select reason from processing.queue where processor = 'knowledge.dependents' and key = %s", (a,)).fetchone()
    assert q and q["reason"] == "contested"
