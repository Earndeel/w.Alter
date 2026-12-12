"""Canonical event store: record (idempotent, validated, append-only) and read."""
from __future__ import annotations

import re
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from . import authors, privacy, types
from .db import connection

ACTOR_FIELDS = ("account", "external_id", "display_name", "handles", "phones", "emails", "is_self", "attributes")
_identity_cache: dict[tuple[str, str, str], str] = {}
_partitions: set[str] = set()


def _ts(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):  # epoch seconds or milliseconds
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, tz=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def upsert_identity(conn, source: str, actor: dict) -> str:
    """Record the actor as the source knows it (A4), with the nature of that author (authors.py: human, walter,
    agent, bot, service — attributes.author). Returns identity_id; no entity resolution here."""
    key = (source, actor.get("account") or "", str(actor["external_id"]))
    if key in _identity_cache and not actor.get("display_name"):
        return _identity_cache[key]
    row = conn.execute(
        """insert into core.source_identities (source, account, external_id, display_name, handles, phones, emails,
                                              is_self, attributes)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
           on conflict (source, account, external_id) do update set
             display_name = coalesce(excluded.display_name, core.source_identities.display_name),
             handles = core.source_identities.handles || excluded.handles,
             phones = coalesce((select array_agg(distinct p) from unnest(core.source_identities.phones || excluded.phones) p), '{}'),
             emails = coalesce((select array_agg(distinct e) from unnest(core.source_identities.emails || excluded.emails) e), '{}'),
             is_self = core.source_identities.is_self or excluded.is_self,
             attributes = core.source_identities.attributes || excluded.attributes,
             last_seen = now()
           returning identity_id, source, account, external_id, display_name, handles, emails, is_self, attributes""",
        (key[0], key[1], key[2], actor.get("display_name"), json.dumps(actor.get("handles") or {}),
         actor.get("phones") or [], actor.get("emails") or [], bool(actor.get("is_self")),
         json.dumps(actor.get("attributes") or {}))).fetchone()
    # the nature is decided on the identity as stored (all it is known by), not on this one message's view of it
    kind, rule = authors.decide(source, row)
    stored = row["attributes"] or {}
    if (kind, rule) != (stored.get("author"), stored.get("author_rule")):
        conn.execute("""update core.source_identities set attributes = attributes
                            || jsonb_build_object('author', %s::text, 'author_rule', %s::text) where identity_id = %s""",
                     (kind, rule, row["identity_id"]))
    _identity_cache[key] = str(row["identity_id"])
    return _identity_cache[key]


def _ensure_partitions(conn, months: Iterable[datetime]) -> None:
    for ts in months:
        name = f"events_{ts:%Y_%m}"
        if name not in _partitions:
            conn.execute("select core.ensure_event_partition(%s)", (ts,))
            _partitions.add(name)


