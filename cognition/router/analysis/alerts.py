"""Alerts: a pinned favourite overtaken, unranked new releases, stale sources — and their Telegram notification."""
from __future__ import annotations

import json
import subprocess

from walter_router.analysis import catalog
from walter_router.analysis import changes
from walter_router import instance
from walter_router.analysis import select as sel

UNRANKED_DAYS = 30
STALE_HOURS = {"aa": 60, "aa_eval": 60, "aa_decision": 60, "mm": 60, "da": 60, "arena": 60, "bridgebench": 60, "aa_stt": 60,
               "agentset": 60, "mteb": 60, "openrouter": 60, "kie": 60, "codex": 60, "hermes_providers": 60,
               "declared": 24 * 365}  # 48 h cycle + 12 h margin (aa_stt / agentset / mteb were at the 48 h default)


def record(conn, kind: str, task: str, subject: str, evidence: dict, status: str, role: str = "") -> bool:
    """Insert or refresh an alert; returns True when it is new. The owner's verdicts are never overwritten; a
    challenger the Router itself closed (adopted then replaced, or set aside when another one was auto-adopted) is
    live again when it beats the model in use once more (2026-11-21: Fable 5.2, #1 in medical and finance, was stuck
    as « adopted » / « auto: … » and could never come back)."""
    row = conn.execute("""insert into models.alerts (kind, task, role, subject, evidence, status)
                          values (%s, %s, %s, %s, %s::jsonb, %s)
                          on conflict (kind, task, role, subject) do update set last_seen = now(), evidence = excluded.evidence,
                            status = case when models.alerts.kind = 'challenger'
                                           and models.alerts.status in ('adopted', 'dismissed')
                                           and (models.alerts.verdict_note like 'auto:%%'
                                                or models.alerts.verdict_note like '%%— remplacé par%%')
                                          then excluded.status else models.alerts.status end,
                            ref = case when models.alerts.kind = 'challenger'
                                        and models.alerts.status in ('adopted', 'dismissed')
                                        and (models.alerts.verdict_note like 'auto:%%'
                                             or models.alerts.verdict_note like '%%— remplacé par%%')
                                       then null else models.alerts.ref end
                          returning (xmax = 0) as inserted""",
                       (kind, task, role, subject, json.dumps(evidence, default=str), status)).fetchone()
    return bool(row["inserted"])


def _unit_cost(offers: list[dict], interface: str, modes: list[str] | None = None) -> float | None:
    if interface == "chat":
        paid = sel.chat_route(offers, None, modes)["paid"]
        return paid["blended_1m"] if paid else None
    paid = sel.media_route(offers, interface, modes)["paid"]
    return paid["cost"] if paid else None


def _callable_via(offers: list[dict]) -> list[str]:
    """Providers that can really run the model: a chat offer Walter has no endpoint for (2026-11-21: Kie sells
    Kimi K3.1 Pro on its /openai/v1/responses API, which Walter does not call yet) is no route."""
    from walter_router.serve import execution
    return sorted({o["provider"] for o in offers
                   if o.get("interface") != "chat" or execution._runnable(o) is not None})


def _board_rows(conn, snaps: dict, benchmark: str, bench_task: str) -> list[dict]:
    sid = sel.board_snapshot(conn, snaps, benchmark, bench_task)
    if sid is None:
        return []
    return [r for r in conn.execute("""select model_id, variant, display_name, score, score_unit, extra from models.benchmarks
                                      where snapshot_id = %s and benchmark = %s and task = %s""", (sid, benchmark, bench_task))
            if not (r["extra"] or {}).get("trusted_access")]   # not publicly available: never a proposal (2026-11-21)


TOP_N = 3


def _order(rows: list[dict]) -> list[str]:
    """Distinct models of a board, best first (variants of one model count once)."""
    seen: list[str] = []
    for r in sorted(rows, key=lambda r: -r["score"]):
        if r["model_id"] not in seen:
            seen.append(r["model_id"])
    return seen


