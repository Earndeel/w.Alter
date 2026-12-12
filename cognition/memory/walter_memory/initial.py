"""Historical initialisation by large blocks (04/12/2026, owner's mission « Accélération massive de l'initialisation
cognitive »): an exceptional operation, not Memory's daily path.

One model call reads a block of tens of thousands of tokens holding many conversations of one period (several sources),
prepared deterministically first (quoted mails cut, promotions and injected noise aside, assistant replies only where
his next message needs them and cut, exact duplicates aside, speakers named, metadata given once per conversation).
The model answers compactly: statements with message numbers and a short exact anchor (never a whole quote); Python
checks every number and anchor against the block. Each conversation's statements then go through the SAME consolidation
as live extraction (extract2.consolidate: validation, reconciliation candidates + one batched Decision per
conversation, entities, write gate, coverage), its index, view invalidation and understanding marks deferred to one pass
per block. A block whose answer is truncated or unreadable is split and read again; what was never read is never
marked covered. Tag init-<slice>-<date> per reading (extract2.backfill_revert undoes it).

Readers run in parallel, each on its own subscription only (organic.toml [initial] readers), never two on one block.
State: extraction.state['initial'] (no new table)."""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import extract2 as x
from . import llm, privacy
from .db import connection

log = logging.getLogger("walter.initial")

KEY = "initial"
BLOCK_CHARS = 110_000          # ≈ 30 k tokens of messages per call: big enough to amortise the instructions, small
                               # enough that the compact answer of a dense block stays far below the output limit
REPLY_CHARS = 500              # an assistant's reply kept as context, cut
AGENT_REPLY_CHARS = 400        # W.Alter's / an agent's reply kept as context, cut
MAX_TOKENS = 30_000
AUTHOR = {"m": "monsieur", "c": "contact", "w": "walter", "t": "tiers"}
KIND_LABEL = {"gmail": "e-mails", "beeper": "messagerie 1:1", "chatgpt": "ChatGPT (assistant externe)",
              "hermes": "W.Alter (Hermes)", "codex": "W.Alter (Codex)", "claude_code": "W.Alter (Claude Code)", "dsh": "W.Alter"}

_lock = threading.Lock()


# ───────────────────────────── preparation (no model) ─────────────────────────────
REREAD_HASHES = ["init-contact", "init-agent"]   # the first block pass (one size for every reader)


def _rows(conn, since: str, until: str | None, classes: list[str] | None, sources: list[str] | None = None,
          reread: str | None = None) -> list[dict]:
    """Uncovered readable messages; with `reread` (a model prefix), instead those covered by that model's first block
    pass (04/12/2026: Neon on 110k-char blocks kept ~6 statements per 100 messages, against ~30 thread by thread)."""
    from .tranches import _readable_sql
    if reread:
        cond = """exists (select 1 from extraction.covered c join extraction.segments g on g.segment_id = c.segment_id
                          where c.processor = %s and c.event_id = e.event_id and g.model like %s
                            and g.prompt_hash = any(%s))"""
        extra = (x.PROCESSOR, reread + "%", REREAD_HASHES)
    else:
        cond = "not exists (select 1 from extraction.covered c where c.processor = %s and c.event_id = e.event_id)"
        extra = (x.PROCESSOR,)
    return conn.execute(f"""
        select e.event_id, {x.EVENT_TYPE} as event_type, e.occurred_at, e.ingested_at, e.content, e.privacy_class,
               e.thread_id, e.payload->>'model' as model, e.payload->>'cwd' as cwd, e.source, e.source_id, e.object_refs,
               e.actor_identity_id::text as actor, e.payload->'chat'->>'type' as chat_type,
               e.payload->'attachments' as files, e.payload->>'subject' as subject, e.payload->>'from' as mail_from,
               e.payload->'labels' as labels
        from core.events e
        where {_readable_sql('e')} and e.occurred_at >= %s and (%s::timestamptz is null or e.occurred_at < %s::timestamptz)
          and (%s::text[] is null or e.privacy_class = any(%s::text[]))
          and (%s::text[] is null or e.source = any(%s::text[]))
          and {cond}
        order by e.source, e.thread_id, e.occurred_at, e.event_id""",
                        (since, until, until, classes, classes, sources, sources, *extra)).fetchall()


