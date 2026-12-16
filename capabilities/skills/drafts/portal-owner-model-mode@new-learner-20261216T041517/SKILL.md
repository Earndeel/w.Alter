---
name: portal-owner-model-mode
description: Use when Monsieur wants a Portal model-picker option that pins W.Alter to an exact model and reasoning effort without letting Decision choose either.
---

## Define the mode before wiring it

- Distinguish a native W.Alter turn from a relay. An owner-picked model still uses W.Alter's conversation, memory, context, and tools. Keep preflight for thread linking and context preparation, but do not let Decision's tier, effort, or step cap control the pinned turn. Preserve the engine's normal safety and execution limits.
- Verify the exact model with Walter Router before editing. For the existing Opus mode, the Portal route is `opus`, the exact model is `claude-opus-5-5`, and the effort is `high`. Check the Router with `walter-router route - --model claude-opus-5-5`. Verify the actual provider route; a model label alone does not establish that the subscription will be used.

## Wire the picker, API, engine, and gateway

1. Work in `/walter/core/engine/walter_engine`. Trace `ui/index.html` (menu entries), `ui/portal.js` (selection, persistence, and label), `ui/app.js` (send and trace rendering), `api.py` (submit validation), and `engine.py` (preflight and model request construction).
2. Accept the new selection as a native owner pick. Do not put it on the relay execution path just because the picker sends a `route`. In `ui/app.js`, distinguish `relay` from a selected model when choosing between `turn.submit` and `turn.steer`: a busy existing native turn should still steer. Keep relay-only checks, such as requiring text alongside attachments, scoped to relays.
3. Use the gateway's existing `exact:<model_id>` request path rather than adding a provider transport. Carry the chosen effort into every model call in the turn, including calls after tools. Keep Decision's routing suggestions from overriding the owner pick. Render the trace as owner-chosen (`tier_by: chosen`), not as a Decision-selected tier.
4. Inspect `/walter/cognition/router/llm/gateway.py` for short-circuits before provider dispatch. In the existing exact-model path, `plan == "model"` must bypass `rule_answer`; otherwise even a pinned turn can answer “merci” locally without calling the model. Leave the normal rule path intact for Auto.

## Test before restart

- Write offline regressions first. Use `/walter/core/engine/tests/test_owner_pick.py` and the fake full-turn patterns in `tests/test_native_engine.py`. Test that conflicting Decision advice does not override the pin, that preflight context survives, that the selected effort reaches subsequent model calls, and that native steering is not treated as a relay. Cover the short-message rule bypass at the gateway boundary.
- Run the engine and gateway suites with the shared runtime:

```sh
cd /walter/core/engine && walter-python -m pytest -q tests/ -p no:cacheprovider
cd /walter/cognition/router && walter-python -m pytest -q tests/test_gateway_telemetry.py -p no:cacheprovider
```

- Use `walter-python` for gateway tests, but use the gateway venv to inspect the installed provider adapter. For Opus 5.5, confirm adaptive thinking and native high effort independently of the engine trace:

```sh
cd /tmp
/walter/cognition/router/llm/venv/bin/python -I - <<'PY'
from litellm.llms.anthropic.chat.transformation import AnthropicConfig
print(AnthropicConfig().map_openai_params(
    non_default_params={'reasoning_effort': 'high'}, optional_params={},
    model='claude-opus-5-5', drop_params=False))
PY
```

- Refresh the changed Portal assets' `?v=` values in `ui/index.html` using the first ten hex digits from `sha256sum`; otherwise an already-open Portal may keep old JS. From `/walter/core/engine/walter_engine`, run `node --check ui/app.js && node --check ui/portal.js && python3 -m py_compile engine.py api.py`. Compile `gateway.py` from its directory too.

## Deploy and prove the live path

1. Check `"$(walter instance path)/state/core/engine/native/active.json"` (note the `native/` directory) and inspect gateway connections with `ss -tnp | grep ':8894'`. Wait for active turns to finish before restarting. Restart `walter-llm` first, check `curl -fsS http://127.0.0.1:8894/health`, then restart `walter-engine` and check `curl -fsS http://127.0.0.1:8895/v1/health`. Confirm both with `systemctl is-active walter-llm walter-engine`. Verify the menu and refreshed asset URLs in the actual Portal; a grep of the file on disk does not prove the browser is running it.
2. Before a live test, check `walter-llm test-budget` and the gateway's account reservation rules. Use `/walter/core/engine/bench/payload_bench.py` as the authenticated client pattern: POST to `http://127.0.0.1:8895/v1` with `version: 1`, a fresh test conversation, and the selected route. Read the bearer credential from `"$(walter instance path)/bootstrap/engine/api.token"` inside the client; never print it or put it in a command line.
3. Run two probes: a short courtesy message such as `Merci !` to catch rule bypass, and a reasoning prompt to exercise provider effort. Inspect the completed turn's `calls` and `decision` in the durable trace. Require a real provider call on the expected exact model and account, high effort, and no Decision-selected execution tier; a plausible reply or a picker label is not proof. Record the behavior and verified results in `/walter/docs/DECISIONS.md`.
