"""Group membership graph, Kardex V1 relationship baselines and communication deviations (L0, no LLM), and the fast
person card (§24). Who is who (accounts → entities, merges) is Memory's: entities.py.
"""
from __future__ import annotations

import os
import threading
import time

from .db import connection

VERSION = "social-3"
_CARD_CACHE: dict[tuple, tuple[float, dict]] = {}
_CARD_TTL_S = 60.0
_CARD_LOCK = threading.Lock()


def invalidate_cards() -> None:
    with _CARD_LOCK:
        _CARD_CACHE.clear()


def sync_groups() -> dict:
    """Group chats → group entities; members → member_of relationships (valid_from = first message)."""
    with connection() as conn:
        groups = conn.execute("""
            select e.thread_id, max(e.payload->'chat'->>'title') title, max(e.source_account) network,
                   min(e.occurred_at) first, max(e.occurred_at) last
            from core.events e where e.source = 'beeper' and e.payload->'chat'->>'type' = 'group'
            group by e.thread_id""").fetchall()
        from . import entities
        gate, n_rel = entities.gate(conn), 0
        for g in groups:
            ent = conn.execute("""select entity_id from core.entities where entity_type = 'group' and attributes->>'thread_id' = %s""",
                               (g["thread_id"],)).fetchone()
            if not ent:
                # a group seen is not yet part of the owner's world: entities.relevance wakes it when he writes there
                ent = {"entity_id": gate.add("entities", {"entity_type": "group", "canonical_name": g["title"] or g["thread_id"],
                                                          "attributes": {"thread_id": g["thread_id"], "network": g["network"],
                                                                         "origin": "account"}, "status": "inactive"},
                                             key="entity:create", verdict="new", decided_by="deterministic:observed_group")}
            n_rel += conn.execute("""
                insert into core.relationships (subject_id, predicate, object_id, valid_from, confidence, status, derived_by,
                                                processor_version)
                select l.entity_id, 'member_of', %s, min(e.occurred_at), 0.9, 'derived', 'social.sync_groups', %s
                from core.events e join core.identity_links l on l.identity_id = e.actor_identity_id and l.status = 'confirmed'
                where e.source = 'beeper' and e.thread_id = %s
                  and not exists (select 1 from core.relationships r where r.subject_id = l.entity_id
                                  and r.predicate = 'member_of' and r.object_id = %s)
                group by l.entity_id""", (ent["entity_id"], VERSION, g["thread_id"], ent["entity_id"])).rowcount
    return {"groups": len(groups), "memberships_added": n_rel}


BASELINE_SQL = """
with self_ent as (select entity_id from core.entities where (attributes->>'is_self')::boolean limit 1),
single as (   -- single chats and their counterpart entity
  select e.thread_id, min(l.entity_id::text)::uuid as other
  from core.events e join core.identity_links l on l.identity_id = e.actor_identity_id and l.status = 'confirmed'
       join core.entities pe on pe.entity_id = l.entity_id and pe.entity_type = 'person'
  where e.source = 'beeper' and e.payload->'chat'->>'type' = 'single' and e.event_type = 'message.received'
    and l.entity_id not in (select entity_id from self_ent)
    and pe.canonical_name !~ '^@[a-z0-9_]*bot:beeper\\.local$'   -- bridge bots (e.g. @whatsappbot) are not the counterpart
  group by e.thread_id having count(distinct l.entity_id) = 1),
first_seen as ( -- earliest exchange per counterpart so new contacts are not diluted while bursts use full calendar window
  select s.other, min(e.occurred_at) first_ever
  from core.events e join single s on s.thread_id = e.thread_id
  where e.source = 'beeper' and e.event_type in ('message.sent','message.received')
  group by s.other),
msgs as (    -- one message once: the same chat bridged through two accounts (two Instagram logins) is not two messages
  select other, source_account, occurred_at, me, len,
         lag(occurred_at) over w as prev_at, lag(me) over w as prev_me
  from (select distinct on (coalesce(e.payload->'chat'->>'id', e.thread_id), e.occurred_at, e.event_type,
                            md5(coalesce(e.content, '')))
               s.other, coalesce(e.payload->'chat'->>'id', e.thread_id) chat, e.source_account, e.occurred_at,
               e.event_type = 'message.sent' as me, length(coalesce(e.content, '')) len
        from core.events e join single s on s.thread_id = e.thread_id
        where e.source = 'beeper' and e.event_type in ('message.sent','message.received')
          and e.occurred_at >= now() - %(win)s::interval
        order by coalesce(e.payload->'chat'->>'id', e.thread_id), e.occurred_at, e.event_type,
                 md5(coalesce(e.content, '')), e.source_account) d
  window w as (partition by chat order by occurred_at))
select m.other as entity_id, array_agg(distinct m.source_account) channels, count(*) messages,
       count(*) filter (where m.me) from_me, count(*) filter (where not m.me) from_them,
       count(*)::real / greatest(1.0, least(extract(epoch from %(win)s::interval) / 86400.0,
                                            extract(epoch from (now() - min(f.first_ever))) / 86400.0)) msgs_per_day,
       count(distinct m.occurred_at::date) active_days,
       (count(*) filter (where m.me and (m.prev_at is null or m.occurred_at - m.prev_at > interval '6 hours')))::real
         / nullif(count(*) filter (where m.prev_at is null or m.occurred_at - m.prev_at > interval '6 hours'), 0) initiation_ratio_me,
       percentile_cont(0.5) within group (order by extract(epoch from m.occurred_at - m.prev_at))
         filter (where m.me and m.prev_me = false and m.occurred_at - m.prev_at < interval '24 hours') median_reply_me_s,
       percentile_cont(0.5) within group (order by extract(epoch from m.occurred_at - m.prev_at))
         filter (where not m.me and m.prev_me and m.occurred_at - m.prev_at < interval '24 hours') median_reply_them_s,
       avg(m.len) filter (where m.me) avg_len_me, avg(m.len) filter (where not m.me) avg_len_them,
       min(m.occurred_at) first_contact, max(m.occurred_at) last_contact
from msgs m join first_seen f on f.other = m.other group by m.other"""