def cover_legacy_twins(apply: bool = True) -> dict:
    """The old Kardex's messages that Beeper also holds (same words, within a day) are covered as duplicates — set aside
    with their reason, kept and readable, never read twice (08/12/2026). Idempotent: only what is still uncovered."""
    with connection() as conn:
        rows = conn.execute("""select k.event_id, k.thread_id, k.occurred_at, k.ingested_at from core.events k
            where k.source = 'kardex_legacy'
              and not exists (select 1 from extraction.covered c where c.processor = %s and c.event_id = k.event_id)
              and exists (select 1 from core.events b where b.source like 'beeper%%' and b.content_hash = k.content_hash
                          and b.occurred_at between k.occurred_at - interval '1 day' and k.occurred_at + interval '1 day')""",
                            (x.PROCESSOR,)).fetchall()
        by = defaultdict(list)
        for r in rows:
            by[r["thread_id"]].append(dict(r))
        if apply:
            for thread, msgs in by.items():
                x._segment_row(conn, source="kardex_legacy", thread_id=thread, status="filtered", msgs=msgs,
                               rejected=[{"event_id": str(m["event_id"]), "reason": "doublon d'un message Beeper (ancien Kardex)"}
                                         for m in msgs[:50]])
    return {"twins": len(rows), "threads": len(by), "applied": apply}


def _fold(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip().lower())


def prepare(conn, since: str, until: str | None, classes: list[str] | None, sources: list[str] | None = None,
            reread: str | None = None) -> dict:
    """The period's uncovered readable messages as conversations ready to read, and what deterministic rules set aside
    (each with its reason: covered as filtered, never as read by a model)."""
    by = defaultdict(list)
    for r in _rows(conn, since, until, classes, sources, reread):
        by[(r["source"], r["thread_id"])].append(dict(r))
    convs, aside = [], []
    for (source, thread), msgs in by.items():
        chan = x.channel(source)
        if chan == "contact":
            msgs = x.contact_messages(conn, msgs)
        keep, seen = [], set()
        for m in msgs:
            why = x._noise(m)
            key = (m["event_type"], m.get("speaker"), _fold(m["content"])[:400])
            if not why and key in seen and len(key[2]) > 0:
                why = "duplicate"
            if why:
                aside.append((source, thread, m, why))
                continue
            seen.add(key)
            keep.append(m)
        if source in x.EXTERNAL_ASSISTANTS:
            keep, cut = x.replies_needed(keep, REPLY_CHARS)
            aside += [(source, thread, m, "assistant_reply_not_needed") for m in cut]
        elif chan == "agent":
            keep = [m if m["event_type"] == "message.sent" or len(m["content"] or "") <= AGENT_REPLY_CHARS else
                    dict(m, content=(m["content"] or "")[:AGENT_REPLY_CHARS] + " … (réponse coupée)") for m in keep]
        if chan == "agent" and not any(m["event_type"] == "message.sent" for m in keep):
            aside += [(source, thread, m, "no_owner_message") for m in keep]
            continue
        if keep:
            convs.append({"source": source, "thread": thread, "chan": chan, "msgs": keep})
    convs.sort(key=lambda c: c["msgs"][0]["occurred_at"])
    return {"convs": convs, "aside": aside}


def _size(m: dict) -> int:
    return min(len(m["content"] or ""), x.MSG_CHARS) + 40


def _local(m: dict) -> bool:
    return m["privacy_class"] == "local_only"


