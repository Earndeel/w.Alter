"""Examen des tiroirs (lot 2) : chaque question ouvre-t-elle un tiroir attendu ? Aucune donnée de personne. Avec « decision » en second
argument : la petite décision choisit quand aucune règle ne reconnaît la question.
« =defaut » : la fiche habituelle est la bonne réponse ; « =tout » : la fiche entière."""
import json
import sys
import time
from pathlib import Path

from walter_memory.drawers import choose, drawers, for_question

qs = json.loads((Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "questions.json")).read_text())
pick = choose if "decision" in sys.argv else for_question
good, ms, opened = 0, [], []
for q in qs:
    for e in q["attendu"]:
        assert e[0] == "=" or e in drawers(), e
    t = time.perf_counter()
    c = pick(q["question"])
    ms.append((time.perf_counter() - t) * 1000)
    got = {"=defaut"} if c.by == "defaut" else {"=tout"} if not c.keys else set(c.keys)
    ok = bool(got & set(q["attendu"]))
    good += ok
    opened.append(len(c.keys))
    if not ok:
        print("ÉCART", q["question"], "| attendu", q["attendu"], "| ouvert", c.by, c.name, sorted(got))
ms.sort()
print(f"{good}/{len(qs)} bons ; médiane {ms[len(ms) // 2]:.1f} ms ; max {ms[-1]:.1f} ms ; {sum(opened) / len(qs):.1f} tiroirs par question")
