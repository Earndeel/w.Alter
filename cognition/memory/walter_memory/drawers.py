"""The drawers of a card (lot 2, 23/12/2026, Monsieur: « aller plus ou moins en profondeur en fonction de la question »).

A person's card is a map of 222 drawers in 19 domains (config/kardex-map.toml). A question opens a few of them
(`for_question`: written rules, then the drawers' own words; no model), and only what is known in those is served, at the
size the question calls for (persona.py). Not understood = no drawer: the usual card, with what is closest to the question.
What Memory already holds is sorted when read: nothing is rewritten in the views, so a better map sorts the past as well.
(23/12: choosing a drawer by the meaning of its name was tried and removed: wrong one time out of two, even when sure.)
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .resolve import fold

SPEEDS = ("J", "L", "V")
SIZES = {"ligne": 60, "resume": 350, "detail": 900}       # tokens per person
MAX_KEYS = 6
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
    by: str                      # regle | mots | defaut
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