def record_events(events: list[dict], *, conn=None) -> dict:
    """Write a batch of observed events. Idempotent on (source, source_id, event_type).

    Each event: event_type, source, source_id, occurred_at, and optionally source_account, content, payload,
    thread_id, reply_to, object_refs, privacy_class, actor ({external_id, account, display_name, ...}) or
    actor_identity_id. Returns {"inserted": n, "duplicates": n, "event_ids": [...] (inserted only)}.
    """
    if conn is None:
        with connection() as c:
            return record_events(events, conn=c)
    prepared = []
    for e in events:
        payload = e.get("payload") or {}
        version = types.validate(e["event_type"], payload)
        occurred = _ts(e["occurred_at"])
        content = privacy.scrub_credentials(e.get("content"))   # a key or a vault value pasted in a message never enters history
        if content and "\x00" in content:          # PostgreSQL text/jsonb cannot hold NUL
            content = content.replace("\x00", "\ufffd")
        actor_id = e.get("actor_identity_id")
        if not actor_id and e.get("actor"):
            actor_id = upsert_identity(conn, e["source"], e["actor"])
        prepared.append({
            "event_id": str(e.get("event_id") or uuid.uuid4()), "event_type": e["event_type"], "type_version": version,
            "source": e["source"], "source_account": e.get("source_account") or "", "source_id": str(e["source_id"]),
            "occurred_at": occurred, "actor_identity_id": actor_id, "thread_id": e.get("thread_id"),
            "reply_to": e.get("reply_to"), "content": content,
            "content_hash": hashlib.sha256(content.encode()).hexdigest() if content else None,
            "object_refs": [str(o) for o in e.get("object_refs") or []],
            "payload": privacy.scrub_credentials(json.dumps(payload, default=str, ensure_ascii=False)).replace("\\u0000", "\\ufffd"),
            "privacy_class": e.get("privacy_class") or privacy.classify_event(conn, e),
        })
    _ensure_partitions(conn, {p["occurred_at"].replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                              for p in prepared})
    inserted = []
    with conn.cursor() as cur:
        for p in prepared:
            cur.execute(
                """with k as (
                     insert into core.event_keys (source, source_id, event_type, event_id, occurred_at)
                     values (%(source)s, %(source_id)s, %(event_type)s, %(event_id)s, %(occurred_at)s)
                     on conflict do nothing returning event_id)
                   insert into core.events (event_id, event_type, type_version, source, source_account, source_id,
                       occurred_at, actor_identity_id, thread_id, reply_to, content, content_hash, object_refs,
                       payload, privacy_class)
                   select k.event_id, %(event_type)s, %(type_version)s, %(source)s, %(source_account)s, %(source_id)s,
                       %(occurred_at)s, %(actor_identity_id)s, %(thread_id)s, %(reply_to)s, %(content)s,
                       %(content_hash)s, %(object_refs)s::uuid[], %(payload)s::jsonb, %(privacy_class)s from k
                   returning event_id""", p)
            row = cur.fetchone()
            if row:
                inserted.append(str(row["event_id"]))
    return {"inserted": len(inserted), "duplicates": len(prepared) - len(inserted), "event_ids": inserted}


def record_event(**event) -> dict:
    return record_events([event])


# Reading filters (owner 2026-11-27, « derniers messages reçus »: order='desc' was refused, event_type='message'
# answered an empty list as if nothing had happened). Common unambiguous spellings are read as what they mean; a
# family is asked explicitly; a filter that names nothing says so, with the valid names, never an empty answer.
ORDERS = {"desc": "desc", "newest": "desc", "asc": "asc", "oldest": "asc"}
# source groups: who the conversation is with. AGENT_SOURCES = the owner's conversations with W.Alter's own agents
# (there his prompts are « message.received »); « people » = every other source, the owner's life with others.
SOURCE_GROUPS = ("people", "agents")


class UnknownFilter(ValueError):
    """A filter that names no registered event type or family; `valid` = the names to use instead."""

    def __init__(self, message: str, valid: list[str]):
        super().__init__(message)
        self.valid = valid


DIRECTIONS = ("sent", "received")     # sent = written by the owner (his own identity), received = by anyone else


def person_scope(person: str) -> dict:
    """The person's confirmed identities and the conversations where only they and the owner write (direct chats,
    one-to-one e-mail threads): what « with X » counts. A name is resolved like person_lookup (the most exchanged with
    first); several people bearing it are said in `others`."""
    from . import resolve
    pid = str(person).removeprefix("entity:").strip()
    others = []
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", pid):
        found = resolve.find(person, ("person",))
        if not found:
            raise UnknownFilter(f"person: nobody known as {person!r}", [])
        pid, others = found[0]["id"], [{"entity_id": f["id"], "name": f["name"]} for f in found[1:4]]
    with connection() as conn:
        ids = [r["identity_id"] for r in conn.execute(
            """select identity_id::text from core.identity_links where entity_id = %s::uuid and status = 'confirmed'""",
            (pid,))]
        direct = [r["thread_id"] for r in conn.execute(
            """with theirs as (select distinct e.thread_id from core.events e
                               where e.actor_identity_id = any(%(ids)s::uuid[]) and e.thread_id is not null)
               select t.thread_id from theirs t join core.events e on e.thread_id = t.thread_id
               left join core.source_identities i on i.identity_id = e.actor_identity_id
               where not coalesce(i.is_self, false)
               group by t.thread_id
               having count(distinct e.actor_identity_id) filter (where e.actor_identity_id <> all(%(ids)s::uuid[])) = 0""",
            {"ids": ids})] if ids else []
        name = conn.execute("select canonical_name from core.entities where entity_id = %s::uuid", (pid,)).fetchone()
    return {"entity_id": pid, "name": name["canonical_name"] if name else None, "identities": ids,
            "direct_threads": direct, **({"others": others} if others else {})}


