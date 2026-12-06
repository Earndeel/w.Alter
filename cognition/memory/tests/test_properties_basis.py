"""How a property value is known stays with it (Monsieur 06/12/2026): « 36 ans le 14 novembre 2026 » gives a birthday
said (day and month) and a birth year deduced from the age — usable, but a deduction."""
from walter_memory import properties


def test_age_on_a_day_gives_a_said_birthday_and_a_deduced_year(monkeypatch):
    monkeypatch.setattr(properties, "_who", lambda conn, span, people, self_id: "p1")
    item = {"content": "Irene a eu 36 ans le 14 novembre 2026", "kind": "fact", "attributes": {}}
    got = {g["key"]: g for g in properties.readings(None, item, [], [], None)}
    assert got["anniversaire"]["value"] == "11-14" and got["anniversaire"]["precision"] == "jour et mois"
    born = got["naissance"]
    assert born["value"] == "1990-11-14" and born["basis"] == "déduction"
    assert "année déduite" in born["precision"] and "36 ans" in born["note"]
