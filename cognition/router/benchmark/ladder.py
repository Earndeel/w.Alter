"""Questions of adjustable difficulty (owner, 2026-12-22: « différencier les modèles de haut niveau… sans être lourd sur
le quota »). A program writes each question and knows its answer, so it is new every time and graded without a model.

A model climbs: solved -> harder, missed -> easier; a handful of questions per family finds the level where it breaks,
where a fixed exam would have every good model at 100 %. `ability` = the level it solves one time in two, with its
uncertainty. Two models are compared on the same seeds; within the uncertainty it is a tie, and the one that uses the
least quota wins (`verdict`). Recorded in models.bench_runs, suite « ladder », item_id « family:level:seed » (the
question can be written again from it; no text is stored)."""
from __future__ import annotations

import itertools
import math
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from walter_router.benchmark import run as bench

VERSION = "2"            # part of item_hash: change it when a family changes, old levels are then no longer compared
TOP = 16
LAST = {"deduction": 12, "code": 12}   # clues cannot say less beyond; longer programs only hit the time limit
START = 9                # every model of the subscriptions solved the levels below on 2026-12-22: asking them is waste
QUESTIONS = 5            # per family
SPREAD = 0.8             # how sharply success falls around the ability, in levels
END = "\n\nTermine par une seule ligne : « RÉPONSE : » suivie du résultat, sans unité ni commentaire."
NAMES = "Alba Bruno Chloé Denis Élise Farid Gaëlle Hugo Inès Jules".split()


def _size(level: int, first: float, last: float) -> int:
    """A size growing by a constant ratio (`last` = level 12): each step is felt the same."""
    return round(first * (last / first) ** ((level - 1) / 11))


# ---- families: (random, level) -> (question, answer) ----

def code(r: random.Random, level: int) -> tuple[str, str]:
    """Follow a program exactly: long chains of small dependent operations."""
    n, turns = 5 + level // 2, _size(level, 10, 320)
    data = [r.randint(1, 9) for _ in range(n)]
    a, b, c, m = r.randint(2, 5), r.randint(1, 7), r.randint(2, 4), r.choice((17, 19, 23, 29))
    src = (f"t = {data}\nk = {r.randint(0, n - 1)}\nfor i in range({turns}):\n"
           f"    t[k] = (t[k] * {a} + t[(k + 1) % {n}] + i) % {m}\n"
           f"    if t[k] % {c} == 0:\n        t[(k + 2) % {n}] += {b}\n"
           f"    k = (k + t[k]) % {n}\nresult = sum(t) * 10 + k")
    scope: dict = {}
    exec(src, {"range": range, "sum": sum}, scope)   # our own generated text, never a model's
    return f"Que vaut `result` à la fin de ce programme Python ? Exécute-le de tête, sans outil.\n\n{src}", str(scope["result"])


def optimum(r: random.Random, level: int) -> tuple[str, str]:
    """Find the best of many plans: a near-best answer is wrong."""
    n = 5 + level * 2 // 3
    d = {p: r.randint(11, 60) for p in itertools.permutations(range(n), 2)}
    # every client waits: a leg counts once per client not served yet, so the shortest tour is usually not the answer
    best = {(1 << j, j): d[0, j] * (n - 1) for j in range(1, n)}
    for size in range(2, n):
        for group in itertools.combinations(range(1, n), size):
            mask = sum(1 << j for j in group)
            for j in group:
                best[(mask, j)] = min(best[(mask ^ (1 << j), k)] + d[k, j] * (n - size) for k in group if k != j)
    answer = min(best[((1 << n) - 2, j)] for j in range(1, n))
    city = "ABCDEFGHIJKLMNOP"
    table = "\n".join(f"{city[x]} : " + ", ".join(f"{city[y]} {d[x, y]}" for y in range(n) if y != x) for x in range(n))
    return (f"Un livreur part de A à l'instant 0 et sert une seule fois chacune des {n - 1} autres villes (sans revenir à A). "
            f"Durée en minutes depuis chaque ville vers les autres (l'aller et le retour diffèrent) :\n{table}\n\nL'attente "
            "d'une ville est l'instant où le livreur y arrive. Quelle est la plus petite somme possible des attentes de toutes "
            "les villes ?"), str(answer)


