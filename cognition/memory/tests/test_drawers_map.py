"""The map of a card: 222 drawers, each attached to a dimension Memory already has."""
from walter_memory import dimensions, drawers


def test_the_map_is_whole_and_its_keys_are_unique():
    ds = drawers.drawers()
    assert len(ds) == 222 and len({d.domain for d in ds.values()}) == 19
    assert all(k == d.key and k.count(".") == 1 and k == k.lower() and k.isascii() for k, d in ds.items())


def test_every_drawer_is_usable():
    for d in drawers.drawers().values():
        assert d.speed in drawers.SPEEDS and d.params and d.label and d.words, d.key
        assert d.parent in dimensions.BASE, d.key


def test_health_intimacy_religion_and_politics_are_sensitive():
    ds = drawers.drawers()
    assert all(d.sensitive for d in ds.values() if d.domain in ("sante", "vie_affective_et_intime"))
    assert ds["valeurs_et_convictions.spiritualite"].sensitive and ds["valeurs_et_convictions.opinions_politiques"].sensitive


def test_every_rule_opens_known_drawers_and_no_more_than_six():
    for name, _, keys, size in drawers._rules():
        assert set(keys) <= set(drawers.drawers()) and len(keys) <= drawers.MAX_KEYS and size in drawers.SIZES, name
