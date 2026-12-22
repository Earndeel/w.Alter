---
name: model-router-intelligence-loop
description: "Build and operate an auto-updating model-router intelligence system for W.Alter: benchmark research, DesignArena/API ingestion, X/Reddit signal collection, free-offer scanning, test harnesses, decision scoring, and safe integration proposals. See references/designarena-and-research-ingestion.md for the no-paid-tests enrichment workflow and references/designarena-code-preference-vs-price.md for the Design Arena category/view segmentation pitfall."
triggers:
  - model router recommendations
  - keep router up to date
  - compare models by task
  - benchmark and pricing watch
  - free model credits or provider offers
  - X Reddit model intelligence
  - routing matrix by usage
---

# Model Router Intelligence Loop

> Reference: `references/composite-loop-aa-designarena-social-2026-06.md` captures the current composite-loop contract: manual-only execution; Artificial Analysis as primary cost/intelligence source; Design Arena as segmented specialized signal; X/Reddit as sourced community evidence only.

Use this skill when Monsieur asks to keep W.Alter's model routing current, choose models per task, monitor model offers/free credits, or build recurring research/test/integration loops for LLM providers.

## Core principle

Do **not** treat model choice as a static benchmark table. Maintain a living router decision system that combines:

- authoritative benchmarks,
- value-density metrics such as Artificial Analysis `Cost per Intelligence Index Task`,
- real provider pricing and availability,
- real task-level tests,
- latency/context/tool-use constraints,
- qualitative community/provider signals,
- safe config integration with dry-runs.

For AA-driven W.Alter/Hermes routing, `Cost per Intelligence Index Task` is mandatory: raw Intelligence Index and token price alone are insufficient for route economics. See `references/aa-cost-per-intelligence-task-2026-06.md`; reusable scraper: `scripts/scrape_aa_cost_per_task.py`.

Router changes should be proposed as a staged diff by default. Do not modify production router configuration automatically unless Monsieur explicitly approves or a prior policy marks the change as auto-safe.

### Architecture before automation

Do **not** create recurring cronjobs before the loop architecture is explicit. For this class of system, first produce:

1. project summary and goals;
2. loop definitions with inputs/outputs;
3. shared data schema/contracts between loops;
4. dry-run plan and budget guardrails;
5. dry-run execution with real sample output;
6. only then recurring jobs or router integration.

If Monsieur says the loops are unclear, stop automation work and formalize the system before adding more scheduled jobs. Oui, même si the cron button is sitting there looking innocent.

## Recommended loop architecture

Run the system as four integrated loops. Each loop should produce structured output that downstream loops can consume.

### 1. Signal Collector

Frequency: daily or every 2-3 days.

Collect:

1. **Benchmarks**
   - Artificial Analysis: Intelligence Index, Coding Index, Agentic/tool-use, long-context, speed, cost per task, input/output/blended price.
   - Design Arena: Elo/rank for frontend, visual design, coding UI output.
   - Aider, SWE-bench, Terminal-Bench, LiveCodeBench, GPQA, HLE, MMLU-Pro, long-context evaluations when available.
2. **Provider catalogs**
   - OpenRouter model catalog.
   - Direct provider docs and announcements.
   - Input/output/cache pricing, context window, rate limits, region limits, moderation constraints, API compatibility.
3. **Community signal**
   - X/Twitter: launch threads, engineer benchmarks, provider announcements, complaints, hidden pricing changes.
   - Reddit: especially r/LocalLLaMA, r/ClaudeAI, r/OpenAI, r/MachineLearning, r/LocalLLM, r/ArtificialInteligence, provider-specific communities.
   - Distinguish hype from verified hands-on results. Require links, screenshots, reproducible prompts, or multiple independent mentions before promoting a model.
4. **Offers and free capacity**
   - Free credits, trial tokens, temporary free routes, beta access, limited-time launch offers, free OpenRouter routes, provider hackathon credits.
   - Record expiry, quota, eligibility, account requirements, payment-card requirements, and whether usage risks surprise billing.