def new_best(conn, run_id: int, chg: dict | None = None) -> list[str]:
    """A new #1 for a specialised task is only PROPOSED (2026-10-16: « je dois toujours appuyer sur le
    bouton pour confirmer les changements de modèle »): the model in use is pinned at once, the message brings the
    facts, and only their « Passer à … » button switches."""
    prev = conn.execute("""select run_id from models.runs where status = 'ok' and run_id < %s
                           order by run_id desc limit 1""", (run_id,)).fetchone()
    if not prev:
        return []
    created = []
    for r in conn.execute("""select n.task, t.label, t.interface, n.model_id as new_id, n.display_name, n.quality,
                                    o.model_id as old_id, o.display_name as old_name
                             from models.selection n join models.selection o
                               on o.run_id = %s and o.task = n.task and o.level = 'best' and o.rank = 1
                             join models.tasks t on t.task = n.task
                             where n.run_id = %s and n.level = 'best' and n.rank = 1 and n.task <> 'general'
                               and n.model_id <> o.model_id
                               and not exists (select 1 from models.preferences p where p.task = n.task
                                               and p.pinned_model_id is not null)""", (prev["run_id"], run_id)):
        old_q = conn.execute("""select quality from models.selection where run_id = %s and task = %s and level = 'best'
                                and model_id = %s""", (run_id, r["task"], r["old_id"])).fetchone()
        if not old_q:   # only the #1 is saved for specialised tasks: score the previous one on the same composite
            from walter_router.analysis.scoring import composite
            prev_c = next((c["composite"] for c in composite(conn, r["task"]) if c["model_id"] == r["old_id"]), None)
            old_q = {"quality": prev_c} if prev_c is not None else None
        if old_q and r["quality"] is not None and old_q["quality"] >= r["quality"]:
            continue  # reshuffle by tie-break, not a better model (an unranked newer version is always proposed)
        chg = chg or changes.events(conn)
        why = changes.changed(chg, r["new_id"]) + [f'{r["old_id"]} dégradé' for _ in chg["nerf"].get(r["old_id"], [])[:1]]
        ev = {"task_label": r["label"], "interface": r["interface"], "name": r["display_name"], "score": r["quality"],
              "previous": r["old_id"], "previous_name": r["old_name"], "previous_score": old_q and old_q["quality"],
              "why": why}
        from walter_router.serve.choose import set_preference
        set_preference(conn, r["task"], pin=r["old_id"], watch="quality",
                       note=f'Gardé en attendant la décision de {instance.owner()} (proposition : {r["new_id"]}).')
        if record(conn, "new_best", r["task"], r["new_id"], ev, "open" if why else "baseline") and why:
            created.append(f'{r["task"]}:{r["new_id"]}')
    return created


def top3(conn, status_for_new: str | None = None) -> list[str]:
    """A model entering the top 3 of a leaderboard in a domain the owner watches (interfaces they have preferences on).
    The first computation records the current podiums as 'baseline'."""
    if status_for_new is None:
        first = conn.execute("select not exists (select 1 from models.alerts where kind = 'top3') as f").fetchone()["f"]
        status_for_new = "baseline" if first else "open"
    snaps = sel.latest_snapshots(conn)
    watched = _watched_interfaces(conn)
    podium: dict[tuple[str, str], dict] = {}
    for tb in conn.execute("""select tb.*, t.interface from models.task_benchmarks tb join models.tasks t using (task)
                              order by tb.benchmark, tb.bench_task""").fetchall():
        if tb["interface"] not in watched:
            continue
        rows = _board_rows(conn, snaps, tb["benchmark"], tb["bench_task"])
        board = f'{catalog.BOARDS.get(tb["benchmark"], tb["benchmark"])} {tb["bench_task"]}'
        for rank, model_id in enumerate(_order(rows)[:TOP_N], 1):
            ev = podium.setdefault((tb["interface"], model_id), {"interface": tb["interface"], "boards": {}})
            ev["boards"][board] = {"rank": rank, "score": max(r["score"] for r in rows if r["model_id"] == model_id)}
    created = []
    for (interface, model_id), ev in podium.items():
        if record(conn, "top3", interface, model_id, ev, status_for_new):
            created.append(f"{interface}:{model_id}")
    return created


# boards whose score is a "higher = better" transform of a lower-is-better measure: (unit marker, raw key, label)
RAW_MEASURES = (("latency", "latency_ms", "ms"), ("WER", "wer_pct", "% WER"))


def _raw_measure(theirs: dict, mine: dict) -> dict:
    """{'raw': [challenger, pinned, unit]} for a latency / WER board, read as measured."""
    for marker, key, unit in RAW_MEASURES:
        if marker in (theirs.get("unit") or "") and theirs.get(key) is not None:
            return {"raw": [theirs[key], mine.get(key), unit]}
    return {}


