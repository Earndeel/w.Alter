"""Observed writing style (Kardex organique, 02/12/2026): how Monsieur writes — in general, to one person — and how
that person writes, computed from the messages themselves (core.events), never stored as a profile that drifts from
them and never written into the Soul (identity stays identity; a style is a measure of the exchanges).

    owner()              Monsieur's general style: his last messages on every channel (cached 1 h)
    toward(entity_id)    his style toward one person, how it differs from his general one, and how the person writes
                         (cached per person until a new message arrives)

Measured, not interpreted: address (tu / vous), length, short-message share, bursts, emojis, punctuation and
capitals, openers, language, and the words each one uses that the other does not (a draft in Monsieur's name must not
borrow the other's words). Corrections of style Monsieur gave (consignes with a person
or universal reach) are read by the reader of the view, from knowledge (understanding.view), not here.
Cost: two indexed reads of ≤ 400 messages, ~40 ms; nothing is written.
"""
from __future__ import annotations

import collections
import re
import time

from . import privacy
from .db import connection

SAMPLE = 400
GENERAL_SAMPLE = 3000
_TTL_GENERAL = 3600
_CACHE: dict = {}
WORD = re.compile(r"[a-zà-ÿœæ']{2,}", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F1E6-\U0001F1FF]")
STOP = set("""le la les un une des de du d l et ou à a au aux en dans pour par sur avec sans ce cet cette ces se sa son
ses mon ma mes ton ta tes je tu il elle on nous vous ils elles me te lui leur y que qui quoi ne pas plus est c j m n s t
qu ça ca oui non bien très tout tous mais donc car si comme alors fait faire être avoir ai as avez ont suis es sont été
the to and of is it you i in for on that this be are with my your me so do not no yes ok c'est j'ai peut n'est qu'il qu'on t'es j'te va vais faut aussi encore même juste après avant là ici""".split())
FR_HINT = set("je tu il est pas de la le et que les des un une pour on ça c'est".split())
EN_HINT = set("the you is are and to of it that this for with i my your what".split())