Output schema should include: `model_id`, `provider`, `source`, `signal_type`, `task_relevance`, `price`, `context`, `latency`, `quality_claim`, `confidence`, `expiry`, `risk_notes`, `url`.

### 2. Test Harness

Frequency: 2x/week or triggered when a promising model/offer appears.

Test candidates per task class:

- `chat_general`
- `reasoning_deep`
- `coding_backend`
- `frontend_design`
- `extraction_json`
- `long_context`
- `agent_tool_calling`
- `cheap_background`
- `multimodal_image_video` when relevant

Use a small stable benchmark set owned by W.Alter: 3-5 prompts per task class, expected-output rubrics, JSON validity checks, latency measurement, token accounting, and cost estimation.

Cost guardrails:

- Prefer free routes, free credits, and promotional offers.
- If account balance/credits are uncertain, suspend paid execution tests and continue metadata/benchmark/community ingestion only.
- **Do the research immediately after suspension.** When Monsieur says to suspend tests but continue filling the DB, do not stop at schema/plumbing or token benchmark ingestion; run the non-paid research pass in the same turn: web search, Design Arena/API scraping, provider catalogs, X/Reddit/community queries, then persist evidence rows with source URLs. Treat "tests suspended" as a branch, not a pause.
- Do not run paid tests above a small explicit budget without approval.
- If credentials/endpoints are missing, credits are exhausted, or the provider returns billing/credit errors, emit a proposed test matrix instead of fabricating results.

### 3. Decision Engine

Frequency: after test harness, usually 2x/week.

Score each model per task using weighted dimensions:

- quality/benchmark fit,
- real test performance,
- cost per task using expected input/output ratios,
- speed and throughput,
- context window,
- structured output reliability,
- tool-calling/agent reliability,
- provider reliability/rate limits,
- availability and offer/free-credit status,
- community risk signals.

Recommended output:

- `promote`: models worth moving up in the router.
- `demote`: models losing value or reliability.
- `test_more`: promising but insufficient evidence.
- `avoid`: risky, unavailable, misleading pricing, bad reports.
- `free_credit_actions`: offers Monsieur could exploit safely.
- `router_matrix`: best/default/fallback/cheap model per task.

Always explain tradeoffs in cost-benefit terms. Monsieur prefers pragmatic percentage impact over micro-optimizing crumbs.

### 4. Integration Proposal

Frequency: after decision engine.

Prepare a staged proposal, not an unapproved production edit:

1. Identify the active Hermes/W.Alter router config and current routes.
2. Produce a pseudo-diff or patch candidate.
3. Include rollback notes.
4. Mark each change with one of:
   - `APPROVAL_REQUIRED`
   - `AUTO_SAFE_CANDIDATE`
   - `DO_NOT_APPLY`
5. Only auto-apply if explicitly allowed, free/no billing risk, tested, reversible, and no secret/provider change is involved.

## Model Value, Benchmarks, and Provider Authenticity Branches

This umbrella absorbs the former `llm-model-value-analysis`, `public-model-benchmark-checks`, and `llm-provider-fingerprinting` skills. They are all branches of the same class-level activity: deciding whether a model/provider route is worth using in the router.

### Value analysis
- Combine benchmark quality, real usage cost, speed, context window, and workload-specific input/output ratios.
- Report cost per useful task, not only token price or leaderboard rank.

### Public benchmark checks
- Use quick public-source verification for single-model questions, then promote durable findings into the router evidence schema.
- Label source freshness and benchmark category; do not mix generic intelligence, coding, agentic, long-context, and design/UI signals.

### Provider fingerprinting
- Before routing a suspicious reseller, verify endpoint anatomy, response IDs, model listing, tool-use format, and behavioral fingerprints.
- Treat provider route authenticity as a router dimension: a good underlying model through a contaminated proxy may still be a bad route.
- Keep detailed fingerprints in `references/` and summarize only the decision-relevant evidence in router outputs.

## Source handling pitfalls

