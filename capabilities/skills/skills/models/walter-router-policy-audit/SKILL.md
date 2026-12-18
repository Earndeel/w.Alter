---
name: walter-router-policy-audit
description: Use when auditing Walter Router tier rules, quota-spent fallbacks, subscription economics, or specialist routes on Monsieur's VM.
---

## 1. Capture policy and live selections

Run from the Router checkout:

```sh
cd /walter/cognition/router
walter-router plans list
walter-router plans consumption
walter-router dossier general
for level in L1 L2 L3; do
  printf '\n== %s ==\n' "$level"
  walter-router pick general --level "$level"
done
```

Use `plans list`, not bare `plans`, which requires a subcommand. Record when you checked and distinguish the supplied index snapshot from later live reads. Use Monsieur's `tier_rules` as the policy baseline. Capture complete `pick` output before narrowing it: the selected model and provider are not the whole execution chain. Inspect the `execution` entries, especially `provider` and `access`. Keep stderr separate when parsing JSON.

## 2. Trace declared fallbacks into runtime execution

```sh
cd /walter/cognition/router
grep -nE 'when_quota_spent|^def ' analysis/knowledge.py analysis/select.py analysis/tiers.py
grep -rnE 'quota_switch|quota_spent|cost_source|KIE_MAX_PREMIUM|KIE_CODEX_MODELS' --include='*.py' serve analysis
```

Read `analysis/knowledge.py` for the declared levels and replans, `analysis/select.py` and `analysis/tiers.py` for candidate construction and eligibility, and `serve/routes.py` and `serve/execution.py` for the actual quota switch and route ordering. Evaluate each tier both normally and with its subscription spent, without forcing a live quota change. Verify that its `when_quota_spent` model and ordinary `fallback` have a usable route in the relevant state; a catalog offer alone does not establish executability. Check score ordering (`L1 < L2 < L3` where required), provider separation, and any marginal-gain or cost rules using comparable benchmark variants from the same snapshot. Use `general_points` to investigate the points behind the tier calculation, not to override the tier rules.

## 3. Check quota telemetry and the cost basis

Use the checkout's Python environment and Router DB connector. Inspect schema before projecting columns: `models.latest_subscription_costs` did not expose `route_provider`, and `models.subscription_usage` uses `read_at`, not `at`.

```sh
cd /walter/cognition/router
venv/bin/python - <<'PY'
from walter_router.store import db

with db.connect() as c:
    for table in ('latest_subscription_costs', 'subscription_usage'):
        cols = c.execute('''
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'models' AND table_name = %s
            ORDER BY ordinal_position
        ''', (table,)).fetchall()
        print(table, [r['column_name'] for r in cols])
    for r in c.execute('''
        SELECT sub_id, window_name, source, estimated, count(*) AS n,
               min(read_at) AS first_read, max(read_at) AS last_read,
               max(used_percent) AS peak_used_percent
        FROM models.subscription_usage
        WHERE read_at > now() - interval '8 days'
        GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4
    '''):
        print(dict(r))
PY
```

The eight-day summary checks freshness and coverage; its peak is not current usage. Check the latest reading and `resets_at` for the window the runtime actually tests. Keep calibration and estimated readings separate from observed usage. Inspect the cost view's `detail.models` if present, and trace a quoted `pace` price through `serve/execution.py` before comparing it with a full-quota estimate or a metered fallback. Don't assume the nominal subscription price describes the cost after the switch.

## 4. Verify offers and specialist routes

Use `walter_router.analysis.select.latest_snapshots(c)` with `load_offers(c, snaps)` to inspect candidate offers from one snapshot, then cross-check them against the runtime route list or eligibility code. For a specialist, run `walter-router pick <task>` (for example, `decision_vision`, `tts`, `document`, or `engineering`) and verify task compatibility as well as route availability. If a task's consumer is unclear, search the Router checkout and then relevant repositories under `/walter`; don't search `/` recursively, which was interrupted before producing useful evidence.

Report each issue with the declared policy, observed selection and route, affected quota state, and the specific rule or cost consequence. Label inferred behavior separately from verified runtime behavior. Keep the audit read-only unless changes are explicitly authorized.

