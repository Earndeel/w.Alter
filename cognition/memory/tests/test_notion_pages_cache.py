"""The Notion read cache never holds a credential in clear (24/12/2026). No network."""
import json
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
import notion_pages as np  # noqa: E402

SECRET = "Zx9-tulipe-47!q"


def page(i, title, parent=None, **props):
    rt = lambda s: [{"plain_text": s}]
    return {"id": i, "parent": parent or {"type": "workspace"}, "created_time": "2024-01-02T10:00:00.000Z", "last_edited_time": "2026-03-03T10:00:00.000Z",
            "archived": False, "in_trash": False, "url": "https://notion.example/" + i,
            "properties": {"Nom": {"type": "title", "title": rt(title)}, **{k: {"type": "rich_text", "rich_text": rt(v)} for k, v in props.items()}}}


@pytest.fixture
def notion_(monkeypatch, tmp_path):
    base = {"type": "database_id", "database_id": "junk-db"}
    pages = [page("a" * 8, "Compte du club", mdp=SECRET), page("b" * 8, "Vieux compte", base, mdp=SECRET)]
    monkeypatch.setattr(np, "all_pages", lambda: pages)
    monkeypatch.setattr(np, "api", lambda path, body=None: {"title": [{"plain_text": "Junk"}]})
    monkeypatch.setattr(np, "read_blocks", lambda i, depth=0: ["Le local ouvre à 9 h", f"mot de passe : {SECRET}"])
    monkeypatch.setattr(np.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": str(tmp_path)})())
    return tmp_path / "cache" / "memory" / "notion_pages.json"


def test_no_credential_reaches_the_cache(notion_):
    np.run(True, ["junk-db"])
    raw = notion_.read_text()
    assert SECRET not in raw and "Le local ouvre à 9 h" in raw and "Compte du club" in raw
    assert stat.S_IMODE(notion_.stat().st_mode) == 0o600 and "b" * 8 not in json.loads(raw)


def test_a_cache_kept_in_clear_is_rewritten_masked_without_the_network(notion_, monkeypatch):
    old = {"a" * 8: {"edited": "2026-03-03T10:00:00.000Z", "lines": [f"mot de passe : {SECRET}"]}, "b" * 8: {"edited": "x", "lines": [SECRET]},
           "_meta": {"pages": np.all_pages(), "dbs": {"junk-db": "Junk"}, "at": "x"}}
    notion_.parent.mkdir(parents=True)
    notion_.write_text(json.dumps(old, ensure_ascii=False))
    monkeypatch.setattr(np, "all_pages", lambda: pytest.fail("no network"))
    r = np.run(True, ["junk-db"], from_cache=True)
    assert SECRET not in notion_.read_text() and r["sections"] == 1 and r["excluded"] == 1
    assert np.run(True, ["junk-db"], from_cache=True)["sections"] == 1            # the cache stays usable