- Do not create cronjobs first. Define loops, schemas, contracts, dry-run tests, and integration gates before scheduling recurring automation.
- Use the existing PostgreSQL instance for persistent model-router intelligence; prefer a dedicated `model_router` schema over a new PG server.
- Treat community information qualitatively: record field reports, recurring claims, reported strengths/failures, reliability notes, pricing complaints, migration signals, hype/controversy, evidence quality, and source reputation. Do not collapse it into a naked `community_score`.
- For every candidate endpoint, test actual hosted behavior before routing: JSON/content shape, tool/format compliance, latency, usage/cost accounting, and null/empty content failure modes.
- Maintain endpoint-specific decisions. A model can benchmark well but fail through one provider route.
- Promotional free access is valuable but volatile. Always capture expiry and billing risk.
- Do not silently substitute model IDs. Load `model-id-lookup` before using exact model IDs.
- Do not recommend a paid provider change without price verification.
- Do not equate open-weight quality with hosted-route quality; providers can differ in quantization, context, throughput, and system prompt behavior.
- Do not update the router based only on launch hype. Require either benchmark evidence, community convergence, or W.Alter test results.

## Useful companion skills

- `model-benchmark-comparison` for benchmark normalization.
- `free-model-offer-watchdog` for offers/free-tier monitoring.
- `x-research-pipeline` for X/Twitter collection.
- `universal-web-extraction-router` for structured web research and known-URL extraction.
- `model-id-lookup` before exact model usage.
- `hermes-agent` for Hermes cron/config mechanics. Treat Hermes docs as source of truth when configuring jobs.

## Design Arena / protected benchmark ingestion

- **No-auth REST contract (Aug 2026):** Design Arena serves plain REST
  endpoints — `POST /api/leaderboard` (Elo per category, needs
  `variationName:"public"`), `GET /api/registry` (full model catalog, ~460
  models). Full endpoint list, valid arena/category keys, response shapes,
  the transient-400 rate-limit quirk, and the DA↔AA slug join recipe
  (dots→hyphens + tier-suffix stripping): `references/designarena-api.md`.
- For Design Arena and other benchmark sources with Cloudflare/anti-bot behavior, do not stop at direct HTTP `403`; escalate through the browsing hierarchy: cheap HTTP → Scrapling if available → Camoufox Max.
- For Design Arena's `https://www.designarena.ai/api/leaderboard/judge-scores`, Camoufox may return the JSON successfully even when Python/urllib is blocked. After navigation, extract content through `/tab/evaluate` with `document.body.innerText`; `/tab/navigate` can succeed without returning text.
- During analysis, report corpus coverage/freshness and source-specific rankings first. If `model_router.router_scores` is empty, explicitly say the router has not produced final decisions yet; analyze upstream benchmarks/pricing/evidence only.
- **Never generalize “Design Arena” across category/view combinations.** Always segment by `category` and `view` before ranking: e.g. `design_quality` + `judge_score_*` is not the same signal as `Code → Preference vs Price`. If Monsieur references a specific Design Arena UI view, verify that the local DB contains that exact category/view; if not, say the DB is incomplete for that view and fetch/ingest that view before analyzing.
- For Code routing, `Preference vs Price` is a separate value signal and can contradict raw judge-score/design-quality rankings. Report both only if clearly labeled; otherwise analyze the requested view alone.

## Router scoring: per-tier normalization (do not global-score)

Ranking every model on one global score is wrong: a $2.3 model crushes a
$0.03 model on raw quality dimensions, so the expensive model wins every
task type. The correct router shape (implemented in
`aa-pareto-model-optimizer/scripts/router.py`, daily cron artifact
`~/.hermes/cache/aa-pareto/router_matrix.json` + `.csv`):

- Resolve need → task type by keyword triggers (13 types: agentic, coding,
  frontend, 3d, dataviz, gamedev, extraction, reasoning, compression,
  tool_calling, slides, logo_graphic, agent_build).
