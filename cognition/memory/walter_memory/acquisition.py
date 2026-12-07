"""How a piece of knowledge was acquired — one vocabulary for knowledge items, understanding points and properties
(07/12/2026, Monsieur: « Harmonise la provenance et le mode d'acquisition … Ne crée pas de champs redondants lorsque
l'information est déjà représentée ou peut être retrouvée de manière déterministe »).

Everything here is READ from what each item already holds — nothing new is stored when it can be derived:

  facet               where it already lives
  ──────────────────  ─────────────────────────────────────────────────────────────────────────────────────────
  original source     core.derived_items.source_event_ids / source_object_ids → core.events.source, core.objects
  author              attributes.speaker_id (who said it) · epistemic (Monsieur / a third party / an agent)
  concerned           subject_entity_ids · attributes.subject
  channel / provider  core.events.source (beeper, gmail, documents, overland, revolut…) · attributes.channel
  acquisition mode    mode() below, from epistemic + derived_by + speaker vs concerned + attributes.acquisition
  nature              attributes.act (fact, preference, decision…) · kind
  evidence            source_event_ids, source_object_ids, attributes.quote / proof
  date, temporality   valid_from / valid_to (outdated ≠ false: an item whose valid_to has passed was true until then)

Only one thing could not be derived and is stored: `attributes.acquisition` when the producer knows better than the
rules (a media analysis, a document read, a public search) — set by that producer, never by a campaign.

The modes, in Monsieur's words: a direct statement (the person concerned speaks of herself — Monsieur of himself
included), a third party's statement, an observation, a multimodal analysis (an observation made from an original
media, with that observation's limits: what a photo shows, at its date, never a measure estimated from it), a measure,
a document, a public search (OSINT), a deduction, an interpretation."""
from __future__ import annotations

MODES = ("déclaration directe", "déclaration d'un tiers", "observation", "analyse multimodale", "mesure", "document",
         "recherche publique", "déduction", "interprétation")
LIMITS = {"analyse multimodale": "ce que montre le média à sa date ; aucune mesure estimée, aucune identification par le visage",
          "déclaration d'un tiers": "vaut ce que vaut la source sur ce sujet",
          "interprétation": "lecture de Walter, à confirmer",
          "déduction": "vaut ce que valent ses prémisses"}
MEASURED = ("flows.visits", "flows.finances", "flows.work_sessions", "flows.appointments")
OBSERVED = ("flows.conversations", "runs.episodes", "episodic", "episodic@1", "episodic.plans")
SUMMARIES = ("l3.conversation_summary",)
PUBLIC = ("browse", "web", "osint", "search")
# a stored mode written by a producer in its own words → the common one
STORED = {"analyse multimodale": "analyse multimodale", "analyse multimodale et conversation": "analyse multimodale",
          "document": "document", "recherche publique": "recherche publique", "osint": "recherche publique",
          "mesure": "mesure", "observation": "observation"}


def mode(*, epistemic: str | None, derived_by: str | None, attributes: dict | None = None,
         subjects: list[str] | None = None, source: str | None = None, owner: str | None = None) -> str | None:
    """The acquisition mode of one item, from its own fields (None when nothing says it: pre-V1 rows without author)."""
    a = attributes or {}
    stored = STORED.get(str(a.get("acquisition") or "").strip().lower())
    if stored:
        return stored
    db = derived_by or ""
    if db == "documents" or source == "documents":
        return "document"
    if source in PUBLIC or db.startswith(PUBLIC):
        return "recherche publique"
    if db.startswith(MEASURED):
        return "mesure"
    if db.startswith(OBSERVED):
        return "observation"
    if db.startswith(SUMMARIES):
        return "interprétation"
    if epistemic == "observed":
        return "observation"
    if epistemic == "inferred" or a.get("act") == "hypothesis":
        return "déduction" if a.get("act") != "hypothesis" else "interprétation"
    subs = {str(s) for s in subjects or []}
    if epistemic == "stated_owner":
        about_self = a.get("subject") == "owner" or (owner and owner in subs) or not (subs - ({owner} if owner else set()))
        return "déclaration directe" if about_self else "déclaration d'un tiers"
    if epistemic == "stated_third_party":
        sp = str(a.get("speaker_id") or "")
        return "déclaration directe" if sp and sp in subs else "déclaration d'un tiers"
    if epistemic == "agent_reported":
        return "déclaration d'un tiers"         # an agent's word: its author says which one (W.Alter, ChatGPT…)
    return None


def author(*, epistemic: str | None, attributes: dict | None = None) -> str | None:
    """Who said it, in words (the speaker's name is resolved by the reader from attributes.speaker_id when needed)."""
    a = attributes or {}
    return {"stated_owner": "Monsieur", "stated_third_party": "un tiers",
            "agent_reported": a.get("assistant") or "un agent", "observed": "observé par Walter",
            "inferred": "Walter"}.get(epistemic or "")


def label(m: str | None, *, speaker: str | None = None) -> str:
    """The short French label an evidence line carries (« déclaration directe », « déclaration d'un tiers (Annie) »)."""
    if not m:
        return ""
    return f"{m} ({speaker})" if speaker and m == "déclaration d'un tiers" else m


def describe(conn, item_id: str) -> dict:
    """Every provenance facet of one item, read from where it lives (nothing stored for this)."""
    from . import entities
    r = conn.execute("""
        select d.item_id::text id, d.kind, d.epistemic, d.derived_by, d.attributes, d.subject_entity_ids::text[] subjects,
               d.source_event_ids::text[] events, d.source_object_ids::text[] objects, d.valid_from, d.valid_to, d.status,
               e.source, e.occurred_at, sp.canonical_name speaker
        from core.derived_items d
        left join core.events e on e.event_id = d.source_event_ids[1]
        left join core.entities sp on sp.entity_id::text = d.attributes->>'speaker_id'
        where d.item_id = %s""", (item_id,)).fetchone()
    if not r:
        return {}
    owner = entities.owner_id(conn)
    a = r["attributes"] or {}
    names = {x["id"]: x["n"] for x in conn.execute(
        "select entity_id::text id, canonical_name n from core.entities where entity_id = any(%s::uuid[])", (r["subjects"] or [],))}
    m = mode(epistemic=r["epistemic"], derived_by=r["derived_by"], attributes=a, subjects=r["subjects"], source=r["source"], owner=owner)
    from datetime import datetime, timezone
    outdated = bool(r["valid_to"] and r["valid_to"] <= datetime.now(timezone.utc))
    return {"source": r["source"], "author": r["speaker"] or author(epistemic=r["epistemic"], attributes=a),
            "concerned": [names.get(s, s) for s in r["subjects"] or []] or ([a["subject"]] if a.get("subject") else []),
            "channel": a.get("channel") or r["source"], "acquisition": m, "limits": LIMITS.get(m or ""),
            "nature": a.get("act") or r["kind"], "evidence": {"events": len(r["events"] or []), "objects": len(r["objects"] or []),
                                                            "quote": bool(a.get("quote"))},
            "date": r["valid_from"], "until": r["valid_to"],
            "temporality": "historique (vrai jusqu'à sa fin de validité, pas faux)" if outdated else "en cours",
            "status": r["status"]}
