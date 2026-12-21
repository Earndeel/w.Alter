---
name: walter-integration-verification
description: Use when auditing Walter's effective module integration or verifying that a routed sub-agent really executes tools and persists its complete run trace.
---

# Verify Walter integration with live evidence

## Establish the live inventory

Run:

```bash
walter modules
walter status
walter check
walter matrix
```

Record command exit codes and the matrix's `observation_snapshot_at`. Inspect `available`, `bound`, and `in_use` separately for each harness/capability binding. Treat an old observation as historical evidence. A healthy module or passing structural check does not establish that a runtime actually uses it.

Read the relevant module contracts and existing architecture decisions before proposing changes. Distinguish implemented, connected, observed in use, and quality-tested capabilities in the report.

## Exercise the real execution path

Run the existing scenario from a neutral working directory:

```bash
cd /tmp
walter-scenario run e2e-minimal --json
```

Allow sufficient execution time: this scenario calls real tools and a routed model. Inspect the JSON's `ok`, `steps`, `assertions`, and `run_id`; do not infer success from process completion alone.

The scenario must exercise the real hook adapter and walter-core MCP path. A direct unit call or mocked gateway does not verify propagation of the caller's run context.

## Verify durable traces

Inspect the returned run:

```bash
walter-memory runs show <run_id>
```

Locate the routed child's task/session identifiers in the result and inspect its log:

```bash
walter-memory logs timeline walter-router/<task_id>
```

Confirm that:

- The routed task belongs to the caller's run and reaches a terminal status.
- The child session has the expected parent session.
- The trace contains the prompt, model/tool activity, tool results, and final answer.
- Tool execution used the requested Walter capability and the answer satisfies the scenario's substantive assertions.

A returned answer is insufficient evidence of successful persistence. During the 2026-10-27 implementation, a routed agent produced an answer while its trace writer failed.

## Diagnose failures at the interface boundary

- If `logs.event_key` raises `AttributeError: 'str' object has no attribute 'astimezone'`, normalize serialized event timestamps to timezone-aware `datetime` objects before handing events to the logs Writer. The observed fix was in `walter_memory/runs.py`; do not bypass the canonical writer.
- If the scenario records an empty answer despite successful execution, inspect the actual tool response shape. The observed response used `output`; the scenario previously read only `answer`, `raw`, or `text`.
- If run correlation fails through the MCP server, inspect the hook's process-context recording. The server's parent-process lookup is part of the real path and must be exercised by the scenario.
- If Router documentation tests report `Undocumented environment variable`, document newly introduced variables in its documentation registry and regenerate the reference through the module's documented interface. This occurred for `WALTER_RUN_TOOLS` and `WALTER_SESSION_ID`.

Back up affected files before fixes, run the relevant module tests, rerun the live scenario, and finish with `walter check`. For memory-service changes, also run `systemctl start memory-autopilot` and inspect its reported score. Report remaining failures explicitly; structural success and execution quality are separate findings.

## Verify a pinned Router level end to end

When a caller such as the development board must always use L3, verify the Router level rather than hard-coding today's model.

1. Inspect the current mapping with `walter-router dossier general`. Treat the L3 provider, model and reasoning variant as mutable configuration, not permanent constants.
2. Trace the level through the caller, engine session and gateway. A session opened with `level: L3` must preserve that override on subsequent calls even when preflight chooses a lower level. Ensure the execution budget is at least the L3 budget; the verified deployment used 60 steps and 35 minutes. Do not infer that pinning a model also pins the level or its budget.
3. Run the affected regression suites:
   ```sh
   cd /walter/cognition/router && walter-python -m pytest -q tests -p no:cacheprovider
   cd /walter/core && node --test interfaces/api/tests/api.test.mjs
   cd /walter/core && node --test engine/tests/plugins.test.mjs
   cd /walter/core && walter-python -m pytest -q engine/tests -p no:cacheprovider
   cd /walter/ops/devboard && walter-python -m pytest -q tests -p no:cacheprovider
   walter check
   ```
   Inspect individual failures, not just aggregate counts. If the Router documentation test reports stale generated references, regenerate with `cd /walter/cognition/router && ./bin/walter-router docs --write`, review the diff and rerun the suite. A test assuming every live preference is locked is invalid when the owner has deliberately unlocked preferences; preserve those settings and test lock behavior with controlled fixtures instead.
4. Before restarting services, check for active engine turns and running development-board resumptions. Once safe and authorized, deploy with:
   ```sh
   systemctl restart walter-llm dsh-web walter-devboard-web
   systemctl is-active walter-llm dsh-web walter-devboard-web walter-telegram walter-devboard-bus
   curl -fsS http://127.0.0.1:8894/health
   ```
