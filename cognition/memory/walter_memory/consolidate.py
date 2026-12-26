"""Upkeep of what Memory consolidates (Memory V1 P1.2; the understandings themselves: understanding.py, 02/12/2026).

  invalidate     a view (understanding, episode, period) depending on an item is marked stale (evidence, backwards), with
                 every view that contains it
  expire         ends task-scoped rules whose work stopped
  related_views  the views closest to a message (local embedding): any reader mobilises any understanding directly
  universal      the owner's universal consignes reviewed at each new one: proposals; a durable rule is never closed by a model
  stock          the pre-V1 items typed a slice at a time
Modes ([consolidation] mode): "active" = g1 views are served; "shadow" = built, not served; "off" = nothing.
Privacy is enforced in the database (migration 029): the class of a view is the strictest of its evidence and a version is
never looser than its view.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from . import organic, privacy
from .db import connection

log = logging.getLogger("walter.consolidate")
TASK_TTL = timedelta(days=7)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def mode() -> str:
    m = organic.settings().get("consolidation", {}).get("mode", "shadow")
    return "active" if m == "apply" else m


def view_status() -> str:
    return "active" if mode() == "active" else "shadow"


def set_embedding(conn, key: str, text: str) -> None:
    """Local embedding of a view (its index + overview), for related_views(): no model call, nothing leaves the VM."""
    try:
        from .search import embed, vec
        conn.execute("update views.view set embedding = %s::vector where view_key = %s", (vec(embed([text[:2000]])[0]), key))
    except Exception as e:  # an embedding is an optimisation
        log.warning("view embedding failed for %s: %s", key, e)


def related_views(query: str, *, max_privacy: str = "cloud_allowed", limit: int = 6, min_sim: float = 0.3,
                  exclude_domains: tuple | list = ()) -> list[str]:
    """Index lines of the active V1 views (subjects, episodes, people, projects) closest to the query: pointers
    a model can open with memory_view(key, depth) — a short context that says where the details are."""
    from .search import embed, vec
    allowed = privacy.allowed_classes(max_privacy)
    qv = vec(embed([query[:2000]])[0])
    with connection() as conn:
        rows = conn.execute("""
            select v.view_key, v.kind, v.epistemic, v.last_at, x.content, x.stale_since,
                   1 - (v.embedding <=> %s::vector) as sim
            from views.view v join lateral (select content, stale_since from views.version where view_key = v.view_key
                                            and depth = 'index' order by version desc limit 1) x on true
            where v.generation = 'g1' and v.status = 'active' and v.privacy_class = any(%s) and v.embedding is not null
              and not (v.domain = any(%s))   -- 28/11: the caller's plan says the message is not about them
              and v.kind <> 'period'   -- 28/11: a day or week is reached by its date (context._periods), never by
                                       -- resemblance: « Journée … — 0 sessions » views filled unrelated contexts
              and case when %s then not exists (select 1 from views.view t where t.view_key = v.view_key || ':local')
                       else v.view_key not like '%%:local' end      -- each view once: its most complete readable projection
            order by v.embedding <=> %s::vector limit %s""",
                            (qv, allowed, list(exclude_domains), "local_only" in allowed, qv, limit * 3)).fetchall()
    out = []
    for r in rows:
        if r["sim"] is None or r["sim"] < min_sim:
            continue
        flag = " (à reconstruire)" if r["stale_since"] else ""
        out.append(f"- [{r['view_key']}] {r['content']}{flag}")
        if len(out) >= limit:
            break
    return out


def invalidate(item_ids: list[str]) -> int:
    """Mark stale the latest versions of the g1 views that depend on these items (evidence, backwards), and of every view that contains or indexes a stale view (episode → day → week → month)."""
    keys: set[str] = set()
    with connection() as conn:
        if item_ids:
            keys |= {r["view_key"] for r in conn.execute(
                "select distinct view_key from views.evidence where ref_kind = 'derived' and ref_id = any(%s)", (item_ids,))}
        frontier = set(keys)
        while frontier:    # parents: a day lists an episode, a week indexes its days, a month its weeks (P1.6)
            parents = {r["view_key"] for r in conn.execute(
                "select distinct view_key from views.evidence where ref_kind = 'view' and ref_id = any(%s)",
                (list(frontier),))} - keys
            keys |= parents
            frontier = parents
        if keys:
            # only the versions not stale yet: rewriting an already stale row changes nothing but moves it on disk,
            # and that churn was re-sent whole by the nightly offsite backup (2026-11-30)
            conn.execute("""update views.version v set stale_since = now()
                            where v.view_key = any(%s) and v.stale_since is null
                              and v.version = (select max(version) from views.version x
                                  where x.view_key = v.view_key and x.depth = v.depth)""", (list(keys),))
            from . import periods    # a stale period is due for its rebuild (event-driven, 2026-11-03)
            for k in keys:
                if k.startswith("period:"):
                    periods.mark_key(conn, k, reason="invalidated")
    return len(keys)


def expire(now: datetime | None = None) -> dict:
    """End task-scoped rules whose work stopped (no message in their thread for TASK_TTL), and mark the views that
    depended on them or on items that reached their valid_to stale."""
    now = now or _now()
    with connection() as conn:
        rows = conn.execute("""
            update core.derived_items d set valid_to = %s,
                   attributes = d.attributes || jsonb_build_object('expired_reason', 'travail terminé (fil inactif)')
            where d.generation = 'g1' and d.derived_by = 'l3.extract' and d.scope = 'task'
              and d.status in ('derived', 'verified') and d.valid_to is null
              and not exists (select 1 from core.events e where e.source = d.source_refs->>'source'
                              and e.thread_id = d.source_refs->>'thread' and e.occurred_at > %s::timestamptz
                              and e.occurred_at >= %s::timestamptz - interval '30 days')
            returning item_id::text""", (now, now - TASK_TTL, now)).fetchall()
        due = conn.execute("""select item_id::text from core.derived_items where generation = 'g1'
                              and valid_to <= %s::timestamptz and valid_to > %s::timestamptz - interval '1 day'""",
                           (now, now)).fetchall()
    ids = [r["item_id"] for r in rows] + [r["item_id"] for r in due]
    return {"expired_task_rules": len(rows), "views_invalidated": invalidate(ids) if ids else 0}


def tick() -> dict:
    """The owner's universal consignes at each new one; a slice of the pre-V1 stock."""
    if mode() == "off":
        return {}
    universal = None
    try:                    # owner 2026-11-26: the universal consignes, at each new one
        if _universal_due():
            universal = reconsolidate_universal()
    except Exception:
        log.exception("consolidate: universal consignes failed")
    stock = start_stock_typing()
    return {**({"stock_typing": stock} if stock else {}),
            **({"universal": {k: v for k, v in universal.items() if k != "proposals"}} if universal else {})}


