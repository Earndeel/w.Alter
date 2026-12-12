"""Google Sheets read deterministically (2026-12-04): one cited section per tab and block, credentials never copied."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gsheets  # noqa: E402


def test_tabs_become_tables_in_blocks_and_secret_columns_stay_out():
    rows = [["Site", "Mot de passe", "Note"]] + [[f"s{i}", "hunter2", "vu sur 10.0.0.12"] for i in range(45)]
    sheet = {"id": "abcdefghijklmnop", "title": "Comptes", "tabs": [{"title": "T", "rows": rows}, {"title": "Vide", "rows": []}]}
    md = gsheets.record(sheet, "sheet-comptes", "essai", "2026-01-02T10:00:00Z")
    assert md.count("\n## T — lignes") == 2 and "## Vide" not in md
    assert "hunter2" not in md and "10.0.0.12" not in md and "Colonnes secrètes jamais copiées : Mot de passe" in md
    assert "| Site | Note |" in md and "| s44 | vu sur [adresse IP] |" in md


def test_a_small_tab_is_one_section_and_pipes_do_not_break_the_table():
    sheet = {"id": "x" * 20, "title": "Repas", "tabs": [{"title": "S", "rows": [["Jour", "Dîner"], ["Lundi", "riz | poulet"]]}]}
    md = gsheets.record(sheet, "sheet-repas", "", None)
    assert md.count("\n## ") == 1 and "| Lundi | riz / poulet |" in md
