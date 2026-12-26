"""The certainty of a knowledge item is read from its proofs, never from the extraction's confidence (07/12/2026)."""
import uuid
from datetime import datetime, timedelta, timezone

from walter_memory import acquisition
from walter_memory.db import connection
from walter_memory.events import record_event


def _event(source, who):
    r = record_event(event_type="message.received", source=source, source_id=uuid.uuid4().hex,
                     occurred_at=datetime.now(timezone.utc) - timedelta(minutes=5), content="x", privacy_class="cloud_allowed",
                     actor={"account": "test", "external_id": who, "display_name": who})
    return r["event_ids"][0]


def _item(events, *, status="derived", epistemic="stated_third_party", confidence=0.99, contested=False):
    with connection() as c:
        return c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage,
                              privacy_class, attributes, source_event_ids, confidence)
                            values ('fact', 'x', %s, 'l3.extract', 'g1', %s, 'stated', 'cloud_allowed', %s, %s::uuid[], %s)
                            returning item_id::text id""",
                         (status, epistemic, '{"contested": true}' if contested else "{}", events, confidence)).fetchone()["id"]


def test_support_comes_from_the_proofs_not_from_the_extraction_confidence():
    tag = uuid.uuid4().hex[:6]
    one = _item([_event("beeper", f"a{tag}")], confidence=0.99)                       # sure extraction, one reported voice
    two = _item([_event("beeper", f"a{tag}"), _event("gmail", f"b{tag}")], confidence=0.5)   # two voices, two messages
    old = _item([], status="legacy_derived")
    doubt = _item([_event("beeper", f"a{tag}"), _event("gmail", f"b{tag}")], contested=True)
    with connection() as c:
        s = acquisition.item_support(c, [one, two, old, doubt])
    assert s[one] == "indirecte" and s[two] == "convergente" and s[old] == "insuffisante" and s[doubt] == "contradictoire"
    with connection() as c:
        assert acquisition.describe(c, two)["support"] == "convergente"
