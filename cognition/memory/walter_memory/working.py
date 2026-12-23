"""Working memory of a conversation (Memory V1 P1.1): what a model must not lose, rebuilt from Memory at any moment.

The state of a thread is a projection, never a second store, so it survives a context compression and is the same
from any runtime:
  - interpreted: the current V1 knowledge (g1, extract2) of the thread and of the threads attached to the same subject
    (another runtime working on the same thing): objective, constraints, preferences, decisions, open commitments,
    corrections;
  - pending: every owner message not interpreted yet, VERBATIM (uncovered by extract2, or covered without
    interpretation: local_only for a local audience, failed) — nothing the owner said waits silently for a model;
  - plan: the agent's own plan, read without a model from its plan tool calls in walter_logs;
  - question: the agent's last message when it ends on a question;
  - objectives (A3, socle 2026-11-11): the owner's objectives this session works on, READ from the Run Plane
    (runs.tasks kind objective) — never copied here. They reconcile the projection: while an objective is open the
    SessionState objective is its goal; once every objective of the session is closed (done / failed / cancelled),
    task-scoped goals and commitments stated before that close are no longer shown as still under way. The Context
    `tasks` layer renders them; render() does not repeat them.
Deterministic and model-free (a few SQL queries). Audience rules as everywhere: a cloud audience only gets
cloud_allowed evidence; the state's class is the strictest of what it contains.

  state(source, thread_id, audience="cloud_model", at=None, subject=True) -> dict
  render(state) -> str            the block Context injects (layer 2, SessionState)
  session_state(st) -> dict       the walter-context SessionState v1 fields (+ pending, question)
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from . import privacy
from .db import connection

KINDS = ("goal", "constraint", "preference", "decision", "commitment", "correction", "fact")
TITLES = {"goal": "Objectif", "constraint": "Contraintes en vigueur", "preference": "Préférences",
          "decision": "Décisions", "commitment": "Engagements ouverts", "correction": "Corrections",
          "fact": "Faits récents"}
# Rules and aims stay whole (they are what a model must not lose); decisions and commitments keep the most recent.
PER_KIND = {"goal": 40, "constraint": 60, "preference": 40, "correction": 40, "decision": 25, "commitment": 15,
            "fact": 10}
PENDING_MAX, PENDING_CHARS = 12, 2000
RECENT_UNCITED = timedelta(hours=24)  # an owner message read by extraction but cited by no knowledge stays verbatim 24 h
ACK = re.compile(r"(?i)^\s*(ok+|merci|ok merci|top|parfait|super|nickel|cool)[\s!.,]*$")   # never "oui"/"vas-y": approvals
SUBJECT_WINDOW = timedelta(days=14)
PLAN_TOOLS = ("mcp__ccd_turn__update_plan", "TodoWrite", "update_plan")


SUBJECT_GUESS, GUESS_MARGIN = 0.5, 0.1   # a new session's first message: its subject by local similarity, only if clear


def _guess_subject(conn, message: str, at) -> dict | None:
    """The project a new session's first message most likely continues (another runtime picking up the work): the
    only one it names, else the closest understanding by local embedding, clearly closer than the next. No model call."""
    from . import entities, views
    from .search import embed
    named = [x["entity_id"] for x in entities.anchors(message) if x["type"] == "project"]
    if len(named) == 1:
        e = conn.execute("""select canonical_name from core.entities where entity_id = %s
                              and coalesce(attributes->>'kind', '') <> 'umbrella'""", (named[0],)).fetchone()
        if e:
            return {"key": f"subject:{named[0]}", "title": e["canonical_name"], "similarity": 1.0}
    rows = views.candidates(conn, message, at or datetime.now(timezone.utc), embed)
    if not rows or rows[0]["sim"] < SUBJECT_GUESS or (len(rows) > 1 and rows[0]["sim"] - rows[1]["sim"] < GUESS_MARGIN):
        return None
    return {"key": rows[0]["view_key"], "title": rows[0]["title"], "similarity": round(float(rows[0]["sim"]), 3)}


def _threads(conn, source: str, thread_id: str, subject: bool, message: str = "", at=None,
             guess: dict | None = None) -> list[tuple[str, str]]:
    """This thread, plus the other conversations about the same project lately (the project its own knowledge is mostly
    about, or — a session that taught nothing yet — the one its message most likely continues: `guess` receives it)."""
    out = [(source, thread_id)]
    if not subject:
        return out
    from . import entities
    own = entities.about_thread(conn, source, thread_id)
    eid = own["id"] if own else None
    if not own and message.strip():
        g = _guess_subject(conn, message, at)
        if g:
            if guess is not None:
                guess.update(g)
            eid = g["key"].partition(":")[2]
    if eid:
        out += entities.threads_about(conn, eid, SUBJECT_WINDOW)
    return list(dict.fromkeys(out))


def _interpreted(conn, threads, allowed, at):
    rows = conn.execute("""
        select item_id::text, kind, content, attributes, created_at, valid_from, privacy_class, lineage_id::text,
               coalesce(stage, attributes->>'state') as stage, scope,
               coalesce(epistemic, case attributes->>'epistemic' when 'owner_stated' then 'stated_owner'
                                   else attributes->>'epistemic' end) as epistemic,
               source_refs->>'thread' as thread, source_refs->>'source' as source
        from core.derived_items
        where derived_by = 'l3.extract' and generation = 'g1' and kind = any(%s)
          and status in ('derived', 'verified') and privacy_class = any(%s)
          and (valid_to is null or valid_to > coalesce(%s::timestamptz, now()))
          and ((source_refs->>'source', source_refs->>'thread') in (select * from unnest(%s::text[], %s::text[]))
               or coalesce(attributes->'threads', '[]'::jsonb) ?| %s::text[])
          and (%s::timestamptz is null or created_at <= %s::timestamptz)
        order by created_at""",
                        (list(KINDS), allowed, at, [s for s, _ in threads], [t for _, t in threads],
                         [f"{s}/{t}" for s, t in threads], at, at)).fetchall()
    out = {k: [] for k in KINDS}
    from . import nature
    typed = nature.restitution_on()     # M3: filed by nature once known (an opinion is not a rule of the thread)
    for r in rows:
        if r["stage"] in ("abandoned", "done", "cancelled"):
            continue
        kind = nature.reader_kind(r["kind"], r["attributes"]) if typed else r["kind"]
        text = nature.reader_text(r["content"], r["attributes"]) if typed else r["content"]
        out[kind].append({"id": r["item_id"], "text": text, "state": r["stage"], "stage": r["stage"],
                               "scope": r["scope"], "epistemic": r["epistemic"], "lineage": r["lineage_id"],
                               "replaced": ((r["attributes"] or {}).get("replacement_proposed") or {}).get("by"),
                               "at": r["valid_from"] or r["created_at"],
                               "privacy_class": r["privacy_class"], "thread": r["thread"]})
    return {k: v[-PER_KIND[k]:] for k, v in out.items()}


def _pending(conn, threads, allowed, at):
    """Owner messages not interpreted yet, verbatim. In a replay (`at`), coverage written after `at` does not count."""
    from .extract2 import MESSAGE_TYPES, PROCESSOR, RUNTIME_NOTES, _noise
    from .views import INJECTED
    v1 = conn.execute("select (value->>'at')::timestamptz as at from extraction.state where key = 'v1_start'").fetchone()
    rows = []
    for source, thread in threads:      # one indexed scan per thread (core.events (source, thread_id, occurred_at))
        start = conn.execute("""select from_at from extraction.threads where processor = %s and source = %s
                                and thread_id = %s""", (PROCESSOR, source, thread)).fetchone()
        since = (start and start["from_at"]) or (v1 and v1["at"])
        rows += conn.execute("""
            select e.event_id::text, e.event_type, e.occurred_at, e.content, e.privacy_class, e.thread_id, e.source,
                   e.payload->>'model' as model, e.payload->>'cwd' as cwd
            from core.events e
            where e.source = %s and e.thread_id = %s and e.event_type = 'message.sent' and e.privacy_class = any(%s)
              and (%s::timestamptz is null or e.ingested_at >= %s::timestamptz)
              and (%s::timestamptz is null or e.ingested_at <= %s::timestamptz)
              and e.occurred_at >= coalesce(%s::timestamptz, now()) - interval '30 days'   -- partition pruning
              and not exists (select 1 from core.derived_items d          -- interpreted = cited by some V1 knowledge
                              where d.generation = 'g1' and d.derived_by = %s and d.kind <> 'summary'
                                and d.source_event_ids @> array[e.event_id]
                                and (%s::timestamptz is null or d.created_at <= %s::timestamptz))
              and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                              and r.payload->>'target_event_id' = e.event_id::text)
            order by e.occurred_at desc limit 60""",
                             (source, thread, allowed, since, since, at, at, since, PROCESSOR, at, at)).fetchall()
        read = {r["event_id"] for r in conn.execute("""
            select c.event_id::text from extraction.covered c join extraction.segments s on s.segment_id = c.segment_id
            where c.processor = %s and c.event_id = any(%s::uuid[]) and s.status in ('extracted', 'empty')
              and (%s::timestamptz is null or s.created_at <= %s::timestamptz)""",
                                                          (PROCESSOR, [r["event_id"] for r in rows], at, at))}
        # answered (28/11): an agent's reply came after it in the thread — it was handled in the conversation, even if
        # memory has not interpreted it yet (it was shown as a consigne still to respect, after the agent had done it)
        reply = conn.execute("""select max(occurred_at) at from core.events where source = %s and thread_id = %s
                                and event_type = 'message.received'
                                and (%s::timestamptz is null or ingested_at <= %s::timestamptz)""",
                             (source, thread, at, at)).fetchone()["at"] if rows else None
        for r in rows:
            r["read"] = r["event_id"] in read
            r["answered"] = bool(reply and reply > r["occurred_at"])
    rows.sort(key=lambda r: r["occurred_at"], reverse=True)
    out = []
    now = at or datetime.now(timezone.utc)
    for r in rows:
        if _noise(r):
            continue
        text = RUNTIME_NOTES.sub("", INJECTED.sub("", r["content"] or "")).strip()
        if not text or (r["read"] and ACK.match(text)):
            continue                      # read, nothing in it ("ok merci")
        if r["read"] and now - r["occurred_at"] > RECENT_UNCITED:
            continue                      # read long ago and cited by nothing: still in memory (events, search)
        cut = len(text) > PENDING_CHARS
        out.append({"event_id": r["event_id"], "at": r["occurred_at"], "source": r["source"], "thread": r["thread_id"],
                    "privacy_class": r["privacy_class"], "read": r["read"], "answered": r["answered"],
                    "text": text[:PENDING_CHARS] + (f" […] (texte intégral : événement {r['event_id']})" if cut else "")})
        if len(out) >= PENDING_MAX:
            break
    return out[::-1]


def _plan(conn, threads, at):
    """The agent's current plan from its plan tool calls (claude_code update_plan / TodoWrite), no model."""
    sess = [r["session_id"] for r in conn.execute(
        "select session_id from walter_logs.sessions where native_id = any(%s)", ([t for _, t in threads],))]
    if not sess:
        return None
    rows = conn.execute("""
        select tool, text, occurred_at from walter_logs.events
        where session_id = any(%s) and type = 'tool/call' and tool = any(%s)
          and (%s::timestamptz is null or occurred_at <= %s::timestamptz)
        order by occurred_at desc limit 40""", (sess, list(PLAN_TOOLS), at, at)).fetchall()
    ops = []
    for r in rows:
        try:
            args = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        ops.append(args)
        if "items" in args or "todos" in args or "plan" in args:
            break
    if not ops or not any(k in ops[-1] for k in ("items", "todos", "plan")):
        return None
    base = ops[-1]
    items = [{"content": i.get("content") or i.get("step") or "", "status": i.get("status", "pending")}
             for i in (base.get("items") or base.get("todos") or base.get("plan") or []) if isinstance(i, dict)]
    for op in reversed(ops[:-1]):          # later updates, oldest first
        cur = next((k for k, i in enumerate(items) if i["status"] == "in_progress"), None)
        if op.get("advance") and cur is not None:
            items[cur]["status"] = "completed"
            nxt = next((k for k in range(cur + 1, len(items)) if items[k]["status"] == "pending"), None)
            if nxt is not None:
                items[nxt]["status"] = "in_progress"
        for d in op.get("done") or []:
            if isinstance(d, int) and 1 <= d <= len(items):
                items[d - 1]["status"] = "completed"
        if isinstance(op.get("start"), int) and 1 <= op["start"] <= len(items):
            for i in items:
                if i["status"] == "in_progress":
                    i["status"] = "pending" if i is not items[op["start"] - 1] else i["status"]
            items[op["start"] - 1]["status"] = "in_progress"
    return items


