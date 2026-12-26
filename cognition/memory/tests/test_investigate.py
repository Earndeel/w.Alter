"""Builder investigations (investigate.py, owner 04/12/2026): the answer goes through Memory's own understanding gate —
proofs checked, connections with their own proofs, versions, authorship — and the routine never rewrites it."""
from __future__ import annotations

import uuid

import pytest

from walter_memory import investigate, understanding
from walter_memory.db import connection

from test_understanding import Model, decide, item, point, thing

def shared(etype, name):
    """A thing a cloud reader may name (an entity without a class is read as local_only)."""
    e = thing(etype, name)
    with connection() as c:
        c.execute("update core.entities set privacy_class = 'cloud_allowed' where entity_id = %s", (e,))
    return e


META = {"at": "2026-12-04T15:00:00+00:00", "model": "claude-opus-5-5", "effort": "high", "account": "anthropic-pro",
        "mode": "agentic", "seconds": 600, "turns": 30, "tools_used": 25, "tokens": {"input": 1, "cache_read": 2, "cache_write": 3, "output": 4}}


def _answer(e, other, ids):
    return {"points": [
        {"from": None, "aspect": "lien", "text": "Ils se parlent surtout de leur projet commun.", "kind": "régularité",
         "refs": [f"derived:{ids[0]}", f"derived:{ids[1]}"],
         "connects": [{"to": f"entity:{other}", "nature": "association", "why": "les mêmes conversations les nomment ensemble",
                       "explains": "pourquoi le projet revient dans leurs échanges", "basis": "partielle", "refs": [f"derived:{ids[2]}"]},
                      {"to": f"entity:{other}", "nature": "séduisante", "why": "elle plaît", "basis": "solide", "refs": [f"derived:{ids[2]}"]},
                      {"to": f"entity:{other}", "nature": "association", "why": "sans preuve", "basis": "solide", "refs": []},
                      {"to": "point:2", "nature": "hypothèse causale", "why": "le projet a précédé le déménagement",
                       "basis": "fragile", "refs": [f"derived:{ids[3]}"]}]},
        {"from": None, "aspect": "histoire", "text": "Le lien date de leurs études.", "kind": "fait", "refs": [f"derived:{ids[3]}"]},
        {"from": None, "aspect": "histoire", "text": "Inventé.", "kind": "fait", "refs": [f"derived:{uuid.uuid4()}"]}],
        "open_questions": [{"text": f"Question {i} ?", "refs": [f"derived:{ids[4]}"]} for i in range(5)],
        "gaps": [{"text": "Rien avant 2020 dans les sources lues.", "refs": []}],
        "method": "lu leurs conversations, croisé avec les e-mails"}


def test_a_builder_answer_goes_through_the_understanding_gate_with_its_proofs_connections_and_gaps():
    e, other = thing("person"), shared("project", "Projet commun")
    ids = [item([e, other], f"Constat partagé {i}") for i in range(6)]
    key = f"entity:{e}"
    b = investigate.brief(key)
    assert "Toutes les sources de Memory" in b["text"] and b["prev"] is None
    r = investigate.store_answer(key, _answer(e, other, ids), b, META, [{"tool": "memory_search", "query": "projet"}])
    assert r["status"] == "stored" and r["points"] == 2 and r["dropped"] == 1           # a proof never read is no proof
    with connection() as c:
        u = understanding.current(c, key)
        ev = {x["ref_id"] for x in c.execute("select ref_id::text from views.evidence where view_key = %s", (key,))}
    assert u["by"] == "builder" and u["investigated"]["model"] == "claude-opus-5-5"
    conns = u["points"][0]["connects"]
    assert [(x["nature"], x["basis"], x["label"]) for x in conns] == [("association", "partielle", "Projet commun"),
                                                                       ("hypothèse causale", "fragile", "Le lien date de leurs études.")]
    assert ids[2] in ev                                       # a connection's own proof is evidence of the understanding
    assert len(u["open_questions"]) == 5                      # the Builder may leave more questions than the routine's 3
    from walter_memory import views
    o = views.read({"depth": "overview", "key": key})["content"]
    assert "↔ Projet commun (association, fondement partielle)" in o and "Encore à assimiler : Rien avant 2020" in o