- Rank models **inside cost tiers** (budget ≤$0.05/task, standard
  $0.05–0.20, premium >$0.20) with min-max normalization computed per tier.
- Normalize cost in **log space** so outliers do not flatten the cost
  dimension; the design dimension comes from Design Arena Elo mapped to the
  task's design categories (not from AA indexes).
- Tiered AA slugs (`gpt-5-6-luna-high`) inherit the base model's DA profile.

This matrix is the cron-fresh decision surface; the PG `walter_router`
`router_scores` table may lag it (it sat empty since Jul 2026) — trust
`generated_at`, not the table. The legacy PG task_types had
`weight_design_arena = 0.0` everywhere; the fresh router.py carries real
design weights.

## References

- `references/absorbed-source-routing.md` — mandatory routing to exact source procedures when consolidated guidance lacks operational detail.

- `references/session-2026-06-router-loop.md` — conversation-derived architecture and initial loop design.
- `references/designarena-camoufox-router-ingestion-2026-06.md` — session-tested Design Arena ingestion fallback via Camoufox and analysis caveats.

## Analyser un cycle déterministe avec corrections limitées aux alias

Quand la collecte et le calcul sont déjà terminés et que seules les corrections de noms sont autorisées :

1. Lire l’état avec les chemins absolus :
   ```bash
   /walter/cognition/router/bin/walter-router review
   /walter/cognition/router/bin/walter-router health
   /walter/cognition/router/bin/walter-router alias-list
   ```
   Le binaire peut être absent du PATH. Juger le succès d’après le code de sortie et le contenu : une enveloppe d’outil marquée « error » peut contenir une commande réussie avec `exit_code: 0`.
2. Lire `/walter/cognition/router/docs/TIERS.md`, `/walter/cognition/router/config/knowledge.json` et `/walter/cognition/router/walter_router/aliases.json`. Examiner au besoin une tâche avec `/walter/cognition/router/bin/walter-router dossier <tâche>`.
3. Vérifier chaque rapprochement sur une source officielle accessible. Exiger la même génération, variante et modalité ; une ressemblance de nom ne suffit pas. Une recherche vide ou un échec d’extraction ne prouve aucune équivalence. Si le backend indique qu’il ne prend pas en charge l’extraction, ne pas répéter cette opération ; utiliser une méthode de lecture autorisée ou laisser le candidat non résolu.
4. Consulter la syntaxe avant toute correction :
   ```bash
   /walter/cognition/router/bin/walter-router alias-add --help
   ```
   Ajouter seulement les équivalences étayées :
   ```bash
   /walter/cognition/router/bin/walter-router alias-add <clé-source> <model_id-canonique> --reason '<preuve de même identité et URL officielle>'
   ```
5. Relire `alias-list` pour confirmer la paire enregistrée. Cette vérification confirme l’écriture, pas l’identité des modèles.
6. Respecter strictement le périmètre de mutation : ne pas modifier directement la base, la configuration ou les fichiers du projet, ni lancer une collecte ou un recalcul. Sans autorisation distincte de produire un fichier de rapport, rendre l’analyse dans la réponse. Distinguer les constats du cycle, les alias effectivement corrigés et les candidats encore incertains.

## Audit model identity and offer lifecycle across the 48 h cycle

When a model is absent, renamed, newly paid, or no longer offered, trace it through collection, parsing, canonical identity, executable access, and the research agent's input before changing aliases.

1. Inspect the live provider catalogue alongside stored snapshots. For OpenRouter, query both catalogue variants; do not infer absence from the default response alone:

```sh
curl -fsS --max-time 30 https://openrouter.ai/api/v1/models -o /tmp/walter-openrouter-default.json
curl -fsS --max-time 30 'https://openrouter.ai/api/v1/models?output_modalities=all' -o /tmp/walter-openrouter-all.json
/walter/cognition/router/venv/bin/python -I - <<'PY'
import json
for path in ['/tmp/walter-openrouter-default.json', '/tmp/walter-openrouter-all.json']:
    with open(path) as f:
        models = json.load(f)['data']
    print(path, 'count', len(models))
    for m in models:
        if 'elephant' in m['id'].lower() or m['id'].startswith('liquid/d1'):
            print(m['id'], m.get('name'), m.get('pricing'), m.get('architecture'), m.get('description'))
PY
```

