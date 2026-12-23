"""Command center (2026-12-14): projects read from the project folders, missions carrying a project and steps, the
home / project / Kanban views, the live feed lines, and the owner's Kanban moves and new missions."""
import json

import pytest
from fastapi.testclient import TestClient

from walter_devboard import cards, center, db, projects, server

S = "claude_code/vm/abc"
MODULES = {"memory", "ops", "context"}
H = {"x-walter-action": "1", "content-type": "application/json"}


@pytest.fixture
def tree(tmp_path):
    (tmp_path / "elie" / "sir-edmund").mkdir(parents=True)
    (tmp_path / "elie" / "sir-edmund" / "README.md").write_text("# Sir Edmund\n\nMarque de **bijoux** en diamant.\n")
    (tmp_path / "scena" / "scena-redesign").mkdir(parents=True)
    (tmp_path / "solo").mkdir()
    (tmp_path / "solo" / "README.md").write_text("Un projet sans client.\n")
    return tmp_path


@pytest.fixture
def c(database, monkeypatch, tree):
    monkeypatch.setattr(cards, "known_modules", lambda: MODULES)
    cfg = server.config.Config(owner_name="Camille", actions_port=3094, actions_host="127.0.0.1",
                               engine_token_file=None, notify_command=[], project_roots=[str(tree)])
    server._cfg.clear()
    server._cfg.append(cfg)
    monkeypatch.setattr(server.config, "load", lambda: cfg)
    monkeypatch.setattr(server, "_layout", lambda: {"walter_root": "/walter", "modules": []})
    monkeypatch.setattr(center, "_session_feed", lambda sid, n=14: [{"seq": 1, "at": None, "text": "Lit x"}])
    center._sync_at[0] = 0.0
    server._owner.clear()
    with db.autocommit() as conn:
        projects.sync(conn, [str(tree)])
        yield conn
        conn.execute("""truncate devboard.cards, devboard.card_evidence, devboard.card_links, devboard.corrections,
                        devboard.activity, devboard.live, devboard.resumes restart identity cascade""")
        conn.execute("delete from devboard.projects where slug <> 'walter'")
    server._cfg.clear()


def mission(conn, title, project=None, module=None, status="in_progress", steps=None, ref=None):
    return cards.apply(conn, S, 1, 9, {"is_development": True, "approvals": [], "cards": [
        {"ref": ref, "title": title, "project": project, "module": module, "status": status, "owner": "claude_code",
         "change": "x", "deadline": None, "steps": steps or [], "decisions": [], "files": [], "blocks": [],
         "evidence": [{"seq": 3, "quote": "q"}]}]})[0]


def row(conn, ref):
    return conn.execute("select * from devboard.cards where ref = %s", (ref,)).fetchone()


def test_project_folders_become_projects(c, tree):
    known = projects.known(c)
    assert known["elie/sir-edmund"] == "Elie · Sir Edmund"
    assert "scena/scena-redesign" in known and known["solo"] == "Solo" and known["walter"] == "Walter"
    desc = c.execute("select description from devboard.projects where slug = 'elie/sir-edmund'").fetchone()
    assert desc["description"] == "Marque de bijoux en diamant."
    (tree / "scena" / "scena-redesign").rmdir()
    out = projects.sync(c, [str(tree)])
    assert out["removed"] == ["scena/scena-redesign"] and "scena/scena-redesign" not in projects.known(c)


def test_pretty_names():
    assert projects.pretty("irene-laoshi") == "Irene Laoshi" and projects.pretty("RevP") == "RevP"


def test_mission_keeps_project_and_steps(c):
    ref = mission(c, "Site boutique", project="elie/sir-edmund",
                  steps=[{"title": "Maquettes", "state": "done"}, {"title": "Pages", "state": "current"},
                         {"title": "Mise en ligne", "state": "todo"}])
    r = row(c, ref)
    assert r["project"] == "elie/sir-edmund" and [s["state"] for s in r["steps"]] == ["done", "current", "todo"]
    # a later reading without steps keeps them; one with steps replaces them
    mission(c, "Site boutique", project="elie/sir-edmund", ref=ref)
    assert len(row(c, ref)["steps"]) == 3
    mission(c, "Site boutique", project="elie/sir-edmund", ref=ref, steps=[{"title": "Tout", "state": "done"}])
    assert row(c, ref)["steps"] == [{"title": "Tout", "state": "done"}]


def test_a_walter_module_means_the_walter_project(c):
    assert row(c, mission(c, "Lot 3", module="memory"))["project"] == "walter"


def test_unknown_project_or_bad_steps_fail_the_reading(c):
    with pytest.raises(ValueError, match="unknown project"):
        mission(c, "X", project="nope/nope")
    with pytest.raises(ValueError, match="step"):
        mission(c, "X", project="solo", steps=[{"title": "a", "state": "maybe"}])


def test_same_title_in_two_projects_stays_two_missions(c):
    a = mission(c, "Refonte du site", project="elie/sir-edmund")
    b = mission(c, "Refonte du site", project="scena/scena-redesign")
    assert a != b