def test_a_proof_a_cloud_reader_may_not_read_is_no_proof():
    e = thing("person")
    ids = [item([e], f"Constat {i}") for i in range(3)] + [item([e], "Secret local", privacy="local_only")]
    key = f"entity:{e}"
    a = {"points": [point("Lu en local seulement.", [f"derived:{ids[3]}"]), point("Lisible.", [f"derived:{ids[0]}"])],
         "open_questions": [], "method": "x"}
    r = investigate.store_answer(key, a, investigate.brief(key), META, [])
    assert r["points"] == 1 and r["dropped"] == 1


def test_the_routine_revises_an_investigated_understanding_point_by_point_and_weighs_a_new_investigation(monkeypatch):
    e, other = thing("person"), shared("project", "Autre projet")
    ids = [item([e, other], f"Constat {i}") for i in range(6)]
    key = f"entity:{e}"
    investigate.store_answer(key, _answer(e, other, ids), investigate.brief(key), META, [])
    for i in range(40):                                       # enough new evidence for the routine to rewrite from scratch
        item([e], f"Nouveau constat {i}")
    weighed = []
    monkeypatch.setattr(investigate, "consider", lambda k, **kw: weighed.append(k))
    m = Model(lambda text: {"points": [{**point("Ils se parlent surtout de leur projet commun, encore.", ["P1", "K1"], src="P1"),
                                        "kind": "régularité"}], "open_questions": []})
    r = understanding.understand(key, force=True, chat=m, decide=decide("deepen"))
    assert r["status"] == "stored" and r["rewrite"] is False and "P1 [" in m.seen[0]   # its points were shown, not rewritten
    assert weighed == [key]
    with connection() as c:
        u = understanding.current(c, key)
    assert u["investigated"]["model"] == "claude-opus-5-5" and u["by"] is None
    assert u["points"][0]["connects"][0]["label"] == "Autre projet"        # a revised point keeps its connections


def test_new_evidence_on_an_investigated_understanding_refreshes_differentially_and_weighs_builder(monkeypatch):
    e, other = thing("person"), shared("project", "Autre projet")
    ids = [item([e, other], f"Constat {i}") for i in range(6)]
    key = f"entity:{e}"
    investigate.store_answer(key, _answer(e, other, ids), investigate.brief(key), META, [])
    for i in range(40):
        item([e], f"Nouveau constat {i}")
    weighed = []
    monkeypatch.setattr(investigate, "consider", lambda k, **kw: weighed.append(k) or {"status": "queued"})
    dry = understanding.understand(key, dry_run=True)
    assert dry["status"] == "dry_run" and dry["rewrite"] is False and dry["differential_deep"] is True
    m = Model(lambda text: {"points": [point("Nouvelle évolution récente.", ["K1"])], "open_questions": []})
    r = understanding.understand(key, chat=m, decide=decide("deepen"))
    assert r["status"] == "stored" and r["rewrite"] is False and len(m.seen) == 1
    assert "P1 [" in m.seen[0]                                              # existing Builder points preserved & shown
    assert weighed == [key]                                                 # Builder still weighed for major drift
    with connection() as c:
        u = understanding.current(c, key)
    assert u["investigated"]["model"] == "claude-opus-5-5"                  # investigated provenance preserved


def test_decision_decides_once_whether_to_investigate_and_queues_it():
    e = thing("person")
    for i in range(30):
        item([e], f"Fait {i}")
    key = f"entity:{e}"
    d = decide("investigate")
    r = investigate.consider(key, decide=d)
    assert r["status"] == "queued" and len(d.asked) == 1
    with connection() as c:
        assert c.execute("select 1 from processing.queue where processor = %s and key = %s", (investigate.PROCESSOR, key)).fetchone()
    assert investigate.consider(key, decide=d)["status"] == "queued" and len(d.asked) == 1
    thin = thing("person")
    item([thin], "Un seul fait")
    assert investigate.consider(f"entity:{thin}", decide=d)["status"] == "too_thin" and len(d.asked) == 1