# Counts (06/12/2026, Monsieur: « Il est inutile de transmettre des centaines de messages au modèle lorsqu'un simple
# résultat numérique suffit »): the same filters as a read, computed in SQL, no content returned.
COUNT_GROUPS = {"year": "to_char(e.occurred_at at time zone 'UTC', 'YYYY')",
                "month": "to_char(e.occurred_at at time zone 'UTC', 'YYYY-MM')",
                "week": "to_char(e.occurred_at at time zone 'UTC', 'IYYY-\"W\"IW')",
                "day": "to_char(e.occurred_at at time zone 'UTC', 'YYYY-MM-DD')",
                "source": "e.source", "type": "e.event_type", "thread": "e.thread_id",
                "direction": "case when coalesce(i.is_self, false) then 'sent' else 'received' end",
                "author": "coalesce(i.display_name, '?')"}
COUNT_ROWS = 200
CHANGES = ("message.edited", "message.deleted")     # changes made to a message, not messages
COUNT_RULES = [
    "each canonical event counts once (one row per source message: the same message ingested twice is one event)",
    "retracted events (duplicates and corrections withdrawn) are not counted",
    "message.edited / message.deleted are changes, not messages: counted only when asked by their exact name; a "
    "message later deleted still counts once as sent or received",
    "the same message seen on two channels (an e-mail and its copy in a chat) is two events",
    "sent = written by the owner's own identity; received = written by anyone else (a group message counts once)",
    "person = their own messages + the owner's messages in conversations where only they and he write",
    "periods in UTC; until is excluded; rows follow the reader's privacy ceiling (same as a read)",
]


def count_events(*, group_by: list[str] | None = None, event_types: list[str] | None = None,
                 max_privacy: str = "local_only", **filters) -> dict:
    """{count, first, last, groups?: [{<group>: value…, n}], rules, person?}: memory_events' filters, counted in SQL."""
    groups = [g for g in (group_by or []) if g]
    bad = [g for g in groups if g not in COUNT_GROUPS]
    if bad:
        raise UnknownFilter(f"group_by: {', '.join(bad)}", sorted(COUNT_GROUPS))
    who = person_scope(filters["person"]) if filters.get("person") else None
    if who:
        filters["person"] = who
    where, args = _filters(event_types=event_types, max_privacy=max_privacy, **filters)
    if not any(t in CHANGES for t in event_types or ()):
        where.append("e.event_type <> all(%s)"); args.append(list(CHANGES))
    hashed = NOT_RETRACTED in where
    where = [w for w in where if w != NOT_RETRACTED] + (["g.t is null"] if hashed else [])
    base = f"""from core.events e left join core.source_identities i on i.identity_id = e.actor_identity_id
               {'left join gone g on g.t = e.event_id' if hashed else ''} where {' and '.join(where)}"""
    head = GONE + " " if hashed else ""
    out: dict = {}
    with connection() as conn:
        tot = conn.execute(f"{head}select count(*) n, min(e.occurred_at) first, max(e.occurred_at) last {base}", args).fetchone()
        out.update(count=tot["n"], first=tot["first"], last=tot["last"])
        if groups and tot["n"]:
            cols = ", ".join(f"{COUNT_GROUPS[g]} as {g}" for g in groups)
            timed = all(g in ("year", "month", "week", "day") for g in groups)
            rows = conn.execute(f"""{head}select {cols}, count(*) n {base} group by {', '.join(str(i + 1) for i in range(len(groups)))}
                                    order by {'1' if timed else 'n desc'} limit %s""", (*args, COUNT_ROWS + 1)).fetchall()
            out["groups"] = [dict(r) for r in rows[:COUNT_ROWS]]
            if len(rows) > COUNT_ROWS:
                out["groups_truncated"] = True
    if who:
        out["person"] = {k: who[k] for k in ("entity_id", "name")} | {"direct_conversations": len(who["direct_threads"])} \
            | ({"others_with_this_name": who["others"]} if who.get("others") else {})
    out["rules"] = COUNT_RULES
    return out