5. Open an isolated test conversation through the engine's declared API with `level: L3`. Send a deliberately trivial message so preflight can select L1. Correlate that turn with its persisted gateway request and selection trace. The demonstrated successful trace contained `req.level: L1`, `req.pinned_level: L3`, and a selection event with `task: general/L3`. Confirm that the selected provider/model matches the current L3 mapping. Also test rejection of an invalid level; the observed error was `invalid_level`.
6. Report separately: tests passing, services healthy, and live routing proven. A successful response or an L3-labelled session alone does not prove the override survived preflight. Avoid claiming that a single-turn smoke test proves multi-turn persistence; cover subsequent turns separately.

For board tests that invoke the resume brief, isolate the real memory CLI. In `tests/test_actions.py`, an autouse fixture can use `monkeypatch.setattr(actions, "_cli", lambda *a, **k: None)`; individual tests should supply controlled responses when testing memory enrichment. Otherwise apparently local tests can query live logs and tasks.

## Trace degraded context preflight through Router decision failover

1. Read `/walter/cognition/context/README.md` and the relevant runbook. Run `systemctl status walter-context-preflight --no-pager` and `journalctl -u walter-context-preflight --since '-60min' --no-pager`. An active unit is not proof of healthy context injection: inspect recent `plan.decision.degraded` records in `$(walter instance path)/state/context/shadow/preflight-*.jsonl`. Use `walter-context-preflight --report` to check degradation counts. Record the UTC time of a representative failure without copying prompts or context payloads.
2. If the shadow error is `HTTP 502: no decision model answered`, correlate that UTC window with `$(walter instance path)/logs/walter-llm.jsonl`. Read a bounded tail (for example, `tail -n 10000 "$(walter instance path)/logs/walter-llm.jsonl"`) and filter on `at` and `task == "decision"`. The preflight error can truncate provider details; inspect the gateway attempts before attributing the failure to a provider, rate limit, or routing policy.
3. Scope source searches to `/walter/cognition/router/llm`, not `/`. In `llm/structured.py`, distinguish whole-request failover from split assignment, per-group fallback, and final required-question checks. The split path can return 502 even when another group answered if a required question failed. Compare `config/decision-needs.json` with the current registry from `walter decisions`. Use `llm/decision.py`'s planner to check both individual questions and the exact compiled group, with the same media constraints as the failing call. A fallback that can carry one question need not carry the group.
4. Reproduce offline with the mocked routes in `tests/test_native_whole.py` and `tests/test_gateway_structured.py`. Preserve the live question mix and required/optional flags, simulate the observed route failure, and assert the HTTP status, required answers, and recorded attempts. From `/walter/cognition/router`, first run `/walter/ops/runtime/venv/bin/python -c 'import fastapi, pytest, httpx'`, then run `/walter/ops/runtime/venv/bin/python -m pytest -q tests/test_native_whole.py tests/test_gateway_structured.py`. On this VM, system Python and Router's `venv/bin/python` lacked FastAPI, while `llm/venv/bin/python` lacked pytest; do not mistake those import failures for regressions.
5. If a Router fix is warranted, inspect `git status` and back up only the files you will edit under `$(walter instance path)/backups/changes/`. After the regression tests pass and the change is deployed, verify a fresh, comparable preflight record and its matching gateway decision trace. Report live recovery only when those traces show the required decisions answered without degradation; neither an active unit nor a passing offline test is sufficient.

## Triage Router reference drift without dispatching a duplicate Guardian repair

1. In `/walter/cognition/router`, run `git status --short` and `venv/bin/python -m pytest -q -p no:cacheprovider tests/test_documentation.py`. Inspect `git diff -- docs/reference` before writing anything. The reference freshness test runs offline; a failure is not evidence of a database or provider fault.
2. Compare the checked-in outputs with a fresh render in memory: `venv/bin/python -c "import sys,difflib; sys.path.insert(0,'tests'); import conftest; from walter_router import documentation,paths; g=documentation.render(documentation.collect(True)); [print('\n'.join(difflib.unified_diff((paths.ROOT/'docs/reference'/n).read_text().splitlines(),g[n].splitlines(),fromfile=n,tofile=n+' (rendered)',n=1))) for n in ('CODE.md','catalog.json')]"`. Compare the changed symbols and source hashes with `git log -p -- llm/gateway.py` when the diff points there. A dirty generated file can still be stale relative to a newer source commit. If generated outputs contain uncommitted work, leave them intact: do not run `walter-router docs --write` or manually edit the outputs to turn the test green.
3. Inspect `guardian/checks.py`, `guardian/repair.py`, and `guardian/run.py`. Give the `docs` incident sole ownership while the docs check reports drift: in `checks.detect`, suppress only the failure with the exact node ID `tests/test_documentation.py::test_generated_reference_is_current_without_private_data_or_a_db_call` while `docs()` reports staleness. In `run.still_broken`, apply the same handoff to already-open `test_failure` incidents for that node ID, so they cannot retry independently. Keep the dirty-output deferral in `repair.regenerate_docs`. Do not skip the pytest test itself or suppress unrelated failures; the node must be eligible for reporting again when the docs check is clear.
4. Run `venv/bin/python -m pytest -q -p no:cacheprovider tests/test_guardian.py`. Cover detection and rechecks, including that unrelated test failures remain visible and that the reference node is not suppressed when docs are current. Run `timeout 900 walter-router-guardian check` to verify detection and `walter-router-guardian status` to inspect recorded incidents; a check does not prove an older persisted incident has been reconciled. To verify the legacy path directly while drift remains, run `venv/bin/python -c "import sys; sys.path.insert(0,'tests'); import conftest; from walter_router.guardian import run,checks; print(checks.docs()); print(run.still_broken(None, {'kind':'test_failure','subject':checks.REFERENCE_TEST}))"`. Expect a docs finding and `False` for the duplicate recheck. Report the raw freshness test as still failing if regeneration is deferred, and keep unrelated suite failures separate.

