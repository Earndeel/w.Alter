"""Family tree (GEDCOM) read deterministically: truncated exports, kinship to the owner, the family record."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import gedcom  # noqa: E402

# a made-up tree, cut mid-record like a MyHeritage export: no FAM record survives
TREE = """0 HEAD
1 SOUR MYHERITAGE
1 DATE 24 JUN 2025
0 @I1@ INDI
1 NAME Paul /Durand/
2 GIVN Paul
2 SURN Durand
1 SEX M
1 BIRT
2 DATE 1960
1 FAMS @F1@
0 @I2@ INDI
1 NAME Anne /Martin/
2 GIVN Anne
2 SURN Martin
2 _MARNM Durand
1 SEX F
1 BIRT
2 DATE 12 MAR 1962
2 PLAC Lyon, France
1 FAMS @F1@
1 FAMC @F2@
0 @I3@ INDI
1 NAME Luc /Durand/
1 SEX M
1 BIRT
2 DATE ABT 1990
1 FAMC @F1@
0 @I4@ INDI
1 NAME Rose /Martin/
1 SEX F
1 FAMS @F2@
0 @I5@ INDI
1 NAME Jean /Martin/
1 SEX M
1 FAMS @F2@
1 DEAT
2 DATE 2001
0 @I6@ INDI
1 NAME Léa /Durand/
1 SEX F
1 FAMC @F1@
0 @I
"""


def test_a_truncated_export_is_read_and_its_families_rebuilt_from_the_people():
    t = gedcom.parse(TREE)
    assert set(t["people"]) == {f"@I{i}@" for i in range(1, 7)}
    f1, f2 = t["families"]["@F1@"], t["families"]["@F2@"]
    assert f1["rebuilt"] and (f1["husb"], f1["wife"]) == ("@I1@", "@I2@") and f1["children"] == ["@I3@", "@I6@"]
    assert (f2["husb"], f2["wife"], f2["children"]) == ("@I5@", "@I4@", ["@I2@"])
    a = t["people"]["@I2@"]
    assert a["name"] == "Anne Martin" and a["married_name"] == "Durand" and a["birt"]["place"] == "Lyon, France"
    assert gedcom.gdate(a["birt"]["date"]) == "12 mars 1962" and gedcom.gdate("ABT 1990") == "vers 1990"
    assert gedcom.when("ABT 1990").year == 1990 and gedcom.when(None) is None


def test_kinship_is_named_from_the_owner_with_its_branch_and_generation():
    k = gedcom.kinship(gedcom.parse(TREE), "@I3@")
    assert {x: v["kin"] for x, v in k.items()} == {"@I1@": "père", "@I2@": "mère", "@I4@": "grand-mère maternelle",
                                                  "@I5@": "grand-père maternel", "@I6@": "sœur"}
    assert k["@I4@"]["generation"] == 2 and k["@I6@"]["generation"] == 0 and k["@I1@"]["branch"] is None
    assert gedcom.label("UUD", "M", "paternelle") == "oncle paternel"
    assert gedcom.label("UUU", "F", "maternelle") == "arrière-grand-mère maternelle"
    assert gedcom.label("UUUD", "M", "paternelle") == "grand-oncle paternel"
    assert gedcom.label("UUUDDD", "F", "maternelle") == "cousine issue de germain maternelle"
    assert gedcom.label("UUUDD", "M", None) == "cousin germain d'un parent"
    assert gedcom.label("UUUUDD", "F", None) == "cousine germaine d'un grand-parent"
    assert gedcom.label("UUDDDD", "F", "maternelle") == "petit-enfant d'un cousin germain maternel"


def test_the_family_record_has_one_section_per_person_and_says_kinship_is_not_closeness():
    t = gedcom.parse(TREE)
    md = gedcom.record(t, gedcom.kinship(t, "@I3@"), "@I3@", "durand")
    assert md.count("\n## ") == 6 and "## Luc Durand (I3)\n- C'est Monsieur." in md
    assert "- Lien avec Monsieur : grand-mère maternelle (branche maternelle)" in md
    assert "- Enfant de : Paul Durand (I1), Anne Martin (I2)" in md and "- Décès : 2001" in md
    assert "ne disent rien de la proximité" in md


def test_a_kin_line_says_kinship_and_birth():
    from walter_memory import entities
    assert entities.kin_line({"kin": "père", "name": "Paul Durand", "sex": "M", "born": "1960", "birth_place": None,
                              "died": None}) == "père : Paul Durand (né 1960)"
    assert entities.kin_line({"kin": "grand-mère maternelle", "name": "Rose Martin", "sex": "F", "born": "vers 1930",
                              "birth_place": "Oran", "died": "2001"}) == "grand-mère maternelle : Rose Martin (née vers 1930, Oran, décès 2001)"
