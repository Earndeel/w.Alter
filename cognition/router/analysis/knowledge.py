"""The owner's model knowledge and the intent-aware decision built on it.

Leaderboards say which model is measured best; `config/knowledge.json` says what each model is *for*
(profiles), which objective calls for which favourite (roles + French request signals), what a model demands
before generating (workflow), how it is accessed (Flow credits, Codex subscription) and who wins a close call
(affinities). `decide()` turns a free-text request into a role, a model, a route and a plan, and returns a short
brief so the orchestrator can overrule the keyword match when the request is subtle.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from walter_router.analysis import catalog
from walter_router.serve import choose
from walter_router import instance

KNOWLEDGE = instance.config_path("knowledge.json")
TIE_MARGIN = {"AA Intelligence Index": 1.0, "Composite /100": 1.5}   # score points inside which two models are a tie
ELO_TIE = 10.0                                  # Elo boards (Arena, AA arenas, Design Arena)


def load(now: datetime | None = None) -> dict:
    """The owner's declarations, dated tiers applied (docs/PLAN.md lot 3, 2026-12-22): `levels.<task>.<Lx>.next` = {at,
    pin, provider, fallbacks, description} replaces the tier from `at` on, at reading: no timer, and no writer can put
    the old tier back. An unreadable date leaves the tier as it is (guardian: `dated_tiers`)."""
    doc = json.loads(KNOWLEDGE.read_text())
    now = now or datetime.now(timezone.utc)
    for task, level, lv in _dated(doc):
        at = _date(lv["next"].get("at"))
        if at and now >= at and "/" in str(lv["next"].get("pin")):
            new = {key: value for key, value in lv.pop("next").items() if key != "at"}
            first = next(iter(new.get("fallbacks") or lv.get("fallbacks") or []), None)
            lv.update({"provider": None, **new, "fallback": first, "when_quota_spent": first})
    return doc


def _dated(doc: dict) -> list[tuple[str, str, dict]]:
    return [(task, level, lv) for task, levels in (doc.get("levels") or {}).items() if isinstance(levels, dict)
            for level, lv in levels.items() if isinstance(lv, dict) and isinstance(lv.get("next"), dict)]


def _date(text) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def unreadable_dates() -> list[dict]:
    """Dated tiers that will never apply: a date that is not one, or a pin without its reasoning."""
    return [{"tier": f"{task}/{level}", "at": lv["next"].get("at"), "pin": lv["next"].get("pin")}
            for task, level, lv in _dated(json.loads(KNOWLEDGE.read_text()))
            if not _date(lv["next"].get("at")) or "/" not in str(lv["next"].get("pin"))]


KEEP = object()


def set_level(task: str, level: str, pin: str, why: str, provider: str | None = None, description: str | None = None,
              evidence: str | None = None, fallback=KEEP, when_quota_spent=KEEP) -> dict:
    """One writer for the owner's declared text tiers (knowledge.json "levels"), the source `declare` re-applies
    every cycle: a tier adopted on Telegram must land here, or the next cycle restores the old pin (2026-10-28).
    Writes the instance's own copy and keeps the previous file in config/router/history/."""
    import os
    import tempfile
    doc = load()
    lv = ((doc.get("levels") or {}).get(task) or {}).get(level)
    if not isinstance(lv, dict):
        raise KeyError(f"no declared level {task}/{level}")
    if "/" not in pin:
        raise ValueError("pin must be model_id/variant")
    lv.pop("next", None)          # a tier chosen now replaces the change that was planned for it
    lv.update({"pin": pin, "provider": provider})
    if not provider:
        lv.pop("provider")
    for key, value in (("description", description), ("evidence", evidence)):
        if value is not None:
            lv[key] = value
    if fallback is not KEEP:
        lv.pop("fallback", None)
        if fallback:
            lv["fallback"] = fallback
    if when_quota_spent is not KEEP:   # the owner's quota rule (2026-11-16): the tier model once its subscription is spent
        lv.pop("when_quota_spent", None)
        if when_quota_spent:
            lv["when_quota_spent"] = when_quota_spent
    if lv.get("fallbacks"):   # the ordered list stays true: a chosen relay leads it, the tier's own model leaves it
        lead = fallback if fallback is not KEEP and fallback else when_quota_spent if when_quota_spent is not KEEP else None
        lv["fallbacks"] = [f for f in dict.fromkeys([lead, *lv["fallbacks"]] if lead else lv["fallbacks"])
                           if f.partition("/")[0] != pin.partition("/")[0]]
    doc.setdefault("changes", []).append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                          "level": f"{task}/{level}", "pin": pin, "why": why})
    target = instance.own_file("knowledge.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        hist = target.parent / "history"
        hist.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        (hist / f"knowledge-{stamp}.json").write_text(target.read_text())
    fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, target)
    return {"level": f"{task}/{level}", "pin": pin, "written": str(target)}


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " " + re.sub(r"[^a-z0-9]+", " ", text).strip() + " "


