"""Observed pragmatic communication style (Kardex organique, 02/12/2026; enriched 17/12/2026):
how Monsieur writes — in general, to one person — and how that person writes & interacts, computed deterministically
from the messages themselves (`core.events`, S0, 0 $), never stored as a frozen profile that drifts from reality.

    owner()              Monsieur's general style: his last messages on every channel (cached 1 h)
    toward(entity_id)    pragmatic communication profile of Monsieur ↔ person: clean lexical/expressive stats,
                         turn-taking & bursting (msgs/turn), silence initiation (>1 h), reply latency, voice/media
                         mix, distinctive vocabulary (stripped of Beeper/IG/HTML noise), and clean verbatim exemplars.
    is_noise_message(t)  single source of truth for filtering platform system placeholders (reused by understanding).
"""
from __future__ import annotations

import collections
import re
import statistics
import time

from . import privacy
from .db import connection

SAMPLE = 400
GENERAL_SAMPLE = 3000
_TTL_GENERAL = 3600
_CACHE: dict = {}
WORD = re.compile(r"[a-zà-ÿœæ']{2,}", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F1E6-\U0001F1FF]")
STRETCHED = re.compile(r"\b[a-zà-ÿ]*([a-zà-ÿ])\1{2,}[a-zà-ÿ]*\b", re.I)
ALL_CAPS_WORD = re.compile(r"\b[A-ZÀ-Ý]{4,}\b")
HTML_TAG = re.compile(r"<[^>]+>")
URL_RX = re.compile(r"https?://\S+", re.I)
SYSTEM_PLACEHOLDER = re.compile(
    r"(?i)^(?:"
    r"(?:this )?(?:image|photo|video|media) can only be (?:replayed|viewed) once\b|"
    r"use the instagram app to view\b|"
    r"you missed (?:an? )?(?:audio|video|voice)?\s*call\b|"
    r"(?:incoming|outgoing|missed|ended)\s+(?:audio|video|voice)?\s*call\b|"
    r"line rich message\.|"
    r"sent (?:an? )?(?:attachment|photo|video|voice message|reel|story|post)\b|"
    r"reacted .+ to\b|"
    r"replied to (?:your|a) story\b|"
    r"shared (?:a )?(?:post|reel|story)\b|"
    r"appel (?:manqué|audio|vidéo|entrant|sortant)\b|"
    r"\[(?:image|video|audio|sticker|gif|media|voicenote)\]"
    r")"
)
NOISE_WORDS = frozenset({
    "href", "blockquote", "http", "https", "www", "com", "instagram", "replayed", "once", "view", "app",
    "incoming", "outgoing", "missed", "answer", "answered", "call", "audio", "video", "line", "rich",
    "message", "check", "details", "preview", "attachment", "span", "div", "br", "class",
})
STOP = set("""le la les un une des de du d l et ou à a au aux en dans pour par sur avec sans ce cet cette ces se sa son
ses mon ma mes ton ta tes je tu il elle on nous vous ils elles me te lui leur y que qui quoi ne pas plus est c j m n s t
qu ça ca oui non bien très tout tous mais donc car si comme alors fait faire être avoir ai as avez ont suis es sont été
the to and of is it you i in for on that this be are with my your me so do not no yes ok c'est j'ai peut n'est qu'il qu'on t'es j'te va vais faut aussi encore même juste après avant là ici""".split()) | NOISE_WORDS
FR_HINT = set("je tu il est pas de la le et que les des un une pour on ça c'est".split())
EN_HINT = set("the you is are and to of it that this for with i my your what".split())


def is_noise_message(text: str | None) -> bool:
    """True when a message is a platform placeholder (Instagram view-once, missed call, LINE rich banner, pure URL)."""
    if not text:
        return True
    s = HTML_TAG.sub(" ", text).strip()
    if not s:
        return True
    if s.startswith(("[", "http://", "https://")) and " " not in s:
        return True
    if SYSTEM_PLACEHOLDER.search(s):
        return True
    if "use the instagram app to view" in s.lower() or "can only be replayed once" in s.lower():
        return True
    return False


def _clean_text(text: str | None) -> str:
    """Strip HTML tags, quoted blockquotes, URLs and platform placeholders, leaving the human words."""
    if not text or is_noise_message(text):
        return ""
    s = re.sub(r"<blockquote\b[^>]*>.*?</blockquote>", " ", text, flags=re.I | re.S)
    s = HTML_TAG.sub(" ", s)
    s = URL_RX.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return "" if is_noise_message(s) else s


