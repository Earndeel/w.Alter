"""28/11 (Monsieur): a compression after one turn made Walter browse again what he had just read. While the provider
cache is warm the last turn stays verbatim; a full record entry keeps an excerpt of each result beside its ref; the
record says which Python kernel names are still defined; capability cards stay outside the memory budget."""
from walter_context import load
from walter_context.assembly import pack
from walter_context.compress import window
from walter_context.compress.layers import dialogue, _results
from walter_context import retrieval

CFG = load()
REL = {"keep_turns": 1, "recent_s": 1800, "verbatim_budget_tokens": 8000, "verbatim_warm_budget_tokens": 40000,
       "thread_full_turns": 6, "record_budget_tokens": 6000, "min_gain_cold_tokens": 1000, "frame_tokens": 60}
NOW = 1_800_000_000_000
MIN = 60_000


def heavy_turn(at, tok=19_500):
    b = {"turn": 1, "visible": True}
    return [{**b, "role": "user", "src": "user", "content": "trouve les 5 meilleurs hôtels", "at": at, "tok": 10},
            {**b, "role": "assistant", "content": "", "at": at + 1000, "tok": 20,
             "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "walter_browse", "arguments": '{"query": "hôtels"}'}}]},
            {**b, "role": "tool", "tool_call_id": "c1", "content": "https://a.example Hôtel A 4,6/5\n" + "z" * 900 + "\nfin: 5 résultats",
             "at": at + 2000, "tok": tok},
            {**b, "role": "assistant", "content": "Voici les 5 hôtels.", "at": at + 3000, "tok": 10}]


def test_a_warm_cache_keeps_the_last_heavy_turn_verbatim():
    msgs = heavy_turn(NOW - 4 * MIN)
    out = window.decide(msgs, model="walter/auto", cfg=CFG, rel=REL, now_ms=NOW, live_turn=2)
    assert out["warm"] and out["turns"]["verbatim"] == 1 and not out["needed"]
    cold = window.decide(msgs, model="walter/auto", cfg=CFG, rel=REL, now_ms=NOW + 3 * 3600_000, live_turn=2)
    assert cold["turns"]["verbatim"] == 0                 # idle past the cache: the record replaces it


def test_a_full_entry_keeps_head_and_tail_of_each_result_and_the_kernel_names():
    msgs = heavy_turn(NOW - 4 * MIN)
    text = dialogue(msgs, _results(msgs), CFG.projection, None)
    assert "ref c1" in text and "https://a.example Hôtel A" in text and "fin: 5 résultats" in text and "z" * 600 not in text
    out = window.decide(msgs, model="walter/auto", cfg=CFG, rel=REL, now_ms=NOW, live_turn=2, force=True,
                        kernel=[{"name": "hotels", "type": "list"}, {"name": "json", "type": "module"}])
    assert "still defined — hotels (list)" in out["content"] and "json" not in out["content"].split("still defined")[1]


def test_capability_cards_are_outside_the_memory_budget():
    from walter_context.plan import ContextPlan, ThreadChoice
    plan = ContextPlan(turn_id="t", thread=ThreadChoice(id=None, new=True), act="new", level="L0")
    card = retrieval.Block("tool_cards", 4, "### browse\n" + "- `walter_browse(url, objective)`\n" * 60)
    mem = retrieval.Block("memory", 4, "## Mémoire\n" + "- fait\n" * 400)
    p = pack(plan, [card, mem], budget=800)
    kept = {b.id: b.tokens for b in p.per_message()}
    assert kept["tool_cards"] == card.tokens and all(c["block"] != "tool_cards" for c in p.cuts)