def challengers(conn, status_for_new: str = "open", only_task: str | None = None,
                only_role: str | None = None, chg: dict | None = None) -> list[str]:
    """Models that overtake one of the owner's pinned favourites on any leaderboard of that task
    (models.task_benchmarks: AA, Design Arena, Arena.ai). One alert per challenger model, listing every board.

    watch = quality   -> any model scoring higher;
    watch = dominance -> scoring higher AND no more expensive per unit (ratio / budget picks);
    watch = none      -> never.
    """
    snaps = sel.latest_snapshots(conn)
    offers = sel.load_offers(conn, snaps)
    chg = chg or changes.events(conn)  # only a CHANGE (new / cheaper challenger, nerfed favourite) is news
    created = []
    for p in conn.execute("""select p.*, t.label, t.interface, t.modes from models.preferences p
                             join models.tasks t using (task) where p.pinned_model_id is not null and p.watch <> 'none'
                             and (%s::text is null or p.task = %s) and (%s::text is null or p.role = %s)""",
                          (only_task, only_task, only_role, only_role)).fetchall():
        boards = conn.execute("""select benchmark, bench_task from models.task_benchmarks where task = %s
                                 order by is_primary desc, benchmark""", (p["task"],)).fetchall()
        if not boards:
            continue
        ref_cost = _unit_cost(offers.get(p["pinned_model_id"], []), p["interface"], p["modes"])
        if p["watch"] == "dominance" and ref_cost is None:
            continue  # no comparable price for the favourite: dominance cannot be established
        found: dict[str, dict] = {}
        measured = False
        costs: dict[str, float | None] = {}

        def cost_of(model_id: str) -> float | None:
            if model_id not in costs:
                costs[model_id] = _unit_cost(offers.get(model_id, []), p["interface"], p["modes"])
            return costs[model_id]

        for b in boards:
            rows = _board_rows(conn, snaps, b["benchmark"], b["bench_task"])
            # Relevance (2026-10-02): only a challenger in the board's top 3 is worth a message —
            # top 3 overall for a quality favourite, top 3 among models no dearer than the favourite for a
            # ratio / budget favourite.
            pool = rows if p["watch"] == "quality" else \
                [r for r in rows if cost_of(r["model_id"]) is not None and cost_of(r["model_id"]) <= ref_cost]
            podium = _order(pool)[:TOP_N]
            same = [r for r in rows if r["model_id"] == p["pinned_model_id"]]
            mine = [r for r in same if r["variant"] == p["pinned_variant"]] or same
            if not mine:
                continue
            measured = True
            ref = max(r["score"] for r in mine)
            board = f'{catalog.BOARDS.get(b["benchmark"], b["benchmark"])} {b["bench_task"]}'
            for r in rows:
                if r["model_id"] == p["pinned_model_id"] or r["score"] <= ref or r["model_id"] not in podium:
                    continue
                cost = cost_of(r["model_id"])
                ev = found.setdefault(r["model_id"], {
                    "task_label": p["label"], "role": p["role"], "watch": p["watch"], "pinned": p["pinned_model_id"],
                    "pinned_unit_cost": ref_cost, "unit_cost": cost, "boards": {},
                    "callable_via": _callable_via(offers.get(r["model_id"], []))})
                prev = ev["boards"].get(board)
                if prev is None or r["score"] - ref > prev["delta"]:
                    ev["boards"][board] = {"score": r["score"], "pinned_score": ref, "delta": r["score"] - ref,
                                           "unit": r["score_unit"], "rank": podium.index(r["model_id"]) + 1,
                                           "variant": r["variant"]}
        if not measured:   # recorded for the dossier / review, never a message (it names no model to adopt)
            record(conn, "challenger", p["task"], f'{p["pinned_model_id"]}:unmeasured',
                    {"pinned": p["pinned_model_id"], "note": "favourite absent from every leaderboard of this task"},
                    "baseline", p["role"])
            continue
        # 2026-10-14: one board is not enough (Grok Imagine 1.5 'agent' led Arena t2v while MiniMax H3
        # stays far ahead overall). A challenger must beat the favourite on the task's weighted composite of all
        # boards; the evidence keeps every board, lost ones included.
        from walter_router.analysis.scoring import composite   # late import (scoring -> select)
        comp = {c["model_id"]: c for c in composite(conn, p["task"], snaps)}
        mine_c = comp.get(p["pinned_model_id"])
        for model_id in list(found):
            theirs = comp.get(model_id)
            if mine_c and (not theirs or theirs["composite"] <= mine_c["composite"]):
                del found[model_id]
                continue
            found[model_id]["composite"] = {"challenger": theirs and theirs["composite"],
                                            "pinned": mine_c and mine_c["composite"],
                                            "rank": list(comp).index(model_id) + 1 if theirs else None,
                                            "pinned_rank": list(comp).index(p["pinned_model_id"]) + 1 if mine_c else None}
            found[model_id]["all_boards"] = {
                name: {"challenger": b.get("score"), "pinned": (mine_c["boards"].get(name) or {}).get("score") if mine_c
                       else None, "variant": b.get("variant"), "unit": b.get("unit"),
                       **_raw_measure(b, (mine_c["boards"].get(name) or {}) if mine_c else {})}
                for name, b in (theirs["boards"] if theirs else {}).items() if "score" in b}
        for model_id, ev in found.items():
            why = changes.changed(chg, model_id) + [f'{p["pinned_model_id"]} dégradé'
                                                     for _ in chg["nerf"].get(p["pinned_model_id"], [])[:1]]
            ev["why"] = why
            status = status_for_new if (why or status_for_new != "open") else "baseline"
            if record(conn, "challenger", p["task"], model_id, ev, status, p["role"]) and \
                    (status == "open" or status_for_new == "baseline"):
                created.append(f'{p["task"]}:{p["role"]}:{model_id}')
    return created


def unranked(conn) -> list[str]:
    """Models released recently on a provider with no measurement on any leaderboard yet (one alert per model)."""
    snaps = sel.latest_snapshots(conn)
    bench_ids = [snaps[k] for k in changes.BENCH_KINDS if k in snaps]
    created = []
    for o in conn.execute("""select o.model_id, o.interface, min(o.provider_created) as released
                             from models.offers o where o.snapshot_id = %s
                             and o.offer_key not like '%% | audio input'   -- a chat model that also hears: one release
                             and o.provider_created > now() - make_interval(days => %s)
                             and not exists (select 1 from models.benchmarks b where b.snapshot_id = any(%s)
                                             and b.model_id = o.model_id)
                             group by 1, 2""",
                          (snaps.get("openrouter"), UNRANKED_DAYS, bench_ids)):
        c = catalog.card(conn, o["model_id"], o["interface"])
        ev = {"interface": o["interface"], "released": o["released"], "name": c["name"], "modes": c["modes"],
              "providers": c["providers"], "prices": c["prices"]}
        if record(conn, "unranked", o["interface"], o["model_id"], ev, "open"):
            created.append(o["model_id"])
    return created


