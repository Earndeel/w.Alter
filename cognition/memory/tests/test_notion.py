"""Notion databases read deterministically (2026-12-04): native properties in the record, inventory stages."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import notion  # noqa: E402

SCHEMA = {"Nom": "title", "Possédé": "checkbox", "Commandé": "checkbox", "Prêté": "checkbox", "Quantité": "number",
          "Etat": "number", "Étiquettes": "multi_select", "Factures": "files", "URL": "url", "Date d'achat": "date"}


def item(i, name, **props):
    base = {"Possédé": False, "Commandé": False, "Prêté": False, "Quantité": None, "Etat": None, "Étiquettes": [],
            "Factures": [], "URL": None, "Date d'achat": None}
    return {"id": f"{i:08d}-0000-0000-0000-00000000000{i}", "name": name, "props": base | props,
            "created": "2024-01-02T10:00:00.000Z", "edited": "2026-03-03T10:00:00.000Z", "archived": False, "url": None}


def test_stages_keep_ordered_and_considered_apart_from_owned():
    assert notion.stage({"Possédé": True})[:2] == ("owns", "possédé")
    assert notion.stage({"Prêté": True})[0] == "owns" and "prêté" in notion.stage({"Prêté": True})[1]
    assert notion.stage({"Commandé": True})[1].startswith("commandé")
    pred, statut, certainty = notion.stage({})
    assert pred == "wants" and "à confirmer" in certainty


def test_the_record_keeps_native_properties_one_section_per_row_with_a_unique_id():
    db = {"title": "Inventaire", "schema": SCHEMA,
          "items": [item(1, "Tente", **{"Possédé": True, "Quantité": 1, "Etat": 0.9, "Étiquettes": ["Outdoor", "Outils"],
                                        "Factures": ["f.pdf"], "Date d'achat": "2023-08-05"}),
                    item(2, "Tente", **{"Commandé": True})]}
    md = notion.record(db, "inventaire")
    assert md.count("\n## Tente (notion ") == 2                       # same name, two rows, two distinct keys
    assert notion.short(db["items"][0]["id"]) != notion.short(db["items"][1]["id"])
    first = md.split("\n## ")[1]
    assert "- Possédé : oui" in first and "- Quantité : 1" in first and "- Etat : 0,9" in first
    assert "- Étiquettes : Outdoor, Outils" in first and "- Factures : 1 fichier(s) dans Notion" in first
    assert "modifiée le 3 mars 2026" in first
    second = md.split("\n## ")[2]
    assert "- Possédé : non" in second and "- Commandé : oui" in second


def test_tags_merge_every_tag_property():
    assert notion.tags({"Étiquettes": ["Outils"], "Tags Outils": ["Tech", "Outils"], "Nom": "x"}) == ["Outils", "Tech"]


def test_credentials_never_leave_notion():
    assert all(notion.secret_prop(k) for k in ("Mdp", "Mot de passe", "IP adress", "Clé API", "password", "Code PIN", "Psw", "PWD"))
    assert not any(notion.secret_prop(k) for k in ("Nom", "Personal Notes", "Monthly Cost", "Passage", "Prix d'achat"))
    schema = {"Nom": "title", "Mdp": "rich_text", "Notes": "rich_text"}
    db = {"title": "Comptes", "schema": schema, "items": [dict(item(1, "Serveur"), props={"Mdp": "hunter2",
                                                                                          "Notes": "sur 10.0.0.12"})]}
    md = notion.record(db, "comptes")
    assert "hunter2" not in md and "10.0.0.12" not in md and "jamais copiées : Mdp" in md


def test_relations_show_the_related_rows_title():
    line = notion.fmt("Auteur", ["a", "b"], {"Auteur": "relation"}, {"a": "Camus"})
    assert line == "- Auteur : Camus (+1 autre(s))"


def test_changed_only_skips_an_unchanged_base_but_reads_it_weekly(monkeypatch):
    """06/12/2026 (« évite les réimports complets »): same stamp and read this week → skipped; older → read again."""
    from datetime import datetime, timedelta, timezone
    import notion as N
    from walter_memory import ingestion
    now = datetime.now(timezone.utc)
    cp = {"stamp": "a|b", "read_at": (now - timedelta(days=1)).isoformat()}
    monkeypatch.setattr(ingestion, "get_checkpoint", lambda c, s="": cp)
    assert N.unchanged("db", "a|b") and not N.unchanged("db", "a|c")
    cp["read_at"] = (now - timedelta(days=8)).isoformat()
    assert not N.unchanged("db", "a|b")