def _stats(texts: list[str]) -> dict:
    texts = [t.strip() for t in texts if t and t.strip()]
    n = len(texts)
    if not n:
        return {"n": 0}
    words = [w.lower() for t in texts for w in WORD.findall(t)]
    tok = collections.Counter(w for w in words if w not in STOP and len(w) >= 3)
    lens = [len(WORD.findall(t)) for t in texts]
    low = [t.lower() for t in texts]
    tu = sum(1 for t in low if re.search(r"\b(tu|toi|t'|ton|ta|tes)\b", t))
    vous = sum(1 for t in low if re.search(r"\b(vous|votre|vos)\b", t))
    emo = collections.Counter(e for t in texts for e in EMOJI.findall(t))
    openers = collections.Counter(WORD.findall(t)[0].lower() for t in texts if WORD.findall(t))
    fr = sum(1 for w in words if w in FR_HINT)
    en = sum(1 for w in words if w in EN_HINT)
    return {
        "n": n, "words": tok, "avg_words": round(sum(lens) / n, 1),
        "short_share": round(sum(1 for x in lens if x <= 4) / n, 2),
        "address": "tu" if tu > 2 * vous and tu >= 3 else "vous" if vous > 2 * tu and vous >= 3 else "mixte" if tu + vous else "?",
        "emoji_share": round(sum(1 for t in texts if EMOJI.search(t)) / n, 2),
        "top_emojis": [e for e, _ in emo.most_common(3)],
        "capital_start": round(sum(1 for t in texts if t[:1].isupper()) / n, 2),
        "final_period": round(sum(1 for t in texts if t.endswith(".")) / n, 2),
        "questions": round(sum(1 for t in texts if "?" in t) / n, 2),
        "laughs": round(sum(1 for t in low if re.search(r"\b(mdr|ptdr|lol|haha+|hihi|xd)\b", t)) / n, 2),
        "openers": [w for w, k in openers.most_common(6) if k >= max(3, n // 40) and w not in STOP][:3],
        "language": "fr" if fr >= 2 * en else "en" if en >= 2 * fr else "fr/en",
    }


def _messages(conn, where: str, args: tuple, limit: int) -> list[str]:
    rows = conn.execute(f"""select content from core.events where {where} and content is not null
                              and privacy_class = any(%s) order by occurred_at desc limit %s""",
                        (*args, privacy.allowed_classes("cloud_allowed"), limit)).fetchall()
    return [r["content"] for r in rows if not r["content"].startswith(("[", "http"))]


def owner() -> dict:
    hit = _CACHE.get("owner")
    if hit and time.time() - hit[0] < _TTL_GENERAL:
        return hit[1]
    with connection() as conn:
        st = _stats(_messages(conn, "event_type = 'message.sent' and source <> 'claude_code' and source <> 'codex'",
                              (), GENERAL_SAMPLE))
    _CACHE["owner"] = (time.time(), st)
    return st


def threads(conn, entity_id: str, limit: int = 3) -> list[dict]:
    """The conversations where this person writes (source, thread_id, messages, last), most active first."""
    return [dict(r) for r in conn.execute("""
        select ev.source, ev.thread_id, count(*) n, max(ev.occurred_at) last
        from core.identity_links l join core.events ev on ev.actor_identity_id = l.identity_id
        where l.entity_id = %s and l.status = 'confirmed' and ev.event_type like 'message.%%'
          and ev.thread_id is not null
        group by 1, 2 order by 3 desc limit %s""", (entity_id, limit)).fetchall()]


def toward(entity_id: str, *, conn=None) -> dict:
    """{owner_to_them, them, owner_general, distinct_owner, distinct_them, n} for the person's main conversation
    (single chats first: the most messages); {} when there is nothing to measure."""
    import contextlib
    stack = contextlib.ExitStack()
    if conn is None:
        conn = stack.enter_context(connection())
    with stack:
        th = threads(conn, entity_id, 1)
        if not th:
            return {}
        t = th[0]
        key = (entity_id, t["last"])
        hit = _CACHE.get(key)
        if hit:
            return hit
        mine = _messages(conn, "source = %s and thread_id = %s and event_type = 'message.sent'",
                         (t["source"], t["thread_id"]), SAMPLE)
        theirs = _messages(conn, "source = %s and thread_id = %s and event_type = 'message.received'",
                           (t["source"], t["thread_id"]), SAMPLE)
    a, b, g = _stats(mine), _stats(theirs), owner()
    if not a.get("n") and not b.get("n"):
        return {}
    out = {"owner_to_them": a, "them": b, "owner_general": g, "thread": {"source": t["source"], "thread_id": t["thread_id"]},
           "distinct_them": _distinct(b, a, g), "distinct_owner": _distinct(a, b, g, general_only=True)}
    _CACHE[key] = out
    return out


def _distinct(x: dict, other: dict, general: dict, *, general_only: bool = False, n: int = 5) -> list[str]:
    """Words x uses often (≥ 3 times, ≥ 1 % of its messages) that the other side (and Monsieur in general) does not."""
    if not x.get("n"):
        return []
    out = []
    for w, k in x["words"].most_common(200):
        if k < max(3, x["n"] // 100):
            break
        o = (other.get("words") or {}).get(w, 0) if not general_only else 0
        gen = (general.get("words") or {}).get(w, 0)
        gen_rate = gen / max(general.get("n", 1), 1)
        if general_only:
            if gen_rate * x["n"] * 3 < k:          # three times more often toward them than in general
                out.append(w)
        elif o == 0 and gen_rate < 0.002:
            out.append(w)
        if len(out) >= n:
            break
    return out


def lines(st: dict, name: str) -> list[str]:
    """French lines for a reader (the context pack): measured facts, said as measures."""
    if not st:
        return []
    a, b, g = st["owner_to_them"], st["them"], st["owner_general"]
    out = []
    if a.get("n"):
        diff = []
        if g.get("n"):
            if abs(a["avg_words"] - g["avg_words"]) >= 3:
                diff.append(f"messages {'plus longs' if a['avg_words'] > g['avg_words'] else 'plus courts'} "
                            f"qu'en général ({g['avg_words']} mots)")
            if abs(a["emoji_share"] - g["emoji_share"]) >= 0.1:
                diff.append(f"{'plus' if a['emoji_share'] > g['emoji_share'] else 'moins'} d'émojis qu'en général")
        out.append(f"Monsieur écrit à {name} ({a['n']} messages mesurés) : {_say(a)}"
                   + (f" ; par rapport à son style général : {', '.join(diff)}" if diff else "")
                   + (f" ; mots plus fréquents avec {name} : {', '.join(st['distinct_owner'])}" if st["distinct_owner"] else ""))
    if b.get("n"):
        out.append(f"{name} écrit ({b['n']} messages mesurés) : {_say(b)}"
                   + (f" ; mots de {name} que Monsieur n'emploie pas (ne pas les reprendre en son nom) : "
                      f"{', '.join(st['distinct_them'])}" if st["distinct_them"] else ""))
    return out


def _say(s: dict) -> str:
    bits = [f"{'tutoie' if s['address'] == 'tu' else 'vouvoie' if s['address'] == 'vous' else 'tu/vous mêlés' if s['address'] == 'mixte' else 'adresse non mesurée'}",
            f"{s['avg_words']} mots en moyenne, {round(100 * s['short_share'])} % de messages très courts",
            f"émojis dans {round(100 * s['emoji_share'])} %" + (f" ({' '.join(s['top_emojis'])})" if s["top_emojis"] else ""),
            f"majuscule initiale {round(100 * s['capital_start'])} %, point final {round(100 * s['final_period'])} %"]
    if s["laughs"] >= 0.05:
        bits.append(f"rires écrits (mdr, haha…) {round(100 * s['laughs'])} %")
    if s["openers"]:
        bits.append("ouvre souvent par « " + " », « ".join(s["openers"]) + " »")
    if s["language"] != "fr":
        bits.append(f"langue : {s['language']}")
    return ", ".join(bits)
