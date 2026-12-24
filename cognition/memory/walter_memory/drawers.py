"""The drawers of a card (lot 2, 23/12/2026, Monsieur: « aller plus ou moins en profondeur en fonction de la question »).

A person's card is a map of 222 drawers in 19 domains (config/kardex-map.toml). A question opens a few of them
(`choose`: Walter Decision, completed by the written rules that agree with it; without an answer, the rules, then the
drawers' own words), and only what is known in those is served, at the
size the question calls for (persona.py). Not understood = no drawer: the usual card, with what is closest to the question.
Measured 24/12/2026 on 40 questions never seen: words alone 28, with the decision 39.
What Memory already holds is sorted when read: nothing is rewritten in the views, so a better map sorts the past as well.
(23/12: choosing a drawer by the meaning of its name was tried and removed: wrong one time out of two, even when sure.)
"""
from __future__ import annotations

import logging
import re
import threading
import tomllib
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .resolve import fold

log = logging.getLogger("walter.drawers")

SPEEDS = ("J", "L", "V")
SIZES = {"ligne": 60, "resume": 350, "detail": 900}       # tokens per person
MAX_KEYS = 6
ASK_AT, ASK_KEYS = 0.04, 4      # a drawer is opened from this probability, so many at most
ASK_WAIT_S = 2.0                # longer: the words choose, the answer never waits
NONE, ALL = "=defaut", "=tout"
CONFIG = Path(__file__).resolve().parent.parent / "config"


@dataclass(frozen=True)
class Drawer:
    key: str
    domain: str
    label: str
    params: tuple[str, ...]
    speed: str
    sensitive: bool
    parent: str = ""
    words: str = ""
    domain_label: str = ""


@dataclass(frozen=True)
class Choice:
    keys: tuple[str, ...]
    size: str
    by: str                      # regle | decision | mots | defaut
    name: str = ""


def _rx(words: str) -> re.Pattern:
    alts = []
    for w in words.split(","):
        w = w.strip()
        f = plain(w)
        if f:
            alts.append(re.escape(f) + (r"\w*" if w.endswith("*") else ""))
    return re.compile(r"\b(?:" + "|".join(sorted(alts, key=len, reverse=True)) + r")\b")


@lru_cache(maxsize=1)
def drawers() -> dict[str, Drawer]:
    out = {}
    for d in tomllib.loads((CONFIG / "kardex-map.toml").read_text())["domaine"]:
        for t in d["tiroirs"]:
            key = f"{d['cle']}.{t['cle']}"
            out[key] = Drawer(key, d["cle"], t["nom"], tuple(t["cases"]), t["vitesse"], bool(t.get("sensible")),
                              t.get("parent") or d["parent"], t["mots"], d["nom"])
    return out


@lru_cache(maxsize=1)
def _patterns() -> dict[str, re.Pattern]:
    return {k: _rx(d.words) for k, d in drawers().items()}


@lru_cache(maxsize=1)
def _rules() -> list[tuple[str, re.Pattern, tuple[str, ...], str]]:
    return [(q["nom"], _rx(q["mots"]), tuple(q["tiroirs"]), q["taille"])
            for q in tomllib.loads((CONFIG / "kardex-questions.toml").read_text())["question"]]


def plain(text: str) -> str:
    return fold((text or "").replace("œ", "oe").replace("Œ", "oe"))


def words_in(folded: str, keys=None) -> dict[str, int]:
    """{drawer: letters of its own words found in this folded text}: a longer expression says more than a short word."""
    pats, out = _patterns(), {}
    for k in keys or pats:
        n = sum(len(m) for m in set(pats[k].findall(folded)))
        if n:
            out[k] = n
    return out


def _unnamed(message: str, names) -> str:
    """The message without the names of the people it is about: « Rose » or « Chat » are not subjects then."""
    text = f" {plain(message)} "
    for n in names or ():
        for w in [plain(n), *plain(n).split()]:
            if len(w) > 1:
                text = text.replace(f" {w} ", " ")
    return text.strip()


