"""In-turn compression, observation only (06/12/2026): walter_context.compress.live."""
import json

from walter_context.compress import live as L


def turn(results: list[tuple[str, str]], echo_last: str | None = None) -> list[dict]:
    """An owner request, then one step per result (assistant call → tool result), then a step that cites `echo_last`."""
    msgs = [{"role": "user", "content": "Retrouve tout sur le projet."}]
    for k, (tool, out) in enumerate(results):
        msgs.append({"role": "assistant", "content": f"Je regarde {k}.",
                     "tool_calls": [{"id": f"c{k}", "type": "function",
                                     "function": {"name": tool, "arguments": json.dumps({"q": k})}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{k}", "content": out})
    msgs.append({"role": "assistant", "content": f"Conclusion partielle {echo_last or ''}",
                 "tool_calls": [{"id": "cz", "type": "function", "function": {"name": "python", "arguments": "{}"}}]})
    msgs.append({"role": "tool", "tool_call_id": "cz", "content": "ok"})
    return msgs


def big(tag: str, n: int = 3000) -> str:
    return "\n".join(f"{tag}-ligne-{i} https://exemple.org/{tag}/{i} valeur {i * 7919}" for i in range(n))


def cfg_live(**kw):
    s = L.settings()
    s.update({"observe": True, **kw})
    return s


def test_old_large_results_would_be_cut_when_the_turn_goes_on():
    msgs = turn([("walter_browse", big("a")), ("walter_browse", big("b")), ("memory_search", "court")] +
                [("python", "x")] * 4)
    out = L.observe(msgs, model="walter/auto", step=9, max_steps=40, prefix_tokens=20_000, idle_s=900, live=cfg_live())
    assert out["cache"] == "cold" and out["would_cut"] and out["best"]["cut"] == "c0" and out["best"]["saved"] > 50_000
    assert out["gain"] > 0 and out["best"]["cost"] < out["nocut"]["cost"]
    heavy_tail = turn([("walter_browse", big("a"))] + [("python", big(f"r{i}")) for i in range(4)])
    warm = L.observe(heavy_tail, model="walter/auto", step=6, max_steps=40, prefix_tokens=20_000, idle_s=20,
                     live=cfg_live(expected_left=1.5))
    assert not warm["would_cut"]       # warm cache, little left, much recent content to re-send: no cut
    long = L.observe(msgs, model="walter/auto", step=9, max_steps=40, prefix_tokens=20_000, idle_s=20,
                     live=cfg_live(expected_left=12))
    assert long["would_cut"]                                    # many calls left: the cut pays even warm
    kinds = {c["ref"]: c["keep"] for c in L.observe(msgs, model="walter/auto", step=9, max_steps=40,
                                                     live=cfg_live(max_listed=50))["candidates"]}
    assert kinds["c2"] == "small" and kinds["cz"] == "recent"          # short and recent results are never candidates


def test_a_result_still_in_use_or_an_original_is_kept():
    msgs = turn([("walter_browse", big("a")), ("memory_events", big("e"))] + [("python", "x")] * 4,
                echo_last="a-ligne-17 https://exemple.org/a/17")
    out = L.observe(msgs, model="walter/auto", step=8, max_steps=40, live=cfg_live(max_listed=50))
    by = {c["ref"]: c for c in out["candidates"]}
    assert by["c0"]["in_latest"] and by["c0"]["keep"] == "likely re-read"
    assert by["c1"]["evidence"] and by["c1"]["reread"] > by["c0"]["reread"] - 0.35


def test_near_the_end_or_off_nothing_is_proposed():
    msgs = turn([("walter_browse", big("a"))] + [("python", "x")] * 4)
    assert L.observe(msgs, step=6, max_steps=6, live=cfg_live())["expected_left"] == 1
    assert L.observe(msgs, step=5, live=cfg_live(observe=False)) == {
        "version": 1, "engine": "walter-context", "mode": "live_observe", "step": 5, "skipped": "off"}
    assert L.observe(msgs, step=2, live=cfg_live())["skipped"] == "early"


def test_bridge_routes_the_observation():
    from walter_context import bridge
    msgs = turn([("walter_browse", big("a", 200))] + [("python", "x")] * 4)
    out = bridge.dispatch({"version": 1, "op": "live_observe", "messages": msgs, "step": 6, "max_steps": 30})
    assert out["mode"] == "live_observe" and "candidates" in out