def included_models(conn) -> dict:
    """Models the owner's subscriptions already contain, close enough to be useful and never tried here (owner,
    2026-12-22: « je suis pas censé avoir à te le dire » — Gemini Helium). One information message per model, once;
    nothing is called and no route changes: the test and the switch stay separate steps."""
    from walter_router.analysis import included, route_plan, yield_pareto
    from walter_router.benchmark import run as bench
    floor = min(v["fallback"] for v in route_plan.rules()["levels"].values())
    try:
        scores = bench.scores(conn)
    except FileNotFoundError:   # an instance without its own questions: nothing judged yet
        scores = {}
    found: dict[tuple, list[dict]] = {}
    for p in included.to_test(yield_pareto.points(conn), scores, floor, route_plan.BENCH_MIN):
        found.setdefault((p["provider"], p["model_id"]), []).append(p)
    created = []
    for (provider, model), rows in found.items():
        best = rows[0]
        ev = {"action": "none", "title_fr": f"{model} est inclus dans un abonnement et n'a jamais été essayé",
              "why_fr": f"Déjà payé ({provider}). Réglage {best['variant']} : {best['score']:.0f} d'intelligence, environ "
                        f"{best['per_dollar']:.0f} tâches par dollar (quota estimé).",
              "consequences_fr": "À passer au benchmark du Router avant tout usage ; rien n'a changé.",
              "levels": [{k: r[k] for k in ("variant", "score", "per_dollar", "basis", "status")} for r in rows]}
        if record(conn, "advice", "general", f"included:{provider}/{model}", ev, "open"):
            created.append(f"{model}@{provider}")
    return {"to_test": sorted("@".join(reversed(k)) for k in found), "new": created}


def stale_sources(conn) -> list[str]:
    created = []
    for r in conn.execute("""select kind, max(fetched_at) as at, now() - max(fetched_at) as age
                             from models.snapshots group by kind"""):
        limit = STALE_HOURS.get(r["kind"], 48)
        if r["age"].total_seconds() > limit * 3600:
            if record(conn, "source_stale", "", r["kind"], {"last": r["at"], "limit_hours": limit}, "open"):
                created.append(r["kind"])
        else:
            conn.execute("""update models.alerts set status = 'dismissed', verdict_note = 'auto: source fresh again'
                            where kind = 'source_stale' and subject = %s and status in ('open', 'notified')""", (r["kind"],))
    return created


def board_states(conn) -> list[dict]:
    """Every weighted leaderboard and whether it can be read: {subject, tasks, source, last_ok, last_read, stale,
    empty_now}. Read-only: shared by the owner's alert below and the guardian's `board_empty` incident (2026-12-01)."""
    out = []
    age = {r["kind"]: r for r in conn.execute("""select kind, max(fetched_at) as at, now() - max(fetched_at) as age
                                                 from models.snapshots group by kind""")}
    for b in conn.execute("""select benchmark, bench_task, array_agg(task order by task) as tasks
                             from models.task_benchmarks where weight > 0 group by 1, 2""").fetchall():
        kind = sel.BENCH_KIND.get(b["benchmark"])
        if kind not in age:
            continue
        stale = age[kind]["age"].total_seconds() > STALE_HOURS.get(kind, 60) * 3600
        last_ok = conn.execute("""select max(s.fetched_at) as at from models.snapshots s where s.kind = %s and exists
                                  (select 1 from models.benchmarks x where x.snapshot_id = s.snapshot_id
                                   and x.benchmark = %s and x.task = %s)""", (kind, b["benchmark"], b["bench_task"])).fetchone()["at"]
        out.append({"subject": f'{b["benchmark"]}:{b["bench_task"]}', "tasks": b["tasks"], "source": kind,
                    "last_ok": last_ok, "last_read": age[kind]["at"], "stale": stale,
                    "empty_now": last_ok is not None and last_ok < age[kind]["at"]})
    return out


def boards_down(conn) -> list[str]:
    """2026-10-14: record when a leaderboard used by a task can no longer be read — the whole source
    stale for more than its limit, or one board empty in the latest snapshot while an earlier snapshot had rows
    (Arena image-edit, 2026-10-10: the task silently lost its model). One alert per outage; closed on recovery.
    Since 2026-12-01 the alert is no longer sent on Telegram: the guardian repairs it (`board_empty` incident) and
    writes only when it is fixed or needs the owner; the alert stays the red notice of the Portal bell and the page."""
    created = []
    for b in board_states(conn):
        subject = b["subject"]
        if b["stale"] or b["empty_now"]:
            ev = {"board": subject, "tasks": b["tasks"], "last_ok": b["last_ok"], "source": b["source"],
                  "reason": "source inaccessible" if b["stale"] else "classement vide dans la dernière lecture"}
            if record(conn, "board_down", "", subject, ev, "open"):
                created.append(subject)
        else:
            conn.execute("""update models.alerts set status = 'dismissed', verdict_note = 'auto: classement de nouveau lisible'
                            where kind = 'board_down' and subject = %s and status in ('open', 'notified')""", (subject,))
    return created


