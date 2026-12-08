"""Dimensions of understanding: a common base, an organic hierarchy, knowledge read by dimension (07/12/2026)."""
import json
import uuid

from walter_memory import dimensions
from walter_memory.db import connection


def _fake(answer):
    calls = []

    def chat(messages, **kw):
        calls.append(json.loads(messages[1]["content"]))
        return {"content": json.dumps({"dimensions": answer(calls[-1]["à ranger"])}), "model": "fake"}
    return chat, calls


def _free(*names):
    with connection() as c:
        dimensions.note(c, names)


def test_the_base_is_there_and_a_free_name_is_tied_to_several_parents_at_any_depth():
    dimensions.sync()
    u = uuid.uuid4().hex[:6]
    games, retro = f"jeux vidéo {u}", f"jeux rétro {u}"
    _free(games, retro, f"Jeux  Vidéo {u}")                    # same name, other spelling: one dimension
    chat, calls = _fake(lambda names: {
        games: {"same_as": None, "parents": ["préférences et centres d'intérêt", "patrimoine et possessions", "inventé"]},
        retro: {"same_as": None, "parents": [games]},
        **{n: {"same_as": None, "parents": []} for n in names if u not in n}})
    r = dimensions.attach(chat=chat)
    assert r["attached"] >= 2 and r["dropped"] >= 1           # « inventé » is not a dimension: dropped, never created
    with connection() as c:
        g = dimensions.graph(c)
    assert g[games]["parents"] == ["préférences et centres d'intérêt", "patrimoine et possessions"]
    assert retro in dimensions.descendants(g, "préférences et centres d'intérêt")      # depth 2, through jeux vidéo
    assert f"préférences et centres d'intérêt › {games} › {retro}" in dimensions.paths(g, retro)
    assert dimensions.attach(chat=chat)["attached"] == 0       # nothing left: never asked again
    assert sum(u in n for c in calls for n in c["à ranger"]) == 2


def test_a_cycle_or_a_name_tied_to_itself_is_refused():
    dimensions.sync()
    u = uuid.uuid4().hex[:6]
    a, b = f"a {u}", f"b {u}"
    _free(a, b)
    chat, _ = _fake(lambda names: {a: {"same_as": None, "parents": [b]}, b: {"same_as": b, "parents": [a]},
                                   **{n: {"same_as": None, "parents": []} for n in names if u not in n}})
    dimensions.attach(chat=chat)
    with connection() as c:
        g = dimensions.graph(c)
    assert g[a]["parents"] == [b] and g[b]["same_as"] is None and g[b]["parents"] == []


def test_knowledge_is_read_once_with_every_dimension_it_belongs_to():
    dimensions.sync()
    u = uuid.uuid4().hex[:6]
    games = f"jeux vidéo {u}"
    _free(games)
    chat, _ = _fake(lambda names: {n: {"same_as": None, "parents": ["préférences et centres d'intérêt"] if n == games else []}
                                   for n in names})
    dimensions.attach(chat=chat)
    with connection() as c:
        item = c.execute("""insert into core.derived_items (kind, content, status, derived_by, generation, epistemic, stage,
                              privacy_class, attributes) values ('preference', %s, 'derived', 'l3.extract', 'g1', 'stated_owner',
                              'stated', 'cloud_allowed', '{}') returning item_id::text id""", (f"Aime Zelda {u}",)).fetchone()["id"]
        key = f"entity:{uuid.uuid4()}"
        c.execute("""insert into views.view (view_key, domain, horizon, title, status, privacy_class, generation, kind)
                     values (%s, 'relations', 'long', 'Test', 'active', 'cloud_allowed', 'g1', 'person')""", (key,))
        c.execute("""insert into views.version (view_key, depth, version, content, source_refs, builder, privacy_class)
                     values (%s, 'overview', 1, 'x', %s, 'test', 'cloud_allowed')""",
                  (key, json.dumps({"points": [{"aspect": games, "text": "Zelda", "items": [item]},
                                               {"aspect": "famille", "text": "dit à son frère", "items": [item]}]})))
    r = dimensions.knowledge("préférences et centres d'intérêt", limit=500)
    found = [(g["dimension"], i) for g in r["groups"] for i in g["items"] if i["id"] == item]
    assert len(found) == 1                                     # once, under its most precise dimension
    dim, it = found[0]
    assert dim == games and "préférences et centres d'intérêt" in it["also"]
    assert games in r["sub_dimensions"]


def test_an_aspect_reads_only_its_nearest_base_dimension():
    from walter_memory.dimensions import nearest_base
    g = {"patrimoine": {"parents": ["patrimoine et possessions", "ancrage et patrimoine"], "same_as": None, "origin": "free"},
         "ancrage et patrimoine": {"parents": ["géographie et mobilité"], "same_as": None, "origin": "free"},
         "patrimoine et possessions": {"parents": [], "same_as": None, "origin": "base"},
         "géographie et mobilité": {"parents": [], "same_as": None, "origin": "base"}}
    assert nearest_base(g, "patrimoine") == {"patrimoine et possessions"}
    assert nearest_base(g, "ancrage et patrimoine") == {"géographie et mobilité"}


def test_a_name_is_tied_with_where_it_is_used(monkeypatch):
    """08/12/2026 (Monsieur: « Une dimension doit être comprise dans son contexte »): the tying model sees, for each name,
    the nature and name of the entity whose understanding uses it — never the bare name only."""
    import json as _json
    import uuid as _uuid
    from walter_memory import dimensions
    from walter_memory.db import connection
    name = f"aspect-{_uuid.uuid4().hex[:6]}"
    seen = []

    def chat(messages, **kw):
        seen.append(messages[1]["content"])
        return {"content": _json.dumps({"dimensions": {name: {"same_as": None, "parents": []}}}), "model": "fake"}
    real = dimensions.graph
    monkeypatch.setattr(dimensions, "graph", lambda conn: {n: r for n, r in real(conn).items()      # only this name pending:
                                                           if n == name or r["attached_by"] is not None})  # real ones untouched
    with connection() as conn:
        conn.execute("insert into views.dimension (name, label, origin) values (%s, %s, 'free')", (name, name))
    try:
        dimensions.attach(chat=chat, limit=1)
        assert seen and '"employé"' in seen[0] and '"nature"' in seen[0]
    finally:
        with connection() as conn:
            conn.execute("delete from views.dimension where name = %s", (name,))