def test_mission_progress():
    assert center.mission_progress({"status": "done", "steps": []}) == 100
    assert center.mission_progress({"status": "in_progress", "steps": []}) is None
    steps = [{"state": "done"}, {"state": "current"}, {"state": "todo"}, {"state": "todo"}]
    assert center.mission_progress({"status": "in_progress", "steps": steps}) == 38


def test_home_lists_projects_with_missions_waiting_first(c):
    mission(c, "Galerie", project="scena/scena-redesign")
    mission(c, "Page produit", project="elie/sir-edmund", status="waiting_owner",
            steps=[{"title": "a", "state": "done"}, {"title": "b", "state": "todo"}])
    r = TestClient(server.app).get("/api/projects").json()
    slugs = [p["slug"] for p in r["projects"]]
    assert slugs[0] == "elie/sir-edmund" and "scena/scena-redesign" in slugs and "solo" not in slugs
    assert r["projects"][0]["state"] == "wait" and r["projects"][0]["progress"] == 50
    assert r["projects"][0]["next"]["title"] == "Page produit"
    assert {"slug": "solo", "name": "Solo", "client": None} in r["others"]
    assert r["totals"]["waiting"] == 1


def test_project_page_and_live_feed(c):
    ref = mission(c, "Galerie", project="scena/scena-redesign")
    c.execute("""insert into devboard.live (session_id, runtime, title, card_id)
                 values (%s, 'claude_code', 'Scena', (select id from devboard.cards where ref = %s))""", (S, ref))
    api = TestClient(server.app)
    p = api.get("/api/projects/scena/scena-redesign").json()
    assert p["name"] == "Scena Redesign" and p["client"] == "Scena" and p["state"] == "live"
    assert [m["ref"] for m in p["missions"]] == [ref] and p["live_sessions"][0]["session_id"] == S
    assert "title" not in p["live_sessions"][0]                     # a session's raw title is never served
    f = api.get("/api/feed?project=scena/scena-redesign").json()
    assert f[0]["ref"] == ref and f[0]["events"][0]["text"] == "Lit x"
    assert api.get("/api/feed?project=solo").json() == []
    assert api.get("/api/projects/nope").status_code == 404


def test_board_columns(c):
    mission(c, "A", project="solo", status="paused")
    mission(c, "B", project="solo", status="waiting_owner")
    mission(c, "C", project="elie/sir-edmund", status="done")
    mission(c, "D", project="solo", status="abandoned")
    cols = TestClient(server.app).get("/api/board").json()
    assert [k["key"] for k in cols] == ["paused", "in_progress", "waiting_owner", "done"]
    assert [x["title"] for x in cols[0]["cards"]] == ["A"] and cols[3]["cards"][0]["project_name"] == "Sir Edmund"
    only = TestClient(server.app).get("/api/board?project=solo").json()
    assert sum(len(k["cards"]) for k in only) == 2


def test_describe_feed_lines():
    d = center.describe
    assert d({"type": "tool/call", "tool": "Bash", "text": json.dumps({"command": "ls", "description": "Liste"})}) == "Liste"
    assert d({"type": "tool/call", "tool": "Edit", "text": json.dumps({"file_path": "/a/b/c.py"})}) == "Modifie b/c.py"
    assert d({"type": "tool/call", "tool": "mcp__walter__memory_search", "text": "{}"}) == "Consulte Walter (memory search)"
    assert d({"type": "tool/result", "tool": "Bash", "text": "secret output"}) is None
    assert d({"type": "user/message", "text": "mon rendez-vous"}) is None          # never the conversation's words
    assert d({"type": "assistant/message", "text": "voici"}) is None


def test_kanban_move_and_new_mission_only_from_the_panel(c):
    ref = mission(c, "A", project="solo", status="paused")
    tailnet = TestClient(server.app, base_url="http://100.64.0.1:3093")
    assert tailnet.post("/api/actions/status", json={"ref": ref, "status": "done"}, headers=H).status_code == 403
    local = TestClient(server.app, base_url="http://127.0.0.1:3094")
    assert local.post("/api/actions/status", json={"ref": ref, "status": "done"}, headers=H).status_code == 200
    assert row(c, ref)["status"] == "done"
    mission(c, "A", project="solo", status="in_progress", ref=ref)           # a reading never undoes his move
    assert row(c, ref)["status"] == "done"
    r = local.post("/api/actions/create", json={"title": "Fiches Instagram", "project": "elie/sir-edmund"}, headers=H)
    new = r.json()["ref"]
    assert r.status_code == 200 and row(c, new)["status"] == "paused" and row(c, new)["project"] == "elie/sir-edmund"
    assert local.post("/api/actions/create", json={"title": "x", "project": "nope"}, headers=H).status_code == 400
    assert local.post("/api/actions/project", json={"ref": new, "project": "solo"}, headers=H).status_code == 200
    assert row(c, new)["project"] == "solo"
    r = local.post("/api/actions/new-project", json={"name": "Leçons audio", "client": "Irene"}, headers=H)
    assert r.json()["slug"] == "irene/lecons-audio"
    assert any(p["slug"] == "irene/lecons-audio" for p in TestClient(server.app).get("/api/projects").json()["projects"])