def blocks(convs: list[dict], limit: int = BLOCK_CHARS) -> list[list[dict]]:
    """Chronological blocks of several conversations, one prompt family each (contact / agent); a conversation larger
    than a block is cut at a pause into consecutive parts."""
    parts = []
    for c in convs:
        cur, size = [], 0
        for m in c["msgs"]:
            # a run of local_only messages is its own part: the rest of the conversation stays readable by every
            # reader instead of following its strictest message to the one reader allowed local_only
            if cur and (size + _size(m) > limit * 0.9 or _local(m) != _local(cur[-1])):
                parts.append({**c, "msgs": cur}); cur, size = [], 0
            cur.append(m); size += _size(m)
        if cur:
            parts.append({**c, "msgs": cur})
    out = []
    for chan, local in (("contact", False), ("agent", False), ("contact", True), ("agent", True)):
        cur, size = [], 0
        for p in sorted((p for p in parts if p["chan"] == chan and _local(p["msgs"][0]) == local),
                        key=lambda p: p["msgs"][0]["occurred_at"]):
            s = sum(_size(m) for m in p["msgs"]) + 80
            if cur and size + s > limit:
                out.append(cur); cur, size = [], 0
            cur.append(p); size += s
        if cur:
            out.append(cur)
    return out


# ───────────────────────────── the block's prompt ─────────────────────────────
def _rules(chan: str) -> str:
    """The live extraction's own definitions (types, portée, rules), without its per-segment frame and output."""
    tpl, _ = x.prompt_for(chan)
    body = tpl[tpl.index("Types (un énoncé"):]
    if chan == "contact":
        body = body.replace("{contact}", "le contact")
    return body.replace("{{", "{").replace("}}", "}").replace("chaque énoncé cite ses numéros et une citation exacte",
                                                            "chaque énoncé cite ses numéros et une ancre exacte")


HEAD = {
    "contact": "Tu extrais la mémoire de plusieurs conversations privées entre Monsieur (le propriétaire) et ses contacts "
               "(messagerie 1:1 et e-mails) : des énoncés typés, détaillés et autonomes, pas un résumé. Chaque conversation "
               "est annoncée par ### et son interlocuteur ; « le contact » d'un énoncé est l'interlocuteur de SA conversation.",
    "agent": "Tu extrais la mémoire de plusieurs conversations entre Monsieur (le propriétaire) et des assistants (W.Alter, "
             "son assistant ; ChatGPT, assistant externe qu'il consulte) : des énoncés typés, détaillés et autonomes, pas "
             "un résumé. Chaque conversation est annoncée par ### avec son assistant. Les réponses d'un assistant externe "
             "sont des informations générales et des suggestions : jamais un fait sur la vie de Monsieur ni une décision de "
             "Monsieur ; ce qui compte est ce que Monsieur dit de lui, de sa vie, de ses proches, de ses projets, de ses choix "
             "et goûts, et ce que ses questions révèlent durablement (« Monsieur s'est renseigné sur … »).",
}

OUT = {
    "contact": """Rends UNIQUEMENT ce JSON compact (pas de prose, pas de résumé) :
{"e":[["nom tel qu'écrit","personne|projet|composant|organisation|outil|lieu|sujet"]],
 "l":[["Monsieur ou nom de e","client_de|fournisseur_de|travaille_avec|travaille_sur|famille_de|ami_de|membre_de|possede|situe_a|utilise|fait_partie_de","Monsieur ou nom de e","actuel|passe|envisage",[numéros],"ancre"]],
 "i":[{"t":"fait|opinion|preference|proposition|hypothese|decision|objectif|action|resultat|etat|annulation","x":"énoncé autonome qui nomme les personnes et donne les détails utiles (dates, lieux, montants, noms)","a":"m|c","w":"contact|monsieur|nom d'une autre personne","d":"personnel|relation|projet|test","p":"universelle|personne|domaine|situation|projet","s":"limite de la portée ou null","g":"annoncee|en_cours|terminee|null","u":"AAAA-MM-JJ|null","n":["noms de e"],"m":[numéros, tous dans UNE conversation],"q":"ancre : 3 à 8 mots copiés EXACTEMENT d'un message cité","c":0.8}],
 "fin":true}
a = auteur (m = Monsieur, c = le contact). Toutes les conversations doivent être lues jusqu'au bout ; "fin":true en dernier.""",
    "agent": """Rends UNIQUEMENT ce JSON compact (pas de prose, pas de résumé) :
{"e":[["nom tel qu'écrit","personne|projet|composant|organisation|outil|lieu|sujet"]],
 "l":[["Monsieur ou nom de e","client_de|fournisseur_de|travaille_avec|travaille_sur|famille_de|ami_de|membre_de|possede|situe_a|utilise|fait_partie_de","Monsieur ou nom de e","actuel|passe|envisage",[numéros],"ancre"]],
 "i":[{"t":"fait|opinion|preference|consigne|proposition|hypothese|decision|objectif|action|resultat|etat|annulation","x":"énoncé autonome et détaillé","a":"m|w|t","p":"universelle|projet|domaine|personne|situation|tache|test","s":"limite de la portée ou null","k":false,"j":"identifiant de projet ou null","h":"personne concernée ou null","g":"annoncee|en_cours|terminee|null","o":"durable|task|until","u":"AAAA-MM-JJ|null","n":["noms de e"],"m":[numéros, tous dans UNE conversation],"q":"ancre : 3 à 8 mots copiés EXACTEMENT d'un message cité","c":0.8}],
 "fin":true}
a = auteur (m = Monsieur, w = l'assistant de la conversation, t = un tiers) ; k = corrige ; j = projet ; h = personne ; o = durée. Toutes les conversations doivent être lues jusqu'au bout ; "fin":true en dernier.""",
}