def _stats(texts: list[str]) -> dict:
    texts = [c for t in texts if (c := _clean_text(t))]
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
        "top_emojis": [e for e, _ in emo.most_common(4)],
        "capital_start": round(sum(1 for t in texts if t[:1].isupper()) / n, 2),
        "final_period": round(sum(1 for t in texts if t.endswith(".")) / n, 2),
        "questions": round(sum(1 for t in texts if "?" in t) / n, 2),
        "excl_share": round(sum(1 for t in texts if "!" in t) / n, 2),
        "ellipsis_share": round(sum(1 for t in texts if ".." in t or "…" in t) / n, 2),
        "stretched_share": round(sum(1 for t in texts if STRETCHED.search(t)) / n, 2),
        "caps_share": round(sum(1 for t in texts if ALL_CAPS_WORD.search(t)) / n, 2),
        "laughs": round(sum(1 for t in low if re.search(r"\b(mdr+|ptdr+|lol+|haha+|hehe+|hihi+|xd+)\b", t)) / n, 2),
        "openers": [w for w, k in openers.most_common(8) if k >= max(3, n // 40) and w not in STOP][:3],
        "language": "fr" if fr >= 2 * en else "en" if en >= 2 * fr else "fr/en",
    }


def _messages(conn, where: str, args: tuple, limit: int) -> list[str]:
    rows = conn.execute(f"""select content from core.events where {where} and content is not null
                              and privacy_class = any(%s) order by occurred_at desc limit %s""",
                        (*args, privacy.allowed_classes("cloud_allowed"), limit)).fetchall()
    return [c for r in rows if (c := _clean_text(r["content"]))]


def _interaction_dynamics(events: list[dict]) -> dict:
    """Deterministic S0 turn-taking, bursting, silence initiation (>1 h), reply latency, and voice/media share
    computed from chronological thread events (`occurred_at`, `event_type`, `attachments`)."""
    if not events:
        return {}
    ordered = sorted(events, key=lambda r: r["occurred_at"])
    turns_me: list[int] = []
    turns_them: list[int] = []
    reply_me_s: list[float] = []
    reply_them_s: list[float] = []
    restarts_me = restarts_them = 0
    voice_me = voice_them = media_me = media_them = total_me = total_them = 0

    prev_side = None
    prev_at = None
    run_len = 0

    for r in ordered:
        side = "me" if r["event_type"] == "message.sent" else "them"
        at = r["occurred_at"]
        atts = [a for a in (r.get("attachments") or []) if isinstance(a, dict)]
        is_voice = any(a.get("isVoiceNote") or str(a.get("type") or "").lower() == "audio"
                       or str(a.get("mimeType") or "").startswith("audio/") for a in atts)
        is_media = bool(atts) and not is_voice
        if side == "me":
            total_me += 1
            voice_me += int(is_voice)
            media_me += int(is_media)
        else:
            total_them += 1
            voice_them += int(is_voice)
            media_them += int(is_media)

        if prev_side is None:
            prev_side, prev_at, run_len = side, at, 1
            continue
        gap_s = (at - prev_at).total_seconds()
        if gap_s >= 3600.0:
            if side == "me":
                restarts_me += 1
            else:
                restarts_them += 1
        if side == prev_side and gap_s < 1800.0:
            run_len += 1
        else:
            (turns_me if prev_side == "me" else turns_them).append(run_len)
            if side != prev_side and 0.0 <= gap_s <= 12 * 3600.0:
                (reply_me_s if side == "me" else reply_them_s).append(gap_s)
            prev_side, run_len = side, 1
        prev_at = at
    if prev_side is not None:
        (turns_me if prev_side == "me" else turns_them).append(run_len)

    restarts = restarts_me + restarts_them
    return {
        "msgs_per_turn_me": round(sum(turns_me) / len(turns_me), 2) if turns_me else None,
        "msgs_per_turn_them": round(sum(turns_them) / len(turns_them), 2) if turns_them else None,
        "init_after_1h_me": round(restarts_me / restarts, 2) if restarts >= 4 else None,
        "init_after_1h_them": round(restarts_them / restarts, 2) if restarts >= 4 else None,
        "restarts_1h": restarts,
        "median_reply_me_min": round(statistics.median(reply_me_s) / 60.0, 1) if len(reply_me_s) >= 3 else None,
        "median_reply_them_min": round(statistics.median(reply_them_s) / 60.0, 1) if len(reply_them_s) >= 3 else None,
        "voice_share_me": round(voice_me / total_me, 2) if total_me else 0.0,
        "voice_share_them": round(voice_them / total_them, 2) if total_them else 0.0,
        "media_share_them": round(media_them / total_them, 2) if total_them else 0.0,
    }


def _pick_samples(texts: list[str], limit: int = 4) -> list[str]:
    """Representative clean verbatim snippets (cloud-safe, masked, varied lengths, skipping 1-word trivialities)."""
    out: list[str] = []
    seen: set[str] = set()
    for t in texts:
        c = _clean_text(t)
        if not c or len(c) < 18 or len(c) > 180 or len(WORD.findall(c)) < 4:
            continue
        k = c[:32].lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(privacy.mask_secrets(c))
        if len(out) >= limit:
            break
    return out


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
    """{owner_to_them, them, owner_general, distinct_owner, distinct_them, dynamics, samples_them, samples_owner, thread}
    for the person's main conversation; {} when there is nothing to measure."""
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
        evs = conn.execute("""
            select event_type, occurred_at, content, payload->'attachments' as attachments
            from core.events
            where source = %s and thread_id = %s and event_type in ('message.sent', 'message.received')
              and privacy_class = any(%s)
            order by occurred_at desc limit %s""",
            (t["source"], t["thread_id"], privacy.allowed_classes("cloud_allowed"), SAMPLE * 2)).fetchall()
    mine_raw = [r["content"] for r in evs if r["event_type"] == "message.sent" and r["content"]]
    theirs_raw = [r["content"] for r in evs if r["event_type"] == "message.received" and r["content"]]
    mine = [c for x in mine_raw if (c := _clean_text(x))][:SAMPLE]
    theirs = [c for x in theirs_raw if (c := _clean_text(x))][:SAMPLE]
    a, b, g = _stats(mine), _stats(theirs), owner()
    if not a.get("n") and not b.get("n"):
        return {}
    dyn = _interaction_dynamics([dict(r) for r in evs])
    out = {
        "owner_to_them": a, "them": b, "owner_general": g,
        "thread": {"source": t["source"], "thread_id": t["thread_id"]},
        "distinct_them": _distinct(b, a, g),
        "distinct_owner": _distinct(a, b, g, general_only=True),
        "dynamics": dyn,
        "samples_them": _pick_samples(theirs, 4),
        "samples_owner": _pick_samples(mine, 3),
    }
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
        if w in NOISE_WORDS:
            continue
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


def lines(st: dict, name: str, *, include_samples: bool = False) -> list[str]:
    """French lines for a reader (Context, understanding._render, Builder brief): clean measured pragmatic facts."""
    if not st:
        return []
    a, b, g = st["owner_to_them"], st["them"], st["owner_general"]
    dyn = st.get("dynamics") or {}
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
    dyn_bits = []
    if dyn.get("msgs_per_turn_me") is not None and dyn.get("msgs_per_turn_them") is not None:
        dyn_bits.append(f"rythme par tour : Monsieur {dyn['msgs_per_turn_me']} msg/tour, {name} {dyn['msgs_per_turn_them']} msg/tour")
    if dyn.get("init_after_1h_me") is not None:
        dyn_bits.append(f"reprise après silence >1 h : Monsieur {round(100 * dyn['init_after_1h_me'])} % / "
                        f"{name} {round(100 * dyn['init_after_1h_them'])} % ({dyn['restarts_1h']} reprises)")
    if dyn.get("median_reply_me_min") is not None and dyn.get("median_reply_them_min") is not None:
        dyn_bits.append(f"délai médian de réponse : Monsieur {dyn['median_reply_me_min']} min, {name} {dyn['median_reply_them_min']} min")
    if (dyn.get("voice_share_them") or 0) >= 0.05 or (dyn.get("voice_share_me") or 0) >= 0.05:
        dyn_bits.append(f"notes vocales : {name} {round(100 * (dyn.get('voice_share_them') or 0))} %, "
                        f"Monsieur {round(100 * (dyn.get('voice_share_me') or 0))} %")
    if (dyn.get("media_share_them") or 0) >= 0.12:
        dyn_bits.append(f"médias partagés par {name} : {round(100 * dyn['media_share_them'])} %")
    if dyn_bits:
        out.append("Dynamique pragmatique mesurée : " + " ; ".join(dyn_bits))
    if include_samples:
        if st.get("samples_them"):
            out.append(f"Exemples réels de {name} : " + " | ".join(f"« {s} »" for s in st["samples_them"][:3]))
        if st.get("samples_owner"):
            out.append(f"Exemples réels de Monsieur à {name} : " + " | ".join(f"« {s} »" for s in st["samples_owner"][:2]))
    return out


def _say(s: dict) -> str:
    bits = [f"{'tutoie' if s['address'] == 'tu' else 'vouvoie' if s['address'] == 'vous' else 'tu/vous mêlés' if s['address'] == 'mixte' else 'adresse non mesurée'}",
            f"{s['avg_words']} mots en moyenne, {round(100 * s['short_share'])} % de messages très courts",
            f"émojis dans {round(100 * s['emoji_share'])} %" + (f" ({' '.join(s['top_emojis'])})" if s["top_emojis"] else ""),
            f"majuscule initiale {round(100 * s['capital_start'])} %, point final {round(100 * s['final_period'])} %"]
    if s.get("questions", 0) >= 0.15:
        bits.append(f"questions {round(100 * s['questions'])} %")
    if s.get("excl_share", 0) >= 0.12:
        bits.append(f"exclamations {round(100 * s['excl_share'])} %")
    if s.get("ellipsis_share", 0) >= 0.08:
        bits.append(f"suspensions (…) {round(100 * s['ellipsis_share'])} %")
    if s.get("stretched_share", 0) >= 0.05:
        bits.append(f"mots étirés {round(100 * s['stretched_share'])} %")
    if s.get("caps_share", 0) >= 0.05:
        bits.append(f"emphase MAJUSCULES {round(100 * s['caps_share'])} %")
    if s["laughs"] >= 0.05:
        bits.append(f"rires écrits (mdr, haha…) {round(100 * s['laughs'])} %")
    if s["openers"]:
        bits.append("ouvre souvent par « " + " », « ".join(s["openers"]) + " »")
    if s["language"] != "fr":
        bits.append(f"langue : {s['language']}")
    return ", ".join(bits)
