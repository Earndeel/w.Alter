"""The owner's history read period after period (04/12/2026, mission « Construction de ma base cognitive personnelle par
tranches »): « procéder par tranches chronologiques cohérentes de mon existence, en mobilisant simultanément toutes les
sources pertinentes », oldest first, « la taille des tranches doit dépendre de la densité et de la richesse des données ».

Nothing here is a new store: the plan and each slice's progress live in extraction.state['tranches'] (the extraction's own
state table); coverage is extraction.covered (computed, never copied); what is learnt goes through the existing doors —
extract2.backfill for the knowledge of every message of the slice (same extraction, reconciliation, write gate), then the
Builder's slice investigation (investigate.run_slice) for the understanding, written into the owner's facets.

A slice = [since, until): its size follows the data — consecutive years merged while thin, a dense year cut into quarters,
months, then weeks (a week is the finest cut). The plan is recomputed only after the last slice already understood: an
understood slice never moves. Each history reader (organic.toml [[history.readers]]) takes, in the earliest slice that
still has messages it may read, whole conversations in order of their first unread message: a stricter reader (Gemini,
never local_only) goes on to the next slice and leaves the rest to Sol.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from .db import connection

log = logging.getLogger("walter.tranches")
KEY = "tranches"
ORIGIN = datetime(1900, 1, 1, tzinfo=timezone.utc)   # the first slice starts at his origins: undated and early facts
TARGET, SPAN_YEARS = 1500, 3                         # messages a slice aims at (up to 4/3 of it), years a merged slice spans


def _readable_sql(alias: str = "e") -> str:
    """The messages a history reading takes: his conversations with agents and ChatGPT, his conversations with
    people (1:1 and groups, 06/12), his e-mails (promotions aside)."""
    from .extract2 import CONTACT_SOURCES, EXTERNAL_ASSISTANTS, MAIL_SOURCES, MESSAGE_TYPES, RUNTIMES
    a = alias
    return f"""{a}.thread_id is not null and (
        ({a}.source = any(array{list(RUNTIMES) + list(EXTERNAL_ASSISTANTS)}) and {a}.event_type = any(array{list(MESSAGE_TYPES)}))
        or ({a}.source = any(array{list(CONTACT_SOURCES)}) and {a}.event_type = any(array{list(MESSAGE_TYPES)})
            and {a}.payload->'chat'->>'type' in ('single', 'group'))
        or ({a}.source = any(array{list(MAIL_SOURCES)}) and ({a}.event_type = 'email.sent' or ({a}.event_type = 'email.received'
            and not coalesce({a}.payload->'labels', '[]'::jsonb) ? 'CATEGORY_PROMOTIONS'))))
        and not exists (select 1 from core.events rx where rx.event_type = 'event.retracted'
                        and rx.payload->>'target_event_id' = {a}.event_id::text)"""


def density(conn) -> dict[date, int]:
    """{first day of a month: messages to read} over his whole history."""
    rows = conn.execute(f"""select date_trunc('month', e.occurred_at at time zone 'UTC')::date m, count(*) n
                            from core.events e where {_readable_sql()} group by 1 order by 1""").fetchall()
    return {r["m"]: r["n"] for r in rows}


def _cut(start: date, end: date, n: int, months: dict[date, int], limit: int) -> list[tuple[date, date, int]]:
    """[start, end) cut until each piece holds at most `limit` messages (or is a week): year → quarters → months → weeks."""
    if n <= limit or (end - start).days <= 7:
        return [(start, end, n)]
    if (end - start).days > 31:             # a year → quarters, a quarter → months
        step = 3 if (end - start).days > 200 else 1
        bounds, d = [], start
        while d < end:
            nxt = date(d.year + (d.month - 1 + step) // 12, (d.month - 1 + step) % 12 + 1, 1)
            bounds.append((d, min(nxt, end)))
            d = nxt
        out = []
        for a, b in bounds:
            k = sum(v for m, v in months.items() if a <= m < b)
            if k:
                out += _cut(a, b, k, months, limit)
        return out
    weeks, d = [], start                    # a month → its weeks (the 1st, 8th, 15th, 22nd); counts by day below
    for s in (1, 8, 15, 22):
        a = start.replace(day=s)
        b = start.replace(day=s + 7) if s < 22 else end
        weeks.append((a, b, -1))
    return weeks


def compute(conn, *, since: date | None = None, target: int = TARGET) -> list[dict]:
    """The adaptive slices from `since` (None: his origins) to now."""
    months = density(conn)
    if since:
        months = {m: n for m, n in months.items() if m >= since.replace(day=1)}
    limit = target * 4 // 3
    years: dict[int, int] = defaultdict(int)
    for m, n in months.items():
        years[m.year] += n
    pieces: list[tuple[date, date, int]] = []
    for y in sorted(years):
        a, b = date(y, 1, 1), date(y + 1, 1, 1)
        if since and since > a:
            a = since
        pieces += _cut(a, b, years[y], months, limit) if years[y] > limit else [(a, b, years[y])]
    # weeks were counted as -1: their real counts, by day
    if any(n < 0 for _, _, n in pieces):
        for i, (a, b, n) in enumerate(pieces):
            if n < 0:
                k = conn.execute(f"""select count(*) n from core.events e where {_readable_sql()}
                                     and e.occurred_at >= %s and e.occurred_at < %s""", (a, b)).fetchone()["n"]
                pieces[i] = (a, b, k)
    slices: list[list] = []                 # [since, until, messages, where its span is counted from]
    for a, b, n in pieces:                  # consecutive thin pieces merged: within the limit and SPAN_YEARS years
        if not n:
            if slices:
                slices[-1][1] = b
            continue
        last = slices[-1] if slices else None
        whole_years = a.month == 1 and a.day == 1 and b.month == 1 and b.day == 1
        thin = last and last[2] < target // 10          # a stray early date (a 1969 e-mail) does not make a slice of its own
        if last and last[2] + n <= limit and (thin or (b.year - last[3].year <= SPAN_YEARS if whole_years else (b - last[3]).days <= 92)):
            last[1], last[2] = b, last[2] + n
            if thin:
                last[3] = a
        else:
            slices.append([a, b, n, a])
    out = []
    for i, (a, b, n, _) in enumerate(slices):
        out.append({"since": a.isoformat(), "until": b.isoformat(), "messages": n})
    if out and not since:
        out[0]["since"] = ORIGIN.date().isoformat()
    if out:
        out[-1]["until"] = None             # the last slice runs to now (live extraction carries on after it)
    return out


def label(s: dict) -> str:
    a = date.fromisoformat(s["since"])
    b = date.fromisoformat(s["until"]) - timedelta(days=1) if s.get("until") else None
    ends_year = b is None or (b.month == 12 and b.day == 31)
    first = "des origines" if a <= ORIGIN.date() else a.strftime("%d/%m/%Y") if a.day != 1 else \
        str(a.year) if a.month == 1 and ends_year else a.strftime("%m/%Y")
    if b is None:
        return f"{first} à aujourd'hui"
    last = b.strftime("%d/%m/%Y") if (b + timedelta(days=1)).day != 1 else b.strftime("%m/%Y") if b.month != 12 else str(b.year)
    if first.startswith("des"):
        return f"Des origines à {last}"
    return first if first == last else f"{first} → {last}"


def state(conn) -> dict:
    r = conn.execute("select value from extraction.state where key = %s", (KEY,)).fetchone()
    return dict(r["value"]) if r else {}


def _save(conn, st: dict) -> None:
    import json
    conn.execute("""insert into extraction.state (key, value) values (%s, %s::jsonb)
                    on conflict (key) do update set value = excluded.value""", (KEY, json.dumps(st, ensure_ascii=False, default=str)))


def plan(*, target: int = TARGET, apply: bool = False) -> dict:
    """The slices: those already understood are kept as they are, the rest recomputed from the data."""
    with connection() as conn:
        st = state(conn)
        old = st.get("slices") or []
        done = [s for s in old if s.get("understood")]
        since = date.fromisoformat(done[-1]["until"]) if done and done[-1].get("until") else None
        fresh = compute(conn, since=since, target=target) if not (done and not done[-1].get("until")) else []
        keep = {(s["since"], s.get("until")): s for s in old}
        slices = done + [{**keep.get((s["since"], s["until"]), {}), **s} for s in fresh]
        for i, s in enumerate(slices, 1):
            s["id"] = f"T{i:02d}"
            s["label"] = label(s)
        new = {**st, "slices": slices, "target": target, "planned_at": datetime.now(timezone.utc).isoformat()}
        if apply:
            _save(conn, new)
    return new


def window(s: dict) -> tuple[datetime, datetime | None]:
    a = datetime.fromisoformat(s["since"]).replace(tzinfo=timezone.utc)
    return a, (datetime.fromisoformat(s["until"]).replace(tzinfo=timezone.utc) if s.get("until") else None)


def next_ids(conn, *, classes: list[str] | None, events: int, sources: list[str] | None = None) -> tuple[dict | None, list[str]]:
    """(slice, event ids): in the earliest slice holding unread messages this reader may read, whole conversations in the
    order of their first unread message, up to about `events` messages (a long conversation is taken whole)."""
    from .extract2 import PROCESSOR
    for s in state(conn).get("slices") or []:
        a, b = window(s)
        base = f"""from core.events e where {_readable_sql()} and e.occurred_at >= %(a)s
                     and (%(b)s::timestamptz is null or e.occurred_at < %(b)s)
                     and (%(src)s::text[] is null or e.source = any(%(src)s::text[]))
                     and (%(cls)s::text[] is null or e.privacy_class = any(%(cls)s::text[]))
                     and not exists (select 1 from extraction.covered cv where cv.processor = %(proc)s and cv.event_id = e.event_id)
                     and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                                     and r.payload->>'target_event_id' = e.event_id::text)"""
        args = {"a": a, "b": b, "src": sources, "cls": classes, "proc": PROCESSOR}
        threads = conn.execute(f"""select e.source, e.thread_id, count(*) n, min(e.occurred_at) first {base}
                                   group by 1, 2 order by first limit 400""", args).fetchall()
        if not threads:
            continue
        pick, total = [], 0
        for t in threads:
            pick.append((t["source"], t["thread_id"]))
            total += t["n"]
            if total >= events:
                break
        ids = []
        for src, tid in pick:
            ids += [str(r["event_id"]) for r in conn.execute(f"select e.event_id {base} and e.source = %(s)s and e.thread_id = %(t)s",
                                                              {**args, "s": src, "t": tid})]
        return s, ids
    return None, []


def coverage(conn, s: dict) -> dict:
    """What the slice holds and how much of it is read, by source and privacy class; the knowledge it produced."""
    from .extract2 import PROCESSOR
    a, b = window(s)
    rows = conn.execute(f"""select e.source, e.privacy_class cls, count(*) n,
                                   count(*) filter (where exists (select 1 from extraction.covered cv
                                                                  where cv.processor = %(proc)s and cv.event_id = e.event_id)) read
                            from core.events e where {_readable_sql()} and e.occurred_at >= %(a)s
                              and (%(b)s::timestamptz is null or e.occurred_at < %(b)s) group by 1, 2""",
                        {"a": a, "b": b, "proc": PROCESSOR}).fetchall()
    by: dict = {}
    for r in rows:
        x = by.setdefault(r["source"], {"messages": 0, "read": 0, "local_only_left": 0})
        x["messages"] += r["n"]
        x["read"] += r["read"]
        if r["cls"] == "local_only":
            x["local_only_left"] += r["n"] - r["read"]
    other = conn.execute("""select source, count(*) n from core.events where occurred_at >= %(a)s
                              and (%(b)s::timestamptz is null or occurred_at < %(b)s)
                              and source in ('calendar', 'revolut', 'overland', 'documents') group by 1""", {"a": a, "b": b}).fetchall()
    know = conn.execute("""select count(distinct d.item_id) n from core.derived_items d
                           where d.derived_by = 'l3.extract' and d.generation = 'g1' and d.status in ('derived', 'verified', 'contested')
                             and exists (select 1 from core.events e where e.event_id = any(d.source_event_ids) and e.occurred_at >= %(a)s
                                         and (%(b)s::timestamptz is null or e.occurred_at < %(b)s))""", {"a": a, "b": b}).fetchone()["n"]
    total = sum(x["messages"] for x in by.values())
    read = sum(x["read"] for x in by.values())
    return {"messages": total, "read": read, "left": total - read,
            "shareable_left": total - read - sum(x["local_only_left"] for x in by.values()),
            "by_source": by, "deterministic": {r["source"]: r["n"] for r in other}, "knowledge": know}


def status(*, detail: bool = True) -> dict:
    """The mission's state: each slice, its coverage, whether the Builder understood it; the next steps."""
    with connection() as conn:
        st = state(conn)
        out = []
        for s in st.get("slices") or []:
            row = {k: s.get(k) for k in ("id", "label", "since", "until", "messages")}
            if detail:
                row["coverage"] = coverage(conn, s)
            u = s.get("understood")
            row["understood"] = {k: u.get(k) for k in ("at", "facets", "new", "revised", "questions", "verification", "window_pct")} if u else None
            row["state"] = ("compris" if u else "lu, à comprendre" if detail and not row["coverage"]["shareable_left"]
                            else "en lecture" if detail and row["coverage"]["read"] else "à lire")
            out.append(row)
    return {"planned_at": st.get("planned_at"), "slices": out}