## Distinguer une alerte `model_calls` résiduelle d’une panne active

1. Depuis `cd /walter/cognition/memory`, lis `README.md`, le runbook et `walter_memory/health.py`, puis lance `walter instance config memory health.toml` pour vérifier les seuils de l’instance. Utilise `walter-python`, pas `venv/bin/python` : le module utilise le runtime partagé. Relève l’alerte exacte et les compteurs par processeur :

   ```bash
   walter-python - <<'PY'
   from walter_memory import health
   problems, metrics = health.check()
   print([p for p in problems if p.startswith('model_calls:')])
   print(metrics['model_calls_window'])
   PY
   ```

2. Date les appels dans `system.model_calls` via `walter_memory.db.connect()` :

   ```bash
   walter-python - <<'PY'
   from walter_memory import db
   with db.connect() as c:
       for row in c.execute('''
           SELECT processor, status, count(*) AS n,
                  min(at) AS first_at, max(at) AS last_at
           FROM system.model_calls
           WHERE at > now() - interval '30 minutes'
           GROUP BY processor, status ORDER BY processor, status
       '''):
           print(row)
   PY
   ```

   Adapte les 30 minutes à la fenêtre configurée. Recherche le nom exact du processeur avec `logs_search`, puis ouvre les événements voisins avec `logs_timeline` pour retrouver l’origine du lot. Un préfixe `pytest-` ne prouve pas qu’un test automatisé l’a produit : les sondes de cette session étaient des appels manuels. Ne parcours pas `/` avec `grep -r` : cela a expiré sans aider à attribuer les appels.

3. Contrôle séparément le processeur de production concerné, même s’il est sous le seuil d’alerte. Compare ses statuts récents à ceux du lot historique et, si nécessaire, rejoue un message fictif sur `POST http://127.0.0.1:8897/preflight` avec `runtime: replay-test`, un `session_id` dédié et un `turn_id` inédit. Vérifie la décision et les traces associées : une réponse HTTP réussie peut masquer un fallback. Ne lance pas l’action que le message simule.

4. Si les traces attribuent l’alerte à un lot terminé et que la route live fonctionne, ne change ni code ni seuils et ne supprime pas les lignes. Calcule l’échéance à partir du dernier appel du lot et de la fenêtre configurée, puis relance `health.check()` après cette échéance. L’expiration de la fenêtre ne suffit pas si les appels live échouent encore.

5. Relance `systemctl start memory-autopilot`, vérifie son code de sortie et consulte `journalctl -u memory-autopilot --since '-6min' --no-pager`. Vérifie que `/user/Lucas/logs/memory-autopilot/latest.json` provient bien de cette exécution, puis lis `score`, `status` et `checks.health.problems`. Dans le verdict Guardian, distingue une alerte historique expirée sans modification d’une panne live effectivement corrigée.

## Diagnose a degraded Context preflight before blaming Router

1. Start in `cd /walter/cognition/context`. Read `README.md` and the relevant runbook, then run `git status --short`, `systemctl status walter-context-preflight --no-pager`, `walter-context-preflight --report`, and `journalctl -u walter-context-preflight --since '-2h' --no-pager`. A healthy service can still emit degraded plans. Treat the report's timeout count as a symptom, not a diagnosis.
2. Compare degraded rows with normal rows in `$(walter instance path)/state/context/shadow/preflight-*.jsonl`. Print only timing and status metadata, not message text or full plans:

```sh
cd "$(walter instance path)/state/context/shadow" || exit 1
python3 - <<'PY'
import json
from pathlib import Path
for path in sorted(Path('.').glob('preflight-*.jsonl'))[-8:]:
    rows = []
    with path.open() as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            d = r.get('plan', {}).get('decision') or {}
            total, decision = r.get('plan_ms'), d.get('ms')
            if isinstance(total, (int, float)) and isinstance(decision, (int, float)):
                rows.append((total - decision, r.get('at'), total, decision,
                             bool(r.get('degraded') or d.get('degraded')),
                             str(r.get('previous'))))
    print(path.name, 'timed rows:', len(rows))
    for row in sorted(rows, key=lambda x: x[0], reverse=True)[:8]:
        print(row)  # residual, UTC time, total ms, decision ms, degraded, previous lookup
PY
```