def test_the_development_account_is_used_only_while_development_is_quiet(monkeypatch):
    from walter_memory import quota
    short = {"anthropic-pro": 10, "anthropic-pro-2": 20}
    monkeypatch.setattr(quota, "_meter", lambda acc: {"session": {"used_percent": short[acc]}})
    monkeypatch.setattr(quota, "background", lambda cfg, meter=None: {"ok": True, "subscription": cfg["subscription"]})
    cfg = {**investigate.DEFAULTS, "accounts": ["anthropic-pro-2", "anthropic-pro"], "dev_account": "anthropic-pro-2"}
    monkeypatch.setattr(investigate, "_dev_busy", lambda m: True)
    assert investigate.capacity(cfg)["account"] == "anthropic-pro"
    monkeypatch.setattr(investigate, "_dev_busy", lambda m: False)
    assert investigate.capacity(cfg)["account"] == "anthropic-pro-2"
    short["anthropic-pro-2"] = 60                         # an investigation would not fit in the five-hour window left
    assert investigate.capacity(cfg)["account"] == "anthropic-pro"
    monkeypatch.setattr(quota, "background", lambda cfg, meter=None: {"ok": False, "reason": "au-dessus du rythme"})
    assert investigate.capacity(cfg) == {"ok": False, "reasons": ["au-dessus du rythme", "au-dessus du rythme"]}


def test_the_builder_has_only_reading_tools():
    assert not {"memory_retain", "task_create", "vault_get", "vault_put", "finance_query", "walter_call", "walter_run"} & set(investigate.READ_TOOLS)
    import tomllib
    from pathlib import Path
    conf = tomllib.loads(Path("/walter/core/config/toolsets.toml").read_text())
    assert conf["clients"][investigate.CLIENT_TAG]["toolset"] == "understanding"
    assert set(conf["toolsets"]["understanding"]) == set(investigate.READ_TOOLS)


@pytest.mark.owner_privacy
def test_with_everything_readable_a_raw_bank_line_is_still_no_proof(monkeypatch):
    """« Ne transmets pas l'historique bancaire brut à un fournisseur externe » (04/12): the Builder reads through cloud
    tools, so a raw bank event cited as a proof is refused, even when the cloud ceiling is local_only."""
    from walter_memory import privacy
    monkeypatch.setattr(privacy, "raw_local_sources", lambda: ["revolut"])
    e = thing("person")
    ids = [item([e], f"Constat {i}") for i in range(3)]
    with connection() as c:
        bank, chat = (c.execute("""insert into core.events (event_type, source, occurred_at, content, privacy_class, source_id, payload)
                                   values (%s, %s, now(), %s, 'local_only', %s, '{}') returning event_id::text id""",
                                (t, s, txt, str(uuid.uuid4()))).fetchone()["id"]
                      for t, s, txt in (("transaction.card", "revolut", "Paiement 12,40 EUR"), ("message.sent", "beeper", "On se voit demain")))
    key = f"entity:{e}"
    a = {"points": [point("Une dépense.", [f"event:{bank}"]), point("Un rendez-vous.", [f"event:{chat}", f"derived:{ids[0]}"])],
         "open_questions": [], "method": "x"}
    r = investigate.store_answer(key, a, investigate.brief(key), META, [])
    assert r["points"] == 1 and r["dropped"] == 1