def render(block: list[dict]) -> tuple[str, list[tuple[int, int]]]:
    """The block's text, messages numbered across the block; index → (conversation, position)."""
    lines, index, n = [], [], 0
    for ci, c in enumerate(block):
        who = next((m.get("speaker") for m in c["msgs"] if m["event_type"] == "message.received" and m.get("speaker")),
                   None) if c["chan"] == "contact" else x.EXTERNAL_ASSISTANTS.get(c["source"], "W.Alter")
        lines.append(f"### C{ci + 1} · {KIND_LABEL.get(c['source'], c['source'])} · avec {who or 'contact'}")
        for pi, m in enumerate(c["msgs"]):
            n += 1
            index.append((ci, pi))
            lines.append(x._line(n, m).replace(f"{n}. [", f"{n} [", 1))
    return "\n".join(lines), index


def prompt(block: list[dict]) -> tuple[str, list[tuple[int, int]], str]:
    chan = block[0]["chan"]
    text, index = render(block)
    mail = any(c["source"] in x.MAIL_SOURCES for c in block)
    p = "\n\n".join(filter(None, [HEAD[chan], x.MAIL_NOTE if mail else None, _rules(chan),
                                  "Ne reprends pas une même information plusieurs fois ; un énoncé par information "
                                  "significative, même petite (un lieu, une date, un nom, un goût, un projet, un lien).",
                                  OUT[chan], "Conversations :\n" + text]))
    return p, index, chan


# ───────────────────────────── one block: read, check, consolidate ─────────────────────────────
def _parse(content: str) -> dict | None:
    c = content or ""
    try:
        d = json.loads(c[c.find("{"):c.rfind("}") + 1])
    except ValueError:
        return None
    return d if isinstance(d, dict) and d.get("fin") is True else None


def _raw(it: dict, chan: str, nums: list[int]) -> dict:
    a = AUTHOR.get(str(it.get("a") or "").lower()[:1], it.get("a"))
    raw = {"type": it.get("t"), "text": it.get("x"), "author": a, "domain": it.get("d"), "portee": it.get("p"),
           "sur": it.get("s"), "stage": it.get("g"), "until": it.get("u"), "names": it.get("n") or [], "msgs": nums,
           "quote": it.get("q") or "", "confidence": it.get("c", 0.8), "about": None}
    if chan == "contact":
        raw.update(who=it.get("w") or "contact", scope="until" if it.get("u") else "durable")
    else:
        raw.update(corrige=bool(it.get("k")), project=it.get("j"), person=it.get("h"), scope=it.get("o") or "durable")
    return raw