# ───────────────────────────── the pre-V1 stock, typed a slice at a time ─────────────────────────────
# 28/11 (Monsieur): the old items without nature or portée are classified once, durably, here — never at read time.
# One slice (nature.retype(stock=True), same poste, definitions, door and reversible tag) every stock_every_s, in a
# background thread of this process: the pipeline loop never waits for it and no interaction depends on it.
# [consolidation] stock_typing = "active" | "paused" (rollback: "paused", then knowledge.revert("typage-g0-…")).
import threading

_stock_lock = threading.Lock()
_stock_last = 0.0


def start_stock_typing(*, now: float | None = None) -> dict | None:
    """Start one stock slice when it is due and none is running → {"started": n} or None."""
    global _stock_last
    import time
    cfg = organic.settings().get("consolidation", {})
    if cfg.get("stock_typing", "paused") != "active" or organic.stage("retype")["mode"] != "active":
        return None
    now = time.monotonic() if now is None else now
    if now - _stock_last < float(cfg.get("stock_every_s", 600)) or not _stock_lock.acquire(blocking=False):
        return None
    _stock_last = now
    n = int(cfg.get("stock_slice", 20))
    threading.Thread(target=_stock_slice, args=(n,), name="memory-stock-typing", daemon=True).start()
    return {"started": n}