WINDOWS = {"7d": "7 days", "14d": "14 days", "30d": "30 days", "90d": "90 days", "365d": "365 days", "all": "100 years"}


def compute_baselines() -> dict:
    out = {}
    with connection() as conn:
        for name, interval in WINDOWS.items():
            rows = conn.execute(BASELINE_SQL, {"win": interval}).fetchall()
            conn.execute("delete from kardex.relationship_baselines where window_name = %s", (name,))
            for r in rows:
                conn.execute("""insert into kardex.relationship_baselines (entity_id, window_name, channels, messages, from_me,
                                    from_them, msgs_per_day, active_days, initiation_ratio_me, median_reply_me_s,
                                    median_reply_them_s, avg_len_me, avg_len_them, first_contact, last_contact, processor_version)
                                values (%(entity_id)s, %(w)s, %(channels)s, %(messages)s, %(from_me)s, %(from_them)s, %(msgs_per_day)s,
                                        %(active_days)s, %(initiation_ratio_me)s, %(median_reply_me_s)s, %(median_reply_them_s)s,
                                        %(avg_len_me)s, %(avg_len_them)s, %(first_contact)s, %(last_contact)s, %(v)s)""",
                             {**r, "w": name, "v": VERSION})
            out[name] = len(rows)
    return out


SUPERSEDED = "superseded:dedupe-2026-12-06"   # deviations measured on doubled Beeper messages (two IG accounts)