def order_of(value: str | None) -> str:
    """'newest'/'desc' → desc, 'oldest'/'asc' → asc (empty: desc)."""
    o = ORDERS.get(str(value or "desc").strip().lower())
    if not o:
        raise UnknownFilter("order: newest (or desc) | oldest (or asc)", ["newest", "oldest"])
    return o


def resolve_types(values: Iterable[str] | None) -> tuple[list[str], list[str]]:
    """(exact names, families). 'message.received' = that type exactly, as before; 'message.*' = every registered
    message.<x> type. A bare family name ('message') or an unknown name raises UnknownFilter with the members or the
    closest registered names."""
    import difflib
    known = sorted(types.names())
    exact, families = [], []
    for v in (str(x).strip() for x in values or [] if str(x).strip()):
        if v.endswith(".*"):
            fam = v[:-2].rstrip(".")
            if not any(n.startswith(fam + ".") for n in known):
                raise UnknownFilter(f"no event family {v!r}", sorted({n.split(".")[0] + ".*" for n in known}))
            families.append(fam)
        elif v in known:
            exact.append(v)
        else:
            members = [n for n in known if n.startswith(v + ".")]
            if members:
                raise UnknownFilter(f"{v!r} is an event family, not a type: event_type='{v}.*' reads all of it, or "
                                    f"name one of its types", members + [f"{v}.*"])
            raise UnknownFilter(f"unknown event_type {v!r}",
                                difflib.get_close_matches(v, known, n=4, cutoff=0.5) or known)
    return exact, families


NOT_RETRACTED = """not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                        and r.payload->>'target_event_id' = e.event_id::text)"""
# a count reads every matching row: the retractions are hashed once (a per-row lookup took 44 s on the whole history)
GONE = """with gone as materialized (select distinct (r.payload->>'target_event_id')::uuid t from core.events r
          where r.event_type = 'event.retracted' and r.payload ? 'target_event_id')"""


def _filters(*, source=None, event_types=None, thread_id=None, actor_identity_id=None, since=None, until=None,
             text=None, include_retracted=False, max_privacy="local_only", event_id=None, person=None,
             direction=None) -> tuple[list[str], list]:
    """The where clause of a read or a count (same filters, same privacy, same hidden retractions)."""
    where, args = [], []
    if event_id:
        where.append("e.event_id = %s::uuid"); args.append(event_id)
    if source in SOURCE_GROUPS:   # by the author's nature, whatever the channel (authors.py, 27/11)
        with connection() as conn:
            others = authors.nonhuman_threads(conn)
        machine = [t for t, k in others.items() if k in ("walter", "agent")]
        if source == "people":
            where.append("""e.source <> all(%s) and coalesce(i.attributes->>'author', 'human') = 'human'
                            and (e.thread_id is null or e.thread_id <> all(%s))""")
            args += [sorted(authors.agent_sources()) + privacy.raw_local_sources(), list(others)]
        else:
            where.append("""(e.source = any(%s) or i.attributes->>'author' in ('walter', 'agent')
                             or e.thread_id = any(%s))""")
            args += [sorted(authors.agent_sources()), machine]
    elif source:
        where.append("e.source = %s"); args.append(source)
    if event_types:
        exact, families = resolve_types(event_types)
        terms = (["e.event_type = any(%s)"] if exact else []) + (["e.event_type like any(%s)"] if families else [])
        where.append("(" + " or ".join(terms) + ")")
        args += ([exact] if exact else []) + ([[f.replace("_", "\\_") + ".%" for f in families]] if families else [])
    if thread_id:
        where.append("e.thread_id = %s"); args.append(thread_id)
    if actor_identity_id:
        where.append("e.actor_identity_id = %s"); args.append(actor_identity_id)
    if since:
        where.append("e.occurred_at >= %s"); args.append(_ts(since))
    if until:
        where.append("e.occurred_at < %s"); args.append(_ts(until))
    if text:
        where.append("e.content ilike %s"); args.append(f"%{text}%")
    allowed = privacy.allowed_classes(max_privacy)
    where.append("e.privacy_class = any(%s)"); args.append(allowed)
    if max_privacy == "cloud_allowed" and privacy.raw_local_sources():   # raw bank rows never leave the VM (04/12)
        where.append("e.source <> all(%s)"); args.append(privacy.raw_local_sources())
    if not include_retracted:
        where.append(NOT_RETRACTED)
    if direction:
        if direction not in DIRECTIONS:
            raise UnknownFilter(f"direction: {direction!r}", sorted(DIRECTIONS))
        where.append("coalesce(i.is_self, false)" if direction == "sent" else "not coalesce(i.is_self, false)")
    if person:
        who = person if isinstance(person, dict) else person_scope(person)
        where.append("""(e.actor_identity_id = any(%s::uuid[])
                         or (coalesce(i.is_self, false) and e.thread_id = any(%s)))""")
        args += [who["identities"], who["direct_threads"]]
    return where, args