def for_question(message: str, needs=(), names=()) -> Choice:
    """The drawers a message opens, and how much of them. Unclear → no drawer (the usual card)."""
    text = _unnamed(message, names)
    if len(text) < 3:
        return Choice((), "resume", "defaut")
    got = [(name, keys, size) for name, rx, keys, size in _rules() if rx.search(text)]
    if got:
        if not got[0][1]:
            return Choice((), got[0][2], "regle", got[0][0])
        keys = list(got[0][1])
        size = got[0][2]
        for _, more, s in got[1:]:                       # two questions in one: the first keeps its best drawers
            if more:
                size = max(size, s, key=lambda x: SIZES[x])
                keys = list(dict.fromkeys([*keys[:3], *more[:3], *keys[3:], *more[3:]]))
        said = [k for k in _best(words_in(text)) if k not in keys][:2]      # what the question names besides
        keys = [*keys[:MAX_KEYS - len(said)], *said]
        return Choice(tuple(keys), size, "regle", got[0][0])
    keys = _best(words_in(text))
    if keys:
        one = len(keys) == 1 and drawers()[keys[0]].speed == "J"
        return Choice(tuple(keys), "ligne" if one else "resume", "mots")
    return Choice((), "resume", "defaut")


def _best(hits: dict[str, int], n: int = 4) -> list[str]:
    top = max(hits.values(), default=0)
    return [k for k, x in sorted(hits.items(), key=lambda kv: -kv[1]) if x >= 3 and x >= 0.4 * top][:n]


# --- the decision ---------------------------------------------------------------------------------
_pool = ThreadPoolExecutor(4, thread_name_prefix="drawers")
_asked: dict[str, Future] = {}
_lock = threading.Lock()


def _asks() -> bool:
    from . import organic
    return (organic.settings().get("kardex") or {}).get("drawers_decision") == "on"


@lru_cache(maxsize=1)
def _criteria() -> dict[str, str]:
    return {**{k: f"{d.label} ({d.domain_label}) : {', '.join(d.params)[:90]}" for k, d in drawers().items()},
            NONE: "aucune case : le message ne demande rien sur cette personne, ou rien de précis",
            ALL: "tout : une présentation complète de la personne"}


def _decide(message: str) -> dict[str, float]:
    from . import llm
    got = llm.decide({"message": message[:1200]}, {"case": {"type": "choice", "criteria": _criteria(), "instructions":
        "Le message est écrit par Monsieur à son assistant, au sujet d'une personne. Quelle case de la fiche de cette personne contient "
        "ce qu'il faut savoir pour lui répondre ou pour l'aider ? Lis seulement message."}},
        processor="memory.card_drawer", privacy_class="cloud_allowed", budget="recurring", purpose="which drawer of the card?",
        timeout=ASK_WAIT_S * 2)
    a = (got.get("answers") or {}).get("case") or {}
    return a.get("probabilities") or ({a["choice"]: 1.0} if a.get("choice") else {})


def ask(message: str) -> Future | None:
    """The decision on this message, asked once however many people it is about; started early, it costs no waiting."""
    if not _asks() or len(plain(message)) < 3:
        return None
    with _lock:
        if message not in _asked:
            if len(_asked) >= 256:
                _asked.pop(next(iter(_asked)))
            _asked[message] = _pool.submit(_decide, message)
        return _asked[message]


def choose(message: str, names=()) -> Choice:
    """The drawers a message opens. The decision chooses; a written rule that agrees with it (one drawer in common) adds its
    own and its size; a rule that does not was set off by a word that says something else (« le chat de Nora est malade »).
    Without the decision: the rules, then the drawers' own words."""
    c = for_question(message, names=names)
    if len(_unnamed(message, names)) < 3:
        return c
    try:
        f = ask(message)
        p = f.result(timeout=ASK_WAIT_S) if f else {}
    except Exception as e:  # noqa: BLE001 — no route, too slow: the words choose, and the next message asks again
        log.warning("drawer: no decision (%s)", type(e).__name__)
        with _lock:
            _asked.pop(message, None)
        return c
    top = sorted(((k, v) for k, v in p.items() if k in _criteria()), key=lambda kv: -kv[1])
    if not top:
        return c
    if top[0][0] == NONE:
        return Choice((), "resume", "defaut")
    if top[0][0] == ALL:
        return Choice((), "detail", "decision", "tout savoir")
    keys = tuple(k for k, v in top if v >= ASK_AT and k not in (NONE, ALL))[:ASK_KEYS]
    if c.by == "regle" and set(keys[:2]) & set(c.keys):
        return Choice(tuple(dict.fromkeys([*keys[:2], *c.keys, *keys[2:]]))[:MAX_KEYS], c.size, "decision", c.name)
    one = len(keys) == 1 and drawers()[keys[0]].speed == "J"
    return Choice(keys, "ligne" if one else "resume", "decision")
