"""Kardex organique (02/12/2026, mission « Évolution organique et cognitive du Kardex »): resolution of approximate,
voice-transcribed, ambiguous and role references, never written as an identity; project ↔ person links; deep
analysis cited and idempotent; style measured, never stored; epistemic labels; partial memory block. Throwaway DB."""
import json
import uuid

import pytest

from walter_memory import context, entities, resolve, runs, style, understanding
from walter_memory.db import connection


# ───────────── pure ─────────────
def test_the_sound_key_keeps_what_a_voice_transcript_keeps():
    p = resolve.phonetic
    assert p("Eli") == p("Elie") == p("Élie")
    assert p("Mathieu") == p("Matthieu") and p("Raphaël") == p("Rafael") and p("Michel") == p("Mishel")
    assert p("Eli") != p("Thomas") and p("Kevin") != p("Kelvin")


def _c(score, name_score=1.0):
    return {"score": score, "name_score": name_score}


def test_status_certain_only_when_written_exactly_and_unrivalled():
    name = {"kind": "name"}
    assert resolve._status(name, []) == "impossible"
    assert resolve._status(name, [_c(0.9)]) == "certain"
    assert resolve._status(name, [_c(0.7, 0.85)]) == "probable"            # sound-alike alone: never certain
    assert resolve._status({"kind": "role"}, [_c(0.9)]) == "probable"       # « mon client »: never certain
    assert resolve._status(name, [_c(0.8), _c(0.79)]) == "ambiguous"        # homonyms: never picked
    assert resolve._status(name, [_c(0.9), _c(0.8, 0.85)]) == "certain"     # exact over a sound-alike
    assert resolve._status(name, [_c(0.7, 0.85), _c(0.55, 0.85)]) == "probable"


def test_labels_keep_who_says_it():
    assert understanding.label("agent_reported", {"act": "proposal"}, "proposed") == "proposé par Walter, non validé"
    assert understanding.label("inferred", {"act": "hypothesis"}, None) == "hypothèse, non vérifiée"
    assert understanding.label("stated_owner", {"act": "decision"}, "decided") == "dit par Monsieur, décidé"
    assert understanding.label("stated_third_party", {}, "stated") == "dit par un tiers"
    assert understanding.label(None, {}, None) == ""


def test_style_is_measured_from_the_messages():
    st = style._stats(["Salut, tu viens demain ?", "ok 👍", "Tu peux m'envoyer ton devis ?", "merci t'es top"])
    assert st["n"] == 4 and st["address"] == "tu" and st["emoji_share"] == 0.25 and st["questions"] == 0.5
    assert style._stats(["Bonjour, pouvez-vous confirmer votre venue ?", "Merci de votre retour.",
                         "Vous avez reçu le contrat ?"])["address"] == "vous"


def test_the_block_is_assembled_from_whatever_sections_are_ready():
    secs = {"knowledge": "- b", "people": "- p", "rules": "- r"}
    full = context.assemble(secs)["text"]
    t = context.TITLES
    assert full.index(t["rules"]) < full.index(t["people"]) < full.index(t["knowledge"])
    assert "Personnes" not in context.assemble(secs, skip=("people",))["text"]
    assert context.assemble({})["text"] == ""


def test_a_doors_marker_is_not_the_owners_goal():
    g = runs._goal("[note vocale de Telegram, transcrite ; audio : /user/x/inbox/218-voice.oga] Réponds à Eli", "cloud_allowed")
    assert g == "Réponds à Eli"
    assert runs._goal("secret", "local_only") is None


# ───────────── throwaway database ─────────────
def _name(prefix: str) -> str:
    syl = "".join("bdfklmnprstv"[int(c, 16) % 12] + "aeiou"[int(c, 16) % 5] for c in uuid.uuid4().hex[:3])
    return (prefix + syl).capitalize()


