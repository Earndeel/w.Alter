"""Lot 1 exam: does the computed certainty say what a careful reader wrote down beforehand? Read-only.
Usage: walter-python bench/kardex/run_facts.py <facts.json>   facts.json = [{"id": first characters of the item id,
"expect": "haute|moyenne|basse", "group": …, "why": …}] — it belongs to the instance (never in this neutral module)."""
import json
import sys
import time

from walter_memory import certainty
from walter_memory.db import connection

facts = json.load(open(sys.argv[1]))
with connection() as c:
    c.execute("set transaction read only")
    full = {f["id"]: c.execute("select item_id::text id from core.derived_items where item_id::text like %s",
                               (f["id"] + "%",)).fetchone() for f in facts}
    ids = {k: r["id"] for k, r in full.items() if r}
    t = time.perf_counter()
    got = certainty.for_items(c, list(ids.values()))
    ms = (time.perf_counter() - t) * 1000
    proofs = certainty.proofs_of(c, list(ids.values()))
ok = high = 0
for f in facts:
    x = got.get(ids.get(f["id"], ""))
    good = bool(x) and x.band == f["expect"]
    ok += good
    high += bool(x) and x.band == "haute" and f["expect"] != "haute"
    if not good:
        print("ÉCART", f["group"], f["id"], "attendu", f["expect"], "obtenu", x and (x.band, x.score, x.why),
              [(p.origin) for p in proofs.get(ids.get(f["id"], ""), [])], "|", f.get("why", ""))
print(f"{ok}/{len(facts)} bons ; {high} trop sûrs ; {ms:.0f} ms")
