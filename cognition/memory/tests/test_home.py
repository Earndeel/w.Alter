"""The place where most nights are spent is the probable home; a Wi-Fi network's name is not a place's name."""
import json
import uuid
from datetime import datetime, timedelta, timezone

from walter_memory import flows
from walter_memory.db import connection


def test_the_probable_home_is_named_so_keeps_its_wifi_as_an_alias_and_moves_with_the_nights():
    now = datetime.now(timezone.utc)
    wifi = f"Box {uuid.uuid4().hex[:5]}"
    with connection() as c:
        c.execute("delete from core.derived_items where derived_by = 'flows.visits'")
        a, b = (c.execute("""insert into core.entities (entity_type, canonical_name, aliases, status, privacy_class, attributes)
                             values ('place', %s, %s, 'active', 'local_only', '{"lat": 1, "lng": 1}') returning entity_id::text id""",
                          (n, [n])).fetchone()["id"] for n in (wifi, f"Lieu {uuid.uuid4().hex[:5]}"))

        def nights(place, n):
            z = flows.tz()
            for d in range(1, n + 1):
                s = (now - timedelta(days=d)).astimezone(z).replace(hour=0, minute=0)
                c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, privacy_class, valid_from, attributes)
                             values ('visit', 'v', 'derived', 'flows.visits', 'g1', 'local_only', %s, %s)""",
                          (s, json.dumps({"place_id": place, "start": s.isoformat(), "end": (s + timedelta(hours=6)).isoformat()})))
        nights(a, 3)
        assert flows.mark_home(c) == 1 and flows.mark_home(c) == 0
        r = c.execute("select canonical_name n, aliases, attributes from core.entities where entity_id = %s", (a,)).fetchone()
        assert r["n"] == "Domicile probable" and wifi in r["aliases"] and r["attributes"]["home"] and r["attributes"]["lat"] == 1
        nights(b, 8)
        assert flows.mark_home(c) == 1
        rows = {x["i"]: x for x in c.execute("select entity_id::text i, canonical_name n, attributes ? 'home' h from core.entities where entity_id = any(%s::uuid[])", ([a, b],))}
        assert (rows[b]["n"], rows[b]["h"], rows[a]["n"], rows[a]["h"]) == ("Domicile probable", True, "Ancien domicile probable", False)
