---
name: walter-browse-memory-guard
description: Use when GPT web or Walter Browse tabs freeze, browser memory or swap grows, or Monsieur asks to diagnose, maintain, or test the Browse memory guard on his VM.
---

## Diagnose before restarting

1. Check both local engines. Compare cgroup usage with `MemoryHigh`, and compare Node RSS and swap with total cgroup usage. High Node RSS points to a different problem than a large browser tab; restarting or reloading a tab will not necessarily reclaim memory held by Node.

```sh
systemctl is-active cloakbrowser-max camoufox-max
free -m
for p in 9377 9378; do
  curl -fsS "http://127.0.0.1:$p/health" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["engine"], d["browserConnected"], json.dumps(d["memory"]))'
done
systemctl show cloakbrowser-max camoufox-max -p MemoryHigh -p MemoryCurrent -p ControlGroup -p NRestarts -p ActiveEnterTimestamp
systemctl list-timers walter-browser-guard.timer --no-pager
journalctl -u walter-browser-guard.service -u cloakbrowser-max -u camoufox-max --since '-15min' --no-pager
```

2. Do not raise memory limits as the first fix. On this VM the browser cgroup hit its 2.5 GB `MemoryHigh` repeatedly and swap filled; a prior limit increase did not solve it. Trace chat tab creation in `/walter/capabilities/browse/runtime/conversation.py` and capture retention in `/walter/capabilities/browse/engine/server-max.js`. Chat tabs use `capture: false` because the conversation runtime does not read the network capture buffer. Keep this opt-out scoped to chat tabs; other Browse workflows may need captures.

## Preserve live conversations during remediation

- Use the existing five-minute `walter-browser-guard.timer` and the guard entry point in `runtime/conversation.py`; do not add a competing timer or restart browsers on a schedule. The guard should do nothing below threshold. Under pressure, retire idle tabs first, then reload the warm tab as appropriate. Recycle the browser or the service process only if pressure persists and the engine is idle. Before a manual restart, check `/user/Lucas/state/core/engine/native/active.json`, Browse conversation locks, and current browser activity; an idle Portal alone does not rule out independent Browse work.
- Match warm state by its canonical file path: inspect `_is_warm` and `_warm_path` in `conversation.py`. Do not select rows by `state.get('conversation') == WARM`: the actual warm record has no `conversation` field. A saved tab ID is not proof the tab still exists after a recycle. Verify repeated keepalive runs really keep a live tab; a stale state record must not win the creation race and cause the replacement tab to be closed.
- Keep unit sources in `/walter/capabilities/browse/ops/`. If deploying changed guard units, install those copies rather than editing the VM copies directly:

```sh
cd /walter/capabilities/browse/ops
sudo install -m 0644 walter-browser-guard.service walter-browser-guard.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now walter-browser-guard.timer
sudo systemctl start walter-browser-guard.service
journalctl -u walter-browser-guard.service -n 20 --no-pager -o cat
```

## Verify recovery, not just unit health

1. Run `walter-python /walter/capabilities/browse/runtime/conversation.py guard` and confirm the normal-threshold pass is a no-op on healthy engines. For regression testing, read the current threshold logic and lower thresholds only in a one-off test invocation, while idle; do not change persistent cgroup limits or actually exhaust RAM. Exercise warm reload with restart deferred, browser recycle, and process restart as separate cases. Check guard output, `/health`, and service timestamps to distinguish the outcomes.
2. After a recycle, check that `walter-chat-warm@chatgpt.com.service` recreates a usable tab. Run it again and look for `kept` in its journal. If a saved tab returns `TabGone`, fix stale-state handling before calling recovery successful. On a confirmed live chat tab, `/tab/network-captures` should return no captures.

```sh
sudo systemctl start walter-chat-warm@chatgpt.com.service
journalctl -u walter-chat-warm@chatgpt.com.service -n 10 --no-pager -o cat
cd /walter/capabilities/browse/runtime
timeout 170 walter-python conversation.py 'Réponds seulement : ok' --host chatgpt.com --conversation "browse-guard-smoke-$(date +%s)" --session chatgpt
cd /walter/capabilities/browse
timeout 300 walter-python -m pytest -q tests runtime/test_search_pace.py
```

3. Require a successful live reply, not just a connected browser. Wait for the Browse suite to finish: it includes real exchanges and can take time. Record simulated recovery and live smoke results separately from long-running production behavior. Document guard or unit changes in `README.md` and keep `contracts/browse.json` aligned with deployed components.