def _stock_slice(n: int) -> None:
    try:
        from . import nature, quota
        q = quota.gate()                 # the extraction poste's real provider limit holds it too
        if not q["ok"]:
            log.info("stock typing waits: %s", q.get("reason"))
            return
        r = nature.retype(n, apply=True, stock=True)
        if r["items"] or r["refused"]:
            log.info("stock typing %s", {k: r[k] for k in ("tag", "typed", "unclear", "refused", "changed", "remaining")
                                         if k in r})
    except Exception:
        log.exception("stock typing failed (the next slice takes it up)")
    finally:
        _stock_lock.release()


DURABLE_RULES = ("constraint", "preference", "correction")



# ───────────────────────── the universal consignes (owner 2026-11-26) ─────────────────────────
# They belong to no subject, so the subject reconsolidation never saw them (0 ledger rows by 26/11): duplicates and
# rewordings piled up. Same mechanism, one more kind of proposal (a portée too broad) and the contradictions, which
# only the owner settles. [consolidation] universal: "propose" (default: every proposal recorded in the ledger,
# nothing applied) · "active" (the safe part applied as for subjects: strict duplicates merged, the newest kept with
# the others' provenance; a durable consigne is never closed nor narrowed by a model — those stay proposals, marked on
# the item) · "off".
UNIVERSAL_KEY = "g1:@consignes-universelles"
RECON_UNIVERSAL_PROMPT = """Voici les consignes UNIVERSELLES de Monsieur à Walter EN VIGUEUR (elles valent pour tous les messages,
toutes les conversations), de la plus ancienne à la plus récente.
Chaque ligne : identifiant, date, texte.

{items}

Repère ce qui est établi par les consignes elles-mêmes :
- "merge" : groupes d'identifiants qui disent la même chose (une reformulation, une répétition) ; le plus récent sera gardé ;
- "supersede" : une consigne plus récente qui en remplace ou corrige une plus ancienne (le même sujet, une règle changée) ;
- "reach" : une consigne qui n'est pas universelle : elle ne vaut que pour un outil, un projet, un domaine, une personne ou une
  situation précise ; donne la portée juste ("project", "domain", "person", "situation") et sur quoi elle porte ("on") ;
- "contradiction" : deux consignes qui demandent des choses incompatibles et qu'aucune date ne départage ; dis en quoi.
Ne regroupe pas deux consignes différentes ; une consigne plus précise qu'une autre n'est pas un doublon. Réponds en JSON :
{{"merge": [["id", "id"]], "supersede": [{{"old": "id", "new": "id", "why": "..."}}],
  "reach": [{{"id": "id", "reach": "situation", "on": "...", "why": "..."}}],
  "contradiction": [{{"ids": ["id", "id"], "why": "..."}}]}}"""


def universal_mode() -> str:
    from . import organic
    return (organic.settings().get("consolidation") or {}).get("universal", "propose")


def _universal_items(conn) -> list[dict]:
    from . import working
    ids = working._applicable_rules("", audience="cloud_model", budget=10 ** 6, exclude=set(), limit=10 ** 4)["consignes"]
    if not ids:
        return []
    return conn.execute("""
        select item_id::text as id, kind, content, stage, scope, epistemic, valid_from, created_at, privacy_class,
               attributes->'replacement_refused' as refused
        from core.derived_items where item_id = any(%s::uuid[]) and status in ('derived','verified')
          and privacy_class = 'cloud_allowed' order by coalesce(valid_from, created_at)""", (ids,)).fetchall()


def _universal_due() -> bool:
    """At each new universal consigne (or changed one): the last review is older than the newest of them."""
    if universal_mode() == "off":
        return False
    with connection() as conn:
        last = conn.execute("select max(at) at from views.ledger where view_key = %s and action like 'reconsolidate.%%'",
                            (UNIVERSAL_KEY,)).fetchone()["at"]
        if last is None:
            return True
        if last > _now() - timedelta(hours=1):
            return False
        newest = max((i["created_at"] for i in _universal_items(conn)), default=None)
    return newest is not None and newest > last


