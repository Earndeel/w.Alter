"""Walter Clean data part: declarations are complete and typed, row filters are applied, markers are matched literally."""
import json
import re

import pytest

from walter_ops import data


def test_shipped_where_excludes_instance_rows():
    assert data.shipped_where({"class": "reference"}) == "true"
    assert data.shipped_where({"class": "reference", "instance_rows": "origin = 'manual'"}) == \
        "not coalesce((origin = 'manual'), false)"


def test_markers_are_matched_literally():
    rx = data.pattern(["a.b", "x-y@z.io"])
    assert re.search(rx, "contact x-y@z.io") and not re.search(rx, "aXb")


def test_declarations_refuse_an_unknown_class(tmp_path, monkeypatch):
    f = tmp_path / "data-classes.json"
    f.write_text(json.dumps({"version": 1, "module": "m", "tables": {"s.t": {"class": "maybe"}}}))
    monkeypatch.setattr(data.clean, "config", lambda: {"data": [{"module": "m"}]})
    monkeypatch.setattr(data.clean, "module_dir", lambda module, sub: f)
    with pytest.raises(ValueError):
        data.declarations()


def test_markers_come_from_the_instance(tmp_path, monkeypatch):
    (tmp_path / "instance.toml").write_text('[owner]\naddress = "Sir"\nemails = ["a@b.cd"]\n[privacy]\nmarkers = ["Zed", "x"]\n')
    monkeypatch.setattr(data.backup, "instance_root", lambda: tmp_path)
    assert data.markers() == ["Sir", "Zed", "a@b.cd"]          # too short markers are ignored


def test_dollar_quote_avoids_fixed_tag_collision():
    payload = "abc$m$def$$ghi"
    quoted = data.dollar_quote(payload)
    tag = quoted[:quoted.index("$", 1) + 1]
    assert tag != "$m$" and quoted.startswith(tag) and quoted.endswith(tag)
    assert quoted[len(tag):-len(tag)] == payload and tag not in payload


def test_seeds_export_uses_single_repeatable_read_transaction(tmp_path, monkeypatch):
    import subprocess
    from walter_ops import seeds
    seen = []

    def fake_live(args, **kw):
        seen.append((args, kw))
        return subprocess.CompletedProcess(args, 0, b"2\nid,name\n1,a\n2,b\n", b"")

    monkeypatch.setattr(seeds.data, "declarations", lambda: {"s.t": {"class": "reference", "module": "m"}})
    monkeypatch.setattr(seeds, "_live", fake_live)
    m = seeds.export(tmp_path / "out")
    assert len(seen) == 1
    sql = seen[0][1]["input"].decode()
    assert "REPEATABLE READ" in sql and "SELECT count(*)" in sql and "COPY (" in sql
    assert m["tables"]["s.t"]["rows"] == 2 and m["tables"]["s.t"]["columns"] == "id,name"