def _hold_why(hold: dict | None, quota: dict | None) -> list[str]:
    """The owner's hold rule (2026-11-20) in words: same price as the declared tier, a better score."""
    if not hold or not hold.get("gain"):
        return []
    pct = round(((hold.get("cost_ratio") or 1) - 1) * 100)
    out = [f'même prix que {hold["declared"]} ({"+" if pct >= 0 else ""}{pct} % par tâche, bande ±{round(hold["band"] * 100)} %) '
           f'et +{hold["gain"]:.1f} pts AA (même index)'.replace(".", ",")]
    if quota and quota.get("estimated_from"):
        out.append(f'coût d’abonnement estimé d’après {quota["estimated_from"]} (même prix API officiel)')
    return out


def tiers(conn, run_id: int | None = None, chg: dict | None = None) -> list[str]:
    """When the owner's method (nightly L1/L2/L3 in models.selection) designates another model x reasoning level than
    the declared tier, one alert per tier; they test and adopt or ignore (never switched automatically)."""
    run = {"run_id": run_id} if run_id else conn.execute("select run_id from models.latest_run").fetchone()
    if not run:
        return []
    created = []
    for r in conn.execute("""select s.level, s.model_id, s.variant, s.display_name, s.quality, s.real_cost, s.reasons,
                                    p.pinned_model_id, p.pinned_variant
                             from models.selection s join models.preferences p
                               on p.task = 'general' and p.role = s.level
                             where s.run_id = %s and s.task = 'general' and s.level in ('L1', 'L2', 'L3')""",
                          (run["run_id"],)):
        if (r["model_id"], r["variant"]) == (r["pinned_model_id"], r["pinned_variant"]):
            conn.execute("""update models.alerts set status = 'dismissed', verdict_note = 'auto: méthode = niveau déclaré'
                            where kind = 'tier' and role = %s and status in ('open', 'notified')""", (r["level"],))
            continue
        pinned = conn.execute("""select score, cost from models.benchmarks b join models.latest_snapshots l using (snapshot_id)
                                 where b.benchmark = 'aa_intelligence' and b.model_id = %s and b.variant = %s limit 1""",
                              (r["pinned_model_id"], r["pinned_variant"])).fetchone()
        ev = {"level": r["level"], "proposed": f'{r["model_id"]}/{r["variant"]}', "name": r["display_name"],
              "score": r["quality"], "real_cost": r["real_cost"],
              "current": f'{r["pinned_model_id"]}/{r["pinned_variant"]}', "current_score": pinned and pinned["score"]}
        reasons = r["reasons"] or {}
        hold = reasons.get("hold")
        if hold:   # same snapshot on both sides: an AA rebase moves both scores together (owner 2026-11-20)
            ev["current_score"] = hold.get("declared_score")
            ev["current_cost"] = hold.get("declared_cost")
        quota = reasons.get("quota_rule")
        if quota:   # the owner's quota rule (2026-11-16): adopting the tier also declares its model once the quota is spent
            ev["subscription"] = quota.get("subscription")
            ev["when_quota_spent"] = (quota.get("when_quota_spent") or {}).get("pin")
        chg = chg or changes.events(conn)
        ev["why"] = _hold_why(hold, quota) + ([f'niveau déclaré {reasons["declared_missing"]} absent de l’index courant']
                                              if reasons.get("declared_missing") else []) + \
            changes.changed(chg, r["model_id"]) + [
            f'{r["pinned_model_id"]} dégradé' for _ in chg["nerf"].get(r["pinned_model_id"], [])[:1]] + \
            changes.rebased_intelligence(chg) + ([
                f'règle des abonnements (propriétaire, 16/11) : {quota.get("subscription")}, '
                f'méthode seule : {quota.get("method_pick") or "—"}'
                + (f', repli {ev["when_quota_spent"]} quand son quota est épuisé' if ev.get("when_quota_spent") else "")]
                if quota else [])
        if record(conn, "tier", "general", ev["proposed"], ev, "open" if ev["why"] else "baseline",
                   r["level"]) and ev["why"]:
            created.append(f'{r["level"]}:{ev["proposed"]}')
    return created


def adopt_orchestrator(conn, model_id: str) -> dict:
    """The owner adopted a new orchestrator: it is a Router poste, walter-llm follows the adoption (Hermes, which
    had its own model setting, was removed on 2026-11-16)."""
    return {"orchestrator": model_id, "applied": "walter-llm"}

def nerfs(conn, run_id: int, chg: dict | None = None) -> list[str]:
    """An ACTIVE model (favourite, text tier, auto #1) lost score on a board of the task it is active for."""
    chg = chg or changes.events(conn)
    created = []
    active = [(r["task"], r["model_id"], r["why"]) for r in conn.execute(
        """select pinned_model_id as model_id, task, 'favori ' || role as why from models.preferences
           where pinned_model_id is not null
           union select model_id, task, 'n°1' from models.selection where run_id = %s and level = 'best' and rank = 1
             and task <> 'general'""", (run_id,))]
    for task, model_id, why in active:
        boards = {f'{b["benchmark"]}:{b["bench_task"]}' for b in conn.execute(
            "select benchmark, bench_task from models.task_benchmarks where task = %s", (task,))}
        hits = [n for n in chg["nerf"].get(model_id, []) if n["board"] in boards]
        if hits and record(conn, "nerf", task, model_id, {"active_as": why, "drops": hits}, "open"):
            created.append(f"{task}:{model_id}")
    return created


