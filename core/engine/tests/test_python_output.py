"""Reduced Python outputs (06/12/2026, Monsieur): every reduced output says the total, what is shown, what is not,
where the whole is and how to read or filter the rest; the hidden middle gets an outline (the beginning and the end
are not assumed to be what matters). Deterministic, no model."""
import json
import re

from walter_engine.tools.python import reduce_output


def test_a_short_output_is_left_as_it_is():
    assert reduce_output("abc\ndef", 8000, "c1", "call_1") == "abc\ndef"


def test_a_long_output_says_total_shown_hidden_reference_and_how_to_read_the_rest():
    full = "\n".join(f"ligne {i} " + "x" * 60 for i in range(1, 1001))
    out = reduce_output(full, 8000, "c7", "call_9")
    head = out.splitlines()[0]
    assert "total : 1 000 lignes" in head and f"{len(full):,}".replace(",", " ") in head
    m = re.search(r"affiché : lignes 1–(\d+) et (\d+)–1000 · non affiché : lignes (\d+)–(\d+)", head)
    assert m and int(m.group(3)) == int(m.group(1)) + 1 and int(m.group(4)) + 1 == int(m.group(2))
    assert '_out["c7"]' in head and 'context_recover(ref="call_9"' in head
    assert '_out.lines("c7"' in head and '_out.grep("c7"' in head and '_results[-1]["result"]' in head
    assert len(out) <= 8000 + 600
    hidden = range(int(m.group(3)), int(m.group(4)) + 1)
    seen = [int(x) for x in re.findall(r"^  L(\d+): ligne", out, re.M)]
    assert len(seen) >= 10 and all(i in hidden for i in seen)       # the middle is outlined, not dropped silently
    assert seen[-1] - seen[0] > len(hidden) // 2                     # spread over the whole hidden part


def test_json_records_are_counted_and_one_long_line_is_cut_by_characters():
    blob = json.dumps([{"id": i, "t": "y" * 40} for i in range(2000)])
    out = reduce_output(blob, 4000, "c2", None)
    head = out.splitlines()[0]
    assert "2000 éléments JSON" in head and "affiché : caractères 1–" in head and "non affiché : caractères" in head
    assert "context_recover" not in head and '_out["c2"]' in head