def get_events(*, source: str | None = None, event_types: list[str] | None = None, thread_id: str | None = None,
               actor_identity_id: str | None = None, since: Any = None, until: Any = None, text: str | None = None,
               limit: int = 50, include_retracted: bool = False, max_privacy: str = "local_only",
               order: str = "desc", event_id: str | None = None, person: str | None = None,
               direction: str | None = None) -> list[dict]:
    """Read events newest first (order="asc"/"oldest": oldest first, e.g. « the first event about X »). Retracted
    events are hidden unless include_retracted. max_privacy: 'cloud_allowed' returns only cloud_allowed rows (for
    callers that will ship them to a cloud model). event_types: exact names and/or families ('message.*'); an unknown
    one raises UnknownFilter. source: one technical source, or a group by the author's nature (authors.py) —
    'people' (exchanges with humans, any channel: no agent runtime, no author that is W.Alter, an agent, a bot or a
    service, no one-to-one conversation with one of them) / 'agents' (the conversations with W.Alter and other
    agents, any channel). Each row says its author's nature (actor_kind)."""
    order = order_of(order)
    where, args = _filters(source=source, event_types=event_types, thread_id=thread_id,
                           actor_identity_id=actor_identity_id, since=since, until=until, text=text,
                           include_retracted=include_retracted, max_privacy=max_privacy, event_id=event_id,
                           person=person, direction=direction)
    sql = f"""select e.event_id::text, e.event_type, e.source, e.source_account, e.source_id, e.occurred_at,
                     e.thread_id, e.reply_to, e.content, e.payload, e.object_refs, e.privacy_class,
                     i.display_name as actor_name, i.is_self as actor_is_self,
                     coalesce(i.attributes->>'author', 'human') as actor_kind
              from core.events e left join core.source_identities i on i.identity_id = e.actor_identity_id
              {'where ' + ' and '.join(where) if where else ''}
              order by e.occurred_at {order}, e.event_id {order} limit %s"""
    with connection() as conn:
        rows = conn.execute(sql, (*args, int(limit))).fetchall()
        if event_id and rows:     # one event in full: its files and their derived text too (A5)
            atts = attachments(rows, max_privacy=max_privacy, chars=4000, conn=conn)
            for r in rows:
                r["attachments"] = atts.get(r["event_id"], [])
        if max_privacy != "local_only":   # a reader that ships rows to a model (cloud-safe): credentials masked before (05/12)
            rows = [privacy.mask_tree(r) for r in rows]
        return rows


def staleness(rows: list[dict], source: str | None = None) -> dict:
    """{"freshness": {source: {state, synced_at, reason}}} for the sources of a newest-first read that Memory no longer
    receives up to date (ingestion.freshness) — with the people group, every messaging and e-mail source, even one that
    returned nothing — so a reader never takes older messages for the latest; {} when all are live."""
    from . import ingestion
    with connection() as conn:
        wanted = {r["source"] for r in rows if r.get("source")}
        if source == "people":
            wanted |= {r["source"] for r in conn.execute(
                "select source from core.sources where kind in ('messaging', 'email')")}
        elif source and source not in SOURCE_GROUPS:
            wanted.add(source)
        late = {s: f for s, f in ingestion.freshness(wanted, conn=conn).items() if f["state"] != "live"}
    return {"freshness": late, "freshness_note": "these sources are not synchronised up to now: newer events may be "
            "missing"} if late else {}