def reconsolidate_universal(*, chat=None, apply: bool | None = None) -> dict:
    """One Router call over the universal consignes in force. Proposals validated (ids exist, the replacing consigne is
    newer and stated by the owner, a known portée) and recorded in the ledger under UNIVERSAL_KEY; with apply (mode
    "active") only the safe part is applied (_safe), the rest is marked on the items for the owner to settle."""
    from . import llm, nature, organic, processing
    if organic.paused("reconsolidation_universal") or universal_mode() == "off":   # its own switch ([stages])
        return {"skipped": "off or paused"}
    chat = chat or llm.chat
    apply = (universal_mode() == "active") if apply is None else apply
    with connection() as conn:
        items = _universal_items(conn)
    if len(items) < 2:
        return {"skipped": "too few items"}
    short = {i["id"][:8]: i for i in items}
    text = "\n".join(f"{k} | {(i['valid_from'] or i['created_at']):%d/%m/%Y} | {' '.join(i['content'].split())}"
                     for k, i in short.items())
    poste = organic.settings().get("consolidation", {}).get("poste", "general/L3")   # a Router tier, never a model
    prompt = RECON_UNIVERSAL_PROMPT.format(items=text)

    def call():
        # 16 000: the L3 route reasons at length before answering; at 4 000 its answer came back empty (26/11)
        res = chat([{"role": "user", "content": prompt}], poste=poste, processor="consolidate.reconsolidate_universal",
                   processor_version="2", privacy_class="cloud_allowed", budget="recurring",
                   purpose="reconsolidate universal consignes", response_format={"type": "json_object"},
                   max_tokens=16000, timeout=600)
        c = (res["content"] or "").strip()
        if "{" not in c:           # an empty answer is a failure, never « nothing to propose » (it would be memoised)
            raise RuntimeError(f"reconsolidate_universal: no JSON in the answer of {res.get('model')}")
        return (json.loads(c[c.find("{"):c.rfind("}") + 1] or "{}"), res.get("model")), res.get("model")

    (data, model), _reused = processing.decide_once("consolidate.reconsolidate_universal", "2",
                                                    {"prompt": prompt, "poste": poste}, call, privacy_class="cloud_allowed",
                                                    refs=[i["id"] for i in items], input_key=UNIVERSAL_KEY)
    when = lambda i: i["valid_from"] or i["created_at"]  # noqa: E731
    ok = {"merge": [], "supersede": [], "expire": [], "reach": [], "contradiction": []}
    for group in data.get("merge") or []:
        g = [short[x] for x in group if isinstance(x, str) and x in short]
        if len(g) >= 2:
            ok["merge"].append([i["id"] for i in sorted(g, key=when)])
    for s in data.get("supersede") or []:
        old, new = short.get(str(s.get("old"))), short.get(str(s.get("new")))
        if old and new and old is not new and when(new) >= when(old) and (new["epistemic"] or "stated_owner") == "stated_owner":
            if any(isinstance(r, dict) and r.get("by") == new["id"] for r in old.get("refused") or []):
                continue                 # the owner refused this very replacement (owner_universal): never proposed again
            ok["supersede"].append({"old": old["id"], "new": new["id"], "why": str(s.get("why", ""))[:300]})
    for r in data.get("reach") or []:
        it = short.get(str(r.get("id")))
        if it and r.get("reach") in nature.REACHES and r.get("reach") not in ("universal", "task"):
            ok["reach"].append({"id": it["id"], "reach": r["reach"], "on": str(r.get("on") or "")[:120],
                                "why": str(r.get("why", ""))[:300]})
    for c in data.get("contradiction") or []:
        ids = [short[x]["id"] for x in c.get("ids") or [] if isinstance(x, str) and x in short]
        if len(ids) >= 2:
            ok["contradiction"].append({"ids": ids, "why": str(c.get("why", ""))[:300]})
    held = {"merge": [], "supersede": []}
    if apply:
        safe, held = _safe({"merge": ok["merge"], "supersede": ok["supersede"], "expire": []},
                           {i["id"]: i for i in items})
    with connection() as conn:
        conn.execute("insert into views.ledger (view_key, action, detail) values (%s, %s, %s)",
                     (UNIVERSAL_KEY, "reconsolidate.applied" if apply else "reconsolidate.proposed",
                      json.dumps({**ok, "withheld": held, "items": len(items), "model": model})))
        if apply:
            for group in safe["merge"]:
                for old in group[:-1]:
                    _supersede(conn, old, group[-1], "merged")
            for s in held["supersede"] + safe["supersede"]:   # a durable consigne is never closed by a model
                conn.execute("""update core.derived_items set attributes = attributes || jsonb_build_object(
                                  'replacement_proposed', jsonb_build_object('by', %s::text, 'why', %s::text, 'at', now()))
                                where item_id = %s and status in ('derived','verified')""", (s["new"], s["why"], s["old"]))
            for r in ok["reach"]:                              # nor narrowed: the owner confirms the portée
                conn.execute("""update core.derived_items set attributes = attributes || jsonb_build_object(
                                  'reach_proposed', jsonb_build_object('reach', %s::text, 'on', %s::text, 'why', %s::text,
                                  'at', now())) where item_id = %s and status in ('derived','verified')""",
                             (r["reach"], r["on"], r["why"], r["id"]))
    return {"proposals": ok, "withheld": held, "applied": apply, "items": len(items), "model": model}