def pareto(conn, run_id: int, chg: dict | None = None) -> list[str]:
    """A price drop (or a release) that puts a model on the text Pareto frontier."""
    chg = chg or changes.events(conn)
    created = []
    for r in changes.frontier_entrants(conn, run_id):
        sub = (r["reasons"] or {}).get("subscription_cost") or {}
        if sub.get("cost") is not None and r["real_cost"] is not None and abs(sub["cost"] - r["real_cost"]) < 1e-9:
            # its real cost is a subscription's cost price (ModelDial, 2026-11-16): that is the reason, not a board
            why = [f'prix de revient via l’abonnement {sub.get("sub_id") or sub.get("provider")} : '
                   f'{sub["ratio"] * 100:.1f} % du prix API '.replace(".", ",", 1)
                   + (f'(estimé d’après {sub["estimated_from"]}, même prix API officiel ; ModelDial ne l’a pas encore mesuré)'
                      if sub.get("estimated_from") else '(quota mesuré par ModelDial)')]
        else:
            why = changes.changed(chg, r["model_id"])
        if not why:
            continue
        ev = {"name": r["display_name"], "variant": r["variant"], "score": r["quality"], "real_cost": r["real_cost"],
              "why": why}
        if record(conn, "pareto", "general", f'{r["model_id"]}/{r["variant"]}', ev, "open"):
            created.append(r["model_id"])
    return created


def billing(conn) -> list[str]:
    """Providers whose last probe found no credit left: one alert each, auto-cleared once topped up."""
    created = []
    for r in conn.execute("select provider, ok, detail from models.provider_status"):
        empty = not r["ok"] and (r["detail"] or "").startswith("crédit épuisé")
        if empty:
            if record(conn, "billing", "", r["provider"], {"detail": r["detail"]}, "open"):
                created.append(r["provider"])
        else:
            conn.execute("""update models.alerts set status = 'dismissed', verdict_note = 'auto: crédit rechargé'
                            where kind = 'billing' and subject = %s and status in ('open', 'notified')""", (r["provider"],))
            conn.execute("delete from models.alerts where kind = 'billing' and subject = %s and status = 'dismissed'",
                         (r["provider"],))  # so a later outage alerts again
    return created


def _watched_interfaces(conn) -> set[str]:
    """Interfaces the owner has a declared preference on: new unranked releases there are worth a message."""
    # Text is governed by the tier method ('tier' alerts) and specialised tasks auto-pick their #1: no decision for
    # The owner there, so no podium messages for chat.
    return {r["interface"] for r in conn.execute(
        "select distinct t.interface from models.preferences p join models.tasks t using (task)")} - {"chat"}


def pending(conn) -> list[dict]:
    """What goes to Telegram. Unranked releases are recorded but never sent (too many, unproven): a new model is
    reported only when it ranks above an active model."""
    # 2026-10-02: only « a new model ranks above one of our active models » — favourites ('challenger'),
    # text tiers ('tier'), auto-picked #1 of specialised tasks ('new_best'). No credit, staleness or podium news.
    # 2026-12-01: no 'board_down' either: an unreadable board is the guardian's to repair (`board_empty` incident).
    # 2026-12-03 (owner): a model no provider sells (Fish Audio S3 Pro, Design Arena's « ohio »: no offer at all)
    # is no proposal. It stays open, unsent, and goes out the cycle a provider starts selling it — if it still
    # beats the model in use (re-seen by the last cycle).
    rows = conn.execute(f"""select a.*, t.interface, t.modes, a.last_seen > now() - interval '{FRESH}' as fresh
                            from models.alerts a left join models.tasks t on t.task = a.task where a.status = 'open'
                            and a.kind in ('challenger', 'tier', 'new_best', 'nerf', 'pareto', 'plan_change', 'advice')
                            and not (a.kind = 'tier' and a.role = 'orchestrator')
                            order by a.kind, a.task, a.alert_id""").fetchall()
    out = []
    for r in rows:
        interface, modes, fresh = r.pop("interface"), r.pop("modes"), r.pop("fresh")
        if r["kind"] in ("challenger", "new_best") and interface and \
                not (fresh and buyable(conn, r["subject"], interface, modes)):
            continue
        out.append(r)
    return out


def buyable(conn, model_id: str, interface: str, modes: list[str] | None = None) -> bool:
    """A provider really sells access to the model for this interface and Walter can call it: a route exists
    (subscription, paid offer or UI) and, for chat, an endpoint Walter runs (same rule as `callable_via`)."""
    from walter_router.serve.choose import routes_for
    if not routes_for(conn, model_id, interface, modes or None)["callable"]:
        return False
    offers = sel.load_offers(conn, sel.latest_snapshots(conn)).get(model_id, [])
    return bool(_callable_via([o for o in offers if o.get("interface") == interface]))


