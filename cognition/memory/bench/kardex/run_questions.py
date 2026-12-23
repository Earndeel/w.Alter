"""Examen des tiroirs (lot 2) : chaque question ouvre-t-elle un tiroir attendu ? Aucun modèle, aucune donnée de personne.
« =defaut » : la fiche habituelle est la bonne réponse ; « =tout » : la fiche entière."""
import json
import sys
import time
from pathlib import Path

from walter_memory.drawers import drawers, for_question

qs = json.loads((Path(__file__).parent / (sys.argv[1] if len(sys.argv) > 1 else "questions.json")).read_text())
good, ms = 0, []
for q in qs:
    for e in q["attendu"]:
        assert e[0] == "=" or e in drawers(), e
    t = time.perf_counter()
    c = for_question(q["question"])
    ms.append((time.perf_counter() - t) * 1000)
    got = {"=defaut"} if c.by == "defaut" else {"=tout"} if not c.keys else set(c.keys)
    ok = bool(got & set(q["attendu"]))
    good += ok
    if not ok:
        print("ÉCART", q["question"], "| attendu", q["attendu"], "| ouvert", c.by, c.name, sorted(got))
ms.sort()
print(f"{good}/{len(qs)} bons ; médiane {ms[len(ms) // 2]:.1f} ms ; max {ms[-1]:.1f} ms")