3. When total time hugs the caller deadline but decision time is much shorter, inspect the work outside the decision in `walter_context/preflight/__main__.py` (`handle()`). Treat `plan_ms - decision.ms` as a residual, not a direct measurement of `subjects()`. Trace previous-exchange lookup, candidate-subject lookup, and deadline/packing logic before attributing it. Use `walter path memory` to locate Memory and inspect `walter_memory/views.py` (`subject_candidates`). Check `free -m` and `cat /proc/pressure/memory /proc/pressure/io`; current pressure is supporting evidence, not proof of historical causation.
4. If optional candidate lookup starves the decision, preserve caller-supplied candidates and use the existing `_bounded` helper around the implicit `subjects(d)` lookup. On timeout, retain the empty-candidates fallback and record that the lookup was late; let the decision proceed within the remaining caller budget. The verified cap here was `SUBJECTS_TIMEOUT_S = 1.5`. Do not increase the caller deadline to hide the issue, or assume that bounding the wait cancels the underlying work. Back up the touched files under `$(walter instance path)/backups/changes/` before editing; do not overwrite unrelated worktree changes.
5. In `tests/test_preflight.py`, inject a slow `subjects()` lookup and assert both timely return and a non-degraded decision. Use the `fake_llm` fixture and populate it with `_full(fake_llm[1])`: the empty fixture causes `ValueError: the decision returned no answers`, which does not exercise the intended failure. Set the test's short cap with `monkeypatch.setattr(cli, 'SUBJECTS_TIMEOUT_S', 0.3, raising=False)` so the old implementation fails on behavior rather than a missing constant. Verify red against the backed-up implementation and green with the fix, then run the full suite from `/walter/cognition/context`:

```sh
timeout 600 walter-python -m pytest -q -p no:cacheprovider tests/test_preflight.py -k 'slow_subjects or caller_waits'
timeout 600 walter-python -m pytest -q -p no:cacheprovider tests/
```

6. After the suite passes, restart the service and verify the live path, not just the working tree:

```sh
systemctl restart walter-context-preflight
systemctl is-active walter-context-preflight
curl -fsS --max-time 10 http://127.0.0.1:8897/health
walter deploy status | grep walter-context-preflight
```

Send three synthetic `POST http://127.0.0.1:8897/preflight` requests with `Content-Type: application/json`, `runtime: "dsh"`, distinct fresh `session_id` and `turn_id` values, a neutral `message`, and `answer_within_ms: 7000`. Check HTTP success, elapsed time, and that the returned `decision` is present and not degraded. Match the fresh rows in the shadow journal; old degraded rows may still appear in `--report`. Report the evidence in the guardian's requested JSON format.

## Diagnose Memory extraction quota holds without replaying the backlog

1. Start in `/walter/cognition/memory`. Read `README.md` and the relevant runbook, then run `git status --short` and `git log --since='6 hours ago' --oneline -- .`. Check for fixes already landed by another agent before editing. Compare `walter-memory health` with `journalctl -u walter-memory-catchup.service --since '-30 min' --no-pager`; look for the active reader, `stopped: pace`, and the reason a reader is held. A rolling health alert can outlive the failure burst.
2. Use `walter-python` and `walter_memory.db.connection()` for a read-only ledger check; `venv/bin/python` does not exist here. Run `walter-python -c 'from walter_memory.db import connection; q="""select date_trunc($$minute$$,at) as minute, provider, model, status, count(*) as n from system.model_calls where processor=$$l3.extract$$ and at > now()-interval $$30 minutes$$ group by 1,2,3,4 order by 1 desc"""; exec("with connection() as c:\n for row in c.execute(q): print(row)")'`. Inspect representative errors locally to separate timeouts and `TransportError` from `QuotaExhausted`. Do not treat HTTP 502 or `every route failed` alone as quota: it is a quota failure only when all reported attempts are limit refusals.
3. For an Antigravity quota refusal, run `walter-router subscriptions show google-ai-pro` and inspect both `meter` and `windows` for utilization and reset timestamps. A short window can be at 100% while the weekly meter is well below its cap. If a true exhaustion gets only a 15-minute hold, inspect `SUBSCRIPTIONS`, `_reset_of`, and `until_for` in `walter_memory/quota.py`: check both the `antigravity` → `google-ai-pro` mapping and whether reset lookup reads individual windows as well as the aggregate meter. Use the reported future reset of the exhausted window plus five minutes; preserve the 15-minute fallback when there is no usable reset. Do not hard-code the observed timestamp or force retries to test the hold.
4. Cover the nested exhausted-window case in `tests/test_assimilation.py`. Run `timeout 900 walter-python -m pytest -q tests/test_assimilation.py tests/test_extract2.py` without piping away the exit status. If unrelated tests fail, rerun those selectors on the unchanged baseline under the same runtime before calling them pre-existing; preserve unrelated working-tree edits. Read the live Router meter and check `quota.real_limit` and `quota.until_for` with a locally constructed `QuotaExhausted` error and current UTC time; this exercises hold calculation without making an extraction call.
5. If you changed worker code and the restart is authorized, restart `walter-memory-pipeline.service`, check `systemctl is-active walter-memory-pipeline.service`, and read `journalctl -u walter-memory-pipeline.service --since '-5 min' --no-pager`. Recheck `system.model_calls` over a fresh interval: report errors, total calls, and the last error timestamp in UTC. Distinguish zero errors with successful calls from zero traffic during a hold, and do not claim post-reset recovery until observed. Return the Guardian verdict in the requested JSON format.