def owner_universal(decisions: dict, *, evidence: list[str], decided_by: str, tag: str, apply: bool = False) -> dict:
    """The owner's decision on the reconsolidation of the universal consignes (owner 2026-11-26: « Conserve toutes les
    sources, les nuances pertinentes et l'historique des consignes consolidées »), through the knowledge gate (one
    transaction, every change in core.derived_changes under `tag`: knowledge.revert(tag) undoes it).
      keep  [{"keep": id, "drop": [ids], "how": "merged"|"replaced", "content"?: str, "reach"?: str, "reach_on"?: str,
              "why": str}]: each dropped consigne ends (superseded_by the kept one, link « supersedes »); the kept one
              gains their sources and the owner's message (evidence), and lists them in attributes.consolidated_from
              (id, date, text: the nuances stay readable); a new text or portée is the owner's, its former value stays
              in the change's « before ».
      refuse [{"old": id, "new": id, "why": str}]: the replacement is refused; marked on the old consigne
              (attributes.replacement_refused) so reconsolidate_universal never proposes it again.
    Dry run unless apply."""
    from . import nature, search
    from .knowledge import Gate
    keep, refuse = decisions.get("keep") or [], decisions.get("refuse") or []
    ids = sorted({x for k in keep for x in [k["keep"], *k["drop"]]} | {x for r in refuse for x in (r["old"], r["new"])})
    out = {"keep": len(keep), "dropped": sum(len(k["drop"]) for k in keep), "refused": len(refuse), "applied": apply,
           "tag": tag}
    with connection() as conn:
        rows = {r["id"]: r for r in conn.execute(
            """select item_id::text as id, content, status, attributes, source_event_ids, valid_from, created_at
               from core.derived_items where item_id = any(%s::uuid[])""", (ids,)).fetchall()}
        missing = [i for i in ids if i not in rows or rows[i]["status"] not in ("derived", "verified")]
        if missing:
            return {**out, "error": "not in force", "ids": missing}
        for k in keep:
            if k.get("reach") and k["reach"] not in nature.REACHES:
                return {**out, "error": "unknown reach", "reach": k["reach"]}
        if not apply:
            return out
        gate = Gate(conn, generation="g1", tag=tag, segment=None)
        at = _now().isoformat()
        for k in keep:
            kept = rows[k["keep"]]
            attrs = dict(kept["attributes"] or {})
            attrs["consolidated_from"] = [*(attrs.get("consolidated_from") or []), *[
                {"id": d, "how": k.get("how", "merged"), "date": f"{(rows[d]['valid_from'] or rows[d]['created_at']):%Y-%m-%d}",
                 "text": rows[d]["content"]} for d in k["drop"]]]
            attrs["consolidation"] = {"by": decided_by, "at": at, "why": k.get("why", "")[:300]}
            if k.get("reach"):
                attrs["reach"] = k["reach"]
                if k.get("reach_on"):
                    attrs["reach_on"] = k["reach_on"][:120]
                else:
                    attrs.pop("reach_on", None)
                attrs["reach_changed_at"] = at
            fields = {"attributes": attrs}
            if k.get("content"):
                fields["content"] = k["content"]
            srcs = sorted({str(e) for d in k["drop"] for e in rows[d]["source_event_ids"] or []}
                          - {str(e) for e in kept["source_event_ids"] or []})
            gate.change(k["keep"], fields, op="reconcile", key=f"{tag}:keep:{k['keep']}", verdict="enriches",
                        decided_by=decided_by, evidence=[*srcs, *evidence], reason=k.get("why"))
            for d in k["drop"]:
                da = {**(rows[d]["attributes"] or {}), "superseded_by": k["keep"], "how": k.get("how", "merged")}
                gate.change(d, {"status": "superseded", "valid_to": _now(), "attributes": da}, op="supersede",
                            key=f"{tag}:drop:{d}", verdict="replaces", decided_by=decided_by,
                            links=[(k["keep"], d, "supersedes")], reason=k.get("why"))
        for r in refuse:
            ra = dict(rows[r["old"]]["attributes"] or {})
            ra["replacement_refused"] = [*(ra.get("replacement_refused") or []),
                                         {"by": r["new"], "why": r.get("why", "")[:300], "at": at, "decided_by": decided_by}]
            gate.change(r["old"], {"attributes": ra}, op="attribute", key=f"{tag}:refuse:{r['old']}:{r['new']}",
                        verdict=None, decided_by=decided_by, reason=r.get("why"))
        conn.execute("insert into views.ledger (view_key, action, detail) values (%s, %s, %s)",
                     (UNIVERSAL_KEY, "reconsolidate.owner_applied",
                      json.dumps({"decisions": decisions, "tag": tag, "decided_by": decided_by, "evidence": evidence},
                                 ensure_ascii=False)))
        changed = sorted(set(gate.changed))
    try:
        search.reindex_derived(changed)
    except Exception as e:  # noqa: BLE001
        log.warning("reindex after owner_universal failed: %s", e)
    return {**out, "changed": len(changed)}