# ───────────────────────────── attachments (A5, 2026-11-11) ─────────────────────────────
# A message's files are resolved at read time through core.object_links (the connectors link each stored file to its
# message) and core.events.object_refs, so the whole history shows its attachments without rewriting append-only rows.
EVENT_LINKS = {"beeper": ("beeper_message", ""), "gmail": ("email", "gmail:")}   # source → (link type, id prefix)
THREAD_LINKS = {"hermes": "hermes_session"}                                       # files linked to a whole thread
ATTACHMENT_CHARS = 300
_KIND_LABEL = {"transcript": "transcript", "extract": "text", "ocr": "ocr", "caption": "caption"}


def link_target(source: str | None, source_id: str | None) -> tuple[str, str] | None:
    """The core.object_links target of a message event, or None when its source links no files per message."""
    if source not in EVENT_LINKS or not source_id:
        return None
    kind, prefix = EVENT_LINKS[source]
    return kind, prefix + str(source_id)


def link_sql(alias: str = "e") -> str:
    """SQL condition joining core.object_links `l` to the events `alias` (per-message links)."""
    return " or ".join(f"({alias}.source = '{s}' and l.target_type = '{t}' and l.target_id = '{p}' || {alias}.source_id)"
                       for s, (t, p) in EVENT_LINKS.items())


def _attachment(o: dict, chars: int, allowed: list[str]) -> dict:
    if o["privacy_class"] not in allowed:
        return {"object_id": o["id"], "kind": o["kind"], "withheld": "privacy"}
    text = o.get("derived_text")
    media = (o.get("meta") or {}).get("media") or {}
    return {"object_id": o["id"], "kind": o["kind"], "mime": o.get("mime"), "name": o.get("original_name"),
            "derived_kind": o.get("derived_kind"),
            "text": None if text is None else (text[:chars] + ("…" if len(text) > chars else "")),
            **({"note": media.get("reason") or media.get("result")} if text == "" and media else {})}


def attachments(rows: list[dict], *, max_privacy: str = "cloud_allowed", chars: int = ATTACHMENT_CHARS,
                conn=None) -> dict[str, list[dict]]:
    """event_id → [{object_id, kind, mime, name, derived_kind, text (bounded)}] for these event rows (they need
    event_id, source, source_id and optionally object_refs). Objects the reader may not see keep only id and kind.
    No query when no row can carry files."""
    keys: dict[tuple[str, str], list[str]] = {}
    refs: dict[str, list[str]] = {}
    for r in rows:
        t = link_target(r.get("source"), r.get("source_id"))
        if t:
            keys.setdefault(t, []).append(str(r["event_id"]))
        for o in r.get("object_refs") or []:
            refs.setdefault(str(o), []).append(str(r["event_id"]))
    if not keys and not refs:
        return {}
    if conn is None:
        with connection() as c:
            return attachments(rows, max_privacy=max_privacy, chars=chars, conn=c)
    found = conn.execute(
        """select l.target_type, l.target_id, null::text as ref, o.id::text as id, o.kind, o.mime, o.original_name,
                  o.derived_kind, o.derived_text, o.privacy_class, o.meta, o.captured_at
           from core.object_links l join core.objects o on o.id = l.object_id
           where (l.target_type, l.target_id) in (select * from unnest(%s::text[], %s::text[])) and o.purged_at is null
           union all
           select null, null, o.id::text, o.id::text, o.kind, o.mime, o.original_name, o.derived_kind, o.derived_text,
                  o.privacy_class, o.meta, o.captured_at
           from core.objects o where o.id = any(%s::uuid[]) and o.purged_at is null
           order by captured_at nulls last, id""",
        ([k[0] for k in keys], [k[1] for k in keys], list(refs))).fetchall()
    allowed = privacy.allowed_classes(max_privacy)
    out: dict[str, list[dict]] = {}
    for o in found:
        owners = keys.get((o["target_type"], o["target_id"]), []) if o["ref"] is None else refs.get(o["ref"], [])
        for eid in owners:
            lst = out.setdefault(eid, [])
            if all(a["object_id"] != o["id"] for a in lst):
                lst.append(_attachment(o, chars, allowed))
    return out