## Attribute OpenAI Plus / Codex quota drain after a reset or over 24 hours

1. Freeze one UTC interval before collecting evidence. For a rolling audit, take `end` once and use `[end - 24h, end)` for every query. For a since-reset audit, find the actual reset in meter history: compare consecutive readings for the same account and window and look for a drop in `used_percent` corroborated by a new `resets_at`. The live `resets_at` is the **next** reset, not the start of the audit. Convert timestamps to `Asia/Bangkok` only for presentation.
2. Run `walter-router subscriptions show openai-plus` for the authenticated gauge and `walter-router plans consumption --since YYYY-MM-DD` for an initial inventory. Use the database for exact timestamps. If the desktop exec fails before running the command with `No such file or directory`, retry with workdir `/tmp`, shell `/bin/bash`, and `login=false`. Use the Router venv and a read-only transaction for database work:
   ```bash
   cd "$(walter path router)" && venv/bin/python - <<'PY'
   from walter_router.store import db
   with db.connect() as c:
       c.execute('set transaction read only')
       for row in c.execute("""select table_schema, table_name
           from information_schema.columns
           where column_name in ('read_at','used_percent','resets_at')
           group by 1,2 having count(distinct column_name)=3"""):
           print(row)
   PY
   ```
   On the meter table, select readings for the OpenAI Plus weekly window, ordered by `read_at`, plus the last reading at or before the start. Report the timestamps of the actual samples and whether the baseline is approximate. Do not subtract readings across different reset windows. Express the difference in percentage points, not tokens.
3. In the same read-only connection, query `system.model_calls` with `at >= %s AND at < %s` and `provider = 'codex'`; restrict to the audited subscription wherever account or route metadata permits. Group by `processor, purpose, model, status`; count calls and sum `input_tokens`, `cached_tokens`, and `output_tokens` separately. Rank successful workloads separately from errors and retries. Check for tightly clustered auth failures when investigating a spike; a retry burst is not evidence that each attempt consumed quota. Verify that cached tokens are a subset of input for the telemetry source before calculating `input - cached + output`, and label that number as an observed volume proxy, not OpenAI's quota formula.
4. Check interactive Codex separately in `/root/.codex/sessions/` and `/root/.codex/archived_sessions/`. Inspect JSONL `token_count` events by timestamp, including the current audit thread. Difference cumulative `total_token_usage` within each session using its pre-window baseline; do not sum successive cumulative snapshots or count a duplicated rollout twice. Split cached input from uncached input and output. Align this timeline with the gauge and Router calls. Do not double-count calls with overlapping telemetry, or treat an absence of VM session events as proof that no other client used the account.
5. If `memory.understanding` dominates, rank successful calls by observed token volume. To explain a costly revision, inspect `system.model_calls` and `processing.decisions`: use the same `processor` and a candidate `decided_at` between `m.at` and `m.at + interval '1 second'`, then check match uniqueness and recover `input_key` and `refs`. Do not claim a match based on proximity alone if candidates are ambiguous. Inspect the saved version and its predecessor in `views.version`; compare evidence references, retained points, open questions, and `source_refs->'points'` entries marked `new` or `revised`. Check `/walter/cognition/memory/walter_memory/understanding.py` for how prior versions and evidence enter the prompt. Report the volume read versus the actual change delivered, using aggregate counts where possible.
6. Report the measured gauge movement, the ranked observed workloads, and any gaps in visibility separately. A meter rise during background processing with no local interactive activity supports identifying a principal observed consumer; it does not prove exclusivity or assign an exact share of quota points.

## Verify an exact provider route for agent use before and after rollout