def test_every_point_and_connection_is_read_again_against_its_proofs_before_it_is_stored(monkeypatch):
    """Exploration and verification are two steps (04/12: the unverified answer was broader but less faithful): the
    verifier keeps, rewords, weakens or withdraws; withdrawn points take their connections with them; nothing unverified
    is stored."""
    e, other = thing("person"), shared("project", "Projet commun")
    ids = [item([e, other], f"Constat partagé {i}") for i in range(6)]
    key = f"entity:{e}"
    a = _answer(e, other, ids)
    a["points"] = a["points"][:2] + [point("Lu trop vite.", [f"derived:{ids[5]}"])]
    a["points"][2]["connects"] = [{"to": "point:2", "nature": "association", "why": "même époque", "basis": "solide",
                                   "refs": [f"derived:{ids[5]}"]}]
    seen = []

    def verdicts(prompt, system, **kw):
        seen.append(prompt)
        return {"result": {}, "trace": [], "meta": {"seconds": 1, "tokens": {}}, "error": None, "answer": {"points": [
            {"n": 1, "decision": "reformuler", "text": "Ils parlent souvent de leur projet commun.", "kind": "interprétation",
             "connects": [{"m": 1, "decision": "affaiblir", "nature": "relation factuelle", "why": "nommés ensemble"},
                          {"m": 2, "decision": "garder"}, {"m": 3, "decision": "garder"}, {"m": 4, "decision": "retirer"}]},
            {"n": 2, "decision": "retirer"},
            {"n": 3, "decision": "garder", "connects": [{"m": 1, "decision": "garder"}]}]}}
    monkeypatch.setattr(investigate, "session", verdicts)
    r = investigate.verified_store(key, a, investigate.brief(key), META, [], account="anthropic-pro", model="m", effort="high")
    assert "Constat partagé 2" in seen[0] and "CONNEXION 1 (association" in seen[0]      # the verifier reads the proofs' text
    assert r["status"] == "stored" and r["verification"]["points"] == {"garder": 1, "requalifier": 0, "reformuler": 1, "retirer": 1, "sans_verdict": 0}
    with connection() as c:
        u = understanding.current(c, key)
    assert [(p["text"], p["kind"]) for p in u["points"]] == [("Ils parlent souvent de leur projet commun.", "interprétation"),
                                                              ("Lu trop vite.", "fait")]
    # 06/12/2026: a weakened link keeps its nature unless the verifier names another with its reason (here it does),
    # and its basis goes down one step; its former reason is kept
    assert [(x["nature"], x["basis"] in ("partielle", "fragile")) for x in u["points"][0]["connects"]] \
        == [("relation factuelle", True)]
    assert u["points"][1].get("connects") in (None, [])                       # its target was withdrawn
    assert u["investigated"]["verified"]["connects"]["retirer"] == 1
    monkeypatch.setattr(investigate, "session", lambda *a, **k: {"result": None, "trace": [], "meta": {}, "error": "timeout", "answer": None})
    assert investigate.verified_store(key, a, investigate.brief(key), META, [], account="x", model="m", effort="high")["status"] == "not_verified"


def test_investigation_reader_never_gets_local_only_even_with_oui_tout(monkeypatch):
    """Monsieur 2026-12-04: local_only never goes to Claude or Gemini, whatever « oui tout » allows other cloud readers."""
    from walter_memory import investigate, privacy, read_policy, organic
    base = organic.settings()
    monkeypatch.setattr(organic, "settings", lambda: {**base, "privacy": {**(base.get("privacy") or {}),
                                                                           "cloud_context": "local_only", "kardex_cloud": "full"}})
    monkeypatch.delenv("WALTER_CLOUD_CEILING", raising=False)
    assert privacy.cloud_ceiling() == "local_only" and read_policy._reasoning_full()
    monkeypatch.setenv("WALTER_CLOUD_CEILING", "local_only")        # restored by monkeypatch after the call below
    # the mechanism (a setting stricter than « oui tout »); since 05/12 Monsieur's setting is local_only for every reader
    monkeypatch.setattr(investigate, "settings", lambda: {**investigate.DEFAULTS, "cloud_ceiling": "redacted_cloud"})
    assert investigate.strict_reader() == "redacted_cloud"
    assert privacy.allowed_classes("cloud_allowed") == ["cloud_allowed", "redacted_cloud"]
    assert not privacy.model_may_receive("local_only") and not read_policy._reasoning_full()
    monkeypatch.setenv("WALTER_CLOUD_CEILING", "local_only")        # never looser than the setting
    monkeypatch.setattr(organic, "settings", lambda: {**base, "privacy": {"cloud_context": "cloud_allowed"}})
    assert privacy.cloud_ceiling() == "cloud_allowed"
