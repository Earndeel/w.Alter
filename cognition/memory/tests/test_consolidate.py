"""P1.1 follow-ups on the test database (understandings: test_understanding.py): stages of an intention, read-but-uncited owner messages kept verbatim, budgeted state."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from walter_memory import events, extract2, generations, working

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def setup():
    extract2.set_v1_start(NOW - timedelta(days=30))
    generations.rollback(confirm=True)


def say(source, thread, who, text, at, privacy="cloud_allowed"):
    return events.record_events([{"event_type": "message.sent" if who == "owner" else "message.received",
                                  "source": source, "source_account": "pytest", "source_id": uuid.uuid4().hex,
                                  "thread_id": thread, "occurred_at": at, "content": text,
                                  "privacy_class": privacy}])["event_ids"][0]


def extract(source, thread, items):
    def chat(messages, **kw):
        known = dict(__import__("re").findall(r"^(K\d+)\. \[[^\]]+\] (.*)$", messages[0]["content"], __import__("re").M))
        out = []
        for it in items:
            it = dict(it)
            if "supersedes_text" in it:
                needle = it.pop("supersedes_text")
                it["supersedes"] = [k for k, v in known.items() if needle in v]
            out.append(it)
        return {"content": json.dumps({"summary": "", "items": out}), "cost_usd": 0, "model": "scripted"}
    return extract2.process_thread(source, thread, force=True, chat=chat)


@pytest.mark.parametrize("raw,owner_msg,agent_msg,stage", [
    ({"kind": "decision", "stage": "executed"}, True, False, "decided"),     # a request is not an execution
    ({"kind": "decision", "stage": "executed"}, True, True, "executed"),     # reported done (still not "verified")
    ({"kind": "decision", "stage": "proposed"}, False, True, "proposed"),    # W.Alter's proposal kept as such
    ({"kind": "decision", "stage": "decided"}, False, True, None),           # never the owner's choice without him
    ({"kind": "goal", "stage": None}, True, False, "requested"),
    ({"kind": "decision", "stage": "verified"}, True, True, "requested"),    # "verified" is never taken from a model
])
def test_stages_of_an_intention(raw, owner_msg, agent_msg, stage):
    seg = []
    if owner_msg:
        seg.append({"event_type": "message.sent", "content": "tu peux déployer le site ce soir"})
    if agent_msg:
        seg.append({"event_type": "message.received", "content": "Je propose de déployer le site ce soir, c'est fait"})
    item = {**raw, "text": "Déployer le site ce soir", "msgs": list(range(1, len(seg) + 1)), "quote": "déployer le site ce soir"}
    it, why = extract2.validate(item, seg, {})
    assert (it["stage"] if it else None) == stage


def test_until_scope_sets_a_validity_end():
    seg = [{"event_type": "message.sent", "content": "jusqu'au 15 décembre, pas de déploiement le week-end"}]
    it, _ = extract2.validate({"kind": "constraint", "text": "Pas de déploiement le week-end", "scope": "until",
                               "until": "2026-12-15", "msgs": [1], "quote": "pas de déploiement le week-end"}, seg, {})
    assert it["scope"] == "until" and it["until"].date().isoformat() == "2026-12-15"


def test_read_owner_message_cited_by_nothing_stays_verbatim_for_a_day():
    t = f"u-{uuid.uuid4().hex[:8]}"
    say("codex", t, "owner", "et surtout préviens Hani avant samedi", NOW - timedelta(minutes=40))
    say("codex", t, "owner", "ok merci", NOW - timedelta(minutes=39))
    extract("codex", t, [])          # read, the model kept nothing
    st = working.state("codex", t)
    assert [p["text"] for p in st["pending"] if not p.get("last")] == ["et surtout préviens Hani avant samedi"]
    assert "sans connaissance extraite" in st["text"]


def test_budget_never_drops_rules_silently():
    t = f"b-{uuid.uuid4().hex[:8]}"
    st = {"interpreted": {k: [] for k in working.KINDS}, "pending": [], "plan": None, "question": None}
    st["interpreted"]["constraint"] = [{"id": uuid.uuid4().hex, "text": f"Règle numéro {k} " + "très importante " * 12,
                                        "stage": "stated", "scope": "durable", "epistemic": "stated_owner", "at": NOW}
                                       for k in range(30)]
    text = working.render(st)
    assert len(text) // 4 < 600 and "+" in text and "non affichés faute de place" in text
    assert "Règle numéro 29" in text                                     # the most recent stays