def ready(conn) -> dict | None:
    """The first slice not understood yet, when everything a cloud reader may read in it is read (its local_only messages
    wait for Sol and never reach the Builder anyway); earlier slices understood first."""
    for s in state(conn).get("slices") or []:
        if s.get("understood"):
            continue
        return s if not coverage(conn, s)["shareable_left"] else None
    return None


def resolve(st: dict, slice_id: str) -> dict | None:
    """A slice by id, or a period of consecutive slices understood together (« T01-T04 », owner 04/12/2026: several
    periods understood in one investigation when they can be): their window, label and members."""
    sl = st.get("slices") or []
    if "-" not in slice_id:
        return next((x for x in sl if x["id"] == slice_id), None)
    a, b = slice_id.split("-", 1)
    ids = [x["id"] for x in sl]
    if a not in ids or b not in ids or ids.index(a) > ids.index(b):
        return None
    members = sl[ids.index(a):ids.index(b) + 1]
    out = {"id": slice_id, "since": members[0]["since"], "until": members[-1].get("until"),
           "messages": sum(x.get("messages") or 0 for x in members), "members": [x["id"] for x in members]}
    return {**out, "label": label(out)}


def mark_understood(slice_id: str, info: dict) -> None:
    with connection() as conn:
        st = state(conn)
        got = resolve(st, slice_id) or {"members": [slice_id]}
        members = set(got.get("members") or [slice_id])
        for s in st.get("slices") or []:
            if s["id"] in members:
                s["understood"] = {"at": datetime.now(timezone.utc).isoformat(), **info,
                                   **({"with": slice_id} if len(members) > 1 else {})}
        _save(conn, st)