def split(data: dict, block: list[dict], index: list[tuple[int, int]]) -> tuple[dict[int, dict], list[dict]]:
    """The block's answer → per conversation {data in the live format, numbers local to it}; what cannot be placed."""
    per = {ci: {"entities": [], "links": [], "items": []} for ci in range(len(block))}
    lost = []
    texts = {ci: " ".join(_fold(m["content"]) for m in c["msgs"]) for ci, c in enumerate(block)}

    def place(nums):
        good = [n for n in nums or [] if isinstance(n, int) and 1 <= n <= len(index)]
        if not good:
            return None, []
        ci = index[good[0] - 1][0]
        return ci, [index[n - 1][1] + 1 for n in good if index[n - 1][0] == ci]

    for it in data.get("i") or []:
        if not isinstance(it, dict):
            continue
        ci, nums = place(it.get("m"))
        if ci is None:
            lost.append({"reason": "invalid_citation", "item": it.get("x")})
            continue
        per[ci]["items"].append(_raw(it, block[ci]["chan"], nums))
    for l in data.get("l") or []:
        if isinstance(l, list) and len(l) >= 6:
            ci, nums = place(l[4])
            if ci is not None:
                per[ci]["links"].append({"from": l[0], "link": l[1], "to": l[2], "when": l[3], "msgs": nums, "quote": l[5]})
    for e in data.get("e") or []:
        if isinstance(e, list) and len(e) >= 2 and isinstance(e[0], str):
            name = _fold(e[0])
            for ci in per:            # an entity belongs to the conversations that name it or whose statements do
                if name and (name in texts[ci] or any(name in _fold(" ".join(i["names"] or [])) for i in per[ci]["items"])):
                    per[ci]["entities"].append({"name": e[0], "type": e[1]})
    return per, lost


def _lease(source, thread) -> bool:
    with connection() as conn:
        return bool(conn.execute("""insert into extraction.threads (processor, source, thread_id, status, claimed_at)
                                    values (%s, %s, %s, 'working', now())
                                    on conflict (processor, source, thread_id) do update
                                      set status = 'working', claimed_at = now(), updated_at = now()
                                    where extraction.threads.status <> 'working' or extraction.threads.claimed_at < now() - %s
                                    returning 1""", (x.PROCESSOR, source, thread, x.LEASE)).fetchone())


def _release(source, thread) -> None:
    with connection() as conn:
        conn.execute("""update extraction.threads set claimed_at = null, updated_at = now(),
                          status = case when dirty_since is not null then 'dirty' else 'idle' end
                        where processor = %s and source = %s and thread_id = %s""", (x.PROCESSOR, source, thread))


def _hash(chan: str, reader: dict) -> str:
    """The prompt family plus the reader's own block size when it has one (so a later pass can tell them apart)."""
    return f"init-{chan}-{reader['name']}{int(reader['block_chars']) // 1000}k" if reader.get("block_chars") else f"init-{chan}"


def _fit(block: list[dict], limit: int) -> list[list[dict]]:
    """A queued block cut to a reader's own size (same packing rules)."""
    if sum(_size(m) for c in block for m in c["msgs"]) <= limit * 1.1:
        return [block]
    return blocks(block, limit)