Adapt the model filter to the incident. Record retrieval time and exact IDs. Treat prices and availability as time-dependent evidence.

2. Inspect database schema before querying guessed columns. Use the router's connection helper rather than reconstructing credentials:

```sh
/walter/cognition/router/venv/bin/python -I - <<'PY'
import sys
sys.path.insert(0, '/walter/cognition/router')
from store.db import connect
with connect() as c:
    rows = c.execute("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'models' ORDER BY table_name, ordinal_position").fetchall()
    for row in rows:
        print(dict(row))
PY
```

The connection returns mapping rows; numeric indexing caused `KeyError: 0`. `models.endpoints` did not have the guessed `provider` column. Follow the discovered schema to compare `snapshots`, `offers`, `canonical`, scores, and endpoints. Presence in raw snapshots does not establish an ingested or routable offer.

3. Read `/walter/cognition/router/analysis/parse.py`, `/walter/cognition/router/analysis/ingest.py`, `/walter/cognition/router/analysis/identity.py`, and `/walter/cognition/router/analysis/aliases_admin.py`. Inspect filtering before blaming identity matching. In this session, the parser discarded IDs containing `:free`; the research agent therefore could not investigate those offers through its normal input. Normalization also produced `elephant-1` and `d1-1`, which does not by itself establish correspondence to benchmark names.

4. Inspect `/walter/cognition/router/bin/walter-router-cycle`, `/walter/cognition/router/research/agent/prompt.md`, and `/walter/cognition/router/research/agent/review.py`. Verify the actual model and actions from the latest run under `/root/.hermes/logs/walter-router/`; do not assume the configured L1 executed successfully. The observed cycle collected and analyzed data, ran a research agent capable of evidence-backed aliases, then analyzed again. Agent availability does not prove that missing offers reached its input.

5. Separate identity from offer lifecycle. Establish model equivalence with provider descriptions and supporting web evidence; check `walter-router alias-add --help` before applying a justified alias. Independently compare successive complete snapshots for removed IDs, replacement IDs, prices, modalities, and access. An alias alone does not retire an obsolete free endpoint or activate its paid replacement. Verify each resulting database and routing state before claiming resolution. Do not promise that the next refresh will fix a case without checking collection, parsing, and identity prerequisites.

## Smoke-test the merged Router advisor after a cycle change

1. Work in `/walter/cognition/router`. Inspect `analysis/advisor.py` and the cycle script before editing. The 48-hour cycle uses the advisor after subscription research; do not revive the retired standalone analyst. Keep deterministic collection and scoring separate from advisory judgment. Let the advisor check sources and candidate name links on cycle runs; apply links through the Router's validated add path. Send routing proposals through Telegram approval, not direct route mutations. Preserve proposal identity across runs so a refused action stays refused.
2. Bound the brief: set its conclusion deadline at `start + budget * 0.75`, include `MAX_CHECKS`, and tell the advisor to use the supplied cycle context rather than reread the code. Use `time.time() if start is None else start` so an explicit `start=0` works in tests. Do not rely on the Engine's conclusion reminder: it can arrive after a short delegation's hard cutoff. A committed Engine change is not live until `walter-engine` is restarted with approval.
3. Regenerate the reference and run the suite: `cd /walter/cognition/router && ./bin/walter-router docs --write && timeout 900 venv/bin/python -m pytest -q -x tests`. Check the actual test exit status; piping through `tail` without `pipefail` can hide failures.
4. Check `systemctl is-active walter-router-refresh.service walter-router-advisor.service` before the smoke test; exit 3 can mean the units are simply inactive. Back up the current `analysis-$(date -u +%Y%m%d).md` under `/user/Lucas/logs/walter-router/` if present. With no overlapping run and approval for a live test that may send Telegram advice, run `cd /walter/cognition/router && venv/bin/python -c "from walter_router.analysis import advisor; print(advisor.launch('cycle', {'manual': 'advisor smoke test'}))"`.
5. Confirm the unit starts, then wait for it to finish within the configured budget. Check `journalctl -u walter-router-advisor.service --since '<UTC launch time>' --no-pager` and the new entry in `/user/Lucas/state/router/advisor/runs.jsonl`. Match `at` and `trigger` to your launch, then inspect `seconds`, `engine`, `summary_fr`, `proposals`, `notify`, and `cycle`. Inactivity alone is not success: require a closing verdict and a fresh cycle report. When the run should have sent advice, verify delivery separately; query `models.alerts` through `walter_router.store.db.connect()` using `last_seen`, not the nonexistent `created_at` column. A fresh report does not prove its advice was delivered.