FRESH = "50 hours"   # an alert re-seen by the last cycle (48 h) still describes the boards as they are


def auto_adopt(conn, only_task: str | None = None, only_role: str | None = None) -> list[dict]:
    """Unlocked favourites follow the best (owner, 2026-11-16: padlock of the library page). For each preference with
    locked = false, the model overtaking it in its category — the best challenger on the task's composite, or the
    tier the method designates for L1/L2/L3 — is adopted through `verdict` (the very path of the Telegram « Passer à … »
    button); its other proposals are closed. Locked preferences (the default) are untouched: their proposals go to
    Telegram and wait for the owner. Returns what changed, for the information message."""
    done = []
    from walter_router.serve.choose import routes_for
    for p in conn.execute("""select p.task, p.role, p.pinned_model_id, p.pinned_variant, t.label, t.interface, t.modes
                             from models.preferences p
                             join models.tasks t using (task) where not p.locked and p.pinned_model_id is not null
                             and (%s::text is null or p.task = %s) and (%s::text is null or p.role = %s)
                             order by p.task, p.role""", (only_task, only_task, only_role, only_role)).fetchall():
        current = f'{p["pinned_model_id"]}/{p["pinned_variant"]}' if p["pinned_variant"] else p["pinned_model_id"]
        if p["task"] == "general":
            pick = conn.execute(f"""select * from models.alerts where kind = 'tier' and task = 'general' and role = %s
                                    and status in ('open', 'notified', 'baseline') and subject <> %s
                                    and last_seen > now() - interval '{FRESH}' order by last_seen desc limit 1""",
                                (p["role"], current)).fetchone()
            others = "kind = 'tier' and task = 'general' and role = %s"
            args = (p["role"],)
        else:
            cands = conn.execute(f"""select * from models.alerts where kind = 'challenger' and task = %s and role = %s
                                     and status in ('open', 'notified', 'baseline') and subject <> %s
                                     and subject not like '%%:unmeasured' and evidence ? 'boards'
                                     and last_seen > now() - interval '{FRESH}'""",
                                 (p["task"], p["role"], p["pinned_model_id"])).fetchall()
            # only a model Walter can call today (2026-11-20: Arrow 2 Telos, no offer, was adopted for svg)
            # and only a comparison made against the model in use (2026-11-21: a 20/11 proposal « Astra beats
            # Sonnet 5.5 » switched medical from Fable 5.2, #1, to Astra, #3, after Fable had replaced Sonnet)
            cands = [a for a in cands if (a["evidence"] or {}).get("pinned") == p["pinned_model_id"]
                     and routes_for(conn, a["subject"], p["interface"], p["modes"] or None)["callable"]]
            pick = max(cands, key=lambda a: ((a["evidence"].get("composite") or {}).get("challenger") or 0), default=None)
            others = "kind in ('challenger', 'new_best') and task = %s and role = %s"
            args = (p["task"], p["role"])
        if not pick:
            continue
        note = f"automatique : modèle déverrouillé (cadenas ouvert), remplace {current}"
        verdict(conn, pick["alert_id"], "adopted", note, _resolved=True, by="auto")
        conn.execute(f"""update models.alerts set status = 'dismissed', verdict_note = %s
                         where {others} and status in ('open', 'notified') and alert_id <> %s""",
                     (f"auto: {pick['subject']} adopté (cadenas ouvert)", *args, pick["alert_id"]))
        done.append({"task": p["task"], "role": p["role"], "label": p["label"], "from": current, "to": pick["subject"],
                     "alert_id": pick["alert_id"]})
    return done


def set_lock(conn, task: str, role: str | None, locked: bool) -> dict:
    """Close or open the padlock of one active model. Opening a task the owner never declared first records the model
    in use as its favourite (pinned, so it is watched); opening a specialised favourite nobody watched (watch = none)
    starts watching its quality, since following the best needs a comparison. Opening also applies at once what the
    last cycle already knows (`auto_adopt` on that row)."""
    role = role or ("L1" if task == "general" else "default")
    row = conn.execute("select * from models.preferences where task = %s and role = %s", (task, role)).fetchone()
    if not conn.execute("select 1 from models.tasks where task = %s", (task,)).fetchone():
        raise KeyError(task)
    if row is None:
        if locked:
            return {"task": task, "role": role, "locked": True, "changed": []}   # nothing declared = already locked
        from walter_router.serve import choose
        d = choose.pick(conn, task, role=None if role == "default" else role)
        if not d.get("model_id"):
            raise ValueError(f"{task}: aucun modèle en place à suivre")
        pin = f'{d["model_id"]}/{d["variant"]}' if d.get("variant") else d["model_id"]
        choose.set_preference(conn, task, pin=pin, role=role, watch="quality",
                              note="Modèle en place gardé à l'ouverture du cadenas (suit le meilleur).")
    elif not locked and row["watch"] == "none" and task != "general":
        conn.execute("update models.preferences set watch = 'quality' where task = %s and role = %s", (task, role))
        challengers(conn, status_for_new="baseline", only_task=task, only_role=role)
    conn.execute("update models.preferences set locked = %s where task = %s and role = %s", (locked, task, role))
    return {"task": task, "role": role, "locked": locked,
            "changed": [] if locked else auto_adopt(conn, only_task=task, only_role=role)}