def read_block(block: list[dict], *, reader: dict, tag: str, depth: int = 0, reread: bool = False) -> dict:
    """One call for the block, then each conversation consolidated (parallel, one lease per conversation). An unusable
    answer (truncated, unreadable) splits the block in two, read again; at the end nothing unread is covered."""
    p, index, chan = prompt(block)
    cls = privacy.strictest(*(m["privacy_class"] for c in block for m in c["msgs"]))
    if reader.get("ceiling") in privacy.ORDER and cls not in privacy.allowed_classes(reader["ceiling"]):
        raise PermissionError(f"{reader.get('name')}: a {cls} block is above its ceiling {reader['ceiling']}")
    names = sorted({m.get("speaker") for c in block for m in c["msgs"] if m.get("speaker") and m.get("speaker") != "Monsieur"})
    t0 = time.perf_counter()
    out = Counter()
    try:
        kw = {"reasoning_effort": reader["effort"]} if reader.get("effort") else {}
        res = llm.chat([{"role": "user", "content": p}], model=reader["model"], processor=x.PROCESSOR,
                       processor_version=x.VERSION, privacy_class=cls, budget="backfill", names=names,
                       purpose=f"init {tag} {len(index)} msgs {len(block)} convs", response_format={"type": "json_object"},
                       max_tokens=MAX_TOKENS, timeout=1500, **kw)
    except Exception as e:  # noqa: BLE001 — a limit or a failure: nothing covered, the block comes back later
        return {"error": str(e)[:300], "msgs": len(index)}
    data = _parse(res["content"])
    usage = res.get("usage") or {}
    if data is None:
        if depth < 2 and (len(block) > 1 or len(block[0]["msgs"]) > 1):
            half = _halves(block)
            r = Counter({"split": 1})
            for b in half:
                r.update({k: v for k, v in read_block(b, reader=reader, tag=tag, depth=depth + 1, reread=reread).items()
                          if isinstance(v, (int, float))})
            return dict(r)
        return {"error": "unreadable_answer", "msgs": len(index)}
    per, lost = split(data, block, index)
    latency = int((time.perf_counter() - t0) * 1000)
    share = {ci: sum(len(m["content"] or "") for m in c["msgs"]) for ci, c in enumerate(block)}
    total = sum(share.values()) or 1
    changed, touched, named = set(), set(), []

    def one(ci):
        c = block[ci]
        waited = 0
        while not _lease(c["source"], c["thread"]):
            if waited >= 900:                 # another part of this conversation is being written: wait for it
                return {"busy": 1}
            time.sleep(5); waited += 5
        try:
            return _one(ci, c)
        except Exception as e:      # this conversation stays uncovered and is read again later; the others are kept
            log.warning("initial: consolidation failed for %s/%s: %s", c["source"], c["thread"], e)
            return {"failed": 1}
        finally:
            _release(c["source"], c["thread"])

    def _one(ci, c):
        if True:
            u = {k: round(v * share[ci] / total) for k, v in usage.items() if isinstance(v, (int, float))}
            with connection() as conn:
                known_rows = x._known(conn, c["source"], c["thread"],
                                      "\n".join((m["content"] or "")[:300] for m in c["msgs"][:20]), ("g1",))
            r = x.consolidate(c["source"], c["thread"], c["msgs"], per[ci], {**res, "usage": u,
                              "cost_usd": (res.get("cost_usd") or 0) * share[ci] / total},
                              known_rows=known_rows, known={}, context=[], latency=latency,
                              prompt_hash=_hash(chan, reader), budget="backfill", backfill=tag, defer=True)
            x._ledger(tag, "g1", [str(r["segment_id"])])
            if reread:       # the new reading now stands for these messages (the first one stays in the ledger)
                with connection() as conn:
                    conn.execute("""update extraction.covered set segment_id = %s
                                    where processor = %s and event_id = any(%s::uuid[])""",
                                 (r["segment_id"], x.PROCESSOR, [str(m["event_id"]) for m in c["msgs"]]))
            return r

    with ThreadPoolExecutor(max_workers=3) as pool:
        for ci, r in enumerate(pool.map(one, range(len(block)))):
            if r.get("busy") or r.get("failed"):
                out["busy_convs" if r.get("busy") else "failed_convs"] += 1
                out["msgs_not_written"] += len(block[ci]["msgs"])
                continue
            out["msgs_done"] += len(block[ci]["msgs"])
            changed.update(r.get("changed") or []); touched.update(r.get("touched") or [])
            if r.get("named"):
                named.append(r["named"])
            for k in ("items", "reused", "superseded", "advanced", "contested", "ignored", "decisions", "rejected"):
                out[k] += r.get(k, 0)
            out["convs"] += 1
    out["msgs_read"] = out.pop("msgs_done", 0)
    out["lost"] = len(lost)
    out["input_tokens"] = usage.get("prompt_tokens") or 0
    out["output_tokens"] = usage.get("completion_tokens") or 0
    out["statements"] = len(data.get("i") or [])
    _after(changed, touched, named)
    return dict(out)