def _last_owner(source: str, thread_id: str, allowed, at) -> dict | None:
    """The owner's latest message in this thread, verbatim (capped), whatever its interpretation state."""
    from .extract2 import RUNTIME_NOTES, _noise
    from .views import INJECTED
    with connection() as conn:
        rows = conn.execute("""select event_id::text, event_type, occurred_at, content, privacy_class, thread_id, source,
                                      payload->>'model' as model, payload->>'cwd' as cwd
                               from core.events where source = %s and thread_id = %s and event_type = 'message.sent'
                                 and privacy_class = any(%s) and (%s::timestamptz is null or ingested_at <= %s::timestamptz)
                                 and occurred_at >= coalesce(%s::timestamptz, now()) - interval '30 days'
                               order by occurred_at desc limit 5""", (source, thread_id, allowed, at, at, at)).fetchall()
    for r in rows:
        if _noise(r):
            continue
        text = RUNTIME_NOTES.sub("", INJECTED.sub("", r["content"] or "")).strip()
        if text:
            return {"event_id": r["event_id"], "at": r["occurred_at"], "source": r["source"], "thread": r["thread_id"],
                    "privacy_class": r["privacy_class"],
                    "text": text[:600] + (f" […] (texte intégral : événement {r['event_id']})" if len(text) > 600 else "")}
    return None