def tick() -> dict:
    """After the history readers: the Builder takes the first slice fully read, when its capacity allows
    (organic.toml [tranches] understand = "auto"; "manual" leaves it to `walter-memory tranches understand`)."""
    from . import investigate, organic
    cfg = organic.settings().get("tranches") or {}
    if cfg.get("understand", "manual") != "auto" or organic.paused("understanding"):
        return {"status": "manual"}
    with connection() as conn:
        s = ready(conn)
    if not s:
        return {"status": "nothing_ready"}
    cfg = investigate.settings()
    with connection() as conn:      # 06/12/2026 (Monsieur): « un maximum de quatre investigations approfondies par jour » —
        today = conn.execute("""select count(*) n from system.model_calls where processor = %s       -- slices included
                                and at > now() - interval '24 hours' and purpose like 'investigate %%(agentic%%'""",
                             (investigate.PROCESSOR,)).fetchone()["n"]
    if today >= cfg["per_day"]:
        return {"status": "day_done", "slice": s["id"], "today": today}
    cap = investigate.capacity()
    if not cap["ok"]:
        return {"status": "waiting_capacity", "slice": s["id"], **cap}
    with investigate._DeepLock() as lk:
        if not lk.ok:
            return {"status": "busy", "slice": s["id"]}
        return investigate.run_slice(s["id"], account=cap["account"])