## Diagnose a Codex subscription quota drop on Monsieur’s VM

1. If Codex Desktop cannot spawn the default shell or workspace (`CreateProcess … os error 2`), retry the exec tool with `cmd: "pwd"`, `workdir: "/tmp"`, `shell: "/bin/sh"`, `login: false`. If Walter MCP is unavailable, recover the local context with `walter-memory context --no-profile 'historique quota OpenAI Codex abonnement Walter Router'` and `walter-skills read walter-model-router`. Do not read or display auth files.

2. Establish which account window moved before attributing it. Run `date -u` and `journalctl -u walter-router-quota --since '12 hours ago' --no-pager -o short-iso | rg -i 'openai-plus|401|error'`. Query the persisted readings read-only; extend the lookback for multiweek audits. Run:

```sh
walter-python - <<'PY'
from walter_memory.db import connect
from psycopg import sql
with connect() as c:
    c.read_only = True
    cols = [r['column_name'] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='models' AND table_name='subscription_usage' AND column_name LIKE 'window%' ORDER BY ordinal_position")]
    if not cols:
        raise SystemExit('Inspect subscription_usage schema before comparing quota windows')
    q = sql.SQL("""SELECT read_at, read_at AT TIME ZONE 'Asia/Bangkok' AS bangkok, used_percent, resets_at, {} FROM models.subscription_usage WHERE sub_id='openai-plus' AND source='codex_usage_api' AND read_at >= now() - interval '10 days' ORDER BY read_at""").format(sql.SQL(', ').join(map(sql.Identifier, cols)))
    for r in c.execute(q):
        print(dict(r))
PY
```

   Separate the 5-hour and weekly windows. Within the selected window, use the previous reset deadline and the first reading with the new deadline to locate or bracket the reset. A VM reboot or the first poll after reset is not proof of the reset time. For a jump, record the two successive readings that bound it in UTC; convert to Bangkok time for Monsieur. State how fresh the last successful poll is. A flat meter during poll failures is not evidence of zero usage. Report differences in percentage points; compute daily changes within a reset cycle, not across it.

3. Correlate the same UTC interval with Router and gateway activity. Replace the two arguments below with the actual UTC poll bounds. The execution timestamp is `at`, not `created_at`.

```sh
walter-python - '2026-11-26T07:18:11Z' '2026-11-26T08:49:14Z' <<'PY'
import sys
from walter_memory.db import connect
with connect() as c:
    c.read_only = True
    for r in c.execute("""SELECT account, task, kind, model, ok, skipped, count(*) AS calls, count(usage) AS with_usage FROM models.exec_log WHERE provider='codex' AND at > %s::timestamptz AND at <= %s::timestamptz GROUP BY 1,2,3,4,5,6 ORDER BY calls DESC""", sys.argv[1:3]):
        print(dict(r))
PY
```

   Cross-check `/user/Lucas/logs/walter-llm.jsonl` (and rotations if the interval is missing). Inspect JSON field names before writing the parser; use timezone-aware timestamps, skip malformed lines, and aggregate only metadata. Group calls by workload tag or ID, task, model and account where recorded. Sum input, cached input and output separately where available; verify whether input already includes cache hits before subtracting. Do not add Router and gateway counts together: the same request can appear in both. Check local Codex session metadata under `/root/.codex/sessions` if the gateway leaves a spike unexplained, and do not count successive cumulative token snapshots as separate usage. Do not print prompts or memory contents. The OpenAI meter is account-wide: call shares, token totals and timing identify likely drivers, not exact quota shares. Leave unobserved account activity unattributed.