def detect_deviations(min_baseline_msgs: int = 30) -> int:
    """Compare the last 14 days with the 90-day baseline; record high-signal measurable changes only (no speculative cause).
    17/12/2026: requires meaningful 14d sample size (>=6 msgs for ratio/latency/length; >=1 msg/day baseline for full
    silence), computes calibrated confidence (high/medium/low), and writes factual contextual observations."""
    checks = [  # metric, min_14d_msgs, threshold test, wording
        ("msgs_per_day", 0, lambda b, c: (c == 0 and b >= 1.0) or (b >= 0.5 and (c < 0.3 * b or c > 3.0 * b)),
         "volume de messages par jour"),
        ("median_reply_them_s", 6, lambda b, c: c > 4.0 * b and c > 600, "délai médian de réponse de la personne (s)"),
        ("initiation_ratio_me", 6, lambda b, c: abs(c - b) > 0.3, "part des conversations lancées par Monsieur"),
        ("avg_len_them", 6, lambda b, c: c < 0.4 * b and b >= 15, "longueur moyenne de ses messages (car.)"),
    ]
    n = 0
    with connection() as conn:
        rows = conn.execute("""select b.entity_id, b.messages bm, coalesce(c.messages, 0) cm, e.canonical_name,
                                      b.last_contact b_last,
                                      b.msgs_per_day b_msgs_per_day, c.msgs_per_day c_msgs_per_day,
                                      b.median_reply_them_s b_median_reply_them_s, c.median_reply_them_s c_median_reply_them_s,
                                      b.initiation_ratio_me b_initiation_ratio_me, c.initiation_ratio_me c_initiation_ratio_me,
                                      b.avg_len_them b_avg_len_them, c.avg_len_them c_avg_len_them
                               from kardex.relationship_baselines b
                               join core.entities e on e.entity_id = b.entity_id
                               left join kardex.relationship_baselines c on c.entity_id = b.entity_id and c.window_name = '14d'
                               where b.window_name = '90d' and b.messages >= %s""", (min_baseline_msgs,)).fetchall()
        for r in rows:
            cm = int(r["cm"] or 0)
            bm = int(r["bm"] or 0)
            for metric, min_cm, test, label in checks:
                if cm < min_cm:
                    continue
                base = r[f"b_{metric}"]
                cur = r[f"c_{metric}"] if cm > 0 else (0.0 if metric == "msgs_per_day" else None)
                if base is None or cur is None or base == 0:
                    continue
                if test(base, cur):
                    # a change is recorded when it appears, not again every day while it lasts
                    if conn.execute("""select 1 from kardex.communication_deviations where entity_id = %s and metric = %s
                                         and detected_on >= current_date - 14
                                         and processor_version = %s""",
                                    (r["entity_id"], metric, VERSION)).fetchone():
                        continue
                    ratio = cur / base if base else None
                    if bm >= 100 and (cm >= 15 or (metric == "msgs_per_day" and cur == 0 and base >= 2.0)):
                        conf = "high"
                    elif bm >= 50 and (cm >= 8 or (metric == "msgs_per_day" and cur == 0)):
                        conf = "medium"
                    else:
                        conf = "low"
                    last_s = f", dernier échange le {r['b_last']:%d/%m/%Y}" if r.get("b_last") else ""
                    if metric == "msgs_per_day" and cur == 0:
                        obs = (f"Silence mesuré avec {r['canonical_name']} : 0 message sur 14 j "
                               f"(contre {base:.1f}/j sur 90 j, {bm} msgs{last_s}).")
                    elif ratio is not None and ratio >= 1.0:
                        obs = (f"Hausse mesurée avec {r['canonical_name']} : {label} {base:.2f} → {cur:.2f} "
                               f"(×{ratio:.1f}, {cm} msgs sur 14 j vs {bm} sur 90 j).")
                    else:
                        drop = round(100 * (1.0 - (ratio or 0.0)))
                        obs = (f"Baisse mesurée avec {r['canonical_name']} : {label} {base:.2f} → {cur:.2f} "
                               f"(-{drop} %, {cm} msgs sur 14 j vs {bm} sur 90 j{last_s}).")
                    n += conn.execute("""insert into kardex.communication_deviations (entity_id, metric, baseline, current, ratio,
                                             baseline_window, current_window, sample_size, confidence, observation, processor_version)
                                         values (%s,%s,%s,%s,%s,'90d','14d',%s,%s,%s,%s) on conflict do nothing""",
                                      (r["entity_id"], metric, base, cur, ratio, cm if cm > 0 else bm, conf, obs, VERSION)).rowcount
    return n


def find_entities(query: str, limit: int = 5) -> list[dict]:
    with connection() as conn:
        return conn.execute("""
            select en.entity_id::text, en.entity_type, en.canonical_name, en.aliases, en.kardex_contact_id,
                   coalesce(b.messages, 0) messages, b.last_contact
            from core.entities en
            left join kardex.relationship_baselines b on b.entity_id = en.entity_id and b.window_name = 'all'
            where en.status <> 'merged' and (en.canonical_name ilike %(q)s or exists (select 1 from unnest(en.aliases) a where a ilike %(q)s)
               or exists (select 1 from core.identity_links l join core.source_identities si on si.identity_id = l.identity_id
                          where l.entity_id = en.entity_id and l.status = 'confirmed'
                            and (si.display_name ilike %(q)s or si.handles::text ilike %(q)s or %(raw)s = any(si.phones))))
            order by en.status = 'active' desc, coalesce(b.messages, 0) desc limit %(n)s""", {"q": f"%{query}%", "raw": query, "n": limit}).fetchall()