def hits(text: str, signals: list[str]) -> list[str]:
    t = norm(text)
    return [s for s in signals if norm(s) in t]


# --- declarations ---------------------------------------------------------------------------------------

def declare(conn, doc: dict | None = None) -> dict:
    """Apply knowledge.json: profiles, roles (favourites per objective), retired roles, affinities. Idempotent."""
    doc = doc or load()
    for model_id, p in doc["profiles"].items():
        conn.execute("insert into models.canonical (model_id) values (%s) on conflict do nothing", (model_id,))
        conn.execute("""insert into models.profiles (model_id, strengths, weaknesses, workflow, effort, access_note,
                          cost_note, content_policy, note, declared_at)
                        values (%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s)
                        on conflict (model_id) do update set strengths = excluded.strengths,
                          weaknesses = excluded.weaknesses, workflow = excluded.workflow, effort = excluded.effort,
                          access_note = excluded.access_note, cost_note = excluded.cost_note,
                          content_policy = excluded.content_policy, note = excluded.note,
                          declared_at = excluded.declared_at""",
                     (model_id, p.get("strengths", []), p.get("weaknesses", []), json.dumps(p.get("workflow", [])),
                      p.get("effort"), p.get("access_note"), p.get("cost_note"), p.get("content_policy"),
                      p.get("note"), p.get("declared_at")))
    roles = {k: v for k, v in doc["roles"].items() if not k.startswith("_")}
    applied = []
    for task in doc["roles"]["_tasks"]:
        for role, r in roles.items():
            current = conn.execute("""select pinned_model_id, pinned_provider, watch from models.preferences
                                      where task = %s and role = %s""", (task, role)).fetchone()
            if not current or (current["pinned_model_id"], current["pinned_provider"], current["watch"]) != \
                    (r["model"], r.get("provider"), r["watch"]):
                choose.set_preference(conn, task, pin=r["model"], provider=r.get("provider"), role=role,
                                      watch=r["watch"], note=r["description"])
                applied.append(f"{task}:{role}")
            conn.execute("""update models.preferences set label = %s, description = %s, signals = %s, priority = %s,
                              pinned_provider = %s
                            where task = %s and role = %s""",
                         (r["label"], r["description"], r["signals"], r.get("priority", 0), r.get("provider"), task, role))
    retired = doc.get("retired_roles") or {}
    for task in retired.get("_tasks", []):
        conn.execute("delete from models.preferences where task = %s and role = any(%s)", (task, retired["roles"]))
    for task, levels in {k: v for k, v in (doc.get("levels") or {}).items() if not k.startswith("_")}.items():
        for level, lv in levels.items():
            current = conn.execute("""select pinned_model_id, pinned_variant, pinned_provider, watch from models.preferences
                                      where task = %s and role = %s""", (task, level)).fetchone()
            model_id, variant = lv["pin"].split("/", 1)
            if not current or (current["pinned_model_id"], current["pinned_variant"], current["pinned_provider"],
                               current["watch"]) != (model_id, variant, lv.get("provider"), lv["watch"]):
                choose.set_preference(conn, task, pin=lv["pin"], provider=lv.get("provider"), role=level,
                                      watch=lv["watch"], note=lv["description"])
                applied.append(f"{task}:{level}")
            conn.execute("""update models.preferences set label = %s, description = %s where task = %s and role = %s""",
                         (lv["label"], lv["description"], task, level))
    for task, hint in (doc.get("task_hints") or {}).items():
        conn.execute("update models.tasks set intent_hint = %s where task = %s", (hint, task))
    for a in doc.get("affinities", []):
        conn.execute("""insert into models.affinities (model_id, scope, weight, reason) values (%s, %s, %s, %s)
                        on conflict (model_id, scope) do update set weight = excluded.weight, reason = excluded.reason""",
                     (a["model"], a.get("scope", "*"), a.get("weight", 1), a["reason"]))
    return {"profiles": len(doc["profiles"]), "roles_changed": applied, "affinities": len(doc.get("affinities", []))}