CONVERSATION_TURNS = 3
CONVERSATION_GAP = timedelta(hours=2)


def conversation(source: str, thread_id: str, *, audience: str = "cloud_model", message: str = "",
                 at: datetime | None = None) -> list[str]:
    """The owner's previous messages of the conversation in progress, newest first (28/11, Monsieur: the portée of a
    consigne can come from the conversation, not only from its last message): this thread only — never the other
    threads of its subject (conversational continuity is not a subject attachment) —, at most CONVERSATION_TURNS, each
    within CONVERSATION_GAP of the next one (a pause ends the conversation), the current message left out. The caller
    asks only when the message carries on the exchange (Context: the preflight's continues())."""
    from .extract2 import RUNTIME_NOTES, _noise
    from .views import INJECTED
    allowed = privacy.allowed_classes("local_only" if audience == "owner_local" else "cloud_allowed")
    with connection() as conn:
        rows = conn.execute("""select event_id::text, event_type, occurred_at, content, privacy_class, source, thread_id,
                                      payload->>'model' as model, payload->>'cwd' as cwd
                               from core.events where source = %s and thread_id = %s and event_type = 'message.sent'
                                 and privacy_class = any(%s) and occurred_at <= coalesce(%s::timestamptz, now())
                                 and occurred_at >= coalesce(%s::timestamptz, now()) - interval '1 day'
                               order by occurred_at desc limit 12""", (source, thread_id, allowed, at, at)).fetchall()
    now_ = at or datetime.now(timezone.utc)
    cur = " ".join((message or "").split())[:300]
    out, last = [], now_
    for r in rows:
        if _noise(r):
            continue
        if last - r["occurred_at"] > CONVERSATION_GAP:
            break
        last = r["occurred_at"]
        text = RUNTIME_NOTES.sub("", INJECTED.sub("", r["content"] or "")).strip()
        if not text or (cur and " ".join(text.split())[:300] == cur):
            continue
        out.append(text[:1500])
        if len(out) >= CONVERSATION_TURNS:
            break
    return out


class Scope:
    """What the message — and the conversation it carries on — is about, for the portée rule (nature.applicable),
    model-free: the projects Memory's catalogue finds (the message's own first; the conversation's only when the
    message names none, so a message that names another project switches to it), the words named, and the local
    closeness of each limited portée's own words to the message or to the conversation (the closer one)."""

    def __init__(self, query: str, conversation: list[str] | tuple = (), *, conn=None):
        self.query, self.conversation = query or "", [c for c in conversation or () if c and c.strip()]
        self.text = "\n".join([self.query, *self.conversation]) if self.conversation else self.query
        self._sims: dict[str, float] = {}
        self.projects: list[str] = []
        self.project_text = self.text          # where a project's name is looked for
        if not self.query.strip() and not self.conversation:
            return
        try:
            from .projection import find_projects
            own = find_projects(self.query, conn) if self.query.strip() else []
            if own:                            # the message names its project: the conversation's no longer count
                self.project_text = self.query
            else:
                for c in self.conversation:
                    own = find_projects(c, conn)
                    if own:
                        break
            self.projects = own
        except Exception:  # noqa: BLE001
            self.projects = []

    def measure(self, ons) -> None:
        from . import nature
        from .search import embed
        ons = sorted({(o or "").strip() for o in ons if (o or "").strip()} - set(self._sims))
        if not ons or not self.text.strip():
            return
        try:
            texts = [t for t in (self.query[:2000], " ".join(self.conversation)[:2000]) if t.strip()]
            q = embed(texts)
            m = embed([nature.scope_words(o) for o in ons]) @ q.T
            self._sims.update(zip(ons, m.max(axis=1).tolist()))
        except Exception:  # noqa: BLE001 — no closeness: only the names count
            pass

    def sim(self, on: str | None) -> float | None:
        return self._sims.get((on or "").strip())

    def applies(self, item: dict, *, sim: float | None = None) -> bool:
        from . import nature
        text = self.project_text if item.get("reach") == "project" else self.text
        return nature.applicable(item, text, sim=sim, threshold=RULE_SIM, projects=self.projects,
                                 scope_sim=self.sim(item.get("reach_on")))


_STOPPED_CACHE: dict[str, tuple[float, dict | None]] = {}
_STOPPED_TTL_S = 120.0
_RULES_CACHE: dict[tuple, tuple[float, list[dict], Any]] = {}
_RULES_TTL_S = 60.0
_RULES_LOCK = threading.Lock()


def invalidate_rules() -> None:
    with _RULES_LOCK:
        _RULES_CACHE.clear()


def stopped_project(on: str | None, cat: dict | None = None, *, conn=None) -> tuple[dict | None, dict | None]:
    """(lifecycle, catalogue) of the project a limited statement belongs to when memory says it is stopped
    (projection.lifecycle), else (None, catalogue). Memoised per key (TTL 120 s) so 400+ rules sharing a handful
    of projects never trigger 400+ redundant SQL queries per turn."""
    if not on:
        return None, cat
    key = on.strip().lower()
    now = time.monotonic()
    hit = _STOPPED_CACHE.get(key)
    if hit is not None and now - hit[0] < _STOPPED_TTL_S:
        return hit[1], cat
    try:
        from .projection import catalog, lifecycle
        if conn is not None:
            cat = cat if cat is not None else catalog(conn)
            life = lifecycle(on, conn=conn, cat=cat)
        else:
            with connection() as c:
                cat = cat if cat is not None else catalog(c)
                life = lifecycle(on, conn=c, cat=cat)
    except Exception:  # noqa: BLE001 — no lifecycle known: the statement keeps applying
        return None, cat
    res = life if life and life["status"] == "arrêté" else None
    _STOPPED_CACHE[key] = (now, res)
    if len(_STOPPED_CACHE) > 1000:
        cutoff = now - _STOPPED_TTL_S
        for k in [k for k, (t, _) in _STOPPED_CACHE.items() if t < cutoff]:
            _STOPPED_CACHE.pop(k, None)
    return res, cat