def conversations(conn, entity_id: str, allowed: list[str], limit: int = 8) -> list[dict]:
    """Where the owner and this person talk: every chat thread (Beeper networks, e-mail…) in which one of the
    person's confirmed identities wrote, direct chats first, then by last exchange. Each entry gives what a reader
    needs to open the exchanges directly — memory_events(thread_id=…, since=…) — without searching by text:
    source, thread_id, network, single/group, message count, first/last exchange, last message from each side.
    Counts skip retracted events (duplicates, corrections)."""
    rows = conn.execute("""
        with gone as materialized (select r.payload->>'target_event_id' id from core.events r where r.event_type = 'event.retracted'
                                     and r.payload->>'target_event_id' is not null),
             mine as (select distinct e.source, e.thread_id from core.events e
                      join core.identity_links l on l.identity_id = e.actor_identity_id
                      where l.entity_id = %(e)s and l.status = 'confirmed' and e.thread_id is not null
                        and e.event_type in ('message.received', 'message.sent', 'email.received', 'email.sent'))
        select m.source, m.thread_id, max(e.payload->'chat'->>'network') network, max(e.payload->'chat'->>'type') chat_type,
               max(e.payload->'chat'->>'title') title, count(*) messages,
               min(e.occurred_at) first_exchange, max(e.occurred_at) last_exchange,
               max(e.occurred_at) filter (where e.event_type like '%%.sent') last_from_owner,
               max(e.occurred_at) filter (where e.event_type like '%%.received') last_from_them
        from mine m join core.events e on e.source = m.source and e.thread_id = m.thread_id
        where e.event_type in ('message.received', 'message.sent', 'email.received', 'email.sent')
          and e.privacy_class = any(%(a)s)
          and not exists (select 1 from gone where gone.id = e.event_id::text)   -- read once: a probe per message and month = 7.5 M reads
        group by 1, 2
        order by max(e.payload->'chat'->>'type') = 'single' desc nulls last, max(e.occurred_at) desc limit %(n)s""",
                        {"e": entity_id, "a": allowed, "n": limit}).fetchall()
    return [{**r, "read_with": {"tool": "memory_events", "thread_id": r["thread_id"], "source": r["source"]}}
            for r in rows]