def rules(r: random.Random, level: int) -> tuple[str, str]:
    """Apply a regulation with conditions, exceptions and cross references to one case."""
    n = _size(level, 6, 200)
    case = {"ancienneté": r.randint(1, 20), "effectif": r.randint(5, 300), "retard": r.randint(0, 60),
            "enfants": r.randint(0, 5)}
    bounds = {"ancienneté": (2, 18), "effectif": (20, 280), "retard": (5, 55), "enfants": (1, 4)}
    amount, applied, text = 1000, [], []
    for i in range(1, n + 1):
        key = r.choice(list(case))
        limit, over = r.randint(*bounds[key]), r.random() < 0.5
        holds = case[key] > limit if over else case[key] <= limit
        cond = f"si {key} {'dépasse' if over else 'ne dépasse pas'} {limit}"
        if i > 2 and r.random() < 0.45:
            ref, was = r.randint(max(1, i - 6), i - 1), r.random() < 0.6
            holds = holds and ((ref in applied) == was)
            cond += f" et que l'article {ref} {'a été' if was else 'n’a pas été'} appliqué"
        kind, v = r.choice(("add", "sub", "double", "floor")), r.randint(3, 90)
        text.append(f"Article {i}. {cond[0].upper() + cond[1:]}, " + {
            "add": f"ajouter {v}.", "sub": f"retrancher {v}.", "double": f"ajouter le reste de la division du montant par {v + 7}.",
            "floor": f"arrondir le montant au multiple de {v % 9 + 2} inférieur."}[kind])
        if holds:
            applied.append(i)
            amount = {"add": amount + v, "sub": amount - v, "double": amount + amount % (v + 7),
                      "floor": amount - amount % (v % 9 + 2)}[kind]
    facts = ", ".join(f"{k} = {v}" for k, v in case.items())
    return (f"Règlement : le montant de départ est 1000. Les articles se lisent dans l'ordre, chacun s'applique au montant "
            f"laissé par les précédents.\n" + "\n".join(text) + f"\n\nDossier : {facts}.\nQuel est le montant final ?"), str(amount)


