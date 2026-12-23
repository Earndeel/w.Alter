"""The three prices of « Intelligence et coût » (interface/cost_modes.py)."""
from walter_router.interface import cost_modes as cm, portal_view as pv


def _offer(provider, pin, pout, **pricing):
    return {"provider": provider, "interface": "chat", "price_in_1m": pin, "price_out_1m": pout, "pricing": pricing}


BENCH = [{"model_id": m, "variant": v, "display_name": n, "score": s, "cost": c} for m, v, n, s, c in (
    ("gpt-9", "high", "GPT-9 (high)", 60, 2.0), ("gpt-9", "low", "GPT-9 (low)", 50, 0.5),
    ("claude-x-9", "high", "Claude X 9 (high)", 55, 3.0), ("tiny-1", "", "Tiny 1", 12, 0.01), ("unsold-1", "", "Unsold 1", 58, 1.0))]
OFFERS = {"gpt-9": [_offer("openrouter", 8, 40, input_cache_read="0.0000004"), _offer("kie", 2.4, 12, **{"Cached Input": "0.12"})],
          "claude-x-9": [_offer("openrouter", 4, 20)], "tiny-1": [_offer("openrouter", 1, 1)]}
QUOTA = [{"model_id": "claude-x-9", "variant": "high", "provider": "claude-pro", "tasks_month": 200, "per_dollar": 10.0,
          "basis": "measured", "status": "service"}]
DATA = cm.build(BENCH, OFFERS, QUOTA)


def test_each_mode_has_its_own_price():
    api = {(r["model_id"], r["variant"]): r for r in DATA["openrouter"]}
    assert api[("gpt-9", "high")]["cost"] == 2.0 and round(api[("gpt-9", "high")]["price"]["cached"], 6) == 0.4
    kie = {(r["model_id"], r["variant"]): r for r in DATA["kie"]}
    assert round(kie[("gpt-9", "high")]["cost"], 6) == 0.6 and kie[("gpt-9", "high")]["price"]["cached"] == 0.12
    quota = DATA["quota"][0]
    assert quota["cost"] == 0.1 and round(1 / quota["ratio"]) == 30


def test_only_what_a_mode_sells_and_what_is_useful_appears():
    assert {r["model_id"] for r in DATA["kie"]} == {"gpt-9"}
    assert {r["model_id"] for r in DATA["openrouter"]} == {"gpt-9", "claude-x-9"}      # not sold, or under the floor


def test_best_ratio_means_nothing_smarter_is_cheaper():
    assert {(r["model_id"], r["variant"]) for r in DATA["openrouter"] if r["best"]} == {("gpt-9", "high"), ("gpt-9", "low")}


def test_the_card_draws_three_modes_and_survives_without_quota():
    html = cm.render(DATA, {("gpt-9", "high"): "L3"}, pv.EFFORT, pv._short, pv._dots)
    assert [html.count(f'data-cm="{m}"') for m, _ in cm.MODES] == [1, 1, 1]
    assert "Kie ne vend pas : Claude X 9." in html or "Kie ne vend pas : X 9." in html
    assert "−70 %" in html and "÷ 30" in html and '<em class="cm-tag">L3</em>' in html
    assert "Pas de prix disponible" in cm.render(cm.build(BENCH, OFFERS, []), {}, pv.EFFORT, pv._short, pv._dots)