def _safe(ok: dict, by_id: dict) -> tuple[dict, dict]:
    """What may be applied without the owner: merges of strict duplicates only (same kind and scope, close meaning,
    mostly the same words, the same numbers — working._same), replacements that do not close a durable rule, and the
    already-guarded expirations of task items. The rest is withheld (kept in the ledger as proposals)."""
    from .working import _same
    applied, held = {"merge": [], "supersede": [], "expire": ok["expire"]}, {"merge": [], "supersede": []}
    try:
        from .search import embed
    except Exception:
        embed = None
    for group in ok["merge"]:
        keep = by_id[group[-1]]
        same = [group[-1]]
        for old in group[:-1]:
            o = by_id[old]
            cos = 0.0
            if embed is not None:
                v = embed([o["content"][:400], keep["content"][:400]])
                cos = float(v[0] @ v[1])
            if o["scope"] == keep["scope"] and _same(o["content"], keep["content"], cos):
                same.insert(0, old)
            else:
                held["merge"].append([old, group[-1]])
        if len(same) >= 2:
            applied["merge"].append(same)
    for sp in ok["supersede"]:
        old = by_id[sp["old"]]
        if old["kind"] in DURABLE_RULES and (old["scope"] or "durable") != "task":
            held["supersede"].append(sp)
        else:
            applied["supersede"].append(sp)
    return applied, held


def _supersede(conn, old: str, new: str, how: str) -> None:
    conn.execute("""update core.derived_items set status = 'superseded', valid_to = now(),
                      attributes = attributes || jsonb_build_object('superseded_by', %s::text, 'how', %s::text)
                    where item_id = %s and status in ('derived','verified')""", (new, how, old))
    conn.execute("""update core.derived_items n set lineage_id = o.lineage_id from core.derived_items o
                    where n.item_id = %s and o.item_id = %s and o.lineage_id is not null""", (new, old))
    conn.execute("""insert into core.provenance (target_table, target_id, source_type, source_id, role)
                    values ('derived_items', %s, 'derived', %s, 'supersedes') on conflict do nothing""", (new, old))
