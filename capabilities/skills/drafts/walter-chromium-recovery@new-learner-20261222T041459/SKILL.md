---
name: walter-chromium-recovery
description: Use when W.Alter’s shared Chromium cannot open a tab or complete a login, or when a Shopify embedded app still fails after the admin loads.
---

## Diagnose before restarting

1. Check Chromium’s health and recent service logs:
   ```sh
   curl -fsS -m 10 http://127.0.0.1:9378/health | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d["memory"]; print("ok",d["ok"],"MiB",m["cgroup"]["current"]//2**20,"tabs",m["tabs"],"inflight",m["inflight"],"idle",m.get("idle"))'
   journalctl -u cloakbrowser-max --since '-30 min' --no-pager | grep -vi snapshot | tail -15
   ```
2. Check `curl -fsS -m 10 http://127.0.0.1:9378/sessions` for recent session activity. Inspect locally; do not copy session details or URLs into reports. `inflight=0` is only a snapshot: a recently used tab can still belong to an active workflow. If another workflow may be affected, explain that restarting closes Chromium tabs and get explicit approval before proceeding. If Monsieur’s Chrome is connected, consider using it instead.
3. Treat a Camoufox HTTP 403 as a separate reachability problem, not proof that Chromium is broken. In the observed incident, Camoufox and the Freebox exit both failed to reach Shopify Admin, and the alternate session did not have the authenticated browser state.

## Restart the process and verify recovery

Once the browser is unused or the interruption is approved, restart the process through the local endpoint. The handler is in `/walter/capabilities/browse/engine/server-max.js`; systemd starts a fresh process.

```sh
curl -fsS -m 30 -X POST -H 'Content-Type: application/json' \
  -d '{"process":true}' http://127.0.0.1:9378/restart
sleep 20
curl -fsS -m 10 http://127.0.0.1:9378/health
```

The POST acknowledges the restart before it completes. Recheck health if the service is still coming up; verify `ok` and compare cgroup memory with the pre-restart reading. Then reopen the saved Shopify login and check the actual admin page, not just the login command’s exit status:

```sh
timeout 200 /opt/walter-core/bin/walter-browser -e chromium -s shopify login shopify
timeout 90 /opt/walter-core/bin/walter-browser -s shopify url
timeout 90 /opt/walter-core/bin/walter-browser -s shopify eval 'document.title'
```

If the CLI reports `no current tab`, run `timeout 90 /opt/walter-core/bin/walter-browser -s shopify new`, then navigate to the intended admin page and verify it renders.

## Distinguish admin recovery from embedded-app failure

If the admin works but an app does not, take a fresh screenshot with `walter-browser -s shopify shot FILE.png` and inspect the rendered app. To check whether a click opened a popup, inspect `curl -fsS -m 20 'http://127.0.0.1:9378/tab/popups?userId=shopify'` locally; do not log popup URLs, which may contain login parameters. A persistent Meta cookie dialog or TikTok storage error (`Access is denied`) after the admin recovers is not a reason to restart again. The restart restored Shopify Admin but did not fix either embedded app. Hand off authorization to Monsieur’s regular authenticated browser and mark the connection pending until the app shows it is connected.