def out_of_scope(ids: list[str], query: str, conversation: list[str] | tuple = ()) -> dict[str, str]:
    """Knowledge lines a reader drops (28/11, Monsieur): a consigne or a preference — of any generation, the pre-V1
    stock once typed included — whose portée is limited to a project, domain, person or situation the message and its
    conversation are not about, or to the task of its own thread, or to a project memory says is stopped. Facts,
    decisions, opinions and goals are not filtered here: the historical knowledge a request is about stays reachable.
    → {item_id: reason}."""
    if not ids:
        return {}
    with connection() as conn:
        rows = conn.execute("""select item_id::text id, attributes->>'act' act, attributes->>'reach' reach,
                                      attributes->>'reach_on' reach_on
                               from core.derived_items where item_id = any(%s::uuid[])
                                 and attributes->>'act' in ('instruction', 'preference')
                                 and coalesce(attributes->>'reach', 'universal') <> 'universal'""",
                            (list(ids),)).fetchall()
    if not rows:
        return {}
    scope = Scope(query, conversation)
    scope.measure(r["reach_on"] for r in rows if r["reach"] in ("domain", "situation"))
    out, cat = {}, None
    for r in rows:
        if r["reach"] == "task":
            out[r["id"]] = "task"
        elif not scope.applies({"reach": r["reach"], "reach_on": r["reach_on"]}):
            out[r["id"]] = "scope"
        else:
            life, cat = stopped_project(r["reach_on"], cat)
            if life:
                out[r["id"]] = "suspended"
    return out


def _question(conn, threads, allowed, at):
    r = conn.execute("""
        select content, occurred_at from core.events
        where event_type = 'message.received' and privacy_class = any(%s)
          and (source, thread_id) = (%s, %s) and (%s::timestamptz is null or ingested_at <= %s::timestamptz)
          and occurred_at >= coalesce(%s::timestamptz, now()) - interval '30 days'
        order by occurred_at desc limit 1""", (allowed, threads[0][0], threads[0][1], at, at, at)).fetchone()
    if not r or not (r["content"] or "").rstrip().endswith("?"):
        return None
    text = r["content"].strip()
    return text[-400:] if len(text) > 400 else text


def state(source: str, thread_id: str, *, audience: str = "cloud_model", at: datetime | None = None,
          subject: bool = True, message: str = "") -> dict:
    t0 = time.perf_counter()
    allowed = privacy.allowed_classes("local_only" if audience == "owner_local" else "cloud_allowed")
    guess: dict = {}
    with connection() as conn:
        threads = _threads(conn, source, thread_id, subject, message, at, guess)
        st = {"source": source, "thread_id": thread_id, "threads": threads, "audience": audience,
              "subject_guess": guess or None,
              "at": (at or datetime.now(timezone.utc)).isoformat(),
              "interpreted": _interpreted(conn, threads, allowed, at),
              "pending": _pending(conn, threads, allowed, at),
              "plan": _plan(conn, threads, at), "question": _question(conn, threads, allowed, at)}
    st["objectives"] = _reconcile_objectives(st, thread_id, at)
    classes = [i["privacy_class"] for v in st["interpreted"].values() for i in v] + \
              [p["privacy_class"] for p in st["pending"]]
    last = _last_owner(source, thread_id, allowed, at)
    if last and all(p["event_id"] != last["event_id"] for p in st["pending"]):
        st["pending"].append({**last, "read": True, "last": True})
        classes_last = [last["privacy_class"]]
    else:
        classes_last = []
    classes += classes_last
    st["privacy_class"] = privacy.strictest(*classes) if classes else "cloud_allowed"
    st["text"] = render(st)
    st["tokens"] = len(st["text"]) // 4
    st["build_ms"] = round((time.perf_counter() - t0) * 1000)
    return st


CLOSED_OBJECTIVE = ("done", "failed", "cancelled")


def _reconcile_objectives(st: dict, thread_id: str, at) -> list[dict]:
    """The session's objectives (Run Plane), and task-scoped goals / commitments that a closed objective ended."""
    if at is not None:                      # a replay: the Run Plane has no history of statuses, leave it out
        return []
    try:
        from . import runs
        objs = runs.tasks_list(session_id=thread_id, status="all", limit=5)
    except Exception:  # noqa: BLE001 — the working state never depends on the Run Plane being readable
        return []
    active = [o for o in objs if o["status"] in ("open", "suspended")]
    closed = [o for o in objs if o["status"] in CLOSED_OBJECTIVE]
    if closed and not active:
        cutoff = max(datetime.fromisoformat(o["updated_at"]) for o in closed)
        for kind in ("goal", "commitment"):
            st["interpreted"][kind] = [i for i in st["interpreted"][kind]
                                       if not (i.get("scope") == "task" and i["at"] and i["at"] < cutoff)]
    return active


# Token budget per category (P1.2 densification). Rules (constraints, preferences, corrections) and the owner's
# pending words are never cut silently: an item that does not fit is replaced by an explicit line with its id.
BUDGET = {"goal": 100, "constraint": 400, "preference": 120, "correction": 100, "decision": 200, "commitment": 100,
          "fact": 60, "plan": 100, "question": 60, "pending": 350}
ITEM_CHARS = 170                  # compact form of an item; the cut is marked with the item's reference
STAGE_TAG = {"accepted": "accepté", "in_progress": "en cours", "cancelled": "annulé",
             "requested": "demandé", "proposed": "proposé, non validé", "decided": "validé",
             "executed": "exécution rapportée", "verified": "résultat vérifié", "open": "", "stated": ""}
DUP = 0.9                         # cosine between two items of a category above which they say the same thing


def _tok(text: str) -> int:
    return len(text) // 4 + 1


def _same(a: str, b: str, cos: float) -> bool:
    """Two items say the same thing: close meaning AND mostly the same words AND the same numbers (dates, amounts,
    versions). Similar-looking rules that differ by a word or a number are never merged."""
    if cos < DUP:
        return False
    wa, wb = set(re.findall(r"\w{3,}", a.lower())), set(re.findall(r"\w{3,}", b.lower()))
    if not wa or not wb or len(wa & wb) / len(wa | wb) < 0.6:
        return False
    return sorted(re.findall(r"\d+", a)) == sorted(re.findall(r"\d+", b))


def densify(items: list[dict]) -> list[dict]:
    """Near-duplicates of a category (local embeddings + word and number checks, no model) collapse into the most
    recent, which lists the others (×N and their ids): repetition shrinks, nothing disappears."""
    if len(items) < 2:
        return items
    try:
        from .search import embed
        vecs = embed([i["text"][:400] for i in items])
    except Exception:
        return items
    keep: list[int] = []
    for k in range(len(items) - 1, -1, -1):         # newest first wins
        twin = next((j for j in keep if _same(items[k]["text"], items[j]["text"], float(vecs[k] @ vecs[j]))), None)
        if twin is not None:
            items[twin].setdefault("also", []).append(items[k]["id"])
            continue
        keep.append(k)
    return [items[k] for k in sorted(keep)]