def _person(name, messages=50):
    with connection() as conn:
        eid = conn.execute("""insert into core.entities (entity_type, canonical_name, aliases) values ('person', %s, %s)
                              returning entity_id::text""", (name, [name.lower()])).fetchone()["entity_id"]
        conn.execute("""insert into kardex.relationship_baselines (entity_id, window_name, messages, from_me, from_them,
                        last_contact, processor_version) values (%s, 'all', %s, %s, %s, now(), 'pytest')""",
                     (eid, messages, messages // 2, messages - messages // 2))
    return eid


def _counts():
    with connection() as conn:
        return tuple(conn.execute(f"select count(*) n from {t}").fetchone()["n"]
                     for t in ("core.identity_links", "core.entities", "core.derived_items"))


def _fresh_index():
    resolve._CACHE.update(at=0.0, rows=[])
    resolve._DESC.clear() if hasattr(resolve, "_DESC") else None


def test_a_misspelt_or_transcribed_name_is_probable_and_homonyms_stay_ambiguous():
    first = _name("Zu") + "lie"
    me = _person(f"{first} Pytest")
    twin = _name("Vo") + "rine"
    a, b = _person(f"{twin} Alpha", 40), _person(f"{twin} Beta", 40)
    _fresh_index()
    before = _counts()
    got = {r["text"]: r for r in resolve.resolve(f"Réponds à {first[:-1]}y pour le devis")}   # « …ly » for « …lie »
    r = next(iter(got.values()))
    assert r["status"] == "probable" and r["candidates"][0]["entity_id"] == me
    r = resolve.resolve(f"Salut {twin}, tu peux me rappeler ?")[0]
    assert r["status"] == "ambiguous" and {c["entity_id"] for c in r["candidates"][:2]} == {a, b}
    r = resolve.resolve(f"Qui est {first} Pytest ?")[0]
    assert r["status"] == "certain" and r["candidates"][0]["entity_id"] == me
    assert _counts() == before                      # a resolution never writes an identity or a merge


def test_a_project_named_after_a_person_involves_them_and_is_retracted_when_no_longer_true():
    first = _name("Ka") + "lia"
    pid_person = _person(f"{first} Pytest")
    with connection() as conn:
        pid = conn.execute("""insert into core.entities (entity_type, canonical_name) values ('project', %s)
                              returning entity_id::text""", (f"Boutique de {first}",)).fetchone()["entity_id"]
    entities.involve([pid])
    with connection() as conn:
        r = conn.execute("""select status, attributes from core.relationships where subject_id = %s and object_id = %s
                            and predicate = 'involves'""", (pid, pid_person)).fetchone()
    assert r and r["status"] == "derived" and "name" in r["attributes"]["basis"]
    with connection() as conn:
        conn.execute("update core.entities set canonical_name = 'Boutique sans nom' where entity_id = %s", (pid,))
    entities.involve([pid])
    with connection() as conn:
        assert conn.execute("""select status from core.relationships where subject_id = %s and object_id = %s
                               and predicate = 'involves'""", (pid, pid_person)).fetchone()["status"] == "retracted"


def test_the_deep_analysis_cites_its_evidence_and_never_runs_twice_on_the_same_evidence(monkeypatch):
    eid = _person(_name("Mo") + "rane Pytest")
    with connection() as conn:
        for i in range(8):
            conn.execute("""insert into core.derived_items (kind, content, status, derived_by, subject_entity_ids,
                            generation, epistemic, stage) values ('fact', %s, 'derived', 'pytest', array[%s::uuid], 'g1',
                            'stated_third_party', 'stated')""", (f"Fait numéro {i} sur la personne.", eid))
    calls = []

    def chat(messages, **kw):
        calls.append(kw)
        return {"content": json.dumps({"points": [
            {"text": "Point fondé.", "kind": "fait", "refs": ["K1", "K2"]},
            {"text": "Point sans preuve.", "kind": "fait", "refs": ["K99"]},
            {"text": "Lecture.", "kind": "bizarre", "refs": ["K3"]}]}), "model": "pytest-model"}
    from walter_memory import llm
    monkeypatch.setattr(llm, "chat", chat)
    r = understanding.consolidate(eid)
    assert r["status"] == "stored" and r["points"] == 2 and r["dropped"] == 1
    assert calls[0]["poste"] == "memory_extraction"          # the Router's choice, never a hardcoded model
    with connection() as conn:
        it = conn.execute("""select epistemic, attributes from core.derived_items where item_id = %s""",
                          (r["item_id"],)).fetchone()
        sup = conn.execute("""select count(*) n from core.provenance where target_id = %s and role = 'supports'""",
                           (r["item_id"],)).fetchone()["n"]
    assert it["epistemic"] == "inferred" and sup >= 2
    assert [p["kind"] for p in it["attributes"]["points"]] == ["fait", "interprétation"]
    assert all(p["latest"] for p in it["attributes"]["points"])
    assert understanding.consolidate(eid)["status"] == "not_due"
    assert understanding.consolidate(eid, force=True)["status"] == "unchanged" and len(calls) == 1
    v = understanding.view(eid, ["analysis"])
    assert "Point fondé." in v["text"] and "Point sans preuve" not in v["text"]