def verdict(conn, alert_id: int, decision: str, note: str | None = None, role: str | None = None,
            _resolved: bool = False, by: str = "owner") -> dict:
    """Record the owner's answer. 'adopted' on a challenger also pins the challenger as the new favourite.
    by = "auto": an open padlock adopted it, never written as the owner's choice (2026-11-21)."""
    who = "automatiquement (cadenas ouvert)" if by == "auto" else f"par {instance.owner()}"
    if decision not in ("adopted", "dismissed"):
        raise ValueError("decision must be adopted or dismissed")
    group = [] if _resolved else conn.execute("""select alert_id, role from models.alerts where ref = %s
                            and status = 'notified' and notified_at > now() - interval '30 days'""",
                                              (alert_id,)).fetchall()
    if group:  # The owner answers with the short number of the message (one number = one model, maybe several roles)
        if role:
            group = [g for g in group if g["role"] == role] or group
        if len(group) > 1:
            return {"ref": alert_id, "results": [verdict(conn, g["alert_id"], decision, note, _resolved=True)
                                                 for g in group]}
        alert_id = group[0]["alert_id"]
    a = conn.execute("update models.alerts set status = %s, verdict_note = %s where alert_id = %s returning *",
                     (decision, note, alert_id)).fetchone()
    if not a:
        raise KeyError(alert_id)
    if a["kind"] == "advice" and decision == "adopted":   # the advisor's proposal: its one action (2026-11-20)
        from walter_router.guardian import advice as advisor
        return {"alert_id": alert_id, "status": decision,
                **advisor.apply(conn, a["evidence"]["action"],
                                f"conseil du Router accepté par {instance.owner()} (alerte {alert_id})")}
    if a["kind"] == "plan_change" and decision == "adopted":
        from walter_router.plan import declared
        e = a["evidence"]
        why = f"mail {e.get('vendor')} du {e.get('mail_date')} (alerte {alert_id})"
        if e["action"] == "none":   # a notice (offer ending): nothing to apply
            return {"alert_id": alert_id, "status": decision}
        done = declared.retire(e["sub_id"], why, source="email") if e["action"] == "retire" else \
            declared.upsert(e["sub_id"], e.get("fields") or {}, why, source="email")
        return {"alert_id": alert_id, "status": decision, "plans": done}
    if a["kind"] == "new_best" and decision == "adopted":
        from walter_router.serve.choose import set_preference
        set_preference(conn, a["task"], pin=a["subject"], watch="quality",
                       note=f"Adopté {who} (alerte {alert_id}).")
        return {"alert_id": alert_id, "status": decision, "pinned": a["subject"]}
    if a["kind"] == "new_best" and decision == "dismissed":
        from walter_router.serve.choose import set_preference
        now = conn.execute("select pinned_model_id from models.preferences where task = %s and role = 'default'",
                           (a["task"],)).fetchone()
        if now and now["pinned_model_id"] and now["pinned_model_id"] != a["evidence"]["previous"]:
            # 2026-12-01: the task moved on since the proposal (padlock, another answer): « Vu » on an overtaken
            # proposal must not put the old model back
            return {"alert_id": alert_id, "status": decision, "pinned": now["pinned_model_id"], "overtaken": True}
        set_preference(conn, a["task"], pin=a["evidence"]["previous"], watch="quality",
                       note=f"{instance.owner()} garde {a['evidence']['previous']} (alerte {alert_id} ignorée).")
        return {"alert_id": alert_id, "status": decision, "pinned": a["evidence"]["previous"]}
    if decision == "adopted" and a["kind"] == "tier" and a["role"] == "orchestrator":
        return {"alert_id": alert_id, "status": decision, **adopt_orchestrator(conn, a["subject"])}
    if decision == "adopted" and a["kind"] == "tier":
        from walter_router.analysis import knowledge
        from walter_router.serve.choose import set_preference
        ev = a["evidence"] or {}
        note = f"Niveau {a['role']} adopté {who} (alerte {alert_id}), méthode des 3 niveaux."
        spent = ev.get("when_quota_spent")
        knowledge.set_level("general", a["role"], a["subject"], why=f"alerte {alert_id} adoptée",
                            description=f"{ev.get('name') or a['subject']} ({ev.get('score')} AA) — {note}",
                            when_quota_spent=spent,
                            # a model is never its own fallback: the declared one gives way to the quota substitute
                            **({"fallback": spent} if spent and knowledge.level_fallback("general", a["role"]) == a["subject"]
                               else {}))
        set_preference(conn, "general", pin=a["subject"], role=a["role"], watch="dominance", note=note)
        return {"alert_id": alert_id, "status": decision, "pinned": a["subject"]}
    if decision == "adopted" and a["kind"] == "challenger" and ("boards" in a["evidence"] or "challenger" in a["evidence"]):
        from walter_router.serve.choose import set_preference
        set_preference(conn, a["task"], pin=a["subject"], role=a["role"] or "default",
                       note=f"Adopté {who} (alerte {alert_id}). {note or ''}".strip())
    return {"alert_id": alert_id, "status": decision}
