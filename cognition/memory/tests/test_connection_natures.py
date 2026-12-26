"""05/12/2026: a connection written with a common word for its kind keeps its kind (it was silently dropped)."""
from walter_memory.understanding import NATURES, basis_of, nature_of


def test_aliases_map_to_the_seven_natures():
    assert "continuité historique" in NATURES and "interdépendance" in NATURES
    assert nature_of({"nature": "continuité"}) == "continuité historique"
    assert nature_of({"nature": "Évolution"}) == "continuité historique"
    assert nature_of({"nature": "tension"}) == "interdépendance"
    assert nature_of({"nature": "cause"}) == "hypothèse causale"
    assert nature_of({"nature": "séduisante"}) is None


def test_direct_basis_is_solid_unknown_is_fragile():
    assert basis_of({"basis": "directe"}) == "solide"
    assert basis_of({"basis": "partielle"}) == "partielle"
    assert basis_of({"basis": "?"}) == "fragile"


def test_redundant_aspects_lead_to_one_dimension():
    from walter_memory.understanding import aspect_of
    assert aspect_of("Délégation") == "délégation numérique"
    assert aspect_of(" activité  professionnelle ") == "parcours professionnel"
    assert aspect_of("santé") == "santé"                 # every other dimension stays free to emerge
    from walter_memory.investigate import _aspect_key
    assert _aspect_key("organisation") == "entity:owner/organisation personnelle"


def test_a_merged_dimension_is_never_reborn():
    from walter_memory.understanding import merged_key
    assert merged_key("entity:owner/travail créatif") == "entity:owner/parcours professionnel"
    assert merged_key("entity:owner/santé") == "entity:owner/santé"
    assert merged_key("entity:owner") == "entity:owner"