def ledger(r: random.Random, level: int) -> tuple[str, str]:
    """Read a long file where later lines correct or cancel earlier ones, then add up one part of it."""
    n = _size(level, 15, 700)
    who, places = NAMES[:4 + level // 3], ("Lyon", "Lille", "Nice", "Nantes")
    entries: dict[int, dict] = {}
    lines = []
    for i in range(1, n + 1):
        roll = r.random()
        old = entries.get(r.choice(list(entries))) if entries and i > 5 else None
        if old and roll < 0.12:
            old["on"] = not old["on"]
            lines.append(f"{i}. {'Annulation' if not old['on'] else 'Rétablissement'} de la ligne {old['id']}.")
        elif old and roll < 0.24:
            old["amount"] += (v := r.randint(-30, 45))
            lines.append(f"{i}. Ligne {old['id']} : montant corrigé de {v:+d}.")
        elif old and roll < 0.32:
            old["who"] = r.choice(who)
            lines.append(f"{i}. Ligne {old['id']} : à mettre au nom de {old['who']}.")
        else:
            e = entries[i] = {"id": i, "who": r.choice(who), "place": r.choice(places), "amount": r.randint(40, 400), "on": True}
            lines.append(f"{i}. {e['who']}, {e['place']}, {e['amount']}")
    name, place = r.choice(who), r.choice(places)
    total = sum(e["amount"] for e in entries.values() if e["on"] and (e["who"] == name or e["place"] == place))
    return ("Journal de dépenses (personne, ville, montant). Une ligne peut en annuler, corriger ou réattribuer une autre :\n"
            + "\n".join(lines) + f"\n\nTotal des lignes valides qui sont au nom de {name} ou situées à {place} (chaque ligne "
            "comptée une seule fois) ?"), str(total)


def deduction(r: random.Random, level: int) -> tuple[str, str]:
    """Rebuild the only order compatible with a few indirect clues. The higher the level, the less each clue says."""
    n = min(9, 5 + level // 2)
    who = NAMES[:n]
    true = who[:]
    r.shuffle(true)
    at = {p: i for i, p in enumerate(true)}
    index = {p: i for i, p in enumerate(who)}

    def clue():
        a, b, c = r.sample(who, 3)
        i, j, k = index[a], index[b], index[c]
        x, y, z = at[a], at[b], at[c]
        inside, gap, more = min(x, z) < y < max(x, z), abs(x - y), x + y > 2 * z
        kinds = [(f"{b} {'est' if inside else 'n’est pas'} entre {a} et {c}.",
                  lambda p: (min(p[i], p[k]) < p[j] < max(p[i], p[k])) == inside)]
        if x + y != 2 * z:
            kinds.append((f"La somme des places de {a} et {b} est {'supérieure' if more else 'inférieure'} au double de la place de {c}.",
                          lambda p: p[i] + p[j] > 2 * p[k] if more else p[i] + p[j] < 2 * p[k]))
        if level < 9:
            kinds.append((f"Il y a exactement {gap - 1} personne(s) entre {a} et {b}.", lambda p: abs(p[i] - p[j]) == gap))
        if level < 5:
            kinds.append((f"{a} est {'avant' if x < y else 'après'} {b}.", lambda p: (p[i] < p[j]) == (x < y)))
        return r.choice(kinds)

    first, last = index[true[0]], index[true[-1]]      # without it, a mirrored order would fit as well
    everyone = [p for p in itertools.permutations(range(n)) if p[first] < p[last]]
    left, clues = everyone, []
    while len(left) > 1:
        said, test = clue()
        kept = [p for p in left if test(p)]
        if len(kept) < len(left):
            clues.append((said, test))
            left = kept
    if level >= 7:                                     # no clue that the others already say
        for one in clues[:]:
            rest = [t for c, t in clues if c is not one[0]]
            if sum(1 for _ in itertools.islice((p for p in everyone if all(t(p) for t in rest)), 2)) == 1:
                clues.remove(one)
    said = [f"{true[0]} est arrivé(e) avant {true[-1]}."] + [c for c, _ in clues]
    r.shuffle(said)
    return (f"{n} personnes sont arrivées l'une après l'autre : {', '.join(who)}. « Entre » ne veut pas dire juste à côté.\n- "
            + "\n- ".join(said) + "\n\nDonne l'ordre d'arrivée, du premier au dernier, avec seulement l'initiale de chaque "
            "prénom, sans espace ni accent (exemple : BACD)."), "".join(bench.graders._plain(p)[0].upper() for p in true)


FAMILIES = {f.__name__: f for f in (code, optimum, rules, ledger, deduction)}


def question(family: str, level: int, seed: int) -> dict:
    prompt, answer = FAMILIES[family](random.Random(f"{VERSION}:{family}:{level}:{seed}"), level)
    return {"id": f"{family}:{level}:{seed}", "family": family, "judge": "exact", "prompt": prompt + END, "answers": [answer]}


# ---- the climb ----

def climb(ask, family: str, seed: int, questions: int = QUESTIONS) -> list[tuple[int, dict]]:
    """[(level, result)] of one model on one family. Steps of three until it first fails (or first succeeds), then one."""
    level, step, done, before, top = START, 3, [], None, LAST.get(family, TOP)
    for i in range(questions):
        q = question(family, level, seed * 100 + i)
        r = ask(q)
        if not r["answered"]:
            r = ask(q)              # a passing refusal of the service (seen on Google, 2026-12-22)
        done.append((level, r))
        if not r["answered"]:       # an outage or a spent quota says nothing about the level
            break
        if before is not None and before != r["passed"]:
            step = 1
        if [(top, True)] * 2 == [(lv, x["passed"]) for lv, x in done[-2:]]:
            break                   # solved the top twice: more of the same would only cost
        before = r["passed"]
        level = min(top, max(1, level + (step if r["passed"] else -step)))
    return done


def ability(results: list[tuple[int, bool]]) -> tuple[float, float]:
    """(level solved one time in two, its standard error): mean and spread of the posterior on a flat prior."""
    grid = [x / 10 for x in range(0, (TOP + 1) * 10 + 1)]
    logs = [sum(-math.log1p(math.exp((lv - g) / SPREAD if ok else (g - lv) / SPREAD)) for lv, ok in results) for g in grid]
    top = max(logs)
    weight = [math.exp(v - top) for v in logs]
    total = sum(weight)
    mean = sum(g * w for g, w in zip(grid, weight)) / total
    return round(mean, 1), round(math.sqrt(sum((g - mean) ** 2 * w for g, w in zip(grid, weight)) / total), 1)


def verdict(scores: dict[str, dict]) -> dict:
    """Best model, and those it does not clearly beat; among them the cheapest one (`choose`)."""
    seen = {t: s for t, s in scores.items() if s.get("level") is not None}
    if not seen:
        return {}
    best = max(seen, key=lambda t: seen[t]["level"])
    tied = [t for t, s in seen.items()
            if seen[best]["level"] - s["level"] <= math.hypot(seen[best]["error"], s["error"])]
    return {"best": best, "tied": tied, "choose": min(tied, key=lambda t: seen[t]["tokens_per_question"])}


def summary(rows: list[dict]) -> dict:
    """rows: {family, level, passed, output_tokens, seconds} of one target -> its level, overall and per family. The
    overall level is the mean of the families': each kind of work counts the same."""
    fam = {}
    for f in sorted({r["family"] for r in rows}):
        fam[f] = ability([(r["level"], bool(r["passed"])) for r in rows if r["family"] == f])
    if not fam:
        return {"level": None, "questions": 0}
    n = len(rows)
    return {"level": round(sum(v[0] for v in fam.values()) / len(fam), 1),
            "error": round(math.sqrt(sum(v[1] ** 2 for v in fam.values())) / len(fam), 1),
            "families": {f: v[0] for f, v in fam.items()}, "questions": n,
            "never_failed": sorted(set(fam) - {r["family"] for r in rows if not r["passed"]}),   # their level is a minimum
            "tokens_per_question": round(sum(r["output_tokens"] or 0 for r in rows) / n),
            "seconds_per_question": round(sum(float(r["seconds"] or 0) for r in rows) / n)}


def run(conn, targets: list[str], only: list[str] | None = None, questions: int = QUESTIONS, seed: int | None = None,
        caller=bench.call) -> dict:
    """Every target climbs every family (or `only` these) on the same seed; recorded answer by answer."""
    families = [f for f in FAMILIES if not only or f in only]
    seed = seed or int(time.time()) % 1_000_000
    batch = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    routes = {t: bench.route_of(t) for t in targets}
    unanswered: dict[str, str] = {}
    with ThreadPoolExecutor(bench.WORKERS) as pool:
        climbs = {pool.submit(climb, lambda q, route=routes[t][1]: bench.ask(route, q, caller), f, seed, questions): (t, f)
                  for t in targets for f in families}
        for future in as_completed(climbs):   # recorded climb by climb: an interrupted run keeps what it already paid for
            t, f = climbs[future]
            model_id, route = routes[t]
            for level, r in future.result():
                bench.record(conn, batch, "ladder", f"{f}:{level}:{seed}", f"ladder-{VERSION}", f, model_id, route, r)
                if not r["answered"]:
                    unanswered[t] = r["detail"]
            conn.commit()
    got = scores(conn, batch=batch)
    return {"batch": batch, "seed": seed, "results": got, "verdict": verdict(got),
            **({"unanswered": unanswered} if unanswered else {})}


def scores(conn, days: int = 60, batch: str | None = None) -> dict[str, dict]:
    """« model/reasoning@provider » -> summary, over the current version of the questions."""
    rows: dict[str, list] = {}
    for r in conn.execute("""select provider, model_id, reasoning, family, item_id, passed, output_tokens, seconds
                             from models.bench_runs where suite = 'ladder' and answered and item_hash = %s
                             and (%s::text is null or batch = %s) and at > now() - make_interval(days => %s)""",
                          (f"ladder-{VERSION}", batch, batch, days)):
        rows.setdefault(f'{r["model_id"]}/{r["reasoning"]}@{r["provider"]}', []).append(
            {**r, "level": int(r["item_id"].split(":")[1])})
    return {t: summary(v) for t, v in rows.items()}