def attachment_line(a: dict) -> str:
    """One attachment as a model reads it: [audio · object <id> · transcript: "…"]."""
    head = f"[{a.get('kind') or 'file'} · object {a['object_id']}"
    if a.get("withheld"):
        return head + " · not readable here]"
    if a.get("text") is None:
        return head + (f" · {a['name']}" if a.get("name") else "") + " · no text yet]"
    if a["text"] == "":
        return head + f" · {a.get('note') or 'no text'}]"
    label = _KIND_LABEL.get(a.get("derived_kind") or "", "text")
    return head + f' · {label}: "' + a["text"].replace("\n", " ") + '"]'


def render_message(row: dict, atts: list[dict] | None = None) -> str:
    """A message's text followed by one line per attachment (for any renderer of a conversation): pass the row and
    `attachments([rows])[event_id]`, or use render_messages."""
    parts = [row.get("content") or ""] + [attachment_line(a) for a in atts or []]
    return "\n".join(p for p in parts if p)


def render_messages(rows: list[dict], *, max_privacy: str = "cloud_allowed", chars: int = ATTACHMENT_CHARS) -> list[str]:
    """Each row's text with its attachment lines (one query for all rows); never raises (text only on error)."""
    try:
        atts = attachments(rows, max_privacy=max_privacy, chars=chars)
    except Exception:  # noqa: BLE001
        atts = {}
    return [render_message(r, atts.get(str(r.get("event_id")))) for r in rows]


def spoken_texts(rows: list[dict], *, max_privacy: str = "cloud_allowed", chars: int = ATTACHMENT_CHARS) -> list[str]:
    """Each row's text plus only the attachments that HAVE words (a voice note's transcript, a document's text): what a
    reader of the conversation would read. Files without text add nothing, so a decision keyed on these words is not
    re-asked for a photo. Never raises (text only on error)."""
    try:
        atts = attachments(rows, max_privacy=max_privacy, chars=chars)
    except Exception:  # noqa: BLE001
        atts = {}
    return [render_message(r, [a for a in atts.get(str(r.get("event_id")), []) if a.get("text")]) for r in rows]


def owner_label() -> str:
    """How the owner is named in a conversation read by an agent: the instance's form of address (instance.toml
    [owner] address), never the technical account ID of a network."""
    global _owner_label
    if _owner_label is None:
        try:
            import tomllib
            from pathlib import Path
            root = Path(Path("/etc/walter/instance").read_text().strip())
            _owner_label = str((tomllib.loads((root / "instance.toml").read_text()).get("owner") or {}).get("address")
                               or "owner")
        except (OSError, ValueError):
            _owner_label = "owner"
    return _owner_label


_owner_label: str | None = None