# --- close calls ----------------------------------------------------------------------------------------

def affinity(conn, model_id: str, task: str) -> int:
    row = conn.execute("""select coalesce(max(weight), 0) as w from models.affinities
                          where model_id = %s and scope in ('*', %s)""", (model_id, task)).fetchone()
    return row["w"]


def tie_margin(unit: str | None) -> float:
    return TIE_MARGIN.get(unit or "", ELO_TIE if unit and "elo" in unit.lower() else 1.0)


def tie_break(conn, task: str, rows: list[dict], score="quality", unit="quality_unit") -> list[dict]:
    """Close calls: every model within the tie margin of the current leader forms a group; inside the group
    the owner's affinity, then a subscription route, then the score decide. A model moved up gets
    reasons['tie_break']."""
    rest = sorted(rows, key=lambda r: -(r[score] if r[score] is not None else float("-inf")))
    out: list[dict] = []
    while rest:
        lead = rest[0]
        if lead[score] is None:
            out += rest
            break
        margin = tie_margin(lead.get(unit))
        group = [r for r in rest if r[score] is not None and lead[score] - r[score] <= margin]
        rest = [r for r in rest if r not in group]
        ordered = sorted(group, key=lambda r: (-affinity(conn, r["model_id"], task), not r.get("subscription"),
                                               -r[score]))
        for r in ordered:
            if r is not lead and ordered.index(r) < group.index(r):
                pref = affinity(conn, r["model_id"], task) > affinity(conn, lead["model_id"], task)
                why = (f'égalité avec {lead["model_id"]} ({lead[score]:.1f} vs {r[score]:.1f}, marge {margin:g}) : '
                       + (f"préférence de {instance.owner()}" if pref else "accès par abonnement"))
                r = {**r, "reasons": {**(r.get("reasons") or {}), "tie_break": why}}
            out.append(r)
    return out


# --- decision -------------------------------------------------------------------------------------------

def level_chain(task: str, level: str | None) -> list[str]:
    """The owner's ordered fallbacks of a text tier (22/12/2026): « model_id/variant », one per subscription. One list for
    every case: the tier's quota spent, a refused call, a failing provider."""
    lv = ((load().get("levels") or {}).get(task) or {}).get(level or "")
    return [p for p in (lv.get("fallbacks") or []) if "/" in p] if isinstance(lv, dict) else []


def specialists() -> dict:
    """The owner's rule for specialised text tasks (22/12/2026), or {} when none is declared: `included_bonus` (points of
    100 a model gets when a subscription serves it), `fallback_level` (tier tried before any paid route), `reasoning`."""
    rule = load().get("specialists") or {}
    return rule if rule.get("enabled") else {}


def level_fallback(task: str, level: str | None) -> str | None:
    """Declared fallback (model_id/variant) of a text tier, used when every route of the pinned model fails."""
    lv = ((load().get("levels") or {}).get(task) or {}).get(level or "")
    return (next(iter(level_chain(task, level)), None) or lv.get("fallback")) if isinstance(lv, dict) else None


def level_when_quota_spent(task: str, level: str | None) -> str | None:
    """Declared model (model_id/variant) of a text tier once every account of its model's subscription is spent."""
    lv = ((load().get("levels") or {}).get(task) or {}).get(level or "")
    pin = (next(iter(level_chain(task, level)), None) or lv.get("when_quota_spent")) if isinstance(lv, dict) else None
    return pin if pin and "/" in pin else None


def declared_fallbacks(model_id: str, task: str, level: str | None, require: str | None) -> list[tuple[str, str]]:
    """Models the owner declared to run when every provider of `model_id` failed, in order, as (model_id, variant):
    the unrestricted favourites after it (for an unrestricted request), then the text tier's declared fallback.
    Nothing undeclared: a model is substituted only when the owner named it."""
    doc = load()
    out: list[tuple[str, str]] = []
    if require == "unrestricted":
        favourites = [f["model_id"] for f in doc.get("unrestricted_favourites") or []]
        after = favourites[favourites.index(model_id) + 1:] if model_id in favourites else favourites
        out += [(m, "") for m in after]
    tier = level_fallback(task, level)
    if tier and "/" in tier:
        out.append(tuple(tier.split("/", 1)))
    seen, chain = {model_id}, []
    for m, v in out:
        if m not in seen:
            seen.add(m)
            chain.append((m, v))
    return chain