## Isoler un timeout de Memory Autopilot

1. Lis `/walter/cognition/memory/README.md` et le runbook du module. Localise les rapports avec `L=$(walter instance path logs memory-autopilot)` et compare `latest.json` aux derniers `run-*.json`. Relève `summary`, `checks.walter_memory` et `checks.recall_probes` : des sondes groupées autour de 20 s et un `health` autour de 60 s signalent les plafonds du superviseur, pas la durée réelle des opérations. Compare aux derniers runs réussis pour repérer une marge déjà faible.
2. Reteste le rappel indépendamment du bilan global. Depuis `/walter/cognition/memory`, lance `walter-python -c 'import time; from walter_memory import client; t=time.monotonic(); r=client.call("recall", {"query":"Walter Router choix du modèle par tâche","budget":"low","max_tokens":1024}, caller="memory-autopilot", timeout=110); print(round(time.monotonic()-t,1),r.get("status"),r.get("code"),len(r.get("records") or []))'`. Garde le client officiel : il gère l’accès à la passerelle sans exposer le jeton. Si le rappel revient mais que `time timeout 90 /usr/local/bin/walter-memory health` expire encore, diagnostique `health` séparément.
3. Vérifie la pression avec `free -m` et `cat /proc/pressure/io`. Ne prends pas l’état Docker `healthy` pour une preuve de latence acceptable. Inspecte les attentes Postgres avec `docker exec walter-pg psql -U walter -d postgres -Atc 'select count(*), datname, state, wait_event_type, wait_event from pg_stat_activity group by 2,3,4,5 order by 1 desc'`. Ici, `postgres` est une base de maintenance, pas un rôle valide ; `-u postgres` côté Docker ne change pas cela. N’affiche pas l’environnement complet du conteneur pour chercher les identifiants.
4. Profile avant de modifier le code ou les délais. Depuis `/walter/cognition/memory`, exécute ce profilage local, hors du timer ; il n’affiche ni SQL ni paramètres :

```sh
time timeout 180 walter-python - <<'PY'
import sys, time
import psycopg
from walter_memory import health

original = psycopg.Cursor.execute

def timed(self, *args, **kwargs):
    caller = sys._getframe(1)
    start = time.monotonic()
    try:
        return original(self, *args, **kwargs)
    finally:
        elapsed = time.monotonic() - start
        if elapsed >= 1:
            print(f'{elapsed:.1f}s {caller.f_code.co_filename}:{caller.f_lineno} {caller.f_code.co_name}', flush=True)

psycopg.Cursor.execute = timed
health.check()
PY
```

Si `walter_memory/purge.py` domine, suis `verify()` → `ledger()` / `present()` et mesure les cardinalités avec `docker exec walter-pg psql -U walter -d walter -Atc 'select kind, count(*) from system.purge_ledger group by 1'`. Inspecte les index et commence par `EXPLAIN` sur les lectures lentes ; réserve `EXPLAIN ANALYZE` (qui exécute la requête) à une fenêtre adaptée avec un délai borné. Ne désactive pas la vérification de purge pour faire passer le contrôle.
5. Après toute correction, vérifie séparément que `walter-memory health` finit avec de la marge sous 60 s, puis qu’un nouveau rapport Autopilot, daté après la correction, montre le succès de `checks.walter_memory` et des trois sondes au délai normal. Un rappel manuel réussi ne suffit pas à déclarer le guardian réparé.

## Triage a Memory Autopilot health timeout