def _halves(block):
    if len(block) > 1:
        return [block[:len(block) // 2], block[len(block) // 2:]]
    c = block[0]
    h = len(c["msgs"]) // 2
    return [[{**c, "msgs": c["msgs"][:h]}], [{**c, "msgs": c["msgs"][h:]}]]


def _after(changed: set, touched: set, named: list) -> None:
    """Once per block: the index, the views resting on what changed, the entities' names and states, what to understand
    again (queued; the understanding stage decides when)."""
    try:
        from . import consolidate, entities, search, understanding
        search.reindex_derived(sorted(changed))
        consolidate.invalidate(sorted(changed))
        for n in named:
            entities.after(n)
        understanding.mark_learned(sorted(touched), sorted(changed))
    except Exception as e:  # noqa: BLE001
        log.warning("initial: after-block pass failed (index_pending catches up): %s", e)


def set_aside(aside: list, tag: str) -> int:
    """The messages deterministic rules set aside: one filtered segment per conversation and reason (covered as filtered,
    with the reason; never as read)."""
    groups = defaultdict(list)
    for source, thread, m, why in aside:
        groups[(source, thread, why)].append(m)
    n = 0
    with connection() as conn:
        for (source, thread, why), msgs in groups.items():
            sid = x._segment_row(conn, source=source, thread_id=thread, status="filtered", msgs=msgs,
                                 rejected=[{"reason": why}], prompt_hash="init-rules")
            x._ledger(tag, "g1", [str(sid)])
            n += len(msgs)
    return n


# ───────────────────────────── the run: readers in parallel over the slices ─────────────────────────────
def settings() -> dict:
    from . import organic
    return {"readers": [], "workers": 2, "block_chars": BLOCK_CHARS, **(organic.settings().get(KEY) or {})}


def _state(conn) -> dict:
    r = conn.execute("select value from extraction.state where key = %s", (KEY,)).fetchone()
    return dict(r["value"]) if r and isinstance(r["value"], dict) else {}


def _note(update: dict) -> None:
    with _lock, connection() as conn:
        st = _state(conn)
        for k, v in update.items():
            if isinstance(v, (int, float)) and isinstance(st.get(k), (int, float)):
                st[k] += v
            elif isinstance(v, dict):
                d = st.setdefault(k, {})
                for kk, vv in v.items():
                    if isinstance(vv, (int, float)):
                        d[kk] = d.get(kk, 0) + vv
                    else:
                        d[kk] = vv
            else:
                st[k] = v
        conn.execute("""insert into extraction.state (key, value) values (%s, %s)
                        on conflict (key) do update set value = excluded.value""", (KEY, json.dumps(st, default=str)))


def _reader_ok(reader: dict) -> tuple[bool, str, bool]:
    """(may read now, why not, lasting: the week's share for this operation is used up)."""
    from . import quota
    q = quota.background({"subscription": reader["subscription"], "ceiling": reader.get("ceiling_pct", 90),
                          "margin": reader.get("margin", -100)})
    hold = quota.gate(f"exact:{reader['model']}")
    if not hold["ok"]:
        return False, hold.get("reason", "limite"), False
    lasting = not q["ok"] and float(q.get("used_percent") or 0) >= float(reader.get("ceiling_pct", 90))
    return q["ok"], q.get("reason", ""), lasting


def run(*, slices: list[str] | None = None, max_blocks: int | None = None, readers: list[str] | None = None,
        sources: list[str] | None = None, reread: str | None = None, dry: bool = False) -> dict:
    """Every reader with room takes the next block in chronological order (slices oldest first), in parallel; a reader
    never takes a block holding a privacy class above its ceiling. Stops when nothing is left or every reader is held."""
    from . import tranches
    cfg = settings()
    only = readers
    readers = [dict(r) for r in cfg["readers"] if not only or r.get("name") in only]
    with connection() as conn:
        plan = tranches.state(conn).get("slices") or []
    todo = [s for s in plan if not slices or s["id"] in slices]
    queue: list[tuple[dict, list[dict]]] = []
    qlock = threading.Lock()
    tag_day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stats = Counter()
    started = time.time()

    def fill() -> bool:
        """Prepare the next slice into blocks (each reader's class ceiling: the strictest reader's blocks first)."""
        while todo:
            s = todo.pop(0)
            with connection() as conn:
                prep = prepare(conn, s["since"], s.get("until"), None, sources, reread)
            if not prep["convs"] and not prep["aside"]:
                continue
            tag = f"init{'r' if reread else ''}-{s['id']}-{tag_day}"
            if not dry and not reread:     # a reread sets nothing aside: the first pass already did
                stats["aside"] += set_aside(prep["aside"], tag)
            for b in blocks(prep["convs"], int(cfg["block_chars"])):
                queue.append(({**s, "tag": tag}, b))
            if dry:
                stats["blocks"] += len(queue)
                stats["msgs"] += sum(len(c["msgs"]) for _, b in queue for c in b)
                stats["chars"] += sum(len(m["content"] or "") for _, b in queue for c in b for m in c["msgs"])
                queue.clear()
                continue
            return True
        return False

    if dry:
        fill()
        return dict(stats)

    done_blocks = Counter()
    attempts = Counter()
    reserved = [0]

    def take(reader):
        """The next block this reader may see, reserved under the lock so max_blocks is never overrun."""
        allowed = set(privacy.allowed_classes(reader["ceiling"])) if reader.get("ceiling") in privacy.ORDER else None
        with qlock:
            if max_blocks and reserved[0] >= max_blocks:
                return None
            while True:
                for i, (s, b) in enumerate(queue):
                    if allowed is None or all(m["privacy_class"] in allowed for c in b for m in c["msgs"]):
                        reserved[0] += 1
                        queue.pop(i)
                        if reader.get("block_chars"):
                            first, *rest = _fit(b, int(reader["block_chars"]))
                            queue[i:i] = [(s, r) for r in rest]
                            b = first
                        return s, b
                if not fill():
                    return None

    def work(reader):
        name = reader["name"]
        while True:
            ok, why, lasting = _reader_ok(reader)
            if not ok:
                _note({"readers": {name: f"en pause : {why}"}})
                if lasting or (not queue and not todo):
                    return
                time.sleep(300)          # a spent short window or a hold: it comes back within hours
                continue
            _note({"readers": {name: "lit"}})
            job = take(reader)
            if not job:
                return
            s, b = job
            done_blocks[name] += 1
            try:
                r = read_block(b, reader=reader, tag=s["tag"], reread=bool(reread))   # take() gave it only classes within its ceiling
            except Exception as e:                               # a worker never dies: the block goes back
                log.exception("initial: block failed")
                r = {"error": f"{type(e).__name__}: {e}"[:300]}
            r["reader"] = name
            log.info("initial %s %s: %s", s["id"], name, r)
            if r.get("error"):
                stats["errors"] += 1
                _note({"errors": 1, "last_error": {"reader": name, "slice": s["id"], "error": r["error"]}})
                key = (s["id"], str(b[0]["msgs"][0]["event_id"]))
                attempts[key] += 1
                with qlock:
                    reserved[0] -= 1
                    if attempts[key] < 3:
                        queue.insert(0, (s, b))  # never lost: the next reader with room takes it again
                    else:                        # left unread (never marked covered), named in the state
                        stats["blocks_left_unread"] += 1
                        _note({"unread_blocks": 1})
                if "QuotaExhausted" in r["error"] or "every route failed" in r["error"] or "Waiting" in r["error"] \
                        or "limite" in r["error"]:
                    time.sleep(60)
                continue
            num = {k: v for k, v in r.items() if isinstance(v, (int, float))}
            stats.update(num)
            _note({**num, "by_reader": {f"{name}_{k}": v for k, v in num.items()},
                   "by_slice": {f"{s['id']}_msgs": r.get("msgs_read", 0), f"{s['id']}_items": r.get("items", 0)},
                   "updated_at": datetime.now(timezone.utc).isoformat()})

    threads = []
    for reader in readers:
        for _ in range(int(reader.get("workers") or cfg["workers"])):
            t = threading.Thread(target=work, args=(reader,), daemon=True)
            t.start(); threads.append(t)
    for t in threads:
        t.join()
    return {**dict(stats), "blocks": dict(done_blocks), "seconds": int(time.time() - started),
            "left_in_queue": len(queue), "slices_left": len(todo)}


def status() -> dict:
    with connection() as conn:
        return _state(conn)