1. Separate catalog price, configured route, and observed capability. On Monsieur's VM, inspect `/user/Lucas/config/llm/gateway.json` for the model and provider, then query the local catalog:
   ```bash
   Q(){ docker exec walter-pg psql -U walter -d walter -P pager=off -c "$1"; }
   Q "select distinct on (o.provider,o.offer_key) o.provider,o.offer_key,o.model_id,o.interface,o.access,o.price_in_1m,o.price_out_1m,s.fetched_at from models.offers o join models.snapshots s using(snapshot_id) where o.model_id ilike '%neon%' or o.offer_key ilike '%neon%' order by o.provider,o.offer_key,s.fetched_at desc nulls last,o.snapshot_id desc;"
   ```
   Replace the search term for other models. Treat these as last-seen offers: a global latest snapshot can miss provider entries, and a stale offer does not establish current availability. Inspect `o.pricing` when the normalized per-million columns do not tell the whole story.
2. Run `walter-llm test-budget` before a paid probe. Pass JSON on stdin: on this VM, `walter-llm call --help` tried to parse stdin and returned `JSONDecodeError`. Consult `/walter/cognition/router/llm/README.md` and the `exact_call` implementation in `llm/gateway.py` for the current request and response shapes. For example, create `t1.json` with:
   ```json
   {"route":{"provider":"kie","model":"gemini-4-neon","reasoning":"low"},"timeout":90,"messages":[{"role":"user","content":"What time is it in Tokyo? Use get_time and report its result."}],"tools":[{"type":"function","function":{"name":"get_time","description":"Return the time in a timezone","parameters":{"type":"object","properties":{"timezone":{"type":"string"}},"required":["timezone"]}}}]}
   ```
   ```bash
   WALTER_RUN_CHANNEL=test /walter/cognition/router/llm/venv/bin/python3 /walter/cognition/router/llm/gateway.py call < t1.json > r1.json
   ```
   Require a real `tool_calls` entry with the expected function and usable arguments, not prose claiming to have called a tool. Build `t2.json` from the same request: append the returned assistant message with its original tool call, then a `role: tool` message with the matching `tool_call_id` and a controlled result such as `{"time":"13:47 JST"}` encoded as a string in `content`. Run the same command with `t2.json` and require a final answer that uses the result. Repeat with the intended provider and reasoning setting; success on Kie does not establish success on Antigravity. Test images, structured output and streaming separately if the route needs them.
3. Change production only with Monsieur's approval. For the already-installed Antigravity transport, the switch is `antigravity_subscription.transport` in `/user/Lucas/config/llm/gateway.json`; `oauth` activates the direct transport. Save a dated backup, check the live file has not changed since the backup, validate the edited JSON and replace it atomically. Review `git -C /walter/cognition/router status --short` and coordinate any overlapping gateway changes or restart with the other session; a restart loads its working-tree changes too. Before restarting, check recent interactive traffic:
   ```bash
   docker exec walter-pg psql -U walter -d walter -Atc "select count(*) from models.exec_log where at > now()-interval '90 seconds' and role in ('agent:engine','agent:devboard');"
   ```
   If nonzero, recheck after 30 seconds rather than restarting immediately. A zero count is a quiet-window signal, not proof that no calls are in flight. Once coordinated:
   ```bash
   systemctl restart walter-llm && systemctl is-active walter-llm
   curl -fsS --max-time 20 http://127.0.0.1:8894/health
   journalctl -u walter-llm --since '2 minutes ago' --no-pager
   ```
4. Prove live behavior separately from the local CLI probe and from `/health`. Use the authenticated loopback HTTP service with an authorized test identity and its supported exact-route selector (inspect `grep -n 'exact:' /walter/cognition/router/llm/gateway.py`; use `vault-lookup` for credential injection without printing secrets). Repeat both tool turns and, if needed, streaming. Check provider/model and outcome against the response and available telemetry:
   ```bash
   Q "select at,role,task,provider,model,ok,skipped,seconds from models.exec_log where at > now()-interval '10 minutes' and provider in ('antigravity','kie') order by at desc limit 20;"
   ```
   Do not count an empty log as a successful production test or a Kie fallback as proof that Antigravity worked. If the rollout breaks service or the route fails validation, coordinate restoration of the backed-up config and recheck health after restarting. Record the verified capabilities and rollback path in `docs/ANTIGRAVITY-SUBSCRIPTION.md` and `llm/README.md` for Antigravity changes.