1. Start in `/walter/cognition/memory` and read `README.md` and the relevant runbook. Check the supervisor journal with `journalctl -u memory-autopilot --since '2 days ago' --no-pager`. Resolve its report directory from the code rather than guessing `/var/log`: `walter-python -c "import sys; sys.path.insert(0, 'ops'); import memory_autopilot as m; print(m.LOG_DIR)"`. Inspect `latest.json` and compare it with recent `run-*.json`; check the report timestamp before treating it as current. Compare `checks.walter_memory.ok` and `.ms` with the recall probe timings under `checks.recall_probes`. Keep raw recall snippets out of reports.
2. Read the current timeout values in `ops/memory_autopilot.py` (`grep -n 'timeout' ops/memory_autopilot.py`). Reproduce separately with `time timeout 300 walter-memory health; rc=$?; printf 'exit=%s\n' "$rc"`. Distinguish a timeout from a completed health report with `status: problems`; the latter may list unrelated queue or assimilation alerts. Do not assume those alerts explain the supervisor failure.
3. While reproducing, sample wait events without dumping query text: `docker exec walter-pg psql -U walter -d walter -At -c "SELECT pid, state, wait_event_type, wait_event, now()-query_start AS query_age FROM pg_stat_activity WHERE datname='walter' AND state<>'idle' AND pid<>pg_backend_pid() ORDER BY query_age DESC;"`. Use the live `walter-pg`, not `walter-memory-testpg`. On this VM, `-U postgres` fails because the role does not exist, and `POSTGRES_USER`/`POSTGRES_DB` were empty in the running container. Use `vmstat 2 4` to check host pressure, but profile the health checks and their SQL individually before attributing the delay to host load.
4. If profiling points to `purge.verify()`, inspect `verify()`, `ledger()`, and `present()` in `walter_memory/purge.py`. Check the actual schema and indexes with `docker exec walter-pg psql -U walter -d walter -c '\d core.events'` and `docker exec walter-pg psql -U walter -d walter -At -c "SELECT indexdef FROM pg_indexes WHERE schemaname='core' AND tablename='derived_items';"`. Compare plans and timings for the slow lookups before changing code or indexes. Preserve the check for purged targets reappearing; do not disable it or just raise the watchdog timeout. After a fix, require a fresh supervisor report showing health and recall within their configured budgets, and report any remaining health alerts separately.

## Trace a core `host:disk` alert to Memory period-version churn

1. Read `/walter/core/README.md` and `/walter/core/guardian/playbook.json`; inspect the current disk check with `grep -nE 'host:disk|MAX_DISK_PCT|MIN_AVAIL' /walter/core/guardian/check`. Run `df -h /`. If a recursive scan hits the tool timeout, run `sudo -n du -xh --max-depth=2 / 2>/dev/null | sort -h | tail -40` as a background job and retrieve its output. Use `-x` to stay on the affected filesystem. Compare with `journalctl --disk-usage` and `sudo -n docker system df`; don't delete backups or restart the Engine to clear a disk alert.
2. If PostgreSQL accounts for the growth, rank physical relations, including indexes and TOAST, without reading user content: `sudo -n docker exec walter-pg psql -U walter -d walter -Atc "SELECT n.nspname||'.'||c.relname, pg_size_pretty(pg_total_relation_size(c.oid)) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.relkind IN ('r','m') ORDER BY pg_total_relation_size(c.oid) DESC LIMIT 20"`. If `views.version` is implicated, sample recent `builder='periods@1'` rows. Use `lag(content::text) OVER (PARTITION BY view_key, depth ORDER BY version)` to compare successive payloads, and report only aggregate counts of identical payloads, reordered content, and substantive changes. Compute the lag before filtering to the observation window so the first new version can be compared with its predecessor. Run expensive payload comparisons on a bounded sample, not the entire history.
3. Inspect `periods.inputs()` in `/walter/cognition/memory/walter_memory/periods.py`. Repeatedly read the same period under the same privacy classes and compare input IDs, order, and digest without printing payloads. Check every query feeding the digest for timestamp ties: one extraction batch can give multiple items the same `valid_from`, and `ORDER BY at` alone leaves their relative order undefined. Preserve chronological order but add a stable unique tie-breaker (for derived items, `ORDER BY at, d.item_id`). Test that equal-timestamp inputs have a stable order and that marking an unchanged period stale doesn't produce a new version.
4. Back up the files and check for unrelated worktree edits before changing them. From `/walter/cognition/memory`, run `timeout 300 env PYTHONDONTWRITEBYTECODE=1 walter-python -m pytest -q -p no:cacheprovider tests/test_assimilation.py -k 'timestamp or stale_period'`. Confirm the new regression fails on the original implementation and passes on the fix, preferably in an isolated worktree and test database. Use the configured test fixtures, never the production DB. If the shared test PostgreSQL reports closed connections or unrelated failures, check for overlapping pytest runs and rerun serially or against an isolated test DB before interpreting the results. Capture pytest output and its exit status separately; a trailing `tail` or `grep` can report the wrong status. Run the broader suite with the same wrapper and `tests/test_assimilation.py tests/test_validity_2026_11_28.py tests/test_episodic.py tests/test_finances_query.py tests/test_purge_policy.py`.
5. When authorized to deploy, record UTC and pre-deploy version counts; restart only `walter-memory-pipeline` with `sudo -n systemctl restart walter-memory-pipeline` and verify `systemctl is-active walter-memory-pipeline`. Compare equal-duration windows after the pipeline catches up. Group fresh `periods@1` versions by `view_key, depth` and check repeat writes against predecessor content and new `core.derived_items` in the same window. Raw totals immediately after restart can reflect catch-up or real inputs, not recurring no-op churn. Re-run `df -h /` and the guardian check separately: stopping new writes does not shrink existing PostgreSQL relations. Treat retention or space reclamation as a separate operation; if observation was interrupted, report live effectiveness as unverified.

## Diagnose a Memory guardian timeout before changing its deadline

