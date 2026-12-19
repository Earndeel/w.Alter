"""The map of Memory (documentation lot 2, 13/12/2026): paging, names and the section list, without a database."""
from walter_memory import memory_map as m


def test_page_bounds_and_next_offset():
    rows = list(range(7))
    assert m._page(rows, 0, 3) == {"entries": [0, 1, 2], "total": 7, "offset": 0, "next_offset": 3}
    assert m._page(rows, 6, 3)["next_offset"] is None
    assert len(m._page(list(range(200)), 0, 500)["entries"]) == m.MAX_LIMIT     # never more than a page
    assert m._page(rows, -4, 0)["entries"] == [0]                               # negative / zero tolerated


def test_short_names_stay_one_line():
    assert m._short("  a\n b  ") == "a b"
    assert len(m._short("x" * 300)) == 120 and m._short("x" * 300).endswith("…")


def test_unknown_section_answers_the_valid_names_without_a_database():
    out = m.section("nope")
    assert "error" in out and out["sections"] == list(m.SECTIONS)


def test_every_entity_section_is_a_section():
    assert set(m.ENTITY_KINDS) <= set(m.SECTIONS)