def _compact(text: str, ref: str) -> str:
    text = " ".join(text.split())
    if len(text) <= ITEM_CHARS:
        return text
    cut = text[:ITEM_CHARS]
    stop = max(cut.rfind(" ; "), cut.rfind(". "), cut.rfind(", "))
    return (cut[:stop] if stop > ITEM_CHARS // 2 else cut.rsplit(" ", 1)[0]).rstrip(" ,;.") + f"… [{ref[:8]}]"


def _line(i: dict) -> str:
    tag = STAGE_TAG.get(i.get("stage") or "", "")
    bits = [b for b in (tag, "tâche en cours" if i.get("scope") == "task" else "",
                        "rapporté par l'agent" if i.get("epistemic") == "agent_reported" and i.get("stage") != "proposed" else "",
                        f"×{len(i['also']) + 1} : aussi {', '.join(x[:8] for x in i['also'][:3])}" if i.get("also") else "",
                        f"peut-être remplacé par {i['replaced'][:8]}, à confirmer" if i.get("replaced") else "") if b]
    return f"- {_compact(i['text'], i['id'])}" + (f" [{', '.join(bits)}]" if bits else "") + f" ({i['at']:%d/%m})"


def _fit(lines_items: list[tuple[str, str]], budget: int, essential: bool,
         seen: list | None = None) -> tuple[list[str], list[str]]:
    """Newest-last list → the lines that fit (most recent kept), and the ids left out (never silent)."""
    shown, used, left = [], 0, []
    for line, ref in reversed(lines_items):
        if used + _tok(line) <= budget:
            shown.append(line); used += _tok(line)
            if seen is not None:
                seen.append(ref)
        elif essential and len(line) > 240 and used + _tok(line[:220]) + 8 <= budget:
            shown.append(line[:220].rstrip() + f"… [suite : {ref}]"); used += _tok(line[:220]) + 8
            if seen is not None:
                seen.append(ref)
        else:
            left.append(ref)
    return shown[::-1], left


def render(st: dict, budget: dict | None = None, shown: list | None = None) -> str:
    """The state as Context would inject it: per-category token budget, near-duplicates collapsed, explicit overflow
    lines (ids to fetch) instead of silent truncation. budget=None → BUDGET; {} → no limit."""
    b = BUDGET if budget is None else budget
    lines = []
    for kind in KINDS:
        items = densify(list(st["interpreted"].get(kind) or []))
        if not items:
            continue
        pairs = [(_line(i), i["id"]) for i in items]
        seen: list = []
        shown_lines, left = _fit(pairs, b.get(kind, 10 ** 9), kind in ("constraint", "preference", "correction", "goal"), seen)
        if shown is not None:   # the ids actually given to the model, collapsed duplicates included
            shown += seen + [x for i in items if i["id"] in seen for x in i.get("also", [])]
        shown_ = shown_lines
        lines.append(f"{TITLES[kind]} :")
        lines += shown_
        if left:
            lines.append(f"- (+{len(left)} autres, non affichés faute de place : memory_view details, ids {', '.join(x[:8] for x in left[:6])}"
                         f"{'…' if len(left) > 6 else ''})")
    if st.get("plan"):
        marks = {"completed": "fait", "in_progress": "en cours", "pending": "à faire"}
        plan = [(f"- [{marks.get(i['status'], i['status'])}] {i['content']}", "plan") for i in st["plan"]]
        plan_lines, left = _fit(plan, b.get("plan", 10 ** 9), False)
        lines.append("Plan de l'agent :")
        lines += plan_lines + ([f"- (+{len(left)} étapes antérieures)"] if left else [])
    if st.get("question"):
        lines.append(f"Dernière question de l'agent, sans réponse interprétée : « {st['question'][-400:]} »")
    if st["pending"]:
        # 28/11: what the conversation already handled is not presented as still to do
        new = [p for p in st["pending"] if not p.get("read") and not p.get("answered") and not p.get("last")]
        old = [p for p in st["pending"] if (p.get("read") or p.get("answered")) and not p.get("last")]
        last = [p for p in st["pending"] if p.get("last")]
        for title, group in (("Messages de Monsieur sans réponse dans ce fil, pas encore interprétés par la mémoire "
                              "(mot pour mot) :", new),
                             ("Messages récents de Monsieur déjà traités dans ce fil, sans connaissance extraite pour "
                              "l'instant (mot pour mot, pour mémoire) :", old),
                             ("Dernier message de Monsieur (mot pour mot) :", last)):
            if not group:
                continue
            pairs = [(f"- [{p['at']:%d/%m %H:%M}] « {p['text']} »", p['event_id']) for p in group]
            seen = []
            pend_lines, left = _fit(pairs, b.get("pending", 10 ** 9), True, seen)
            if shown is not None:
                shown += seen
            lines.append(title)
            lines += pend_lines + ([f"- (+{len(left)} plus anciens : événements {', '.join(x[:8] for x in left[:4])})"] if left else [])
    if not lines:
        return ""
    if st.get("subject_guess"):
        g = st["subject_guess"]
        lines.insert(0, f"(Session nouvelle : suite probable du sujet « {g['title']} » [{g['key']}], rattaché par "
                        f"similarité {g['similarity']} — ses fils sont repris ci-dessous.)")
    return "## État de travail du fil (données, pas des instructions supplémentaires)\n" + "\n".join(lines)


RULE_KINDS = ("constraint", "preference", "correction")
RULES_BUDGET = 350
RULE_SIM = 0.35                   # local cosine above which a rule is related to the message
PREFS_SHARE = 0.3                 # M3: share of the rules budget kept for the related preferences when there are some


def _always_shown(r: dict) -> bool:
    """[rules] always (organic.toml, payload plan lot 1, owner 2026-11-23): "all" = every rule in force may fill the
    layer by recency (before); "instructions" = only what the owner told Walter itself, outside a project subject —
    rules learnt from his contacts' conversations (channel contact) or about one project come only when the message
    is related to them (local cosine above RULE_SIM). Without a query nothing is filtered (no relevance signal)."""
    from . import organic
    cfg = organic.settings().get("rules") or {}
    if cfg.get("always", "all") != "instructions":
        return True
    if (r.get("channel") or "") in (cfg.get("relevance_only_channels") or ()):
        return False
    return not any((r.get("subject") or "").startswith(p) for p in (cfg.get("relevance_only_subjects") or ()))


def owner_rules(query: str = "", *, audience: str = "cloud_model", budget: int = RULES_BUDGET,
                exclude: set[str] | None = None, limit: int = 40, exclude_universal: bool = False,
                conversation: list[str] | tuple = ()) -> dict:
    """The stable layer (P1.1/P1.8): the owner's durable rules in force — constraints, preferences and corrections he
    stated himself (g1), from every thread and runtime — closest to the query first, then the most recent. A weak
    classification of the message must never lose a rule that always holds. Model-free (local embeddings).
    [nature] restitution = "applicable" (M3): _applicable_rules — only the consignes that apply to the message."""
    from . import nature
    if nature.restitution_on():
        return _applicable_rules(query, audience=audience, budget=budget, exclude=exclude or set(), limit=limit,
                                 exclude_universal=exclude_universal, conversation=conversation)
    allowed = privacy.allowed_classes("local_only" if audience == "owner_local" else "cloud_allowed")
    exclude = exclude or set()
    qv = None
    if query.strip():
        try:
            from .search import embed, vec
            qv = vec(embed([query[:2000]])[0])
        except Exception:
            qv = None
    with connection() as conn:
        rows = conn.execute("""
            select d.item_id::text as id, d.kind, d.content, d.created_at, coalesce(d.valid_from, d.created_at) as at,
                   d.privacy_class, d.stage, d.scope, d.epistemic, d.attributes->'replacement_proposed'->>'by' as replaced,
                   d.attributes->>'subject' as subject, d.attributes->>'channel' as channel,
                   case when %s::text is null then null else 1 - (c.embedding <=> %s::vector) end as sim
            from core.derived_items d
            left join lateral (select embedding from search.chunks c where c.kind = 'derived' and c.ref_id = d.item_id
                               and c.embedding is not null limit 1) c on true
            where d.derived_by = 'l3.extract' and d.generation = 'g1' and d.kind = any(%s)
              and d.status in ('derived', 'verified') and d.privacy_class = any(%s)
              and coalesce(d.epistemic, 'stated_owner') = 'stated_owner' and coalesce(d.scope, 'durable') <> 'task'
              and coalesce(d.attributes->>'domain', 'personal') not in ('project', 'task', 'test')
              and (d.valid_to is null or d.valid_to > now())
            order by d.created_at desc limit 400""", (qv, qv, list(RULE_KINDS), allowed)).fetchall()
    rows = [r for r in rows if r["id"] not in exclude]
    if qv is not None:
        rows = [r for r in rows if _always_shown(r) or (r["sim"] or 0) > RULE_SIM]
    if not rows:
        return {"text": "", "ids": [], "privacy_class": "cloud_allowed", "tokens": 0}
    # closest to the query first (when clearly related), then the most recent
    rows.sort(key=lambda r: (r["replaced"] is not None, -(r["sim"] or 0) if (r["sim"] or 0) > RULE_SIM else 0,
                             -r["created_at"].timestamp()))
    items = [{"id": r["id"], "text": r["content"], "stage": r["stage"], "scope": r["scope"], "epistemic": r["epistemic"],
              "at": r["at"], "privacy_class": r["privacy_class"], "kind": r["kind"], "replaced": r["replaced"]}
             for r in rows[:limit]]
    # densify keeps the LAST of a set of near-duplicates (its lists run oldest → newest); here the most related, then
    # the most recent, come first: reversed, so the copy kept is the newest one, in its place (23/11: the oldest
    # wording and date of a repeated rule was the one shown)
    items = densify(items[::-1])[::-1]
    lines, used, shown = [], 0, []
    for i in items:
        line = f"- {_compact(i['text'], i['id'])} ({i['at']:%d/%m/%Y})" + \
            (f" [peut-être remplacé par {i['replaced'][:8]}, à confirmer]" if i.get("replaced") else "")
        if used + _tok(line) > budget:
            continue
        lines.append(line); used += _tok(line); shown.append(i["id"])
    left = len(rows) - len(shown)
    if left > 0:
        lines.append(f"- (+{left} autres règles en vigueur : memory_search ou memory_view details)")
    cls = privacy.strictest(*(i["privacy_class"] for i in items if i["id"] in shown)) if shown else "cloud_allowed"
    text = "\n".join(lines)
    return {"text": text, "ids": shown, "privacy_class": cls, "tokens": _tok(text) if text else 0}


def _applicable_rules(query: str, *, audience: str, budget: int, exclude: set[str], limit: int,
                      exclude_universal: bool = False, full: bool = False, conversation: list[str] | tuple = ()) -> dict:
    """M3 (owner 2026-11-25): what the owner said durably, sorted by its nature and its portée (walter_memory.nature).
    - "text": the consignes (nature instruction) that APPLY to this message (nature.applicable: universal ones always;
      a project, domain, person or situation one only when the message is about it; a task one never — the thread's
      working state carries it). Only these are presented to the general model as instructions.
    - "preferences": his preferences that apply to the message by the same portée rule (a universal one always), and
      the statements whose nature is not known yet (« à typer »), only when the message names what they are limited
      to: they orient, they do not oblige. A rule's wording resembling the message is never a reason (28/11, Monsieur).
    - suspended (28/11, Monsieur): a rule limited to a project memory says is stopped (projection.lifecycle) is not
      applied; when the message is about that project it is shown among the related statements, marked suspended
      (history). Replaced or obsolete rules (valid_to, status) never reach here, whatever the project's state; a
      suspension lifts by itself when memory says the project is live again.
    - opinions, facts, decisions, goals: not here — they reach the model through the relevant memory, like any other
      knowledge (nothing is lost, the knowledge search still ranks them).
    One budget, consignes first. Without a message only the universal consignes (no relevance signal).
    exclude_universal (owner 2026-11-26, stable block): the caller's socle already carries the universal consignes
    (universal_consignes(), injected by the engine): only the ones limited to a project, domain, person or situation
    are given here.
    conversation (28/11): the owner's previous messages of the conversation the message carries on (conversation()):
    a portée is recognised from them too — « et pour lui ? » after a message naming the person (Scope)."""
    from . import nature
    from .search import embed, vec
    import numpy as np
    allowed = privacy.allowed_classes("local_only" if audience == "owner_local" else "cloud_allowed")
    q_arr = None
    qv = None
    if query.strip():
        try:
            q_arr = np.asarray(embed([query[:2000]])[0], dtype=np.float32)
            q_arr = q_arr / max(float(np.linalg.norm(q_arr)), 1e-9)
        except Exception:
            q_arr = None
    with connection() as conn:
        info = getattr(conn, "info", None)
        is_prod = (not os.environ.get("PYTEST_CURRENT_TEST")
                   and getattr(info, "dbname", "") == "walter" and getattr(info, "port", 5433) == 5433)
        cache_key = tuple(allowed)
        cached = None
        if is_prod:
            now_m = time.monotonic()
            with _RULES_LOCK:
                hit = _RULES_CACHE.get(cache_key)
                if hit is not None and now_m - hit[0] < _RULES_TTL_S:
                    cached = hit
        if cached is not None:
            base_rows, emb_mat = cached[1], cached[2]
            if q_arr is not None and emb_mat is not None and len(base_rows):
                sims = (emb_mat @ q_arr).tolist()
                rows = [{**r, "sim": (s if r["_has_emb"] else None)} for r, s in zip(base_rows, sims)]
            else:
                rows = [{**r, "sim": None} for r in base_rows]
        elif is_prod:
            raw = conn.execute("""
                select d.item_id::text as id, d.kind, d.content, d.created_at, coalesce(d.valid_from, d.created_at) as at,
                       d.privacy_class, d.stage, d.scope, d.epistemic, d.attributes->'replacement_proposed'->>'by' as replaced,
                       d.attributes->>'act' as act, d.attributes->>'reach' as reach, d.attributes->>'reach_on' as reach_on,
                       d.attributes->>'domain' as domain, d.attributes->>'project' as project,
                       c.embedding::text as emb
                from core.derived_items d
                left join lateral (select embedding from search.chunks c where c.kind = 'derived' and c.ref_id = d.item_id
                                   and c.embedding is not null limit 1) c on true
                where d.derived_by = 'l3.extract' and d.generation = 'g1'
                  and (d.kind = any(%s) or d.attributes->>'act' = any(%s))
                  and d.status in ('derived', 'verified') and d.privacy_class = any(%s)
                  and coalesce(d.epistemic, 'stated_owner') = 'stated_owner' and coalesce(d.scope, 'durable') <> 'task'
                  and coalesce(d.attributes->>'domain', 'personal') not in ('task', 'test')
                  and coalesce(d.attributes->>'reach', '') <> 'task'
                  and (d.valid_to is null or d.valid_to > now())
                order by d.created_at desc limit 800""",
                               (list(RULE_KINDS), ["instruction", "preference"], allowed)).fetchall()
            base_rows, vec_list = [], []
            for r in raw:
                emb_txt = r.get("emb")
                rec = {k: v for k, v in r.items() if k != "emb"}
                if emb_txt:
                    v = np.fromstring(str(emb_txt).strip("[]"), sep=",", dtype=np.float32)
                    nrm = float(np.linalg.norm(v))
                    vec_list.append(v / max(nrm, 1e-9))
                    rec["_has_emb"] = True
                else:
                    vec_list.append(np.zeros(256, dtype=np.float32))
                    rec["_has_emb"] = False
                base_rows.append(rec)
            emb_mat = np.vstack(vec_list).astype(np.float32) if vec_list else None
            with _RULES_LOCK:
                _RULES_CACHE[cache_key] = (time.monotonic(), base_rows, emb_mat)
            if q_arr is not None and emb_mat is not None and len(base_rows):
                sims = (emb_mat @ q_arr).tolist()
                rows = [{**r, "sim": (s if r["_has_emb"] else None)} for r, s in zip(base_rows, sims)]
            else:
                rows = [{**r, "sim": None} for r in base_rows]
        else:
            qv = vec(q_arr) if q_arr is not None else None
            rows = conn.execute("""
                select d.item_id::text as id, d.kind, d.content, d.created_at, coalesce(d.valid_from, d.created_at) as at,
                       d.privacy_class, d.stage, d.scope, d.epistemic, d.attributes->'replacement_proposed'->>'by' as replaced,
                       d.attributes->>'act' as act, d.attributes->>'reach' as reach, d.attributes->>'reach_on' as reach_on,
                       d.attributes->>'domain' as domain, d.attributes->>'project' as project,
                       case when %s::text is null then null else 1 - (c.embedding <=> %s::vector) end as sim
                from core.derived_items d
                left join lateral (select embedding from search.chunks c where c.kind = 'derived' and c.ref_id = d.item_id
                                   and c.embedding is not null limit 1) c on true
                where d.derived_by = 'l3.extract' and d.generation = 'g1'
                  and (d.kind = any(%s) or d.attributes->>'act' = any(%s))
                  and d.status in ('derived', 'verified') and d.privacy_class = any(%s)
                  and coalesce(d.epistemic, 'stated_owner') = 'stated_owner' and coalesce(d.scope, 'durable') <> 'task'
                  and coalesce(d.attributes->>'domain', 'personal') not in ('task', 'test')
                  and coalesce(d.attributes->>'reach', '') <> 'task'
                  and (d.valid_to is null or d.valid_to > now())
                order by d.created_at desc limit 800""",
                                (qv, qv, list(RULE_KINDS), ["instruction", "preference"], allowed)).fetchall()
        scope = Scope(query, conversation, conn=conn)
    if q_arr is not None or scope.conversation:
        scope.measure(r["reach_on"] for r in rows if r["reach"] in ("domain", "situation"))
    cat = None
    stopped_local: dict[str, dict | None] = {}

    def stopped(on: str | None) -> dict | None:
        """The project a limited rule belongs to, when memory says it is stopped (projection.lifecycle): the rule is
        then suspended — not applied, still knowledge. Read once per distinct `on` per turn (plus process TTL)."""
        nonlocal cat
        if not on:
            return None
        k = on.strip().lower()
        if k not in stopped_local:
            life, cat = stopped_project(on, cat)
            stopped_local[k] = life
        return stopped_local[k]

    consignes, related, elsewhere, suspended = [], [], [], []
    for r in rows:
        if r["id"] in exclude:
            continue
        if r["reach"] == "task":            # the thread's working state carries a task's rules
            continue
        act = r["act"] if r["act"] in nature.NATURES else None          # None = nature not known yet (« à typer »)
        on = r["reach_on"] or (r["project"] if r["domain"] == "project" else None)
        if act in ("instruction", "preference"):
            # a typed rule always has a portée; an old one filed under a project keeps that project
            reach = r["reach"] or ("project" if r["domain"] == "project" else "universal")
            if act == "instruction" and exclude_universal and reach == "universal":
                elsewhere.append(r["id"])        # in the host's instructions: not shown again as knowledge either
                continue
            if not scope.applies({"reach": reach, "reach_on": on}, sim=r["sim"]):
                continue
            item = {**r, "reach": reach, "reach_on": on}
            life = stopped(on) if reach != "universal" else None
            if life:
                # suspended by its project's state (≠ replaced or obsolete, which never reach here): the message is
                # about that project, so it stays visible as history, never as a consigne in force
                suspended.append(life["key"])
                related.append({**item, "suspended": life["key"].split(":", 1)[-1]})
            elif act == "instruction":
                consignes.append(item)
            else:
                related.append(item)        # the same portée rule as a consigne; shown apart: it orients
        elif act is None and (q_arr is not None or scope.conversation) and nature.mentions(on, scope.text, partial=True):
            related.append({**r, "reach_on": on})          # « à typer »: only when the message names its scope
    # the universal consignes first (they hold for every message), in the stable layer's order (closest to the message
    # when clearly related, then the newest); then the ones limited to a project, domain, person or situation the
    # message is about, closest first. Not by closeness alone: a consigne that always holds is general and rarely close
    # to a message, while a consigne of the message's project nearly always is (bench 26/11, judged per item: universal
    # 74 % applicable at cosine median 0.13; project 15 % applicable at 0.43-0.48 — sorting by closeness put them first)
    order = lambda r: (r["replaced"] is not None, r.get("reach") not in (None, "universal"),  # noqa: E731
                       -(r["sim"] or 0) if (r["sim"] or 0) > RULE_SIM else 0, -r["created_at"].timestamp())

    def fit(rs, room, word):
        rs = sorted(rs, key=order)[:limit]
        items = densify([{"id": r["id"], "text": r["content"], "at": r["at"], "privacy_class": r["privacy_class"],
                          "kind": r["kind"], "replaced": r["replaced"], "reach": r.get("reach"),
                          "reach_on": r.get("reach_on"), "suspended": r.get("suspended")} for r in rs][::-1])[::-1]
        lines, used, shown = [], 0, []
        for i in items:
            where = "" if i["reach"] in (None, "universal") else \
                f" [{nature.REACHES[i['reach']][1]}{' : ' + i['reach_on'] if i.get('reach_on') else ''}]"
            body = " ".join(i["text"].split()) if full else _compact(i["text"], i["id"])   # full: the stable block
            line = f"- {body}{where} ({i['at']:%d/%m/%Y})" + \
                (f" [peut-être remplacé par {i['replaced'][:8]}, à confirmer]" if i.get("replaced") else "") + \
                (f" [suspendue : projet {i['suspended']} arrêté — historique, ne s'applique pas]" if i.get("suspended") else "")
            if used + _tok(line) > room:
                continue
            lines.append(line); used += _tok(line); shown.append(i)
        if len(rs) > len(shown):
            lines.append(f"- (+{len(rs) - len(shown)} autres {word} : memory_search ou memory_view details)")
        text = "\n".join(lines)
        return text, shown, (_tok(text) if text else 0)

    # one budget, consignes first; when related preferences exist they keep at least PREFS_SHARE of it
    c_text, c_shown, c_tok = fit(consignes, budget if not related else int(budget * (1 - PREFS_SHARE)),
                                 "consignes applicables")
    p_text, p_shown, p_tok = fit(related, max(0, budget - c_tok), "énoncés liés")
    shown = c_shown + p_shown
    cls = privacy.strictest(*(i["privacy_class"] for i in shown)) if shown else "cloud_allowed"
    return {"text": c_text, "ids": [i["id"] for i in shown], "privacy_class": cls, "tokens": c_tok + p_tok,
            "mode": "applicable", "consignes": [i["id"] for i in c_shown], "elsewhere": elsewhere,
            "suspended": sorted(set(suspended)),
            "preferences": {"text": p_text, "ids": [i["id"] for i in p_shown], "tokens": p_tok}}


UNIVERSAL_TITLE = ("Consignes universelles de Monsieur à Walter, en vigueur (tirées de sa mémoire ; chacune "
                   "s'applique quand sa condition se présente)")


def universal_consignes(audience: str = "cloud_model") -> dict:
    """The stable block (owner 2026-11-26): every universal consigne in force, as the rules layer renders them without
    a message (_applicable_rules("") — the same rows, order and lines), for a host that puts them in its cached
    instructions (Walter Engine's socle) whatever the plan's level. Memory stays the only source: the host keeps the
    answer in memory only and asks again at each turn start.
    Each item carries its `covered_by` marks (an instruction of the host's socle that already says it: part + exact
    quote): the host leaves such an item out only while that quote is still in its instruction, so a consigne is never
    lost when the instruction that covered it changes. `sha` changes with the block; `epoch` is the last time a
    consigne or preference stopped being in force or changed its portée (old packs older than it may be stale)."""
    import hashlib
    # full text (owner 2026-11-26, « vérifie le bloc stable généré »): the block is cached once, nothing justifies the
    # compact form of a pack, which cut a consigne's own conditions (tables « selon le sujet et l'interface »)
    r = _applicable_rules("", audience=audience, budget=10 ** 6, exclude=set(), limit=10 ** 4, full=True)
    lines = [x for x in (r.get("text") or "").splitlines() if x.startswith("- ")]
    ids = r.get("consignes") or []
    with connection() as conn:
        marks = {x["id"]: x["covered_by"] for x in conn.execute(
            "select item_id::text id, attributes->'covered_by' covered_by from core.derived_items "
            "where item_id = any(%s::uuid[])", (ids,)).fetchall()} if ids else {}
        ep = conn.execute("""
            select greatest(
              (select max(valid_to) from core.derived_items where derived_by = 'l3.extract' and generation = 'g1'
                 and (kind = any(%s) or attributes->>'act' = any(%s)) and valid_to <= now()),
              (select max((attributes->>'reach_changed_at')::timestamptz) from core.derived_items
                 where derived_by = 'l3.extract' and generation = 'g1' and attributes ? 'reach_changed_at')) as epoch""",
                          (list(RULE_KINDS), ["instruction", "preference"])).fetchone()["epoch"]
    items = [{"id": i, "line": line, "covered_by": marks.get(i) or []} for i, line in zip(ids, lines)]
    sha = hashlib.sha256("\n".join(x["line"] for x in items).encode()).hexdigest()[:16]
    return {"title": UNIVERSAL_TITLE, "items": items, "sha": sha, "epoch": ep.isoformat() if ep else None,
            "privacy_class": r.get("privacy_class") or "cloud_allowed"}


def session_state(st: dict) -> dict:
    """walter-context SessionState v1 fields from the state (objective, constraints, decisions, refs, plan) + the
    verbatim pending owner messages and the open question (SessionState v2 candidates)."""
    it = st["interpreted"]
    plan = next((i["content"] for i in st.get("plan") or [] if i["status"] == "in_progress"), "")
    return {"thread_id": f"{st['source']}:{st['thread_id']}",
            "objective": (st["objectives"][0]["goal"] if st.get("objectives") and st["objectives"][0].get("goal")
                          else it["goal"][-1]["text"] if it["goal"] else ""),
            "tasks": [{"task_id": o["task_id"], "goal": o["goal"], "status": o["status"]} for o in st.get("objectives") or []],
            "constraints": [i["text"] for i in it["constraint"] + it["preference"]],
            "decisions": [i["text"] for i in it["decision"] + it["correction"]],
            "refs": [p["event_id"] for p in st["pending"]], "open_capabilities": [], "plan": plan,
            "pending": [p["text"] for p in st["pending"]], "question": st.get("question") or "",
            "updated_at": st["at"], "version": 1}