1. In `/walter/cognition/memory`, read `README.md`, the runbook, and `guardian/check`. Confirm the current deadline with `grep -n 'walter-memory.*health\|timeout=120' guardian/check`. Reproduce outside the guardian with `d=$(mktemp -d); time timeout 250 walter-memory health >"$d/health.json" 2>"$d/health.err"; rc=$?; printf 'exit=%s\n' "$rc"`. Health already emits JSON; `--json` is rejected. An exit of 1 with a complete `status: problems` report is not a timeout; GNU `timeout` normally returns 124 when the deadline expires. Do not use `| tail` and then read `$?` as the health exit status.
2. Trace the CLI handler into `walter_memory/health.py`. Time its component calls separately with `time.perf_counter()` and flush each timing so a slow later call doesn't hide earlier results. Use the installed `walter-python` wrapper, not a guessed module-local `venv/bin/python`. To isolate the purge check, run `cd /walter/cognition/memory && time timeout 250 walter-python -c 'from walter_memory.purge import verify; verify()'`.
3. If `purge.verify()` dominates, inspect `ledger()`, `present()`, and `_kept()` in `walter_memory/purge.py` with `grep -nE '^def (verify|ledger|present|_kept)\(' walter_memory/purge.py`. Time the ledger read and each query separately. Inspect the plan and indexes for the `core.derived_items.source_event_ids && ...` predicate. A sequential scan with a large UUID array can spend most of its time comparing arrays row by row. Benchmark a read-only set-based candidate: unnest the same filtered ledger UUIDs and the row's `source_event_ids`, then join for matches. Preserve the existing kept-ID filtering, projection, and one-result-per-row behavior. Compare the exact returned identity sets on the same database snapshot, not just counts, and record timings without printing IDs or ledger contents.
4. Before editing, run `git status --short -- walter_memory/purge.py tests/` and `ls tests | grep -i purge`. After a fix, run the relevant purge tests, then repeat the full health command under the guardian's actual deadline (`timeout 120 walter-memory health` if unchanged). Verify that it produces a complete report with time to spare and that the guardian consumes it. Report any remaining health findings separately; a faster check does not resolve them.

## Diagnose and verify a Liquid decision-pin 404 reported by Memory

1. Read `/walter/cognition/memory/README.md`, its runbook, and `walter_memory/health.py`. Query the actual call ledger using Memory's configured connection; do not inspect `.pgpass` or other credential files. Group recent calls by processor, provider, model, status, and error to distinguish a bad route from a provider-wide failure:

   ```sh
   cd /walter/cognition/memory
   walter-python - <<'PY'
   from walter_memory.db import connection
   with connection() as c:
       for row in c.execute("""
           SELECT processor, provider, model, status, left(error, 60) AS err,
                  count(*) AS calls, min(at) AS first_at, max(at) AS last_at
           FROM system.model_calls
           WHERE at > now() - interval '30 minutes'
             AND (processor = 'walter-context-preflight' OR provider = 'liquid'
                  OR model LIKE 'liquid%')
           GROUP BY 1, 2, 3, 4, 5 ORDER BY last_at DESC
       """):
           print(dict(row))
   PY
   ```

2. Inspect live resolution from `/walter/cognition/router`: run `walter-router decision-chain` (not `walter-router decision chain`) and `walter-router decision-needs`. Compare the `task='decision'` row in `models.preferences` (`pinned_provider`, `pinned_model_id`) with the current offer keys in `models.offers` and the latest applicable snapshot in `models.snapshots`. Read `_native_pin` in `serve/intent.py` and `tests/test_decision_native_pin.py`. A reseller delisting can remove the offer that supplied the API spelling and expose a fallback that emits a catalog ID as if it were a native model name.

3. Isolate native model-name resolution with a direct Router probe. Use only synthetic text because the request goes to the provider. A direct success proves the provider accepts the name, not that the gateway uses it:

   ```sh
   cd /walter/cognition/router
   walter-python - <<'PY'
   from walter_router.serve import intent
   from urllib.error import HTTPError
   state = {'text': 'The sky is blue.'}
   questions = {'q': {'type': 'noul', 'instructions': 'Is the sky described as blue?'}}
   for model in ('liquidai/d1-2-ultra', 'liquidai/d1.2-ultra'):
       try:
           print(model, intent._nace(model, {'model': model, 'state': state, 'questions': questions}, 20))
       except HTTPError as exc:
           print(model, exc.code, exc.read()[:200])
   PY
   ```

4. If the no-resale fallback is the cause, back up `serve/intent.py` and `tests/test_decision_native_pin.py` under `$(walter instance path)/backups/changes/` before editing. Fix the native-name conversion in the Liquid fallback rather than changing the stored preference, switching model versions, or blindly replacing all hyphens. Add a regression case in which the reseller offer is absent and the catalog pin `d1-2-ultra` resolves to `liquidai/d1.2-ultra`; preserve the existing resale behavior. Run the focused pin tests and rerun `walter-router decision-chain` to check the resolved chain.