def person_card(entity_id: str, max_privacy: str = "local_only", audience: str | None = None) -> dict:
    """Fast social card (§24): identity, accounts, relationship metrics, deviations, Kardex knowledge, shared groups,
    recent interactions, media counts. Deep dive happens through events/objects.
    What may be shown is decided by read_policy (one place for every reader): audience owner_local (max_privacy
    local_only), cloud_model (cloud_allowed: anything that reaches a cloud model) or third_party. Only current claims
    (not superseded/retracted/expired), within the audience's sensitivity, mention policy, disclosure and origin
    rules; unconfirmed claims are marked; phones are masked and the current location withheld outside owner_local."""
    from . import privacy, read_policy
    audience = audience or read_policy.audience_for(max_privacy)
    shown_as = "owner_local" if audience == "cloud_model" and read_policy._reasoning_full() else audience
    allowed = privacy.allowed_classes("local_only" if audience == "owner_local" else "cloud_allowed")
    cache_key = (str(entity_id), max_privacy, audience, shown_as)
    with connection() as conn:
        info = getattr(conn, "info", None)
        is_prod = (not os.environ.get("PYTEST_CURRENT_TEST")
                   and getattr(info, "dbname", "") == "walter" and getattr(info, "port", 5433) == 5433)
        if is_prod:
            now_m = time.monotonic()
            with _CARD_LOCK:
                hit = _CARD_CACHE.get(cache_key)
                if hit is not None and now_m - hit[0] < _CARD_TTL_S:
                    return hit[1]
        en = conn.execute("select * from core.entities where entity_id = %s", (entity_id,)).fetchone()
        accounts = conn.execute("""select si.source, si.account, si.display_name, si.handles, si.phones, l.method
                                   from core.identity_links l join core.source_identities si on si.identity_id = l.identity_id
                                   where l.entity_id = %s and l.status = 'confirmed'""", (entity_id,)).fetchall()
        if shown_as != "owner_local":
            accounts = [{**a, "phones": [read_policy.mask_phone(p) for p in (a["phones"] or [])]} for a in accounts]
        metrics = {r["window_name"]: {k: r[k] for k in ("messages", "from_me", "from_them", "msgs_per_day", "initiation_ratio_me",
                                                         "median_reply_me_s", "median_reply_them_s", "avg_len_me", "avg_len_them",
                                                         "first_contact", "last_contact", "channels")}
                   for r in conn.execute("select * from kardex.relationship_baselines where entity_id = %s", (entity_id,)).fetchall()}
        deviations = conn.execute("""select metric, observation, detected_on from kardex.communication_deviations
                                     where entity_id = %s and acknowledged_at is null
                                       and processor_version is distinct from %s
                                       and confidence in ('high', 'medium')
                                       and detected_on >= current_date - 21
                                     order by detected_on desc limit 3""",
                                  (entity_id, SUPERSEDED)).fetchall()
        # what Walter Memory knows about the person (E2E 20/11: one truth): the canonical knowledge whose subject is
        # this entity — current statements and plans, then what they replaced — read exactly as the relation state
        # (P3, relation._items) reads it, never a second copy
        from . import relation
        k = relation._items(conn, entity_id, None, allowed, shown_as != "owner_local")
        trim = lambda xs, n: [{f: x.get(f) for f in ("id", "text", "who", "stage", "said", "until", "how")  # noqa: E731
                               if x.get(f) is not None} for x in sorted(xs, key=lambda x: str(x.get("said")), reverse=True)[:n]]
        knowledge = {"current": trim(k["statements"], 12), "plans": trim(k["plans"], 8),
                     "history": trim(k["history"], 8), "withheld": k["withheld"]}
        kardex = {}
        if en["kardex_contact_id"] is not None:
            fields = read_policy.CONTACT_FIELDS[shown_as]
            c = conn.execute(f"select {', '.join(fields)} from kardex.contacts where id = %s",
                             (en["kardex_contact_id"],)).fetchone()
            upd = conn.execute("select updated_at from kardex.contacts where id = %s", (en["kardex_contact_id"],)).fetchone()
            # the old Hermes card (frozen since 08/2026): kept, dated, never presented as confirmed (audit 06/12)
            kardex = {"contact": c, "claims": read_policy.kardex_claims(conn, en["kardex_contact_id"], audience),
                      "card_updated_at": upd["updated_at"] if upd else None, "legacy": True}
        from . import certainty, properties as _props
        props = certainty.annotate(conn, _props.of(conn, entity_id))
        groups = conn.execute("""select g.canonical_name, g.attributes->>'network' network from core.relationships r
                                 join core.entities g on g.entity_id = r.object_id
                                 where r.subject_id = %s and r.predicate = 'member_of' limit 15""", (entity_id,)).fetchall()
        recent = [] if audience == "third_party" else conn.execute("""
                                 select e.event_id::text, e.source, e.source_id, e.object_refs, e.occurred_at, e.event_type,
                                        e.source_account, left(e.content, 200) content
                                 from core.events e join core.identity_links l on l.identity_id = e.actor_identity_id
                                 where l.entity_id = %s and l.status = 'confirmed' and e.event_type like 'message.%%'
                                   and e.privacy_class = any(%s)
                                   and not exists (select 1 from core.events r where r.event_type = 'event.retracted'
                                                   and r.payload->>'target_event_id' = e.event_id::text)
                                 order by e.occurred_at desc limit 8""", (entity_id, allowed)).fetchall()
        if recent:   # a voice note says its words in its transcript (events.attachments), as every reader shows it
            from . import events
            atts = events.attachments(recent, max_privacy="local_only" if audience == "owner_local" else "cloud_allowed",
                                     chars=200, conn=conn)
            for m in recent:
                said = [f"[{a.get('kind') or 'fichier'} : {a['text']}]" for a in atts.get(m["event_id"], []) if a.get("text")]
                m["content"] = " ".join(x for x in [m["content"] or ""] + said if x)[:300] or None
                for k in ("event_id", "source", "source_id", "object_refs"):
                    m.pop(k)
        threads = [] if audience == "third_party" else conversations(conn, entity_id, allowed)
        media = conn.execute("""select o.kind, count(*) n from core.objects o join core.object_links ol on ol.object_id = o.id
                                where ol.target_type = 'beeper_message' and split_part(ol.target_id, '|', 1) in (
                                  select distinct e.thread_id from core.events e join core.identity_links l on l.identity_id = e.actor_identity_id
                                  where l.entity_id = %s and e.payload->'chat'->>'type' = 'single')
                                group by 1""", (entity_id,)).fetchall()
        kin = []                                 # what this person is to the owner, as his family tree declares it
        if shown_as == "owner_local":
            from . import entities
            me = conn.execute("""select entity_id::text id from core.entities where entity_type = 'person' and status <> 'merged'
                                 and (attributes->>'is_self')::boolean limit 1""").fetchone()
            kin = [f for f in entities.family(conn, me["id"]) if f["id"] == str(entity_id)] if me else []
    res = {"entity": {k: en[k] for k in ("entity_id", "entity_type", "canonical_name", "aliases", "kardex_contact_id")},
           "kin_to_owner": kin,
           "accounts": accounts, "relationship": metrics, "deviations": deviations, "knowledge": knowledge,
           "kardex": kardex, "properties": props,
           "shared_groups": groups, "conversations": threads, "recent_interactions": recent,
           "media": {m["kind"]: m["n"] for m in media},
           "audience": audience}
    if is_prod:
        with _CARD_LOCK:
            if len(_CARD_CACHE) > 200:
                _CARD_CACHE.clear()
            _CARD_CACHE[cache_key] = (time.monotonic(), res)
    return res
