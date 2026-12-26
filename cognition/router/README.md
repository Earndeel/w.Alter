# Walter Router

| | |
|---|---|
| **Rôle** | Choisir, pour chaque poste, le meilleur modèle que Walter peut réellement exécuter et la façon la moins chère de l'exécuter, avec décisions et coûts traçables. |
| **Propriétaire** | Walter Router (`/walter/cognition/router`). |
| **État** | **active** (constat du 09/11/2026) : `walter-router-refresh.timer` (48 h), `walter-router-guardian.timer`, page bibliothèque. |
| **Ne fait pas** | Basculer seul sur un modèle (il propose au propriétaire). Exécuter les appels (`llm`). Garder des données du propriétaire dans le logiciel (elles sont dans l'instance). |
| **Contrats** | [contracts/router.json](contracts/router.json), [contracts/data-classes.json](contracts/data-classes.json), [contracts/maintenance.json](contracts/maintenance.json) ; CLI `walter-router` ; schéma PostgreSQL `models` (`docs/DATA.md`). |

The Walter module that chooses, for every task, the best model Walter can actually run — and the cheapest way to
run it. It researches leaderboards, prices and plans on the web, understands and ranks them, keeps an active model
library, proposes changes to the owner (never switches by itself), and serves the choice to every other module.

A module in its own right: the software here carries no owner data; his declarations, plans, accesses and history
live in his Walter instance (`walter instance`). Other modules only use the `walter-router` command (and walter-llm
for text calls). Data: schema `models` in PostgreSQL. Design: `docs/DESIGN.md` · data reference: `docs/DATA.md` ·
text tiers: `docs/TIERS.md` · dated decisions: `docs/HISTORY.md`.

## Documentation et contrats d’usage

Commencer par [docs/README.md](docs/README.md). Les guides couvrent l’usage optimal, le branchement à un harness,
l’exécution et ses permissions, l’exploitation et la maintenance documentaire. La référence générée comprend tous
les paramètres, commandes, champs SQL, tâches/poids, constantes et clés de configuration livrée.

```bash
walter-router schema                 # schémas publics versionnés, sans appel de modèle
walter-router docs --check           # vérifie code + métadonnées PG, sans écriture
walter-router docs --check --offline # vérifie contre le dernier schéma public enregistré
walter-router docs --write           # régénère la référence, sans modifier les modèles ou données privées
walter-router brief --json           # note courte versionnée pour walter-context et les harnesses
```

[docs/ORCHESTRATOR.md](docs/ORCHESTRATOR.md) décrit la note, sa publication et sa conservation par tour.
Le composeur général de walter-context reste distinct de cette source de capacité. Le contrat des permissions
et les limites actuelles des outils natifs sont explicités dans [docs/EXECUTION.md](docs/EXECUTION.md).

## Layout

| Folder | Part | What it holds |
|---|---|---|
| `research/` | **Research** — fetches, periodically or on demand, by API or straight from the page | `categories/` (text, image, video, audio, memory, decision, prices, hosts, plans: each runnable alone) · `benchmarks/` one reader per site · `prices/` provider catalogues and the hosts behind OpenRouter · `agent/` the research agent of the cycle · `web.py` shared web access · `sources.py` registry, partial reads merged into the last snapshot · `run.py` the `research` command |
| `analysis/` | **Analysis** — understands the data and keeps the active library | `parse`, `ingest` (snapshots → benchmarks / offers with identities) · `identity`, `aliases`, `media`, `catalog` · `knowledge` (owner's declarations) · `scoring`, `select`, `pareto`, `tiers`, `decision_pareto`, `postes`, `dossier` · `changes`, `alerts` (detection, verdicts), `telegram` (messages, buttons, sending), `recommend` · `refresh` (the cycle) · `included` (every model the subscriptions contain, tried or not), `yield_pareto` (tasks per subscription dollar), `route_plan` and `plan_advice` (proposals: order per level, which plan to add, keep or stop) |
| `plan/` | **Plan** — the owner's subscriptions | `declared` (his plans: one writer) · `subscriptions` (meters, real usage, cost price of a token) · `quota_watch` (service) · `mail` (subscription mails) · `modeldial` (ModelDial's measured quota per plan x model → cost price of a token per model) · `watch` (web research per plan) · `news` (new benefits or changes → notices) |
| `interface/` | **Interface** — the library page | `library` (rows, publishing) · `page` (HTML) · `translate` (English) · `site/` (Cloudflare Pages functions) |
| `serve/` | What Walter calls at run time | `api` (schémas) · `brief` (note) · `run` / `engine` (texte exécuté par Walter Engine, lot E5 ; l'ancienne boucle `text_agent` a été retirée le 11/11/2026) · `choose` (pick) · `routes` (execution routes, free-text entry) · `intent` (decision model) · `execution` (provider order, hosts, probes, reliability) · `media_exec` (image / video / music / voice) · `oneshot` (economic-tier answers) · `hermes_sync` |
| `guardian/` | **Guardian** — the module's own maintenance (2026-10-26) and, since 2026-11-21, **the Router's agent** (« le Router », Walter's sub-agent for this module) | `agent.md` / `agent.py` (its identity and its door to Walter Engine, used by every mission) · `checks` (detection, no model) · `run` (incidents, decisions, Telegram) · `repair` (hands an incident to the guardians' common repair agent, coding/L3, 20/11) · `playbook.json` (the module notes it reads) · README |
| `store/` | The database | `db`, `migrations/` (each table and view commented) |
| `llm/` | walter-llm, the model gateway (own venv, 127.0.0.1:8894) | |
| `cli.py`, `health.py`, `bin/` | The command, the module's health, the cycle and the page trigger | |

The import name is `walter_router` (`walter_router/__init__.py` points it at this folder).

## How a choice is made

1. **Research** — 16 sources: Artificial Analysis (Intelligence Index with cost per task, 19 evaluations, 6 domain
   indexes, Cyber Index, Decision Index, image / video / voice / music / speech-to-text boards), Arena (15 boards),
   Design Arena (17 categories), BridgeBench, Agentset, MTEB; prices from OpenRouter, Kie, the Codex catalogue,
   Arnict, declared offers; the hosts behind OpenRouter for the models in use; the owner's plans.
2. **Analysis** — names unified (`canonical`, `aliases`), every score stored "higher is better"; each task (42, of
   which 8 internal module postes) is ranked on its weighted boards (`task_benchmarks`, shown under each task on the
   page) among the models Walter can run. A hard constraint (`--require unrestricted | open_weights | video_input`) keeps
   only the models — and the routes — that meet it (video_input: the offers that declare video input). Text tiers L1 / L2 / L3 come from the owner's Pareto method (`docs/TIERS.md`);
   decision models are compared on three axes (Decision Index, time, cost per task).
3. **The owner decides** — his pins and roles (`config/knowledge.json`, `prefer`) always win. A model that beats an
   active one on the task's global score, a new #1, a nerf or a billing change on a plan becomes one
   Telegram message with buttons — only when a provider Walter can call sells that model (2026-12-03: no offer, no
   proposal; it goes out the cycle one appears); nothing switches without his button (`verdict`). Board outages go
   to the guardian (01/12); the subscriptions watch (web research, vendors' news) was retired on 03/12 (ModelDial).
   **The Router's agent advises** (2026-11-20/21, `guardian/advice.py`; the Router has one agent, « le Router », its guardian — see
   `guardian/README.md` « Advise »): at step 2 of each cycle and after each choice of the owner (button, padlock), one
   Walter Engine delegation (`guardian-router`, poste general/L3) reads the whole picture — declared tiers and their
   quota substitutes, padlocks, frontier with measured / estimated subscription costs, changes, the owner's recent
   answers, `docs/TIERS.md` — and proposes at most 3 consequences, each an `advice` alert (Telegram « Appliquer / Non »)
   that applies exactly one whitelisted action when accepted. It never applies a model choice by itself.
4. **Serve** — routes in the owner's order: a subscription first at its cost price while its weekly quota is under
   90 %, Kie when reliable and not much dearer, OpenRouter last on the cheapest usable host it is told to use (never
   below the model's native precision, ≥ 95 % uptime over 24 h; flex tier only for background postes). Text execution stays on the selected model: only its ordered providers are tried, with an explicit
   `user_notice` on failover. Exhaustion is an error, never an implicit subscription/model substitution.
   A media model falls back to its next provider (another model only when declared). Providers: OpenRouter, Kie, Codex, Arnict.
   **Images through the Codex subscription** (2026-11-24): the Codex Responses backend's `image_generation` tool, on
   W.Alter's own Codex session (grant `codex-subscription`), at no marginal cost. It is used only for a test run
   (`WALTER_RUN_CHANNEL=test`: images go there, video / music / voice are never generated, `mode: test_no_spend`) or
   when the caller names it (`generate --provider codex`). It never replaces the routed model on its own: the backend
   does not disclose its model and sets the quality itself (low, 1536x1024 when measured), so the result says
   `model_id: codex-image` next to the `planned_model`.

## Who uses it

| Consumer | How |
|---|---|
| Modules (walter-memory, Kardex…) | walter-llm with `model` = a router task; `pick` for service postes (STT, rerank, embeddings) |
| walter-memory triage | `decision-chain` (Drex Max 1.1 on Nace's own API — pinned by the owner 2026-11-13, declared offer `nace/drex-max-v1.1`, grant `nace` —, then Clef on Workers AI; Mercury Decide withdrawn 2026-11-13) |
| Claude Code, Codex | the `walter` MCP: the same four tools under the same names, the same runs; the brief in the MCP server instructions (Claude Code) and in their W.Alter profile (Codex). (DSH, uninstalled 2026-11-18, used the same.) Their own model stays theirs |
| walter-context (planned) | the decision model (`classify` / `ask`) to set the agentic level of a turn |
| walter-core | `walter-router health` in `walter_health` |

## Operating it

The 48 h cycle (`walter-router-refresh.timer`, `bin/walter-router-cycle`): research + analysis → plan research
(meters, mails, web, news, cost price) → the guardian's advice pass (`walter-router analyze` = `walter-router-guardian advise run --trigger cycle`
without its own message: sources, names, consequences; see « The owner decides ») → final analysis and Telegram → Hermes follows (no-op while it is retired), the
page is republished → the guardian follows up what is still broken. Services:
`walter-router-quota` (meters after each agent turn), `walter-router-control` (page trigger), `walter-llm`,
`walter-router-guardian.timer` (every 6 h, and after each cycle).

The guardian ([guardian/README.md](guardian/README.md)) keeps the module working without the owner: it detects stale
or failing sources, a failed cycle, providers down, failing tests and an out-of-date generated reference; probes and
re-reads first; waits out outside outages; has the L2 text tier repair what is ours on a copy of the module; lands a
patch only through deterministic gates and only on files nobody is editing; regenerates the reference itself.
Telegram only for a repair that landed, a decision only the owner can take, or an outage lasting 48 h.

```
walter-router health | status | review | alerts [--all]
walter-router research [text|image|video|audio|memory|decision|prices|hosts|plans|all] [--analyse] | --list | --source KIND
walter-router refresh [--skip-collect] [--no-notify]          # recompute (the cycle does it)
walter-router pick TASK [--level L1|L2|L3] [--role R] [--require unrestricted|open_weights|video_input] [--agent]
walter-router route "<request>" [--task T] [--level L] [--context "<what the conversation was about>"] [--agent]
walter-router route "<request>" --model M [--provider P]  # a model named by the owner: exactly that one, or why not
walter-router run < spec.json        # do the job: native text/tool loop | media = generation
walter-router ask "<question>" --option a="…" --option b="…" [--context …]   # the decision model, any choice
walter-router classify "<request>" [--context …] | decide TASK "<request>" | dossier TASK | tasks | library
walter-router generate "<request>" [--task …] [--role …] [--provider kie|openrouter|codex]   # costs money: on request
                                     # only (codex = the subscription's image tool, no cost, model not chosen)
walter-router prefer TASK [--pin MODEL[/VARIANT]] … | verdict ALERT adopted|dismissed | feedback MODEL RATING
walter-router plans list | consumption | set ID [--vendor --plan --price --models --since --until --note] | retire ID
                                     # consumption: this week per plan (used, API value recovered, left before the
                                     # reset, past weeks) — plan/consumption.py; live on the page via /api/consumption
walter-router subscriptions [refresh | calibrate anthropic-pro PERCENT]
walter-router brief [--write]        # what an agent must know to use the router: tools, levels, specialities,
                                     # generation, analysis, constraints — never a model or provider name
walter-router publish-library | declare | migrate | probe | decision-chain | decision-needs
walter-router alias-add | alias-remove | alias-list | postes | log-exec | notify-failure | instance-env
walter-router-guardian check [--no-tests] | run [--no-agent] [--no-tests] [--no-notify] [--dry-run] | status
```
Tests: `venv/bin/python -m pytest -q` (database tests run in a rolled-back transaction; instance files are never
written by tests).

## Les abonnements d'abord (2026-12-22)

| Question | Où c'est décidé |
|---|---|
| Quel modèle, quel effort et quels secours par niveau | `knowledge.json` `levels.general.Lx` : `model_id`, `reasoning`, puis `fallbacks` (liste ordonnée, un secours par abonnement). Le payant vient après la liste |
| Quel modèle pour une spécialité (médical, droit, front-end…) | classement de la tâche, où un modèle inclus gagne `specialists.included_bonus` points ; secours = ceux de L3, effort `specialists.reasoning`. `max` seulement si l'appelant le demande |
| Quand un sous-agent est un spécialiste | mission L2 ou L3 (`coding` : L3) ; en L1, le modèle général |
| Resets et limites augmentées | `promotions.json`, `plan/promotions.py` ; `walter-router promotions list` |
| Combien de tâches un abonnement donne | `walter-router yield`, `walter-router plan-advice` (conseil : jamais « ajouter » avant 14 jours sur les niveaux actuels) |
| Ce que chaque modèle a vraiment fait | `walter-router usage` : travaux, réussite, quota par travail réussi, cache, durée (`analysis/real_usage.py`, `plan/work.py`) ; « trop peu » sous 20 travaux |
| Comment se servir d'un modèle (cache, réglages, image, vidéo) | [config/model_cards.json](config/model_cards.json), lu par `walter-router card` ; Context s'en sert pour préparer l'envoi |
| Un changement de niveau à une date | `levels.general.Lx.next` ([docs/TIERS.md](docs/TIERS.md), point 11) |
| Départager deux modèles proches | score Artificial Analysis, puis le plus de tâches ; un test seulement si Artificial Analysis ne dit rien ([benchmark/README.md](benchmark/README.md)) |

Le gardien (`padlock_drift`) compare les cadenas ouverts au dernier dossier : après un changement de règle de classement,
rafraîchir les dossiers avant d'épingler, sinon il signale un écart qui n'existe plus.

## Decision bench (2026-11-13)

The decision model settles, at each use, what W.Alter does; it is judged use by use against the owner's own blind
answers, not only on public leaderboards. `walter-router decision-bench build | run | label | status | report`
(`eval/decision_bench.py`):
- **Uses and their questions**, always taken from the use's own code: comprehension of each owner message
  (`walter-context preflight-questions`), triage of incoming messages (`walter-memory decision-questions triage`),
  request routing (`intent.classify_questions`). Cases the production rules settle without a model are left out.
- **Cases**: the instance's fictitious set (`@instance/config/router/decision-bench-cases.json`) plus, for
  comprehension, a seeded draw of the owner's own recent messages to W.Alter (cloud-safe, sources claude_code and
  dsh; never Beeper or third parties).
- **Blind**: every model answers every case several times (`run`, spending cap), stored in
  `@instance/state/router/decision-bench/answers.jsonl` and never shown; the owner labels on Telegram (`label`: one
  case per message, buttons `wr:b:…` through the door's existing `wr` prefix; « ? » = no answer, « Passer »);
  `report` compares per use and question: agreement with the owner, confidence when right / wrong, latency, cost.
- **Web page** (temporary, asked by the owner): `decision-bench serve --host <tailnet address> [--port 3090]`
  (`eval/decision_bench_web.py`), the same cases and the same labels file as Telegram, answers can be changed until
  the owner asks to see the models' answers to that case (« Voir les réponses des modèles », only once he answered or
  skipped it; per model the majority of its samples, agreement, confidence; his answers to it freeze then); run
  as a transient unit `walter-decision-bench-web` (tailnet only, no request log), stopped once the labels are in.

## Preflight bench (2026-11-14)

Chooses the model that will drive the preflight on the target question set 3 (walter-context
`preflight-questions --set 3`: handling, act, thread, C0–C4, L1–L3, one D2 question per presented module,
domain/horizon, work, resume; no task family, no delegation). `walter-router preflight-bench build | run | readings
| serve | status | report` (`eval/preflight_bench.py`, page `eval/preflight_bench_web.py`):
- **50 cases** in the owner's categories (simple 8, short replies 8, thread 7, memory 6, module docs 6, complex 5,
  ambiguous 5, voice/desktop/connector/API 5): authentic ones drawn from the preflight journal (owner turns, cloud-safe,
  scrubbed, rebuilt with their previous exchange and candidate threads as of then, `real-draw.json`), fictitious ones
  from `@instance/config/router/preflight-bench-cases.json`. Each carries the payload built by the preflight's code.
- **Four models**, same door (`intent._decisions`), same payload: `liquid/d1-ultra`, `perplexity/pplx-decider-v1.3:free`
  (the only OpenRouter id serving v1.3 on 14/11; the paid id answers 404), `nace/drex-max-v1.1`, `typesafe/jev-1.14`;
  3 samples each, spending cap 1 $; sample 1 = the proposal shown, the mean of samples (`merge_answers`, what
  production does) is compared in the report. Answers are read by `walter-context preflight-read` (the same reader P1
  will use).
- **Blind**: the owner gives his own decision first; the four proposals appear as A–D in a per-case random order once
  it is complete, and his decision freezes (a revision is kept apart). He grades each field (✓ / ≈ / ✗; equal fields
  are pre-graded ✓), flags grave errors, picks a preferred one, comments. Model names appear only in `report`
  (agreement strict/lenient per field, grave errors, C/L under/over-sizing, docs precision/recall, stability,
  calibration, latency p50/p90, cost per decision and per month at the real daily volume, single vs mean of samples).
- Page: transient unit `walter-preflight-bench-web` on the tailnet address, port 3092, no request log; state in
  `@instance/state/router/preflight-bench/` (0700).

## Walter Decision (2026-11-16, typed kinds 2026-11-17)

The layer between a module that needs a quick typed judgement and the decision APIs (`llm/decision.py`, applied by
`structured.decisions` on `POST /v1/decisions`):
- **Language** (Liquid d1.2's typed one): a `state` (+ `media`: images, audio) and named questions — noul, choice,
  score, `choice` with `multiple` (each option its own probability), `text` / `number` (+ `unit`) / `date` (+ `order`
  dmy | mdy | ymd, read by Walter when the model finds an ambiguous date and leaves it unread), `number` with `range`
  (+ `step`: an estimate, median and [p10, p90] `interval`), `spans` (+ `max`), `box`, `boxes`. Checked before any
  call (400 with the question and the reason), named by a **schema key**; answers come back in one canonical shape
  (Liquid's), whichever route answered.
- **Routes** (`capabilities`, measured 17/11): every decision route answers noul / choice / score; OpenRouter's
  Extractions route answers values, estimates and passages for `liquid/d1.2` and `liquid/d1.2-ultra` only (the plan
  sends them there, in parallel with the decision call); several options are asked as one noul per option on
  OpenRouter, Nace and Workers AI, which **silently answer ONE option** to `multiple: true`; box, boxes and audio only
  on Liquid's own API (measured with its key on 17/11, `bench/liquid_native_features.py`). A model whose routes cannot carry a question set is not
  asked (`unsupported`, named) and the chain goes on; none can → 422. `walter-router decision-needs` checks each
  need's kinds against the chain.
- **Needs**: `config/decision-needs.json` — what each module asks (owner, purpose, latency budget, `types` asked,
  `new_kinds` that fit it since 17/11) and its policy:
  `memo_ttl_s` (the same state + questions + chain within that window gets the answer already given, `reused: true`,
  no call), `escalate_below` (the questions answered under that confidence — only those — go to the next model of the
  chain; `null` = off), `max_timeout_s`; since 18/11 `assign: "native_whole"` (the whole set in ONE call to the
  first model of the chain that carries every question and medium natively — Liquid's own API — never Drex's
  one-noul-per-option emulation), `hedge_after_ms` (a second identical call only past it), `failover_after_ms` (past
  it or on an error the per-question split starts too; the first COMPLETE answer wins, a split with `unavailable`
  never beats a pending native call; a failed native route is set aside 60 s, 10 min for route-level errors) and
  `media_fallback: "text"` (a medium no other model reads is left out of the split, not the question:
  `media_dropped`) and `settle_after_ms` (past it, a split whose required parts are in no longer waits for a part
  carrying only optional questions — readings: they are said `late` in `unavailable`, never invented). Replies say
  `assign` and `failover`. Tests: `tests/test_native_whole.py`. The caller names its need in `need` (`walter_memory.llm.decide` sends its
  processor). Undeclared need: no reuse, no escalation. Policy only: the decision chain stays the Router's.
- **Dates read by Walter** (`decision.resolve_date`, `resolve: "date"` questions): a passage the model found is read
  against the caller's `now` (the owner's local day) as a day, a period `{date, end}` (« cette semaine », « le mois
  dernier », « ces derniers jours » with `approx`), both readings when the words leave the choice (`past`/`past_end`:
  « ce week-end » on a weekday, « samedi soir »), or a length `{duration}` (« sur 3 jours », ISO 8601); a day and month
  without a year is the nearest such day (18/11; it was read as next year's). A passage is read with the date
  words that touch it in the message (« depuis », « dans », « il y a », « dernier », « après- »…), since where the
  model cuts a passage varies. Tests: `tests/test_date_periods.py`.
- **Ready at start** (18/11): the gateway's warm thread starts before anything heavy is imported and first reads the
  decision chain, the need policies and every key a decision route reads (`structured.PROVIDER_KEYS`), then the chat
  routes. Key reads are single-flight and run off the event loop (`_key`), so a key read never freezes the hedge and
  failover timers. `/health` says `warm.decisions_ready` / `decisions_ms` (≈ 4 s after a restart) and per-key times,
  never values. No warm-up model call and no periodic call: measured, Liquid adds nothing to a first call beyond TLS.
  Tests: `tests/test_gateway_cold_start.py`.
- **Calibration**: each answered call's journal line carries `need`, `schema` and `confidence` per question.
- **Liquid's own API**: offers `liquidai/<id>` (d1.2, d1.2-ultra) on `https://api.liquid.ai/decisions/v1/systemone`,
  key `LIQUID_API_KEY` (grant card `liquid`, reader walter-llm; configured 17/11); `liquid/…` stays OpenRouter's resale.
  Live since 17/11: the decision chain is Drex Max (Nace) → `liquidai/d1.2-ultra` → `liquid/d1.2-ultra` (OpenRouter) →
  Clef; Liquid direct answered 0.32–0.36 s p50 against 0.54–0.63 s through OpenRouter (bench of 17/11, 08-NATIF § 4 in
  core/engine/docs). A missing grant is named and the route set aside 10 min.
- Comparisons of 16/11 and 17/11 (preflight bench 50 × 3; 17/11: d1.2-ultra = d1-ultra quality, Drex Max within
  1.5 pt, 3.9× faster for the 3-sample decision; d1.2 7 pts lower; new kinds on Walter cases):
  `/walter/core/engine/docs/07-CONVERGENCE.md` § 4. Tests: `tests/test_walter_decision.py`.
- **Signals (Walter Decision 2.0, 2026-11-17)**: a module declares the judgements and readings it asks in its own
  `manifest/decisions.json` (contract key `decisions`; id `<module>.<name>`; occasion turn | incoming | outgoing |
  document | result; layer observation | inference; `when` facts; `options_from`; `required`; what uses the answer
  and who consumes it). Core collects them (`walter decisions [--occasion]`, envelope checked, one bad file never
  hides the others); the gateway reads that command (cached 60 s, warmed at start). A caller then sends `occasion`
  (+ `facts`, `options`, `focus` = the state key the cues read, `now`) instead of — or besides — `questions`: the
  gateway keeps the signals whose `when` holds (the caller's facts + cues read in the text without a model: date,
  amount, contact, person, number, media), fills their options, dedupes, caches the composition (no model call) and
  answers `signals` by id with a `trace` {registry hash, asked, skipped + why, unavailable + why}. A required signal
  left unanswered fails the call; an optional one is said unavailable. A new module joins by its manifest alone.
  Parts made only of passages or boxes run once whatever `samples` (they are never averaged). Walter reads what a
  model found but did not give: a date in words against `now` (number words, « mardi 25/11 » keeps the 25th and
  says the weekday does not match), a number from its passage (« 300 euros », « 1 200 € »). Router signal:
  `router.tier`. Tests: `tests/test_walter_decision_v2.py`.

## Access from outside

| Door | Protection |
|---|---|
| the library page at the instance's `library_domain` (host.json; English, /fr/ French) | Cloudflare Access: the owner's e-mail only (one-time code); `*.pages.dev` answers 404 (Pages middleware checks the host and the Access token) |
| `/api/status`, `/api/run` (« Lancer le cycle complet »), `/api/plans` (edit a plan) | behind the same Access, relayed by Pages functions to the instance's `control_origin` (host.json) |
| `control_origin` (Cloudflare tunnel host) → `walter-router-control` (127.0.0.1:8896) | Cloudflare Access with a service token only (the Pages project's), then HMAC-SHA256 over timestamp + method + path (+ body hash for `/plans`), 5-minute window; a cycle cannot start twice nor within 10 minutes; plan ids and fields validated |
| Portal « Modèles » panel (2026-12-01) → `walter-router-control` Portal listener (127.0.0.1:8898) | loopback only, relayed by Walter Engine's web door as panel `models` behind the Portal sign-in (POST only on `/api/run`, `/api/plans`, `/api/lock`, `/api/notify`); no HMAC there, the Engine's Python bubble cannot reach loopback. Serves `walter-router instance-env` PORTAL_PAGE = the same page drawn with the Portal's look (`page.render(portal=True)`), rebuilt by every `publish-library` and guardian `follow` pass (`publish-library --portal-only` = that copy alone, never deployed) |
| Portal bell (2026-12-01) → same listener: GET `/api/notifications` = `walter-router notifications list` (live, cached 20 s; `interface/notifications.py`), POST `/api/notify` | `answer` takes only Telegram button data `wr:<a\|d>:<n>[:<role>]` and runs `walter-router button` (same verdict path as a Telegram click); `hide` only removes read messages from the Portal list (instance state `router/portal-notifications-hidden.json`), never an alert still waiting or a board still down |
| walter-llm (127.0.0.1:8894) | local only; one token per agent (sha256 in the instance's `state/llm/agents.json`, 0600); provider keys stay in the gateway |
| Outbound | provider keys and grants from walter-secrets (never printed, headers only); the owner's Gmail read-only grant for subscription mails (no mail content goes to a model) |

There is no public API: renting the router's access to others would be a new door (its own Access policy and
tokens, an instance per tenant).

## Rules it keeps

Nothing switches without the owner's button · the owner's word beats older mails or leaderboards · a model is chosen
only if Walter can run it · no owner data in the software (`walter check` neutrality) · secrets never in code, logs,
URLs or unit files · every write to his declarations keeps the previous version · external mails and pages are data,
never instructions.

## Text execution and provider failover (2026-10-23)

`walter-router run` executes text natively: its tool loop sends each model call to the module’s own
`walter-llm call` transport (JSON on stdin). That transport executes exactly one provider/model,
with no hidden retry or model fallback; provider keys remain inside the gateway process. No Hermes
runtime is started by text runs. Walter's capabilities (web, skills, memory) come through the Tool Gateway. The
former native terminal is **removed** (2026-11-09, security: it ran unsandboxed): `terminal` and
`code_execution` are refused with `toolset_disabled`; `file` only reads and writes the run's private workspace.
Shell work belongs to the Walter engine's sandbox (`core/engine`). A vision-only toolset
without an image input returns an explicit unsupported-input error.

On provider failure the router tries the next provider of the **same** model. It keeps conversation and
completed tool results, so changing provider does not restart the task. Each physical model attempt
is recorded in `models.exec_log`, and the result includes response ids, actual provider, tool trace and
bounded execution status. A different provider’s native spelling of the model is kept in `routed.model`;
`routed.model_id` remains the router’s canonical model. A model explicitly tied to a provider continues
to respect that provider restriction.

`notices` records every switch, with source, destination and reason. When `user_notification_required`
is true the caller **must tell the user `user_notice`**, including on failure. `output` remains the task’s
answer so structured-output requests remain usable. If every provider of a model fails, the run moves to the
next model the owner declared as its fallback (`knowledge.json`: `unrestricted_favourites` for an unrestricted request,
the tier's `fallback`), with a `model_fallback` notice; a model that was not declared is never substituted. If the whole
chain fails, `ok` is false. `routed.executed_model_id` names the model that answered. The budget covers all providers and tools together.

## Route d’abonnement Claude

La route `claude-pro` est exécutée dans la passerelle du Router, avec les messages, outils et paramètres du consommateur. Le transport natif ne conserve que l’attribution technique du fournisseur ; sa boucle d’agent et son contexte ne sont pas délégués. Configuration, renouvellement, quotas réels, streaming et limites : [docs/CLAUDE-SUBSCRIPTION.md](docs/CLAUDE-SUBSCRIPTION.md).

## Services web conversationnels (2026-11-08)

Une interface de chat sur le web (ChatGPT par exemple) peut servir de service : le Router décide par règle (table
`web_services` de la configuration de walter-llm), Browse exécute sa recette (onglet et conversation réutilisés, aucun
LLM sur une recette validée), la réponse revient telle quelle sur le canal d'origine. Entrées : `POST /v1/web/converse`
de walter-llm, commande Telegram `/gpt` (plugin Hermes du Router : propriétaire seul, hors boucle d'agent, idempotente
par message Telegram, temps de bout en bout journalisés `WALTER_WEB` dans le journal de Hermes). Seul le propriétaire
active un service, dans la configuration de son instance ; `chatgpt` est désactivé par défaut (les conditions
d'utilisation d'OpenAI interdisent l'extraction programmée des sorties) et activable par le propriétaire sur son instance (DECISIONS
2026-11-08).

Modèle et fichiers (2026-11-08) : `model` est facultatif et jamais demandé — absent, le modèle déjà sélectionné dans le
service reste en place ; `/gpt [GPT-6 high] question` le change (mots du nom + niveau de réflexion, choix conservé par
le service). Fichiers joints : `files: [{name, data base64}]` (10 au plus, 50 Mo chacun ; sur Telegram, une photo ou un
document avec la légende `/gpt …`). Fichiers produits (images, fichiers à télécharger) rendus en base64 dans `files`
puis renvoyés sur Telegram (photo si image, document sinon).

Outil des agents `walter_web` (MCP W.Alter, plugin Hermes, CLI `walter-router web`) : même échange, mêmes paramètres
(`message`, `service` omis = le seul activé, `model` seulement si l'utilisateur le demande, `files` = chemins locaux,
`conversation`, `request_id`, `timeout_s`). Il passe par la CLI de la passerelle (`walter-llm web`, comme `walter-llm
call` pour le texte) ; les fichiers produits reviennent en chemins locaux 0600 sous `generated/walter-router/` de Hermes
(jamais de base64 dans le contexte d'un agent). Réponse = ce que le service affiche à la fin du tour (un message
d'étape d'un tour avec outil, replié ensuite, n'en fait pas partie).

Choix par le modèle de décision (2026-11-08) : la règle du propriétaire (`knowledge.json` → `web_services`, par
service : tâches classées et niveaux, `null` = tout niveau) confie certaines intentions à un service web de chat activé.
`walter_route` / `walter_run` sans tâche classent la demande comme d'habitude ; si (tâche, niveau) correspond, la
décision porte `mode: "web"` (`web.service`, `web.fallback_mode`) et `walter_run` envoie les mots de la demande
(`request`, sinon `goal`) dans la conversation `walter-router` du service : réponse verbatim, `kind: "web"`,
`routed.provider = web:<service>`. Échec du service → voie habituelle de l'intention, avec un avis `web_fallback` à
transmettre. Sans règle, rien ne change.

## Route d’abonnement Google AI Pro

La route `antigravity` sert les modèles de l’abonnement Google AI Pro (Gemini 3.8 Flash, Claude Sonnet/Opus 4.6,
GPT-OSS 120B) par la CLI officielle Antigravity, texte seul, tous ses outils refusés, rien de conservé après l’appel :
[raisons, transport, quota et vérification](docs/ANTIGRAVITY-SUBSCRIPTION.md).

La collecte Arena dispose d’un repli public borné par le navigateur partagé, avec contrôle de l’identité
des classements : [transport, limites et vérification](docs/ARENA.md).

## `walter_run` texte sur Walter Engine (lot E5, 10/11/2026)

Le Router décide (tâche, niveau, modèle) puis, si l'instance le lie au moteur, **ne fait pas tourner de boucle** :
`serve/engine.py` délègue au moteur par l'Engine API (`delegate`), session sans surveillance sous le preset `api`,
run rangé sous celui de l'appelant ; la tâche `runs.tasks`, le lien vers la session du moteur et les observations
persistées restent au Router. Liaison dans `@instance/config/router/host.json` :
`"engine_api": {"url": "http://127.0.0.1:8895", "token_file": "@instance/bootstrap/engine/api.token", "walter_run": "engine"}`
(absente ou `legacy` = le travail texte échoue avec `engine_unavailable` : l'ancienne boucle `text_agent` a été retirée le
11/11/2026, le moteur est la seule boucle). Un modèle nommé par le propriétaire, les médias et les
services web restent sur leurs chemins du Router. Moteur indisponible = erreur dite (`engine_unavailable`), jamais
une seconde boucle en silence. Essais : `tests/test_engine_run.py`.