5. Verify the running gateway separately. Inspect `_refresh_chain`, `_DECISION_CHAIN`, and `ROUTE_TTL` in `llm/gateway.py`. The observed TTL was 10 minutes, and a request after expiry can trigger background refresh while still using the previous chain. Do not rely on passive polling or an immediate successful response. After expiry, send a synthetic decision, allow refresh to finish, then send a decision with different synthetic input to avoid a memo hit. From `/walter/cognition/memory`, use:

   ```sh
   walter-python - <<'PY'
   from walter_memory import llm
   print(llm.decide(
       {'text': 'This sample mentions a blue notebook.'},
       {'q': {'type': 'noul', 'instructions': 'Does the sample mention a notebook?'}},
       processor='guardian-check', privacy_class='cloud_allowed',
       purpose='guardian memory repair check',
   ))
   PY
   ```

   Record the probe start time and rerun the ledger query with `at` bounded to times after it. Require a fresh `guardian-check` row with `model='liquidai/d1.2-ultra'` and `status='ok'`; a successful result from another model is only failover. Check fresh `walter-context-preflight` rows for recurrence of the malformed-ID 404. If there is no post-fix preflight traffic, report gateway proof and preflight recovery separately. Historical errors can remain in the health window after the route is fixed.

## Diagnose paid-media routing when a provider catalogue changes

1. Start in `/walter/cognition/router` (confirm with `walter path router`). Run `git status --short` and `venv/bin/python -m pytest -q -p no:cacheprovider tests/test_media_exec.py`. Read `serve/media_exec.py::choose_provider` and `analysis/select.py::{latest_snapshots,load_offers}`. Check configured provider IDs, catalogue membership, comparable prices at the requested resolution, and probe health separately. A configured adapter or green probe does not prove that the provider still lists the model.
2. Compare persisted snapshots with normalized offers before editing the parser or router. Run the following from the Router directory, replacing the model ID and search term for the incident. Use `PYTHONPATH=.` for standalone probes, especially scripts in `/tmp`. `db.connect()` returns rows keyed by column name; `models.snapshots` uses `snapshot_id` and `kind`, not `id` or `source`. Inspect only counts, not full raw payloads.

```sh
cd /walter/cognition/router
PYTHONPATH=. venv/bin/python - <<'PY'
import json
from walter_router.analysis import select as sel
from walter_router.store import db
model, term = 'seedance-2-5', 'seedance'
with db.connect() as c:
    c.execute('SET TRANSACTION READ ONLY')
    snaps = sel.latest_snapshots(c)
    print('selected snapshots:', snaps)
    print('selected providers:', sorted({o['provider'] for o in sel.load_offers(c, snaps).get(model, [])}))
    for r in c.execute("""SELECT s.snapshot_id, s.kind, s.fetched_at, s.row_count,
        (SELECT count(*) FROM models.offers o WHERE o.snapshot_id = s.snapshot_id AND o.model_id = %s) AS model_offers,
        s.raw FROM models.snapshots s WHERE s.kind = 'kie'
        ORDER BY s.fetched_at DESC LIMIT 4""", (model,)):
        raw = r['raw'] if isinstance(r['raw'], str) else json.dumps(r['raw'])
        print(r['snapshot_id'], r['kind'], r['fetched_at'], r['row_count'], r['model_offers'], raw.lower().count(term))
    print(list(c.execute("SELECT provider, ok FROM models.provider_status WHERE provider IN ('kie', 'kie-media', 'openrouter')")))
PY
```

3. If normalized offers disappeared, check whether the stored raw catalogue still contains the model. If the raw entries remain, inspect normalization and model mapping. If they are absent from an otherwise populated snapshot, check upstream without ingesting anything: inspect `research/prices/kie.py`, then run `PYTHONPATH=. timeout 100 venv/bin/python -c 'from walter_router.research.sources import SOURCES; d, _, _ = SOURCES["kie"](); rows = d["data"]; print(len(rows), sum("seedance" in (str(r.get("modelDescription") or "") + str(r.get("anchor") or "")).lower() for r in rows))'`. Treat a fetch error, missing snapshot, or obviously incomplete catalogue as unknown, not as a delisting. Absence from the pricing catalogue is evidence about catalogue membership, not proof that the generation API rejects the model.
4. Make ordering tests independent of live prices and health. In `tests/test_media_exec.py`, use the test connection's rollback transaction to seed snapshots, matching offers, and provider status so `latest_snapshots()` selects the fixtures. Cover a listed model with comparable prices, the existing health fallback, and a populated Kie catalogue that omits the model while OpenRouter lists it. Prove that the delisting regression fails against the old implementation, then passes with the fix. Compare against the baseline in an isolated checkout or worktree; do not overwrite a dirty source file with `git show HEAD:... > file`.
5. Run `venv/bin/python -m pytest -q -p no:cacheprovider tests`. Re-run unexpected failures against the baseline before attributing them to the patch. Verify the live order by calling `choose_provider` with the actual model, interface, resolution, and configured provider IDs inside a read-only DB transaction; do not submit a paid generation. Check the actual caller and its process lifetime before deciding whether any service needs a restart.