4. Trace the dominant tag to the job that produced it. For payload benchmarks, map the logged bench IDs to `/user/Lucas/state/core/engine/bench/payload/scenarios`, `/walter/core/engine/bench/payload_scenarios.json` and `/walter/core/engine/bench/payload_bench.py`. Report which variants and scenario families were repeated; count model turns rather than assuming one call per scenario. For memory backfills, run `rg -n 'memory_extraction|retype|rerank' /walter/cognition/memory/walter_memory/{nature,extract2,llm}.py`, then inspect `journalctl -u walter-memory-pipeline -u walter-memory-extract --since '<UTC start>' --until '<UTC end>' --no-pager -o short-iso`. Confirm the actual model/account from the call records, not merely the configured default. The `retype` catch-up job uses `memory_extraction` to assign category and scope to each item in batches. A reranker orders results by relevance; a lighter classifier, not a reranker, is the comparable replacement. Keep the audit read-only unless Monsieur requests a routing or job change.

## Verify and deploy a new Router model route end to end

1. **Check the authenticated catalog before editing routes.** Run `cd "$(mktemp -d)" && env -i HOME=/user/Lucas/state/router/antigravity/home PATH=/usr/bin:/bin timeout 60 /user/Lucas/state/router/antigravity/bin/agy models`. Compare the exact IDs, including effort suffixes, with `antigravity_subscription.verified_models` in `/user/Lucas/config/llm/gateway.json`. A catalog entry is not proof the model answers, and a successful call is not a live quota reading.
2. **Probe the adapter before changing the live allowlist.** From `/walter/cognition/router/llm`, inspect `antigravity_subscription.py` for the `completion` signature and make a minimal call using `./venv/bin/python3`, not `walter-python` (which lacked `litellm`). Load only the Antigravity stanza into an in-memory copy; resolve leading `@instance/` paths to `/user/Lucas/` and add only the exact catalog IDs under test to the copied `verified_models`. The standalone adapter does not expand the placeholder itself: leaving it unresolved produced `FileNotFoundError` on `.walter-calls.lock`. Keep the authenticated HOME and do not print the full configuration.
3. **Test each fallback model, not just its family or documentation.** For example, run `printf '%s\n' '{"route":{"provider":"kie","model":"gemini-4-neon","reasoning":"low"},"messages":[{"role":"user","content":"Reply only: OK"}]}' | WALTER_RUN_CHANNEL=test timeout 200 walter-llm call`. If the gateway rejects the response, isolate the provider in the gateway venv with `await gateway.provider_completion(route, **gateway.litellm_target(route), messages=messages, reasoning_effort='low')`; omitting `litellm_target` kwargs left LiteLLM without its required `model` argument. Inspect the returned model and content without logging credentials. For a verified OpenAI-compatible endpoint that omits `response.model`, scope any missing-ID exception to that route; still reject a nonempty mismatch and do not report the requested ID as provider-confirmed. If LiteLLM filters `reasoning_effort`, explicitly allow it with `allowed_openai_params: ['reasoning_effort']` on that target and verify it reaches the provider. Smoke-test low and high effort, structured JSON, and streaming before enabling those capabilities. An HTTP response or a docs page is not a pass: Kie answered for Neon, Hydrogen and Carbon, but Argon repeatedly returned no usable `choices`. Allowlist only the models that answer.
4. **Check execution, accounting, and display together.** In `/walter/cognition/router`, trace the provider subtype through `serve/execution.py` (candidate order and `_journal_provider`), `llm/gateway.py`, `serve/named.py`, `interface/library.py`, and `interface/providers.py`. Keep the execution, journal, and pricing mappings consistent: `kie-gemini` could execute correctly while the Portal showed no price. Confirm the resolved order for the affected named tasks against verified availability and prices, not just the order in a source file.
5. **Regenerate, test, and verify deployment.** Review the diff and preserve a rollback copy before deploying. From `/walter/cognition/router`, run `walter-router docs --write` (bare `walter-router docs` fails), `walter-python -m pytest -q tests/test_documentation.py`, and `walter-python -m pytest -q tests/ -p no:cacheprovider`. Reproduce and report unrelated failures separately; do not treat excluded tests as passing. After an authorized deployment, run `systemctl restart walter-llm walter-router-control`, then `systemctl is-active walter-llm walter-router-control` and `timeout 300 walter-router publish-library`. Verify deployment output and inspect `/user/Lucas/state/router/portal/index.html` for the actual order and prices. Repeat the gateway smoke test on the deployed route.