def compact(rows: list[dict], text: str | None = None, width: int = 500, budget: int = 16000, *,
            max_privacy: str = "cloud_allowed", limit: int | None = None) -> dict:
    """Events as an agent reads them: no payload, the content cut to a window around the searched text, the whole
    answer bounded. One full event = get_events(event_id=…). A 50-event answer used to be ~56K chars: spilled to a
    file, then grepped, then searched again (11 steps for « the first event about Sagora », 07/11).
    Each message carries its files (`attachments`, with their derived text, bounded) — A5."""
    out, used, low = [], 0, (text or "").lower()
    try:
        atts = attachments(rows, max_privacy=max_privacy)
    except Exception:  # noqa: BLE001 — attachments enrich the answer, never break it
        atts = {}
    # a conversation read (one thread, no searched words) is a transcript: the thread is said once, each line keeps
    # only what a reader cites (event_id, instant, author, text), and the hint names the exact next window, so the
    # following call continues where this one stopped instead of re-reading the same days
    thread = bool(rows) and not text and len({(r.get("source"), r.get("thread_id")) for r in rows}) == 1
    for r in rows:
        content = r.get("content") or ""
        if thread:
            item = {"event_id": r["event_id"], "at": str(r["occurred_at"])[:19],
                    "who": owner_label() if r.get("actor_is_self") else (r.get("actor_name") or "?"),
                    "text": content[:width] + ("…" if len(content) > width else "")}
            if r["event_type"] not in ("message.sent", "message.received"):
                item["type"] = r["event_type"]
            if r.get("actor_kind") not in (None, "human"):
                item["kind"] = r["actor_kind"]           # W.Alter, an agent, a bot or a service (authors.py)
            if atts.get(str(r["event_id"])):
                item["attachments"] = atts[str(r["event_id"])]
            size = len(json.dumps(item, ensure_ascii=False, default=str))
            if out and (used + size > budget or (limit and len(out) >= limit)):
                break
            out.append(item); used += size
            continue
        i = content.lower().find(low) if low else -1
        start = max(0, i - width // 3) if i > 0 else 0
        snippet = ("…" if start else "") + content[start:start + width] + ("…" if start + width < len(content) else "")
        item = {"event_id": r["event_id"], "occurred_at": str(r["occurred_at"]), "source": r["source"],
                "event_type": r["event_type"], "thread_id": r.get("thread_id"), "source_id": r.get("source_id"),
                "actor": owner_label() if r.get("actor_is_self") else r.get("actor_name"),
                "chars": len(content), "content": snippet,
                **({"actor_kind": r["actor_kind"]} if r.get("actor_kind") not in (None, "human") else {})}
        if atts.get(str(r["event_id"])):
            item["attachments"] = atts[str(r["event_id"])]
        size = len(json.dumps(item, ensure_ascii=False, default=str))
        if out and (used + size > budget or (limit and len(out) >= limit)):
            break
        out.append(item); used += size
    more = len(rows) - len(out)   # with `limit`, the caller fetched one row more: « more » then means « there is more »
    if thread:
        newest_first = len(rows) > 1 and rows[0]["occurred_at"] > rows[-1]["occurred_at"]
        # until is exclusive (the last shown), since inclusive (the first not shown): no event read twice
        edge = (str(rows[len(out) - 1]["occurred_at"]) if newest_first else str(rows[len(out)]["occurred_at"])) \
            if more and out else None
        nxt = ({"until": edge} if newest_first else {"since": edge}) if edge else None
        from .refs import encode_cursor
        cursor = encode_cursor("events", nxt) if nxt else None   # lot 3e: the one paging form, passed back as is
        return {"source": rows[0]["source"], "thread_id": rows[0]["thread_id"], "events": out, "truncated": more,
                **({"next": nxt, "cursor": cursor,
                    "hint": f"{more} more not shown: call again with cursor={cursor!r} (or {nxt}) to continue without overlap"}
                   if nxt else {})}
    return {"events": out, "truncated": more,
            **({"hint": f"{more} more not shown: narrow with since/until, or read one event in full by event_id"}
               if more else {})}


def with_refs(rows: list[dict], *, max_privacy: str = "local_only") -> list[dict]:
    """Full events as read by event_id (lot 3e): each with its `typed_ref`, and `reply_to_event_id` when the message it
    answers is a known event the same reader may read (`reply_to` keeps the source's own message id). Nothing about an
    event the reader may not read is revealed, not even that it exists."""
    out = []
    for r in rows:
        r = {**r, "typed_ref": f"event:{r['event_id']}"} if r.get("event_id") else dict(r)
        if r.get("reply_to") and r.get("source"):
            try:
                with connection() as conn:
                    hit = conn.execute("""select event_id::text from core.events where source = %s and source_id = %s
                                          and (thread_id is not distinct from %s) limit 1""",
                                       (r["source"], r["reply_to"], r.get("thread_id"))).fetchone()
                if hit and get_events(event_id=hit["event_id"], limit=1, max_privacy=max_privacy):
                    r["reply_to_event_id"] = hit["event_id"]
            except Exception:  # noqa: BLE001 — an enrichment, never a failure of the read
                pass
        out.append(r)
    return out


def stats() -> list[dict]:
    with connection() as conn:
        return conn.execute("""select source, event_type, count(*) as n, min(occurred_at) as first, max(occurred_at) as last
                               from core.events group by 1, 2 order by 1, 2""").fetchall()