def effective_policy(conn, model_id: str) -> str:
    row = conn.execute("""select coalesce(p.content_policy, c.content_policy) as cp from models.canonical c
                          left join models.profiles p using (model_id) where c.model_id = %s""", (model_id,)).fetchone()
    return row["cp"] if row else "standard"


def profile(conn, model_id: str) -> dict | None:
    return conn.execute("select * from models.profiles where model_id = %s", (model_id,)).fetchone()


def _role_line(conn, task: dict, p: dict) -> str:
    c = catalog.card(conn, p["pinned_model_id"], task["interface"], task["modes"])
    prof = profile(conn, p["pinned_model_id"])
    extra = f' ({prof["cost_note"]})' if prof and prof["cost_note"] else ""
    return f'{p["label"] or p["role"]} → {catalog.line(c)} : {p["description"] or ""}{extra}'.strip()


def decide(conn, task: str, intent: str, level: str | None = None, jev: dict | None = None) -> dict[str, Any]:
    """Free-text request -> role (objective) -> favourite model -> route, workflow and a brief for the orchestrator.

    `jev` = intent.classify() result when available: its video role (confidence >= 0.5) and its unrestricted
    verdict win over keywords; keywords remain the fallback when Jev is unavailable or unsure."""
    t = conn.execute("select * from models.tasks where task = %s", (task,)).fetchone()
    if not t:
        raise KeyError(f"unknown task: {task}")
    doc = load()
    unrestricted = hits(intent, doc.get("unrestricted_signals", []))
    if jev and jev.get("unrestricted") and (jev.get("unrestricted_confidence") or 0) >= 0.6:
        unrestricted = unrestricted or ["jev:unrestricted"]
    roles = conn.execute("select * from models.preferences where task = %s and pinned_model_id is not null",
                         (task,)).fetchall()
    if not any(r["signals"] or r["role"] == "default" for r in roles) or len(roles) < 2:
        if unrestricted:
            return {**choose.pick_required(conn, t, "unrestricted"), "signals": unrestricted}
        return choose.pick(conn, task, level)
    scored = sorted(((len(hits(intent, r["signals"])), r["priority"], r) for r in roles),
                    key=lambda x: (x[0], x[1]), reverse=True)
    by_role = {r["role"]: r for r in roles}
    if jev and jev.get("video_role") in by_role and (jev.get("role_confidence") or 0) >= 0.5:
        chosen, role_source = by_role[jev["video_role"]], "jev"
    elif scored[0][0] > 0:
        chosen, role_source = scored[0][2], "keywords"
    else:
        chosen, role_source = by_role.get("default", scored[0][2]), "default"
    warning = None
    if unrestricted and effective_policy(conn, chosen["pinned_model_id"]) == "standard":
        permissive = [r for r in roles if effective_policy(conn, r["pinned_model_id"]) != "standard"]
        if permissive:
            chosen = permissive[0]
        else:
            return {**choose.pick_required(conn, t, "unrestricted"), "signals": unrestricted}
    if unrestricted and effective_policy(conn, chosen["pinned_model_id"]) == "permissive":
        warning = "modèle réputé permissif, pas garanti sans restriction : à vérifier sur le résultat"
    answer = choose.pick(conn, task, role=chosen["role"])
    prof = profile(conn, chosen["pinned_model_id"])
    others = [r for r in roles if r["role"] != chosen["role"]]
    brief = "\n".join([f'Tâche {t["label"]} — rôles de {instance.owner()} (choisis selon l\'objectif de la demande) :']
                      + [f'- {"[choisi] " if r["role"] == chosen["role"] else ""}{_role_line(conn, t, r)}'
                         for r in [chosen] + others])
    return {**answer, "role": chosen["role"], "role_label": chosen["label"], "role_source": role_source,
            "matched_signals": hits(intent, chosen["signals"]), "unrestricted_signals": unrestricted,
            "warning": warning,
            "profile": {k: prof[k] for k in ("strengths", "weaknesses", "effort", "workflow", "access_note",
                                             "cost_note", "note")} if prof else None,
            "alternatives": [{"role": r["role"], "label": r["label"], "model_id": r["pinned_model_id"],
                              "signals_matched": hits(intent, r["signals"])} for r in others],
            "brief": brief}