## Calibrate reasoning routes against local subscription yield

1. Start with read-only Router data. Run `timeout 120 walter-router plans list` and save `timeout 120 walter-router plans consumption > /tmp/router-consumption.json` (keep stderr separate; check the exit status and validate the JSON with `python3 -m json.tool /tmp/router-consumption.json >/dev/null`). For each plan, record its reference model, quota window, measured capacity, external estimate, and whether the routing code actually uses that measurement. Inspect `/walter/cognition/router/plan/subscriptions.py` to verify the calculation and distinguish a displayed metric from a live routing input.
2. For deeper inspection, run `cd /walter/cognition/router && PYTHONPATH=/walter/cognition/router ./venv/bin/python /path/to/scratch.py`. Use `from walter_router.store import db` and `with db.connect() as conn:` for read-only inspection of `walter_router.plan.subscriptions` and `walter_router.plan.modeldial`. Use the Router's connection helper; never print the DSN. The venv alone did not resolve `walter_router` when the script ran from a scratch directory. For Claude quota snapshots, use `from walter_router.research.prices.claude_pro import read_usage` and capture only `window`, `used_percent`, and `resets_at` for each account separately.
3. Audit cache before blaming Context or transferring capacity across clients. Read usage metadata from `/user/Lucas/logs/walter-llm.jsonl`; parse JSON, filter on `at`, and keep only successful calls with usage. Split by caller, provider, model and time period; report call counts and cached-read input divided by total input, summing tokens rather than averaging per-call percentages. Check provider usage normalization before choosing the denominator. Separate pre-fix and post-fix traffic (for the 18 Dec 2026 fix, the session used `2026-12-18T12` as the cutoff). Inspect `/walter/cognition/router/llm/gateway.py` for `cache_control`/TTL and `/walter/cognition/router/llm/claude_subscription.py` for metering. Compare Walter and external clients on the same task, effort, cache state and pause cadence; don't infer TTL from a hit rate or generalize from long conversations to short extraction jobs.
4. Compare ModelDial and SemiAnalysis estimates with local API-equivalent capacity only when model, billing period and cache/pricing basis are explicit. Keep an uncached basis separate from observed cached usage. For a calibration run, bracket a known workload with quota snapshots from the same account and window; discard intervals that cross a reset or include unaccounted traffic. Keep temporary limit multipliers and promotional resets out of the steady-state baseline. Mark missing measurements as unknown; if a new model inherits an older model's capacity for a `capacity / benchmark cost per task` estimate, label the result a projection, not measured yield.
5. Build the routing shortlist by task and effort, not model family alone. Resolve aliases to exact model IDs, compare like-for-like benchmark versions and effort settings, and keep quality, latency, projected tasks per subscription window, and live quota availability distinct. Propose a primary plus fallbacks for quota exhaustion or provider failure, and verify the actual route before claiming it changed. Don't promote a new release or recommend retiring an account solely on a projected yield; validate with representative Walter tasks and normal-window quota measurements first.
