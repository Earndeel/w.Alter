# Inventaire du code

> Généré par `walter-router docs --write`. Modifier les sources, puis régénérer ; ne pas éditer ce fichier.


## analysis/__init__.py

Analysis: understands the collected data and organises it in the database (parsing, identities, media


## analysis/alerts.py

Alerts: a pinned favourite overtaken, unranked new releases, stale sources — and their Telegram notification.

- `record(conn, kind: str, task: str, subject: str, evidence: dict, status: str, role: str='')` — Insert or refresh an alert; returns True when it is new. The owner's verdicts are never overwritten; a
- `_unit_cost(offers: list[dict], interface: str, modes: list[str] | None=None)` — 
- `_callable_via(offers: list[dict])` — Providers that can really run the model: a chat offer Walter has no endpoint for (2026-11-21: Kie sells
- `_board_rows(conn, snaps: dict, benchmark: str, bench_task: str)` — 
- `_order(rows: list[dict])` — Distinct models of a board, best first (variants of one model count once).
- `new_best(conn, run_id: int, chg: dict | None=None)` — A new #1 for a specialised task is only PROPOSED (2026-10-16: « je dois toujours appuyer sur le
- `top3(conn, status_for_new: str | None=None)` — A model entering the top 3 of a leaderboard in a domain the owner watches (interfaces they have preferences on).
- `_raw_measure(theirs: dict, mine: dict)` — {'raw': [challenger, pinned, unit]} for a latency / WER board, read as measured.
- `challengers(conn, status_for_new: str='open', only_task: str | None=None, only_role: str | None=None, chg: dict | None=None)` — Models that overtake one of the owner's pinned favourites on any leaderboard of that task
- `unranked(conn)` — Models released recently on a provider with no measurement on any leaderboard yet (one alert per model).
- `included_models(conn)` — Models the owner's subscriptions already contain, close enough to be useful and never tried here (owner,
- `stale_sources(conn)` — 
- `board_states(conn)` — Every weighted leaderboard and whether it can be read: {subject, tasks, source, last_ok, last_read, stale,
- `boards_down(conn)` — 2026-10-14: record when a leaderboard used by a task can no longer be read — the whole source
- `_hold_why(hold: dict | None, quota: dict | None)` — The owner's hold rule (2026-11-20) in words: same price as the declared tier, a better score.
- `tiers(conn, run_id: int | None=None, chg: dict | None=None)` — When the owner's method (nightly L1/L2/L3 in models.selection) designates another model x reasoning level than
- `adopt_orchestrator(conn, model_id: str)` — The owner adopted a new orchestrator: it is a Router poste, walter-llm follows the adoption (Hermes, which
- `nerfs(conn, run_id: int, chg: dict | None=None)` — An ACTIVE model (favourite, text tier, auto #1) lost score on a board of the task it is active for.
- `pareto(conn, run_id: int, chg: dict | None=None)` — A price drop (or a release) that puts a model on the text Pareto frontier.
- `billing(conn)` — Providers whose last probe found no credit left: one alert each, auto-cleared once topped up.
- `_watched_interfaces(conn)` — Interfaces the owner has a declared preference on: new unranked releases there are worth a message.
- `pending(conn)` — What goes to Telegram. Unranked releases are recorded but never sent (too many, unproven): a new model is
- `buyable(conn, model_id: str, interface: str, modes: list[str] | None=None)` — A provider really sells access to the model for this interface and Walter can call it: a route exists
- `auto_adopt(conn, only_task: str | None=None, only_role: str | None=None)` — Unlocked favourites follow the best (owner, 2026-11-16: padlock of the library page). For each preference with
- `set_lock(conn, task: str, role: str | None, locked: bool)` — Close or open the padlock of one active model. Opening a task the owner never declared first records the model
- `verdict(conn, alert_id: int, decision: str, note: str | None=None, role: str | None=None, _resolved: bool=False, by: str='owner')` — Record the owner's answer. 'adopted' on a challenger also pins the challenger as the new favourite.

## analysis/aliases_admin.py

Validated name links (aliases) — how the 48 h analysis agent fixes naming gaps between sources

- `_read()` — 
- `_write(doc: dict)` — Learned links belong to the instance: written where they are read from (identity.AUTO_ALIASES), except the
- `add(conn, key: str, model_id: str, reason: str, origin: str='agent')` — 
- `remove(key: str)` — 
- `listing()` — 

## analysis/catalog.py

Model cards: what a model does, what it costs per resolution, where to call it and how it ranks — and the

- `card(conn, model_id: str, interface: str, modes: list[str] | None=None)` — Everything known about one model on one interface, from the latest snapshots.
- `money(x: float)` — 0.0525 -> '0,053' ; 1.2 -> '1,2' (French decimals, 2 significant digits under 1 $).
- `price_text(c: dict)` — 
- `icon(c: dict)` — 🖼️ image, 🎬 video, 🗣️ voice, 🎵 music, 💬 text; 🔓 added for an unrestricted model.
- `line(c: dict)` — 

## analysis/changes.py

What CHANGED since the previous cycle — the only thing worth a Telegram message (2026-10-04).

- `_versions(conn, snapshot_id: int)` — Board -> version label of a snapshot. The first AA v5.0 snapshot (2026-10-28) only had `index_version`.
- `rebased_boards(conn, cur: int, prev: int)` — {board: {'before', 'after'}} for the boards whose version label changed. A label missing from the latest
- `_limit(board: str)` — 
- `recalculated_boards(old: dict, rows: list, labelled: dict)` — Boards AA recomputed without changing their version label (owner 2026-11-20: « faut faire attention au
- `_previous(conn, kind: str)` — 
- `events(conn)` — {'new': {model_id: [why]}, 'nerf': {model_id: [why]}, 'price_drop': {model_id: [why]},
- `changed(ev: dict, model_id: str)` — Reasons a model counts as news (new or cheaper).
- `rebased_intelligence(ev: dict)` — The reason to put every text tier to the owner again: the AA Intelligence Index changed version.
- `frontier_entrants(conn, run_id: int)` — Text Pareto frontier points of this run that were not on the previous run's frontier.
- `latest_snapshot_ids(conn)` — 

## analysis/decision_pareto.py

Decision models on three axes (2026-10-16): intelligence (AA Decision Index, higher), speed (median

- `points(conn, modes: list[str] | None=None)` — 
- `dominates(a: dict, b: dict)` — 
- `frontier(pts: list[dict])` — 
- `verdict(new: dict, current: dict | None, pts: list[dict])` — Where a newcomer stands: on the frontier?, models it dominates, models dominating it, the frontier itself.

## analysis/details.py

What each model can do (models.model_details), from catalogues the cycle already reads — no extra call, nothing

- `_openrouter(m: dict)` — 
- `_ids(conn, sid: int, provider: str)` — 
- `collect(conn)` — 
- `refresh(conn)` — 

## analysis/dossier.py

One JSON dossier per task, rebuilt at every refresh (models.dossiers): everything the router / orchestrator

- `build(conn, task: str, run_id: int, n: int=8)` — 
- `_ranking(conn, t: dict, pinned: set[str], n: int)` — Every measured model of the task in composite order (callable or not), the owner's pinned models always shown
- `build_all(conn, run_id: int)` — 
- `latest(conn, task: str)` — 

## analysis/identity.py

Deterministic model identities: every external key is normalised to (model_id, variant).

- `canon(base: str)` — Spelling-only normalisation shared by every namespace: glued family/version and '.0' versions.
- `_load_manual()` — aliases.json (hand-written) + config/aliases_auto.json (validated additions by the analysis agent).
- `reload()` — 
- `slugify(text: str)` — 
- `_variant_from_paren(name: str)` — 'Claude Opus 5.5 (xhigh with fallback)' -> ('Claude Opus 5.5', 'xhigh'); 'based on ...' notes are dropped.
- `_compact(text: str | None)` — 
- `stt_name(model: str, host: str | None=None)` — AA Speech-to-Text row name without its host: 'Whisper (L, v3, Turbo), Groq' -> 'Whisper Large v3 Turbo',
- `policy(model_id: str)` — ('unrestricted', base model) for uncensored / abliterated fine-tunes, else ('standard', None).
- `normalize(namespace: str, key: str, name: str | None=None)` — Return (model_id, variant) for an external key of a namespace (aa | da | mm | arena | openrouter | kie | codex).

## analysis/included.py

Every model the owner's subscriptions contain, whether the gateway already serves it or not (owner, 2026-12-22).

- `split(key: str)` — A catalogue id -> (model_id, level or ''): `gemini-helium-low` -> (gemini-helium, low), `gpt-6.2-sol` -> gpt-6-2-sol.
- `_gateway()` — 
- `models(conn)` — (provider, model_id) -> {status, levels: set or None when the catalogue does not list them}
- `to_test(points: list[dict], bench: dict, floor: float, answers: int)` — Included models worth one pass of our benchmark: on or near the overall frontier, or on or near the frontier of

## analysis/ingest.py

Writes a snapshot and its parsed rows, with identities (models.canonical / aliases).

- `_display_name(namespace: str, name: str | None)` — 
- `_apply_meta(conn, namespace: str, model_id: str, meta: dict | None)` — Open weights / licence: 'open' from any source wins (Arena licence, AA open_weights, a Hugging Face id);
- `_ensure_identity(conn, namespace: str, key: str, model_id: str, vendor: str | None=None, name: str | None=None)` — 
- `_f(v)` — 
- `_insert_endpoints(conn, sid: int, doc: dict)` — Hosts behind OpenRouter (research.prices.openrouter_endpoints) -> models.endpoints, prices in $/M tokens.
- `_insert_rows(conn, sid: int, kind: str, doc: dict)` — (Re)derive benchmarks/offers of one snapshot from its raw document with the current identity rules.
- `store(conn, kind: str, doc: dict, fetched_at: datetime, url: str)` — Insert the snapshot (deduplicated by content) and (re)derive its rows. Returns (snapshot_id, is_new).

## analysis/knowledge.py

The owner's model knowledge and the intent-aware decision built on it.

- `load(now: datetime | None=None)` — The owner's declarations, dated tiers applied (docs/PLAN.md lot 3, 2026-12-22): `levels.<task>.<Lx>.next` = {at,
- `_dated(doc: dict)` — 
- `_date(text)` — 
- `unreadable_dates()` — Dated tiers that will never apply: a date that is not one, or a pin without its reasoning.
- `set_level(task: str, level: str, pin: str, why: str, provider: str | None=None, description: str | None=None, evidence: str | None=None, fallback=KEEP, when_quota_spent=KEEP)` — One writer for the owner's declared text tiers (knowledge.json "levels"), the source `declare` re-applies
- `norm(text: str)` — 
- `hits(text: str, signals: list[str])` — 
- `declare(conn, doc: dict | None=None)` — Apply knowledge.json: profiles, roles (favourites per objective), retired roles, affinities. Idempotent.
- `affinity(conn, model_id: str, task: str)` — 
- `tie_margin(unit: str | None)` — 
- `tie_break(conn, task: str, rows: list[dict], score='quality', unit='quality_unit')` — Close calls: every model within the tie margin of the current leader forms a group; inside the group
- `level_chain(task: str, level: str | None)` — The owner's ordered fallbacks of a text tier (22/12/2026): « model_id/variant », one per subscription. One list for
- `specialists()` — The owner's rule for specialised text tasks (22/12/2026), or {} when none is declared: `included_bonus` (points of
- `level_fallback(task: str, level: str | None)` — Declared fallback (model_id/variant) of a text tier, used when every route of the pinned model fails.
- `level_when_quota_spent(task: str, level: str | None)` — Declared model (model_id/variant) of a text tier once every account of its model's subscription is spent.
- `declared_fallbacks(model_id: str, task: str, level: str | None, require: str | None)` — Models the owner declared to run when every provider of `model_id` failed, in order, as (model_id, variant):
- `effective_policy(conn, model_id: str)` — 
- `profile(conn, model_id: str)` — 
- `_role_line(conn, task: dict, p: dict)` — 
- `decide(conn, task: str, intent: str, level: str | None=None, jev: dict | None=None)` — Free-text request -> role (objective) -> favourite model -> route, workflow and a brief for the orchestrator.

## analysis/media.py

What a media offer actually sells: generation mode(s), output resolution, audio, and a comparable unit price.

- `resolution(text: str, tier_label: str='')` — 
- `resolution_rank(res: str | None)` — Sort key: 480p < 720p < 1080p ~ 1K < 2K < 4K.
- `audio(text: str)` — 
- `classify(interface: str, label: str, input_modalities: list[str] | None=None)` — Classify one offer. `label` is the provider's own SKU text (without the model id); `input_modalities`
- `norm_price(interface: str, unit_price: float | None, unit: str | None, label: str)` — Price in the interface's comparable unit; 'per video' with an explicit duration ('10s', '6.0s') -> per second.
- `compatible(offer_modes: list[str] | None, wanted: list[str] | None)` — A generation offer fits a task when it declares one of the task's modes; a generic SKU (no declared mode)
- `short_modes(modes: list[str])` — 

## analysis/needs.py

What each poste really uses (models.poste_needs) and whether a challenger can do it (owner 2026-11-22: D1.2 Ultra

- `_journal_lines(tail_bytes: int=TAIL_BYTES)` — 
- `_split(task: str)` — 
- `observed(window_days: int=WINDOW_DAYS, lines: list[bytes] | None=None)` — 
- `declared_decision_kinds()` — 
- `refresh(conn, window_days: int=WINDOW_DAYS)` — 
- `fit(conn, task: str, model_id: str, level: str | None=None)` — What the poste uses that `model_id` keeps, loses, or no free catalogue says. -> {"kept", "lost", "unknown"},
- `_features(d: dict | None)` — 
- `compare(conn, task: str, challenger: str, current: str | None, level: str | None=None)` — The poste's real use checked on the challenger (`fit`), plus what the current model can do that the challenger

## analysis/pareto.py

Pareto mathematics of the text tiers: the cost/score frontier with epsilon and pragmatic pruning

- `finite_number(value: Any)` — 
- `compact_frontier_row(row: dict[str, Any], score_field: str, cost_field: str)` — 
- `_log_cost_slope(left: dict[str, Any], right: dict[str, Any], score_field: str, cost_field: str)` — 
- `supported_frontier(frontier: list[dict[str, Any]], score_field: str, cost_field: str)` — Keep supported Pareto points on score versus logarithmic cost.
- `standout_frontier(frontier: list[dict[str, Any]], score_field: str, cost_field: str, minimum_knee_strength: float=2.0)` — Keep endpoints and local knees relative to strict-frontier neighbors.
- `select_value_anchor(supported: list[dict[str, Any]], score_field: str, cost_field: str)` — Select the strongest global knee on the supported Pareto frontier.
- `build_upgrade_ladder(strict: list[dict[str, Any]], value_anchor: dict[str, Any], score_field: str, cost_field: str, display_cost_field: str | None=None)` — Build the raw-cost concave envelope above a global value anchor.
- `compact_frontier_rows(rows: list[dict[str, Any]], score_field: str, cost_field: str)` — 
- `epsilon_prune(frontier: list[dict[str, Any]], score_field: str, cost_field: str, min_score_gain: float, max_cost_premium_pct: float)` — Remove a cheaper frontier row when a near-priced, better row exists.
- `pragmatic_prune(rows: list[dict[str, Any]], score_field: str, cost_field: str, min_gain: float, max_incremental_cost_per_score_point: float)` — Filter low-gain and high-marginal-cost steps against retained neighbors.
- `make_frontier(rows: list[dict[str, Any]], score_field: str, cost_field: str, minimum_score: float, min_gain: float, epsilon_score_gain: float, epsilon_cost_premium_pct: float, minimum_knee_strength: float, max_incremental_cost_per_score_point: float=0.75)` — 
- `ladder_knee(tiers: list[dict[str, Any]], min_drop: float=2.0)` — Return the upgrade-ladder tier just before the sharpest fall in marginal return.

## analysis/parse.py

Understanding a snapshot: leaderboard rows -> models.benchmarks, catalogue rows -> models.offers.

- `_num(value: Any)` — 
- `_mm_unit_price(row: dict)` — AA list price normalised to the provider units we compare against (reference only, never 'callable').
- `aa_decision_slug(row: dict)` — AA Decision row key 'host_model'. AA renamed `slug` to `contestantSlug` (same values) between 2026-11-23 and 11-25 and added
- `parse_benchmarks(kind: str, doc: dict)` — 
- `_or_name(name: str | None)` — 'Black Forest Labs: FLUX.3 Image' -> 'FLUX.3 Image'; short names keep their vendor ('MiniMax H3', 'HeyGen Video 1').
- `_kie_interface(rec: dict)` — 
- `_media_fields(interface: str, label: str, unit_price: float | None, unit: str | None, inputs: list[str] | None=None, tier_label: str='')` — What the offer sells (media.classify) and its price in the interface's comparable unit.
- `parse_offers(kind: str, doc: dict)` — 

## analysis/plan_advice.py

What each subscription is worth, and what the next one should be (owner, 2026-12-22: « jouer avec les abonnements »).

- `next_renewal(since: str | None, today: date)` — The next monthly anniversary of the subscription (the last day of a shorter month).
- `peaks(readings: list[dict], now: datetime, raised=lambda start, end: False)` — Highest use of each weekly window that ran to its end, oldest first (one the vendor or the owner reset early says
- `advise(points: list[dict], conf: dict, plans: dict[str, dict], pinned: dict[str, str] | None=None, settled: bool=True)` — pinned: level -> "model_id/variant" routed today. plans: provider -> {price, buy_price, weeks: [[peaks per account]], accounts}; -> provider -> levels + verdict
- `propose(conn, now: datetime | None=None)` — 

## analysis/points.py

Weekly quota points of calls another module lists (Walter Memory's share of a subscription, owner 23/12/2026).

- `of(calls: list[dict], measured: dict, prices: dict)` — 
- `answer(conn, calls: list[dict])` — 

## analysis/postes.py

Fiches de poste: which model fits a JOB (orchestrator, agent worker), not only a task.

- `_board(conn, snaps: dict, benchmark: str, task: str)` — 
- `_access(conn, snaps: dict)` — 
- `rank(conn, poste: str, limit: int=8)` — 

## analysis/real_usage.py

Real use of each model x reasoning level (docs/PLAN.md, lot 1, 2026-12-22): what a work costs in subscription quota,

- `call_points(call: dict, measured: dict, prices: dict)` — Weekly points of one call; None when its model has no measured quota or no list price.
- `summarise(works: list[dict], calls: list[dict], points)` — 
- `table(conn, days: int=30)` — 
- `gaps(calls: list[dict], card=cards.card)` — Per model x provider: share of the previous request re-read from cache in real conversations (one run, at least
- `cache_gaps(conn, days: int=7, since: str | None=None)` — `since` = only the calls after a restart: a corrected gateway is not judged on what it did before.
- `text(rows: list[dict])` — 

## analysis/recommend.py

A recommendation in the proposal message (2026-10-16: « à la place de 'meilleur sur les 3 axes', ajoute

- `_per_call(point: dict)` — Same basis for both models: AA cost per task (AA cost per 1M tasks / 1e6).
- `_volume(conn, task: str)` — Decisions per day attributable to this task over the last 14 days.
- `facts(conn, alert: dict, new: dict, cur: dict)` — 
- `fallback_text(new: dict, cur: dict)` — 
- `recommendation(conn, alert: dict, new: dict, cur: dict)` — Stored in the alert's evidence ('reco'); computed once.

## analysis/refresh.py

The router's cycle as the analysis runs it: research collects (or the latest snapshots are re-derived), then the

- `rederive(conn)` — Re-derive the latest snapshot of every source with the current identity rules (no network).
- `refresh(notify: bool=True, dry_run: bool=False, skip_collect: bool=False)` — 

## analysis/route_plan.py

Proposed order of subscription routes per level (owner, 2026-12-22). A PROPOSAL: nothing here changes a route.

- `rules()` — 
- `choose(pool: list[dict])` — The cheapest, or the smartest of those that cost the same.
- `surplus(sub: dict, now: datetime | None=None)` — sub: {weekly_used, session_used, resets_at}
- `eligible(points: list[dict], conf: dict, level: str)` — Points above the fallback floor and not vetoed. Inside one subscription an estimated quota never competes with a
- `order(points: list[dict], meters: dict, bench: dict | None=None, now: datetime | None=None, conf: dict | None=None)` — {level: {"live": [routes], "background": [routes]}} from yield_pareto.points and the live meters per provider.
- `meters(conn)` — provider -> the account whose week ends first among those with quota left.
- `lost(conn, days: int=28)` — sub_id -> quota points lost at each weekly reset seen in the readings (a plan that often loses many is a
- `propose(conn)` — 

## analysis/scoring.py

One quality score per task from several leaderboards (AA, Arena, Design Arena, BridgeBench...).

- `_reliability(row: dict)` — 
- `board_quality(rows: list[dict])` — Best row per model on one board, with its 0-100 quality and rank.
- `composite(conn, task: str, snaps: dict | None=None)` — Every model measured on at least one board of the task, best composite first.

## analysis/select.py

Compute ranked candidates per task from the latest snapshots, on the cheapest *real* price.

- `latest_snapshots(conn)` — 
- `board_snapshot(conn, snaps: dict[str, int], benchmark: str, bench_task: str)` — Snapshot to read one board from: the latest of its source, or — when the board is empty there (page changed,
- `load_offers(conn, snaps: dict[str, int])` — 
- `blended(offer: dict)` — AA's blended token price: 3 parts input, 1 part output.
- `load_subscription_costs(conn)` — Cost price of each model through the owner's subscriptions (owner, 2026-11-16: ModelDial's measured quota, see
- `_family(model_id: str)` — (line, version) of a model id: gpt-6-2-sol -> (('gpt', 'sol'), (6, 2)); claude-opus-5-5 -> (('claude', 'opus'), (5, 5)).
- `_list_price(offers: list[dict])` — 
- `estimate_from_predecessor(measured: dict, offers: dict)` — Owner, 2026-11-20: a new model of a subscription that ModelDial has not measured yet takes the measured ratio of
- `route_cost(route: dict)` — Real cost of a chat route: the cheaper of its best paid offer and its subscription's cost price.
- `chat_route(offers: list[dict], list_cost: float | None, modes: list[str] | None=None)` — Cheapest paid route for a chat model, scaling AA's list-price task cost by the provider/list price ratio.
- `_fields(o: dict)` — Stored classification of an offer (models.offers columns), or computed from its key when absent.
- `decision_route(offers: list[dict], modes: list[str] | None=None)` — Cheapest Decisions-API offer (decision models are billed on input tokens only) that reads every input the
- `media_list_costs(conn, snaps: dict[str, int])` — AA's list price of a media model in the interface's comparable unit (image: $/image, video: $/second), from its
- `_token_billed(o: dict)` — 
- `media_route(offers: list[dict], interface: str, modes: list[str] | None=None, list_cost: float | None=None)` — Cheapest generation offer in the interface's comparable unit (video per second, image per image), restricted
- `_intelligence_index(conn, snaps: dict[str, int], offers: dict[str, list[dict]])` — 
- `_row(task: str, level: str, rank: int, cand: dict, **extra)` — 
- `_ladder(cands: list[dict], minimum_score: float, cost_cap: float)` — 
- `_on_subscription(p: dict)` — The point's real cost is a subscription's cost price (not a paid route).
- `_sub_of(p: dict)` — Which subscription serves the point at its cost price (two Claude accounts = one route provider).
- `_without_subscription(pts: list[dict], provider: str)` — The same points once `provider`'s subscription is spent: its models at their best paid price, or gone.
- `_spent_fallback(pts: list[dict], p: dict, level: str, picked: dict)` — The tier's pick once `p`'s subscription is spent (the 16/11 rule on the remaining pool, else the method).
- `_quota_info(pts, p, level, picked, method_pick)` — 
- `_tier_rows(cands: list[dict], pins: dict | None=None)` — The owner's three text tiers (tiers.py) on the AA frontier of callable model x reasoning level, real costs.
- `_best_by_composite(conn, t: dict, snaps: dict, offers: dict, cands: list[dict], n: int=6)` — 'best' level: callable models ordered by the weighted multi-board score (scoring.composite).
- `family(model_id: str)` — 'gpt-image-2-5-sunburst' -> ('gpt-image', (2, 5), 'sunburst'); 'gpt-image-2' -> ('gpt-image', (2,), '').
- `same_line(model_id: str, newer_id: str)` — newer_id is a later version of the SAME product line: same prefix, higher version, and it keeps every product
- `_executable_first(conn, t: dict, ranked: list[dict], offers: dict)` — The owner (2026-10-14, logo): the best measured model must be one Walter can run; and when a newer version of
- `general_points(conn)` — Every callable model x reasoning level on the AA Intelligence Index with its real cost per AA task (the cloud
- `_declared_tiers(conn)` — The owner's declared text tiers as pinned (knowledge.json "levels", re-applied to preferences each cycle).
- `compute(conn)` — 
- `save(conn, run_id: int, rows: list[dict])` — 

## analysis/telegram.py

Telegram side of the alerts: one message per piece of news with its buttons (2026-10-16 owner's format: header

- `_challenger_line(conn, a: dict)` — 
- `_short_board(name: str)` — 
- `_fr(x, digits: int)` — 
- `_head(c: dict)` — 
- `_money_line(c: dict)` — 
- `_why(e: dict)` — 
- `_pin(conn, task: str, role: str | None)` — 
- `_standing(conn, task: str, model_id: str | None)` — The model's line in the task's latest ranking: {rank, composite, callable, providers}.
- `_plans(c: dict)` — 
- `_cost(c: dict, cur: dict | None)` — One cost line comparing the proposed model with the one in use, and its sign: -1 cheaper, 0 same, +1 dearer.
- `_sign(r: float | None)` — 
- `_ratio_fr(r: float)` — 
- `_usable(conn, a: dict, c: dict)` — 
- `_verdict(gain: float | None, cost: int | None, usable: bool, caveat: str | None)` — 
- `_obsolete(conn, a: dict)` — A proposal overtaken since it was sent (the padlock moved the task, or another answer did): clicking « Passer »
- `_effects(kind: str, new: str, cur: str, where: str, extra: str='', usable: bool=True)` — 
- `_ord(n)` — 
- `_unusable(conn, a: dict)` — A proposal nobody could run (no provider wired): only « Garder » is offered.
- `_title(task_label: str, role: str | None)` — 
- `_proposal(conn, a: dict, c: dict, cur: dict, task_label: str, role: str | None, gain: float | None, quality: str, caveat: str | None=None, where: str | None=None, extra: str='')` — 
- `_ranks(r: dict | None, r_cur: dict | None)` — 
- `_challenger_group(conn, group: list[dict])` — One new model beating one of the owner's choices (several roles of one task are one message).
- `_new_best(conn, a: dict, task: dict)` — 
- `_tier(conn, a: dict)` — 
- `_nerf(conn, a: dict, task: dict | None)` — 
- `_pareto(conn, a: dict)` — 
- `_short(text: str | None, n: int)` — At most n characters, cut after a whole sentence when one ends late enough (a cut sentence loses its point).
- `_plan_block(a: dict)` — 2026-10-22: a billing e-mail differs from the declared plans, or news about a plan the owner has.
- `_advice_block(a: dict)` — The Router guardian's advice (2026-11-20): what it saw, what each answer does.
- `_board_down(conn, a: dict)` — 
- `_block(conn, a: dict)` — 
- `_decision_block(conn, a: dict, task: dict)` — Decision model proposal, short (2026-10-16: « trop gros, des informations inutiles »): who replaces
- `_group_key(conn, a: dict)` — 
- `_board_fr(key: str)` — 'Arena text_to_video' -> 'Arena vidéo depuis texte'.
- `_modes_fr(modes: list[str])` — 
- `_origin(e: dict)` — 'nouveau chez kie' -> 'Nouveau chez Kie'.
- `_price_lines(c: dict, current: dict | None=None)` — One line per resolution with its cheapest provider, then the current model's entry price.
- `_per_m(c: dict)` — One price per million tokens to compare two models: input only for decision and rerank models (their output
- `_token_compare(c: dict, current: dict | None)` — 2026-11-21 (owner): « 1 point de mieux mais quasiment 3 fois plus cher » must be in the message itself.
- `_route_line(conn, a: dict, c: dict)` — '🔁 Fournisseurs : Kie → OpenRouter · Secours : Wan 3' for a media model (what would run if adopted).
- `render(alerts: list[dict], conn=None, typed: bool=False)` — 
- `render_each(alerts: list[dict], conn=None, typed: bool=False)` — One message per piece of news (2026-10-16: « 2 messages différents, pas un gros message »).
- `_actionable(a: dict)` — 
- `keyboard(conn, alerts: list[dict])` — 
- `_name(conn, model_id: str | None)` — 
- `_button_text(conn, a: dict, label: str, code: str)` — '✅ Passer à Grok Imagine Video 1.5' / '✖️ Garder MiniMax H3' (names, not numbers: several news per message).
- `send_with_buttons(text: str, rows: list[list[dict]])` — Through Walter's own Telegram door (lot E6, 2026-11-10: `walter-telegram send`, no longer Hermes' bot): it
- `_pin_name(conn, pin: str)` — 
- `render_auto(changes: list[dict], conn=None)` — Information only, no button (owner 2026-11-16): models whose padlock is open switched by themselves.
- `notify_auto(conn, changes: list[dict], dry_run: bool=False)` — 
- `_assign_refs(conn, alerts: list[dict])` — Short numbers the owner can answer with (1, 2, 3…), unique among alerts still awaiting their answer.
- `notify(conn, dry_run: bool=False)` — 

## analysis/tiers.py

The owner's method for the three functional text tiers (declared 2026-10-02).

- `frontier(points: list[dict])` — points: {'model_id', 'variant', 'score', 'cost', ...}; strict Pareto frontier with 'marginal' filled.
- `_gain(a: dict, b: dict)` — Points per extra dollar going from a to b.
- `affordable(f: list[dict], floor: float=QUALITY_FLOOR, min_gain: float=CEILING_MIN_GAIN)` — The frontier up to its first point above the floor that buys less than `min_gain` points per extra dollar.
- `compute(points: list[dict], floor: float=QUALITY_FLOOR, band: float=CEILING_BAND, knee_drop: float=KNEE_DROP, min_gain: float=CEILING_MIN_GAIN)` — 
- `hold_price(points: list[dict], anchor: dict, band: float=HOLD_BAND, min_gain: float=HOLD_MIN_GAIN, allow=lambda p: True)` — The declared tier's successor at about its price: the best-scoring point costing at most (1 + band) x the
- `_best(ps)` — 
- `quota_levels(points: list[dict], in_pool, sub_of=lambda p: None)` — The owner's subscription rule (2026-11-16): the subscriptions are already paid, so L2 and L3 are sought among
- `above(points: list[dict], in_pool, base: dict)` — The subscription model above `base` (the tier just below) with the best gain from it — L3's pick once its own
- `price_steps(points: list[dict], floors: dict | None=None)` — {L1..L3: point | None}: the smartest model that gives at least the step's tasks per month (tie: more tasks). Only a

## analysis/yield_pareto.py

Intelligence against what OUR subscriptions buy: AA tasks per month and per dollar (owner, 2026-12-22).

- `quota_figure(info: dict, model_id: str)` — 
- `pareto(rows: list[dict])` — Mark each row `frontier` (nothing at least as smart yields more) or `near`.
- `points(conn, measured: dict | None=None, included_models: dict | None=None)` — One row per model x level each subscription CONTAINS (analysis/included.py), served today or not (`status`).

## cli.py

walter-router CLI: migrate | refresh | pick | prefer | alerts | verdict | status | route | run | web …

- `feedback(conn, model: str, rating: int, task: str | None, note: str | None)` — 
- `_instance_env()` — LOG, CONTROL_ENV, LIBRARY_URL and PORTAL_PAGE, as shell assignments (the analysis prompt rendering left with the cycle
- `build_parser()` — 
- `main(argv: list[str] | None=None)` — 

## documentation.py

Reproducible reference documentation. Metadata only; never read provider/account payloads.

- `database(conn)` — 
- `source_files()` — 
- `normal(value)` — 
- `inventory()` — 
- `cli_reference()` — 
- `_neutral_metadata(value, owner)` — Remove the active owner's address form from public descriptive catalog metadata.
- `collect(offline=False)` — 
- `cell(value)` — 
- `render(c)` — 
- `maintain(write=False, offline=False)` — 

## guardian/__init__.py

Guardian of the Walter Router: keeps the module working without the owner (2026-10-26), and since 2026-11-21 the


## guardian/__main__.py

walter-router-guardian check | run [--no-agent] [--no-tests] [--no-notify] [--dry-run] | status

- `main(argv: list[str] | None=None)` — 

## guardian/advice.py

The Router guardian's « advice » mission (owner, 2026-11-20: « le router doit avoir un vrai agent intelligent qui

- `_pin(model_id, variant)` — 
- `_aa(conn, model_id: str, variant: str)` — 
- `_routes(conn, pin: str | None)` — 
- `state(conn, trigger: str='manual', extra: dict | None=None)` — Everything the guardian needs to advise, compact and in one snapshot of the index.
- `challengers_to_send(conn)` — The proposals step 3 of the cycle is about to send (status open): each with the current choice, the scores and
- `notes_to_alerts(conn, v: dict | None)` — `challenger_notes` of the verdict → evidence.agent_note of each open challenger, shown as « 🧠 Le Router ».
- `_cycle_facts(conn)` — What the former cycle analyst read: sources, providers, name candidates, price moves, health, existing links.
- `brief(st: dict, budget: int=BUDGET, start: float | None=None)` — The mission's instructions (advice-brief.md, readable and editable) and the state; agent.goal puts the identity
- `verdict_of(output: str)` — The agent's closing JSON: the last object carrying `proposals`.
- `_callable(conn, task: str, pin: str)` — 
- `validate(conn, action: dict)` — None when the action can be applied as is, else why not.
- `subject(action: dict, title: str='')` — One proposal = one action: the same action proposed twice is the same alert (a refusal stays a refusal). A note
- `apply(conn, action: dict, note: str)` — The owner adopted the guardian's advice: one action through the Router's usual writers.
- `record(conn, verdict: dict, run: dict)` — The guardian's proposals as 'advice' alerts (open → sent on Telegram); refused actions are kept in the run log.
- `_log(entry: dict)` — 
- `temporary_offers(v: dict | None)` — The offers the agent read on the vendors' pages, recorded in the register once checked (plan/promotions.py).
- `cycle_report(conn, v: dict | None, ran: dict, *, add=None, log_dir: Path | None=None, now: datetime | None=None)` — The cycle's part of the verdict: name links applied through the validated add, report written.
- `run(trigger: str='manual', extra: dict | None=None, dry_run: bool=False, notify: bool=True, budget: int=BUDGET)` — One advice pass of the guardian. trigger 'cycle' = step 2 of the 48 h cycle (names, sources, report; `notify=False`: step 3's
- `launch(trigger: str, extra: dict | None=None, delay: int=0)` — Start a run in its own transient unit (the cycle or the Telegram click never waits for it). One at a time.

## guardian/agent.py

The Router's agent (owner, 2026-11-21): « il doit s'identifier comme le Router, il fait partie intégrante de ce

- `owner_rules()` — The owner's own rules for the agent (lines « - … » of the instance file); they win over the rest.
- `identity()` — Who the agent is, what Walter and the Router are, the owner's rules (agent.md + instance rules).
- `goal(mission: str)` — The identity first, then the mission's own brief.
- `_engine_token()` — 
- `delegate(mission: str, key: str, *, task: str='general', level: str | None=None, budget: int=900)` — One mission of the Router's agent on Walter Engine (Engine API, the declared door to the runtime).

## guardian/checks.py

Deterministic detection: what is wrong with the module right now. No model is called here.

- `sources(conn)` — 
- `boards(conn, sources_down: set[str]=frozenset())` — A leaderboard empty in the latest read of a source that was read fine (2026-12-01, owner: AA Decision stayed
- `cycle(conn)` — 
- `provider_side(detail: str)` — 'ours' (the request looks wrong: repairable here), 'account' (key, credit: the owner's), 'external'.
- `credits(conn)` — 
- `providers(conn)` — 
- `dirty_paths(root=None)` — Files with uncommitted changes in the live module (someone's work in progress), relative to its root.
- `run_tests(root, timeout: int=TEST_TIMEOUT)` — The module's test suite in `root`: {ok, failures: {node id: one-line reason}, tail}.
- `tests(root=None, skip: frozenset[str]=frozenset())` — Failing tests, except those whose test file is itself someone's uncommitted work (still being written) and
- `docs_check()` — `walter-router docs --check`: the generated reference against code and schema. {} when the installed version
- `docs()` — 
- `padlocks(conn)` — Invariant of the open padlocks (owner 2026-11-16/20): the model in use is the best callable one of its
- `_gateway_started()` — When walter-llm last started (UTC ISO), "" when unknown: only the code in service is judged.
- `claude_cache(journal=None, since: str | None=None)` — Does each step of a Claude conversation read the previous one from the prompt cache? Nothing fails when it does
- `cache_gaps(conn)` — A model whose conversations re-read much less than its card says (docs/PLAN.md 2.4). Claude has its own finer
- `dated_tiers()` — A planned tier change that can never happen (owner's dated tiers, 2026-12-22): the tier silently stays.
- `detect(conn, with_tests: bool=True)` — 

## guardian/repair.py

Repair of one incident by the guardians' common repair agent (2026-11-20).

- `_git(cwd: Path, *args: str, check: bool=True)` — 
- `agent(incident: dict, tried: str='')` — The common repair agent on this incident (blocking): {ok, verdict, model, engine…}.
- `regenerate_docs(message: str)` — Generated reference out of date: regenerate it (no model), and commit the regenerated files alone, unless one
- `prune(days: int=7, keep: set[str]=frozenset())` — Old work folders of the guardian go (the former copies of the module included).

## guardian/run.py

One guardian pass: detect, follow incidents, act, tell the owner only what is worth it.

- `_now()` — 
- `_age_h(ts)` — 
- `sync(conn, problems: list[dict], tests_checked: bool)` — Open or refresh one incident per problem; close those no longer seen (a test incident only when the
- `_set(conn, inc: dict, status: str, verdict: dict | None=None, attempt: bool=False)` — 
- `_padlock(conn, inc: dict)` — An open padlock not on its #1: the adoption goes through the usual path (a proposal compared with the model in
- `reread_source(kind: str)` — The router's own read of one source (writes its snapshot when it works).
- `board_still_empty(conn, inc: dict)` — Read the board's source again (a fixed reader re-derives the same page too), then look at the board itself.
- `_needs_agent(inc: dict)` — 
- `_tried(inc: dict)` — 
- `still_broken(conn, inc: dict)` — The incident's own check, run again after the agent: its word is never enough.
- `_repair(conn, inc: dict, dry_run: bool)` — The guardians' common repair agent (walter-guardian repair) on this incident, then its own check again.
- `_docs(conn, inc: dict, dry_run: bool)` — Generated reference: regenerated mechanically, never by the agent; quiet when it works.
- `handle(conn, inc: dict, budget: list[int], dry_run: bool=False)` — 
- `_message(inc: dict)` — What the owner reads, once per outcome; None = nothing worth a message.
- `notify(conn, incidents: list[dict], send: bool=True)` — 
- `run(agent: bool=True, tests: bool=True, send: bool=True, dry_run: bool=False)` — 
- `status()` — 

## health.py

Health of the Walter Router module: last refresh, source ages, providers, subscriptions, dossiers (`walter-router

- `status()` — 
- `health()` — Is the router fed and usable? ok=False lists what is wrong (used by walter_health and the failure alert).
- `notify_failure()` — Called by systemd OnFailure: tell the owner on Telegram that the nightly refresh failed (one short message).

## instance.py

What the Router needs from the active Walter instance, asked through its public interface (`walter instance`).

- `_walter(*args: str)` — 
- `_show()` — 
- `owner()` — How messages, notes and prompts name the person this instance serves (its declared address form).
- `config_path(name: str)` — An instance's own Router file (config/router/<name>) when it has one, else the shipped default.
- `host()` — Host bindings of the instance (config host.json): runtime profiles, cron jobs, publishing helpers.
- `gateway_journal()` — The walter-llm journal, resolved as the gateway does: the instance's config/llm/gateway.json first, the shipped
- `_expand(value: str)` — 
- `host_path(key: str)` — A path binding of host.json (absolute, ~/ or @instance/); None when the instance has none.
- `own_file(name: str)` — Where the instance keeps its own copy of a Router file it writes (config/router/<name>).
- `media_dir()` — Where the Router writes the media it generates (host.json `media_dir`, default
- `secret_value(name: str)` — A key the Router component is granted under NAME (Walter Secrets: instance accounts/<id>.toml, `allow` + [env],
- `codex_session()` — W.Alter's own Codex subscription session (grant `codex-subscription`, renewed by the Codex CLI through
- `state_file(name: str)` — A file the Router generates for the instance (state/router/<name>), e.g. the agents' brief.

## interface/__init__.py

Interface: the model library page (English, French), rebuilt and published after every change.


## interface/cost_modes.py

« Intelligence et coût » of the Portal overview: the same models priced three ways (owner, 2026-12-23).

- `_family(model_id: str)` — 
- `_offer(offers: list[dict], provider: str)` — The provider's cheapest chat offer: prices per million tokens, cached input included when published.
- `build(bench: list[dict], offers: dict, quota: list[dict])` — {mode: rows best first}, each row with `cost` ($ per AA task) and `best` (nothing smarter is cheaper).
- `load(conn)` — 
- `_dec(x: float, digits: int=1)` — 
- `_ticks(lo: float, hi: float, most: int)` — 
- `_yield(cost: float)` — 
- `_title(r: dict, effort: dict, short)` — 
- `_away(box: tuple, x: float, y: float)` — Distance from a point to a label's box.
- `_svg(rows: list[dict], levels: dict, names: dict, W: int, H: int, cls: str, tip)` — 
- `_cells(mode: str, r: dict)` — The columns proper to a mode, in the order of HEADS.
- `_table(mode: str, rows: list[dict], levels: dict, effort: dict, short, dots)` — 
- `_missing(data: dict, short)` — The best models Kie does not sell, so that their absence is not read as a bad rank.
- `render(data: dict, levels: dict[tuple, str], effort: dict, short, dots)` — `levels`: {(model_id, variant): 'L1'}. The first mode shows; JS switches the panes.

## interface/library.py

The model library as the owner reads it (2026-10-14): per task and category, the model in use, who chose it, the

- `provider_label(route: dict)` — Gateway-only routes have no direct Hermes provider; show their actual provider name.
- `subscription_label(routes: list[dict])` — Name the actual subscription instead of labelling every subscription as Codex.
- `_name(conn, mid: str | None)` — 
- `best_hosts(conn)` — model_id -> usage (interactive | background) -> cheapest usable host behind OpenRouter (models.best_endpoints).
- `_chat_price(offers: dict, mid: str, prov: str, hosts: dict | None=None)` — 
- `_route_price(route: dict, offers: dict, mid: str, hosts: dict)` — Price of one chat route as Walter pays it: a subscription at its cost price per token (plan price / API value it
- `_media_price(offers: dict, mid: str, prov: str, interface: str)` — 
- `sel_model_id(route: dict)` — Canonical model id of an execution route ('openai/gpt-6.1-sol', 'gpt-6-1-sol' -> 'gpt-6-1-sol').
- `_service_price(offers: dict, mid: str, prov: str, iface: str)` — 
- `boards_of(conn, task: str)` — « Arena vidéo depuis texte 50 % · AA vidéo depuis texte 50 % » (fr, en): the weighted leaderboards behind the
- `_decision_route(conn, mid: str, price: str, provider: str)` — (providers of the decision model in use, models tried after it), read from the chain the calls really follow.
- `rows(conn)` — 
- `render(rs: list[dict])` — 
- `_context(conn)` — 
- `render_html(rs: list[dict], ctx: dict)` — 
- `portal_page()` — The library drawn for Walter's Portal (« Modèles » panel, 2026-12-01), next to the site build, never deployed to
- `write_portal(conn, rs: list[dict] | None=None, ctx: dict | None=None)` — 
- `differs(new_html: str, published_html: str | None)` — The page says something new (its generation time aside).
- `follow(conn)` — Guardian pass (2026-11-20): the page tracks quotas, routes and choices that move between two 48 h cycles;
- `publish(conn, deploy: bool=True)` — Rebuild the library page in the instance's build folder (host.json site_build) and deploy it to Cloudflare

## interface/notifications.py

The Router's notifications in the Portal (Monsieur 01/12): the bell of the model library shows the messages the cycle

- `_hidden_path()` — 
- `hidden()` — 
- `_save(ids: set[int])` — 
- `_split(body: str)` — 
- `_body(text: str)` — 
- `items(conn)` — Newest first, red boards-down on top; one entry per Telegram message (same grouping).
- `hide(conn, ids: list[int] | None=None)` — Clear messages from the Portal list: the given ones, or (no ids) every read one that waits for nothing. A message

## interface/page.py

Library web page (v3, 2026-10-14: « le design fait trop IA, pas pro » ; v4 2026-11-16 « plus lisible » : level cards, task rows in three zones, first provider in clear and the rest folded, long lists folded).

- `_portalize(page: str)` — Portal variant: headings without their leading emoji (the Portal draws no emoji in its chrome).
- `_lock(task: str, role: str | None, locked: bool)` — Padlock of one active model (owner 2026-11-16), sent to /api/lock (Access + HMAC), applied by walter-router lock.
- `_steps(text: str | None)` — 'Claude Pro ≈ 0,068/0,34 $/M (prix de revient, …) → Kie 1,6/8 $/M' -> [(name, price, detail), …]
- `_route_block(providers: str | None, fallback: str | None=None)` — First provider in clear, the rest folded under « Ensuite : … », fallback on its own line.
- `aa_frontier(points: list[dict])` — The Pareto frontier of the same points priced at AA's official cost — the owner's method (tiers.frontier, same
- `_chart(points: list[dict], frontier: list[dict], levels: dict[str, dict], key: str='cost')` — 
- `_da(conn, rs: list[dict])` — 
- `_tasks(rs: list[dict])` — One task per row in three zones — task, model, providers — instead of a 7-column table (readable page v4,
- `_tok(n: float | None)` — 
- `_usd(x: float | None)` — 
- `_codex_observed(usage: dict | None)` — Visible token totals by caller, within the same window as the global quota.
- `_subscriptions(conn)` — Subscriptions pane (information only): our measurement on the owner's account + SemiAnalysis' plan values.
- `_pct(x: float | None)` — 
- `_consumption(conn)` — This week on each plan (owner, 2026-11-16: get every token the subscriptions offer): used, API value recovered,
- `_providers(conn)` — « Fournisseurs » pane (Monsieur 01/12): balance left on each prepaid provider, 7-day spend and how long it lasts,
- `_plan_costs(conn, names: dict[str, str] | None=None)` — Cost price of a token per plan (2026-10-22): what the router uses to price a subscription route. Plans shown by
- `_plan_facts(conn)` — Everything known about each plan, with its source (web research, billing mails, measures, the owner).
- `_plan_forms(subs: list[dict])` — Edit a plan, cancel it, or add one (2026-10-22). Sent to /api/plans (Access + HMAC), applied by
- `render(conn, rs: list[dict], ctx: dict, portal: bool=False)` — The library page; `portal=True` = the same page drawn for Walter's Portal (« Modèles » panel, 2026-12-01): Portal

## interface/portal_art.py

Drawings of the Portal's model library (`portal_view.py`): one illustration per task, one logo and one colour per maker.

- `maker(model_id: str)` — (key, logo, colour) of the company behind a model; an unknown one is its own maker, in grey.
- `_mark(logo_: str | None, name: str)` — 
- `logo(model_id: str, name: str='')` — 
- `provider_logo(name: str)` — 
- `tint(model_id: str)` — CSS variables of a card: the maker's colour and how strongly it lights the drawing's corner.
- `art(key: str)` — 
- `css()` — One class per logo file. White marks (`currentColor`) are painted in the page's ink, Qwen's dark blue is lifted.
- `L(d, s='#5a5a5a', w=3)` — 
- `R(x, y, w, h, f='#3a3a3a', r=4, e='')` — 
- `C(x, y, r, f='#3a3a3a', e='')` — 
- `P(d, f='#3a3a3a', e='')` — 

## interface/portal_view.py

The model library drawn for Walter's Portal (« Modèles » panel) — layout of 2026-12-23, cards.

- `_num(x: float | None, digits: int=0)` — 
- `_provider(name: str)` — 'Codex (abonnement)' -> 'Codex', 'Claude Pro (compte 2)' -> 'Claude Pro 2'.
- `_price(price: str, provider: str='')` — '≈ 0,045/0,23 $/M' -> '0,045 / 0,23 $' (per million tokens, said in the tooltip); other units stay.
- `_tip(price: str)` — 
- `_short(name: str)` — 
- `_dots(effort: str | None)` — 
- `_head(title: str, meta: str='')` — 
- `_models(r: dict, name_of)` — The model in use among its rivals, best first: the measured n°1, then the best model of every other maker.
- `_model(m: dict)` — 
- `_card(r: dict, title: str, drawing: str, page, name_of)` — One task on one card; the rest unfolds.
- `tasks(key: str, title: str, rs: list[dict], page, name_of=str)` — A task page: one grid of cards per family. `name_of` = display name of a model id (the rivals).
- `_weekly(conn)` — 
- `_when(iso: str | None)` — « sam. 26/12, 23 h 44 », in the owner's time zone (CARD_JS `rsWhen` writes the same).
- `_in(iso: str | None)` — « 3,6 j », or hours on the last day (CARD_JS `rsIn`).
- `_tz()` — 
- `_spare(resets: dict | None)` — The resets he can press himself: how many, until when.
- `_tiles(rows: list[dict], page)` — This week on each plan, small: share used, API value recovered, what is left and for how long.
- `home(conn, lvdata: list[dict], da: list[dict], pts: list[dict], page)` — 
- `_plan_tint(name: str)` — 
- `_capacity(conn, s: dict, models: dict, page)` — What the plan holds when used at 100 %, per model and per source (measures first).
- `subscriptions(conn, page)` — 
- `providers(conn, page)` — Same data block and live refresh as the site (`page._providers`); the cards come from CARD_JS.

## interface/providers.py

The Router's providers and what is left on each (Monsieur 01/12: « un onglet pour les providers avec les crédits

- `_get(url: str, headers: dict, data: bytes | None=None)` — 
- `_key(name: str)` — 
- `_openrouter()` — 
- `_kie()` — 
- `_nanogpt()` — 
- `_nace()` — 
- `spend(days: int=SPEND_DAYS, path=None)` — USD spent per journal provider over `days` (gateway journal; calls without a known cost count 0, so this is a
- `_state(left: float | None, readable: bool, error: str | None, days_left: float | None=None)` — « Bas » = under LOW_USD and not lasting LASTS_DAYS at the current pace (a small balance barely used is fine).
- `items(conn=None, live: bool=True)` — {providers: [...prepaid], subscriptions: [...], read_at}. live=False (page build, tests) reads no endpoint:

## interface/translate.py

English version of the library page (2026-10-14: « une version anglaise et française à choisir en bas »).

- `_text(t: str)` — 
- `_tag(tag: str)` — 
- `to_english(html: str)` — 

## llm/antigravity_oauth.py

Google AI Pro through Antigravity's own login: the Gemini protocol, tools, images and streaming (2026-12-16).

- `serves(route: dict, config: dict)` — This transport runs the route: switch `transport = "oauth"` and a Gemini model (others keep the CLI).
- `wire_model(model: str, effort: str | None, verified: list[str])` — The service's model id for a router model + reasoning level (the closest level the account offers).
- `_token()` — 
- `_user_agent(config: dict)` — The CLI's own client string (its version read once from the binary's --version).
- `_remaining(model: str, headers: dict)` — The model's remaining quota fraction (fetchAvailableModels, re-read at most once a minute), None = unknown.
- `_wrap(model: str, request: dict)` — 
- `_handler(config: dict)` — 
- `bridge(config: dict)` — (api_base, key) of this process's loopback bridge, started on first use.
- `litellm_kwargs(route: dict, kwargs: dict, config: dict)` — The LiteLLM call for one route on this transport: Gemini protocol to the bridge, the level in the model id.

## llm/antigravity_subscription.py

Antigravity subscription transport (Google AI Pro / Ultra): the official Antigravity CLI, text only.

- `base_id(cli_id: str)` — Router offer key of a CLI model id: the reasoning level is a route parameter, not a model
- `cli_model(model: str, effort: str | None, verified: list[str])` — The verified CLI id for a router model + reasoning level (the closest level the account offers).
- `_text(content)` — 
- `prompt_of(messages: list[dict], response_format: dict | None=None)` — One prompt from OpenAI chat messages: instructions, then the conversation, then the message to answer.
- `_paths(config: dict)` — 
- `_forget(state: Path, conversation: str | None)` — Delete what the CLI kept of this call; summaries of past calls only when no other call is running.
- `_meter_after_call(config: dict, home: Path)` — Re-read the subscription's live quota after a call (2026-12-04: `meter_refresh` command in the instance's
- `_command(config: dict, model: str, schema: dict | None, timeout: float)` — 
- `_usage(u: dict | None)` — 
- `_failure(result: dict, stderr: str)` — 
- `completion(config: dict, *, model: str, messages: list, stream: bool=False, timeout=None, reasoning_effort: str | None=None, response_format: dict | None=None, tools=None, **_)` — OpenAI-shaped answer (ModelResponse, or an async iterator of chunks when streaming) from one CLI call.

## llm/claude_login.py

Official Claude sign-in (OAuth PKCE) for one of the instance's Claude subscription accounts. Prints no credential.

- `_root()` — 
- `_dir(account: str)` — 
- `_write(path: Path, data: dict)` — 
- `prepare(account: str)` — 
- `_profile(client, token: str)` — 
- `exchange(account: str, replace: bool=False)` — 
- `main(argv: list[str])` — 

## llm/claude_subscription.py

Claude subscription transport; Walter owns every message, tool and model parameter.

- `record_usage(config: dict, response)` — Metadata-only actual subscription usage; never prompts, outputs or CLI synthetic token counts.
- `owned_payload(payload: dict, native: dict, model: str)` — Allow only native billing attribution; never import CLI messages, tools or settings.
- `acknowledgement(model: str)` — Terminate the CLI after one transport request, without giving it real model output.
- `completion(config: dict, access_token: str, **kwargs)` — OpenAI completion, including real streaming/tool calls, over native subscription transport.

## llm/decision.py

Walter Decision (2026-11-16): the typed decision language, the needs registry, reuse and escalation — the layer

- `_canon(value)` — 
- `_digest(value)` — 
- `compile_questions(questions)` — Check a question set against the language → (the questions, their schema key). Extra fields a provider
- `_num(v)` — 
- `provider_question(q: dict)` — 
- `check_media(media)` — `media` beside the state: [{type: image | audio, data: base64 or a data: URL}], 8 at most (Liquid's limit).
- `kind(q: dict)` — The kind of a question: its type, `multiple` for a choice of several options, `estimate` for a number with
- `capabilities(provider: str, model: str)` — What a route carries: `native` kinds (its decision call), `extract` kinds (OpenRouter's Extractions route),
- `options(q: dict)` — 
- `_option_key(name: str, i: int)` — 
- `plan(provider: str, model: str, questions: dict, media=())` — Split a question set for one model → {native, extract, emulated}; raises Unsupported naming what it cannot
- `render_state(state)` — The state as text for a text-only route: as Liquid renders a JSON state (2-space indentation), so the
- `extraction_fields(extract: dict)` — Walter questions → OpenRouter Extractions fields (estimate = number with a range, list of text = spans).
- `from_extraction(q: dict, a, text: str)` — One Extractions answer → the canonical (Liquid) shape.
- `parse_number(text)` — The first number written in a passage: « 1 200 € », « 89,90 € », « 1,200.50 $ », « 2k€ ». One separator
- `finish(questions: dict, answers: dict)` — What Walter reads itself, whatever the model: a date the model found but left unread because its written form
- `assemble(questions: dict, p: dict, native: dict, extracted: dict, text: str)` — The answers of the parts of a plan, in the order of the questions and in the canonical shape.
- `needs()` — Declared needs (re-read when the file changes); {} when there is no registry.
- `coverage(chain: list[str], provider_of)` — For each declared need: each kind it asks (`types`) or could ask (`new_kinds`) → per model of the chain, how it
- `policy(need: str | None)` — 
- `confidence(answer)` — How sure the model was of one answer: a choice's confidence (else its top probability), a noul's distance
- `confidences(answers: dict)` — 
- `uncertain(answers: dict, below: float | None)` — 
- `_with_lead(text: str, span: list, written: str | None)` — 
- `_count(word: str)` — 
- `_today(now)` — 
- `_iso_duration(n: int, unit: str)` — 
- `_span(a, b, **extra)` — 
- `_period(t: str, today)` — A period or a duration the words name (no weekday, no day number), else None. See the comment above.
- `_month_span(month: int, t: str, today)` — « en octobre », « octobre dernier », « début décembre », « fin novembre »: that month (or part of it), the
- `resolve_date(text: str, now=None, order: str='dmy')` — Words of a date → {date, end?, past?, past_end?, time?, ambiguous?, approx?} or {duration} against `now` (the
- `_in_context(text: str, source: str | None)` — The passage with the date words that touch it in `source` (the message), when it is found there once.
- `resolve(questions: dict, answers: dict, now=None, source: str | None=None)` — `resolve: "date"`: every passage of a spans answer, and a date the model found but could not read, read by
- `cues(text: str)` — Facts read in the text without a model: is there something that looks like a date, an amount, a contact, a
- `state_text(state)` — The text of a state (a JSON state's string values), for the cues.
- `holds(when, facts)` — Every term of `when` holds: a fact, `!fact` (absent), or `a|b|!c` (any of them).
- `compose(signals: list, occasion: str, facts=(), options: dict | None=None, *, registry: str='', only=None, layers=None)` — The decision of one event from the declared signals → {questions, ids: {signal id: question key}, asked,
- `by_signal(composed: dict, answers: dict)` — Answers keyed by signal id (None = asked, not answered).

## llm/gateway.py

exec" "$(dirname "$(readlink -f "$0")")/venv/bin/python3" "$0" "$@"  # sh: run on the module venv

- `_walter(*args: str)` — Walter's public interface (`walter` on the PATH): module roots and the active instance.
- `_instance_path(value: str)` — 
- `provider_key(env_name: str)` — The provider key the walter-llm component is granted under `env_name` (walter_secrets.grants: the instance's
- `_read_key(env_name: str)` — 
- `_ledger()` — 
- `_ledger_add(entry: dict)` — 
- `test_budget()` — Paid spend of test runs over the window against the cap (+ the owner's approvals in the same window), USD.
- `_price_usd(route: dict, usage: dict | None, body: dict)` — Cost of one call from its usage (or, before the call, from the request size) at the route's price.
- `_priced(route: dict, telemetry: dict, body: dict)` — A paid call the provider reports no cost for (Venice, Kie…) gets its cost at the router's price for this
- `test_gate(route: dict, body: dict)` — None when this paid call of a test fits the budget, else the refusal (and one Telegram notice per window).
- `_sub_key(route: dict)` — 
- `test_reserve(route: dict)` — Why a test call leaves this subscription route to production (see TEST_BUDGET), else None.
- `candidate(route: dict)` — The ids that make a model under qualification (`candidate_models` of the instance) callable, by a test call only;
- `exact_test_reserve(route: dict)` — test_reserve for a test call that names its route (walter-llm call: benches and judges, 26/11: the reserve held
- `test_hold(route: dict)` — A test call met this subscription's real limit: tests leave it for `limit_hold_minutes`.
- `_charge(route: dict, entry: dict, telemetry: dict, body: dict)` — Record the paid spend of a test call (provider cost, else estimated from its usage or size).
- `_telegram(text: str)` — One message to the owner through Walter's Telegram door (`walter-telegram send`, lot E6; best effort).
- `approve_tests(eur: float, note: str='')` — The owner's approval of EUR more paid spend for tests, valid for the window.
- `_router(*args: str)` — 
- `exact_task(requested: dict)` — `exact:<model_id>[@<provider>]` for a run whose plan names a model, else None (malformed = None too).
- `_refresh(task: str)` — task = a router task, task/LEVEL for one of the instance's text tiers ("general/L2"), or exact:<model>[@<provider>]
- `decision(task: str)` — The router's routes for a task. A stale entry is served at once and refreshed in the background (a phone call
- `_refresh_chain()` — 
- `decision_chain()` — The Router's decision models in order (`walter-router decision-chain`: the owner's pinned / the cycle's best
- `_refresh_signals()` — 
- `decision_signals()` — The decision signals the modules declare (Core: `walter decisions`), for decisions asked by occasion (Walter
- `structured_key(env_name: str)` — provider_key for the decision / rerank adapters, with a refusal that names what to provision (the variable and
- `warm_decisions()` — The decision path first (cold start, 18/11): every key a decision route reads, the decision chain beside
- `warm()` — Fill the caches at start-up (background): the decision path first, then the route of every chat task.
- `chat_tasks()` — 
- `owner_tasks()` — Chat tasks an owner message can ask for: the internal postes (memory extraction, compression, voice…) are
- `anthropic_protocol(route: dict)` — 
- `_all_text_parts(content)` — 
- `_unmarked(message: dict)` — The message as an OpenAI protocol takes it: system text parts joined, no cache marker anywhere.
- `_cache_marks(message: dict)` — 
- `_with_cache_mark(message: dict)` — A copy of the message marked as a cache point: on the message for a text, on its last part for a list.
- `cache_layout(route: dict, kwargs: dict, conf: dict | None=None)` — The call's cache layout for its route's protocol (switch: gateway.json `cache_layout.enabled`).
- `litellm_target(route: dict)` — LiteLLM arguments for one router route, or None when this gateway cannot run it (yet).
- `_gemini_4_as_gemini_3()` — LiteLLM 1.98 treats only ids containing "gemini-3" as the current Gemini generation (thinkingLevel, function
- `provider_completion(route: dict, **kwargs)` — One provider transport; Claude's native client contributes no agent context or tools.
- `claude_accounts(config: dict)` — subscription id -> Walter Secrets grant, first = the default account (before accounts: one grant).
- `_rate_limited(exc: BaseException)` — 
- `start_completion(route: dict, kwargs: dict, stream: bool, waits: tuple | None=None)` — (response, iterator, first chunk): the call, up to its first token when streaming. A subscription's rate-limit
- `codex_access_token()` — W.Alter's Codex access token, from its grant (renewed through the Codex CLI by walter-secrets).
- `_codex_account_id()` — 
- `_install_codex_auth()` — LiteLLM's chatgpt provider reads W.Alter's Codex CLI session (read-only) instead of its own device login.
- `codex_cache_request(req: dict, session_id: str | None, base: str, conf: dict | None=None)` — The ChatGPT request the backend can cache. Measured 2026-11-23 (payload lot 2, same 10k-token conversation
- `_install_codex_prompt_cache()` — Applies `codex_cache_request` to every ChatGPT (Codex) request LiteLLM builds. Idempotent.
- `_install_codex_stream_arguments()` — Parallel tool calls on the ChatGPT backend stream no argument deltas: the arguments come only in each call's
- `codex_cache_session(agent: str, task: str, body: dict, correlation: dict)` — The ChatGPT backend keeps a prompt prefix warm on the server a session id is routed to; LiteLLM draws a new id
- `chatgpt_ready()` — 
- `request_needs(body: dict)` — What a call asks of its model, without its content (owner 2026-11-22: a challenger is judged against what each
- `decision_needs(body: dict)` — The same counts for a typed decision: media beside the state, samples, question kinds (never the state).
- `json_instruction(fmt: dict)` — 
- `as_json(text: str | None)` — The JSON object of a Codex answer; ValueError (= next route, which honours response_format) when there is none.
- `exact_call(spec: dict)` — Local router transport: one provider, one model, no retries or model fallbacks.
- `_usage(resp)` — 
- `_est_input_tokens(body: dict)` — Fast local estimate of input tokens for cache-aware marginal-cost route arbitration.
- `_with_json_instruction(messages: list, response_format: dict)` — Append JSON output guidance into the existing single system/developer block so Claude & Codex keep ONE contiguous
- `_prefix_tokens_of(telemetry: dict)` — 
- `_number(value)` — A finite nonnegative measurement, or unknown when missing or malformed.
- `_telemetry(resp)` — Vendor-reported cost and transport estimate stay distinguishable; absence is never zero.
- `_uuid(value)` — Validate a local correlation identifier without echoing its supplied value.
- `_dsh_session(value)` — Accept DSH's native session-UUID and bare UUID forms, preserving exact local identity.
- `_memory_gateway_token()` — 
- `_memory_http_get(path: str, params: dict)` — Fast pooled HTTP call to walter-memory-gateway (:8890). Returns None on transport/404 so caller falls back to CLI.
- `_session_run(session: str)` — Metadata-only lookup via warm Memory HTTP gateway (:8890), falling back to CLI.
- `_run_metadata(run_id: str)` — Validate explicit request correlation via warm Memory HTTP gateway (:8890), falling back to CLI.
- `_channel(row: dict)` — The channel of an identified run, for the test budget and the journal: `test` when the run was asked by a test
- `_correlation(request, body: dict, agent: str)` — Request-local transport metadata. DSH's public pi-ai cache key carries its native session identity only
- `planned_task(asked: str, requested: dict | None)` — (Router task for this call, what the plan set). Lot 2 (2026-11-07): `auto` takes the task and tier the
- `_text_parts(content)` — 
- `rule_answer(requested: dict | None, body: dict)` — The preflight's rule answer, only when this request ends on the very owner message it answers (its hash):
- `_rule_completion(text: str)` — 
- `_rule_stream(text: str)` — 
- `_rule_routing(run_id: str)` — 
- `_record_attempt(row: dict, entry: dict)` — Persist through public ports. DSH routing becomes applied only after an observed response.
- `log(entry: dict)` — 
- `reserved_accounts()` — 
- `account_reserved(route: dict, agent: str, correlation: dict)` — "account_reserved" or "interactive_reserve:*" when this route's account is kept for others than this caller, else None.
- `web_services()` — 
- `_browse_converse()` — Browse's public client (walter_browse.converse), in process: no subprocess on the fast path.
- `_browse_entity()` — 
- `web_entity(agent: str, body: dict)` — The side panel of an underlined element of a web service's reply (ChatGPT, 2026-11-30), read by Browse in the
- `web_dot(agent: str, body: dict)` — Dot, the owner's persistent ChatGPT agent (owner 2026-12-14, « l'accès à Dot » in the Portal): the room read,
- `web_converse(agent: str, body: dict, on_progress=None)` — 
- `served_headers(task: str, route: dict)` — Which Router task, reasoning effort, and account served the call (2026-12-10: the Portal shows them per turn).
- `cost_headers(telemetry: dict)` — The call's cost for the caller's own ledger (Walter Memory's system.model_calls): reported by the provider, or
- `route_state(route: dict)` — 
- `selection_plan(d: dict)` — 
- `selection_check(plan: list[dict])` — True when every subscription route with quota left comes before every paid route (the owner's rule).
- `log_selection(agent: str, task: str, d: dict, chosen: int | None, passed: list[dict], correlation: dict)` — 
- `web_dictation_rule()` — The owner's rule `web_services.<service>.dictation = true` (2026-12-14, ChatGPT): live dictation (`stt_live`)
- `web_transcribe(audio: bytes | None, mime: str='audio/webm;codecs=opus', duration_ms: float=0)` — One recording transcribed by the dictation service of the rule (Browse, owner's session); None warms it.
- `realtime_pick(task: str)` — The Router's choice for a live speech poste, with the routes of the fallback models the Router itself declares
- `build_app()` — 
- `add_agent(name: str, cred_file: str, ref: str='WALTER_LLM_TOKEN')` — New token for NAME (one per agent: rotates). cred_file = a DSH credentials YAML, or `env:FILE[:VAR]` = a

## llm/realtime.py

walter-llm — real-time speech sessions (Walter Realtime v1, 2026-11-29).

- `provider_model(route: dict)` — The provider's model name of a declared live offer (`google-ai-studio/gemini-3.8-live` → `gemini-3.8-live`).
- `candidates(pick: dict)` — Routes to try for the poste, in the Router's order: its pinned/best model on its route, then the models the

## llm/resolver.py

Walter Decision — the Decision Resolver (2026-11-17, mission « Native Engine × Cognitive Architecture » §6).

- `_num(v)` — 
- `_conf(a)` — 
- `_probs(a: dict)` — 
- `evaluate(cond: dict, answers: dict, facts: set)` — → (holds, how sure). None = no answer to judge it on (unanswered, unavailable, set aside).
- `_make(cond: dict, answers: dict, hold: bool)` — Change the answer of `cond`'s signal so that `cond` holds (or not) → the new answer; None = cannot (a fact,
- `_side(cond: dict)` — 
- `resolve(answers: dict, relations: list, facts=(), *, floor: float=FLOOR, required=(), asked=None)` — The answers of one decision (by signal id) resolved against the declared relations → {signals, changed,
- `brief(res: dict)` — What a consumer journals or shows: counts and names, no answers.

## llm/structured.py

Structured model calls of walter-llm (SOCLE A6, 2026-11-11): typed decisions and rerank.

- `merge_answers(samples: list[dict])` — The mean of several answers to the same questions. noul: mean probability. choice: mean probability per option,
- `keys_of(model: str)` — 
- `_key(key, name: str)` — A provider key off the event loop: a key not yet in the gateway's cache is a Bitwarden read (seconds), which
- `provider_of(model: str)` — 
- `is_free(model: str)` — 
- `reason(exc: BaseException)` — A short, safe reason for one failed attempt.
- `_error_code(data)` — 
- `_json(resp)` — 
- `_float(value)` — 
- `decide_once(client, key, model: str, state: dict, questions: dict, timeout: float, media=None)` — One decision on one model → {answers, usage, model, cost_usd, cost_status, input_tokens}. Walter Decision's
- `_extract_once(client, key, model: str, text: str, fields: dict, timeout: float)` — OpenRouter's Extractions route (text state, typed fields).
- `_liquid_media(media)` — Images and audio for Liquid's own API (measured 17/11, against its docs): images go in `images` (data URLs);
- `_decide_route(client, key, model: str, state: dict, questions: dict, timeout: float, media=None)` — One decision call on the model's own decision route.
- `_requested(body: dict, offered: list[str])` — The models to try: the Router's list, or the caller's narrowing of it (each must be offered).
- `_floor(body: dict)` — 
- `_timeout(body: dict)` — 
- `_straggler(body: dict)` — Seconds the late samples are given once a majority has answered; `straggler_s: null` waits for all of them.
- `_samples(once, n: int, grace: float | None)` — n parallel samples. Once a majority has answered, the others get `grace` seconds, then are dropped: the mean
- `_route_level(why: str)` — 
- `_first(once, n: int)` — Hedged samples: n identical calls at once, the first answer is the decision, the others are cancelled
- `_assign(models: list[str], questions: dict, media, usable: dict)` — Each question → the first usable model of the chain that carries it (its kind, the media). Returns
- `_carries(model: str, questions: dict, media)` — 
- `_native(model: str, questions: dict, media)` — The model answers the whole set in one decision call: every kind and medium native, nothing emulated or
- `_hedged(tasks: list, once, n: int, wait: float)` — Wait for the first answer of `tasks` (calls returning (call, result|None)); start another call when none
- `decisions(body: dict, *, chain: list[str], key, client, log, balance=None, signals=None)` — Execute a decision request along the Router's chain. `log(entry)` receives one entry per physical call.
- `_escalate(out: dict, doubt: list[str], model: str, state: dict, questions: dict, *, key, client, log, timeout: float, tag: dict, media=None)` — Ask the uncertain questions — only those — to the next model of the chain; its answers replace them.
- `rerank_once(client, key, model: str, query: str, documents: list[str], top_n: int, timeout: float)` — 
- `rerank(body: dict, *, routes: list[dict], key, client, log, balance=None)` — Execute a rerank request on the Router's `rerank` poste routes, in order.

## llm/transcription.py

Transcription-only models behind the chat door (owner 2026-11-20: STT poste = MAI-Transcribe-2).

- `accepted_audio(audio: dict)` — {data, format} the endpoint takes: as given when its format is accepted, else converted to mono mp3.
- `audio_part(messages: list[dict])` — The last `input_audio` part of the request ({data, format}), or None.
- `chat_shape(model: str, text: str, cost: float | None, seconds: float | None)` — 
- `completion(model: str, api_key: str, messages: list[dict], *, stream: bool=False, timeout: float=180, language: str | None=None, client=None)` — 

## paths.py

Folders of the Walter Router module (software side; instance data comes from walter_router.instance).


## plan/__init__.py

Plan: the owner's subscriptions, a part of Walter Router on its own (owner, 2026-10-22).


## plan/codex_account.py

The owner's ChatGPT/Codex account read with W.Alter's OWN Codex session (2026-11-10: no longer through Hermes).

- `_token()` — 
- `headers(token: str)` — Bearer + the workspace headers the backend derives from the OAuth JWT (account id, data residency).
- `_get(path: str, timeout: int=30)` — A 401 drops the token kept by this process and reads the grant again, once: the session's token is refreshed
- `ranked(entries: list)` — Visible slugs by (priority, slug): `visibility: hide` entries are not offered to the account.
- `catalog_entries()` — The account's catalogue entries (first client version that answers a non-empty list): slugs and what each
- `catalog()` — Model slugs the account may run.
- `details(entries: list)` — {slug: what it accepts}, kept with the catalogue snapshot (models.model_details).
- `windows(payload: dict)` — Quota windows of a /wham/usage answer, named by their published duration (position only as fallback).
- `usage()` — 

## plan/consumption.py

What the owner's subscriptions give back each week (owner, 2026-11-16: « les rentabiliser au maximum en essayant de

- `_tier_models()` — 
- `_windows(conn, sub_id: str, weeks: int)` — Weekly windows of one plan, newest first: the highest % read in each, the latest one (`now_percent`) and what
- `weekly(conn, weeks: int=4, *, observed: bool=True)` — 
- `summary(rows: list[dict])` — The whole week across plans: API value used and left, price paid.

## plan/declared.py

The owner's plans (subscriptions), editable from anywhere (owner, 2026-10-22: « les plans peuvent être ajoutés dans

- `_path()` — 
- `read()` — 
- `_write(doc: dict, why: str)` — 
- `upsert(sub_id: str, fields: dict, why: str, source: str='owner')` — Create or change one plan. Unknown fields are refused; a new plan needs vendor, plan and price.
- `retire(sub_id: str, why: str, source: str='owner')` — A cancelled plan leaves the active list but stays in `retired` with its date.
- `bind_claude_meter(sub_id: str, why: str)` — One-writer activation of the real Claude quota and bridge usage, preserving plan/price/history.
- `excluded_sources()` — Web sites the owner no longer wants among the plan facts (owner, 2026-11-21: Wokey « pas très intéressant ») :
- `is_excluded(url: str | None, domains: list[str] | None=None)` — 
- `evidence_filter(alias: str='')` — SQL condition (and its parameter) keeping only plan facts from sources that are not excluded.
- `exclude_source(domain: str, why: str, source: str='owner')` — 
- `expiring(conn, days: int=30)` — A dated offer (`until`, e.g. Google AI Pro 15 months) ending within `days` becomes one Telegram notice.

## plan/mail.py

Plan changes read from billing e-mails (owner, 2026-10-22: « par events en analysant les mails »). Walter Memory

- `_token()` — 
- `_get(token: str, path: str)` — 
- `parse(sender: str, subject: str, snippet: str)` — vendor, plan, amount, currency, event of one subscription mail (None when it is not one).
- `_match(found: dict, plans: list[dict])` — 
- `proposal(found: dict, plans: list[dict])` — What the owner is asked to adopt given the LATEST mail of a plan, or None when it matches what is declared.
- `scan(conn, days: int=120)` — Read the vendors' subscription mails of the last `days`; store each once; propose on the LATEST event per plan.

## plan/measure.py

Our own quota measurement per subscription x model (owner, 2026-12-22: it replaces ModelDial's published figures).

- `_day(at: datetime)` — 
- `points_by_day(readings: list[dict])` — Meter points moved per day (rises inside a window; the new level after a reset).
- `_claude_tokens(start: datetime)` — 
- `_journal_tokens(start: datetime, provider: str)` — 
- `_codex_tokens(start: datetime, now: datetime)` — 
- `_median(rates_: list[tuple[float, float]])` — Median of (rate, weight) pairs, by weight.
- `rates(points: dict[str, float], tokens: dict[str, dict], prices: dict)` — {'plan': figure|None, 'models': {model: figure}} from points per day and tokens per day x model.
- `recent(conn, max_age_s: float=3600)` — measure() at most an hour old, for a report read often: the whole reading takes ~25 s (28 days of transcripts) and
- `measure(conn, days: int=DAYS, now: datetime | None=None)` — sub_id -> rates(). Accounts of the same Claude plan are pooled (transcripts do not name the account).

## plan/modeldial.py

ModelDial: the measured weekly quota of each AI subscription, model by model (owner, 2026-11-16: « intègre

- `_text(fragment: str)` — 
- `_num(text: str)` — 
- `parse(page: str)` — Every measured cell of the page: {row_id, model_name, weekly_tokens, weekly_api_usd, measured}.
- `model_id(name: str, plan_key: str, known: set[str])` — Router id of a ModelDial row name, exact canonical match only: « Opus 5.5 » on a Claude plan -> claude-opus-5-5,
- `cells_for(cells: list[dict], plan_key: str)` — The cells of one plan key: the row id is « <plan key>-<model>[-date] »; a longer key never steals a shorter one
- `run(conn, page: str | None=None)` — 
- `latest(conn, sub_id: str)` — model_id -> {usd_value_month, tokens_month, published, url} from the newest ModelDial rows of one plan.

## plan/news.py

RETIRED 2026-12-03 (owner): no longer called — the subscriptions watch is off (ModelDial). Kept for rollback.

- `clean(text: str)` — 
- `body_text(token: str, mid: str, limit: int=420)` — First real sentences of the mail (text part, else the HTML without tags), boilerplate lines dropped.
- `_vendors_owned()` — 
- `_sender_vendor(sender: str, owned: dict[str, str])` — 
- `from_mail(conn, days: int=NEWS_DAYS)` — New product / plan mails from the vendors of the owner's plans -> evidence + notice. Returns alert ids.
- `_worth_sending(conn, row, prices: dict)` — A price that differs from the declared one, or a limit that changed from its last known value. A first
- `from_web(conn, evidence_ids: list[int])` — Facts the web research just added for one of the owner's plans, unless the same fact was already known.

## plan/promotions.py

What a vendor offers for a while on a plan the owner has: raised limits, a limit reset to use before a date

- `_at(value)` — 
- `load()` — The register; an absent or unreadable file is an empty one (never blocks a call).
- `problem(o: dict)` — Why an entry cannot be used, or None.
- `active(kind: str, sub_id: str, now: datetime | None=None, offers: list[dict] | None=None)` — 
- `factor(sub_id: str, now: datetime | None=None, offers: list[dict] | None=None)` — How many times further the plan's quota goes right now (1.0 outside any offer).
- `raised_between(sub_id: str, start: datetime, end: datetime, offers: list[dict] | None=None)` — Was the plan under raised limits at any time of [start, end]? Then that period says nothing of a normal one.
- `add(offer: dict, known_subs: set[str])` — Record one offer; returns why it was refused, or None. An id already there is kept as it stands.
- `_save(target: Path, doc: dict)` — 
- `used_since(readings: list[dict])` — A weekly meter that fell by itself inside its window: the reset was pressed.
- `resets(conn, sub_id: str, now: datetime | None=None, offers: list[dict] | None=None, state_path: Path | None=None)` — Resets the owner can still press on a plan: {count, until}. The vendor's own counter when its meter gives one
- `advise(offer: dict, used: float, resets_at: datetime | None, now: datetime)` — « now » (quota nearly empty), « last » (the offer is about to end), or None: nothing to tell the owner yet.
- `message(offer: dict, label: str, used: float, why: str, tz)` — 
- `watch(conn, now: datetime | None=None, send=None, offers: list[dict] | None=None, state_path: Path | None=None)` — Every quota sweep: close the resets already used, tell the owner once per account when one is worth pressing.
- `_label(sub_id: str)` — 
- `_zone()` — 
- `_send(text: str)` — 

## plan/quota_watch.py

Subscription meters on the Walter bus (information only): after agent turns, re-read the meter of the plan that turn used.

- `react(events: list[dict])` — 
- `sweep()` — 
- `main()` — 

## plan/spend.py

Where the quotas and the money go, in the owner's four kinds (Monsieur, 06/12/2026: « Je souhaite néanmoins

- `_at(e: dict)` — 
- `_base_provider(p: str | None)` — 
- `read(journal: Path, since: datetime)` — (calls, selections by (agent, task) as sorted [(time, plan)]) within the window.
- `_plan_for(plans: dict, call: dict)` — The selection nearest in time for this caller and task (a plan is stable for minutes).
- `classify(call: dict, plan: list[dict] | None)` — 
- `report(journal: Path, days: float=7.0, now: datetime | None=None)` — 
- `text(r: dict)` — 

## plan/subscriptions.py

The owner's subscriptions: meters, usage and the cost price of a token through each plan.

- `doc()` — 
- `load()` — 
- `get(sub_id: str)` — 
- `_add(acc: dict, model: str, **kinds: float)` — 
- `claude_code_usage(since: datetime | None, root: Path=CLAUDE_PROJECTS, until: datetime | None=None)` — Tokens per Claude model in the Claude Code transcripts (each API call once), between `since` and `until`.
- `_rollout(path: Path)` — 
- `codex_cli_usage(since: datetime | None, root: Path=CODEX_SESSIONS, until: datetime | None=None)` — Per-model deltas in persisted Codex rollouts, including resumed threads and archives.
- `codex_activity(since: datetime, until: datetime, *, journal: Path | None=None, root: Path=CODEX_SESSIONS, prices: dict | None=None)` — Combine disjoint observations from the gateway and persistent Codex sessions.
- `walter_claude_usage(since: datetime | None, sub: dict | None=None, until: datetime | None=None)` — Actual model usage of the subscription bridge (not the CLI's synthetic acknowledgement), for one account:
- `usage(sub: dict, since: datetime | None, until: datetime | None=None)` — 
- `_points_moved(readings: list[dict])` — Meter points one account consumed over a run of readings: the rises inside a window, and the new window's
- `measured_claude(conn, subs: list[dict], prices: dict, now: datetime | None=None)` — Real capacity of ONE Claude subscription (Monsieur, 2026-12-14: « le calcul en parallèle » of ModelDial's
- `list_prices(conn)` — $ per million tokens at list API rates (OpenRouter's first-party pricing) per model.
- `priced(acc: dict, prices: dict)` — Totals of a usage dict + its API value; models without a list price are counted but not valued.
- `read_codex()` — Live Codex windows of the owner's ChatGPT account, read with W.Alter's own Codex session (read-only;
- `units(row: dict, weights: dict)` — Meter units of a token row: what moves the Claude meter, cache reads ~free.
- `claude_week_units(sub: dict, now: datetime | None=None)` — 
- `estimate_claude(sub: dict)` — 
- `record(conn, sub_id: str, windows: list[dict], source: str, estimated: bool)` — 
- `refresh(conn, only: str | None=None, min_age_s: float=0)` — Read every meter (or one); skip a meter read less than `min_age_s` ago. A ChatGPT reading carries the
- `calibrate(conn, sub_id: str, weekly_percent: float)` — The owner read the weekly % on claude.ai: capacity = units of the last 7 days / that %. Written to the config.
- `blended(prices: dict, mix: dict)` — $ per million tokens of a model on SemiAnalysis' workload mix.
- `measured_point_value(readings: list[dict])` — API value per meter point from ChatGPT readings of one weekly window (oldest → newest of the window with the
- `state(conn)` — Everything the library shows, per subscription.
- `model_costs(conn, sub_id: str)` — Cost price of a token of each model through one plan, from ModelDial's measured quota (owner, 2026-11-16):
- `record_costs(conn)` — Cost price of a token through each plan (owner, 2026-10-22): price / API value carried per month, at the current

## plan/watch.py

RETIRED 2026-12-03 (owner): no longer called — ModelDial measures each plan's quota. Kept for rollback.

- `known(conn)` — 
- `parse(text: str)` — The JSON array of the agent's answer (tolerates text or a code fence around it).
- `store(conn, items: list[dict], origin: str='web')` — 
- `run(conn)` — 

## plan/work.py

What became of each work of Walter Engine (docs/PLAN.md, lot 1, 2026-12-22): the bus event `turn.ended` → one row

- `record(conn, event: dict)` — One `turn.ended` event {id, at, payload}; True when it counted.
- `sync(conn, limit: int=5000)` — Every `turn.ended` of the engine not read yet, in order.
- `verdict(row: dict)` — ok | failed | unserved (no model answered) | open (cancelled by the owner, or unknown).

## research/__init__.py

Research: everything the router goes and fetches — leaderboards, specialised evaluation sites, provider


## research/agent/__init__.py

The research agent of the 48 h cycle (economic text tier): reads the cycle digest, verifies names on


## research/agent/review.py

Deterministic digest of a refresh cycle, the input of the 48 h analysis agent (economic tier model).

- `_previous_snapshot(conn, kind: str, latest: int)` — 
- `_family(model_id: str)` — 
- `basket(conn, board_top: int=BOARD_TOP, aa_top: int=AA_TOP)` — « Le haut du panier » (owner 2026-11-21: « que la partie agentique ne s'éparpille pas sur des modèles inutiles,
- `blocked_challengers(conn)` — A model that beats one of the owner's choices on a board but has no offer: often the same model sold under
- `unmatched(conn, limit: int=25)` — Callable models without any score, next to a scored model with a very similar id: probable naming gaps
- `board_gaps(conn, top: int=12)` — Leading models (AA Intelligence top, and the text tiers in use) a Design Arena reference has not measured yet:
- `price_changes(conn)` — Price moves since the previous snapshot of each provider, restricted to the router's short list.
- `digest(conn)` — 

## research/agent/run.py

Name links and the cycle report, for the Router guardian's advice mission (guardian/advice.py).

- `apply(conn, aliases: list[dict], add)` — 
- `report_text(day: str, answer: dict | None, added: list[dict], refused: list[dict], raw: str | None)` — 

## research/benchmarks/__init__.py

Leaderboards and evaluations, one module per site (fetch only; parsing is analysis.parse).


## research/benchmarks/aa.py

Artificial Analysis Intelligence Index and its cost per task, per model x reasoning level.

- `finite_number(value: Any)` — 
- `decode_rsc_string(encoded: str)` — 
- `strip_rsc_prefix(decoded: str)` — Strip a single-letter RSC flight-stream prefix such as ``c:`` or ``d:``.
- `flight_text(page: str)` — The page's whole flight stream, decoded (a row may span several pushes).
- `leaderboard_models(page: str)` — The `initialModels` array of the leaderboard page: one object per model x reasoning level.
- `task_cost(value: Any)` — Cost per AA task: a number on the leaderboard page, {'cost': {'total': …}} on the older model pages.
- `api_resolution(scores: dict[str, dict])` — The step the API publishes its scores at (1.0 when every score is a whole number, 0.1 for one decimal...).
- `score_tolerance(scores: dict[str, dict])` — Largest page/API gap that is only the API's rounding (half its step, never below SCORE_TOLERANCE).
- `records(raw_models: list[dict[str, Any]], api: dict[str, dict] | None=None)` — One record per scored model x reasoning level; the API's score wins over the page's when they differ beyond
- `api_key()` — The instance's AA key, read from its vault through walter-secrets (host.json `aa_api_key`: item + field).
- `api_scores()` — {slug: {'score', 'name'}} from the free Data API, and an error label when it could not be read.
- `index_version()` — The current Intelligence Index version from AA's methodology page; None when it cannot be read.
- `updates()` — AA's own map of recently changed evaluations ({slug: {'type': 'updated'|'new'|'underReview', 'description',
- `disagreement(raw_models: list[dict[str, Any]], scores: dict[str, dict])` — 
- `source_aa()` — 

## research/benchmarks/aa_data.py

AA's full public model catalogue, loaded like its web client from the page-data manifest.

- `flight_values(page: str)` — JSON records of the complete flight stream, including records split across script pushes.
- `objects(value: Any)` — Walk object/list trees without interpreting React reference strings as data.
- `fetch_data(path: str)` — Bounded binary read from AA's fixed origin; manifests cannot select another host or arbitrary path.
- `manifest_data(manifest: dict)` — Decode and authenticate the public page-data format; malformed/incomplete data fails closed.
- `catalogue_models(page: str)` — The model context's catalogue, excluding the separate host-endpoint manifest on the same page.
- `model_catalogue()` — Read a current model page and its full catalogue; try other anchors if one is retired.

## research/benchmarks/aa_decision.py

AA Decision Index (decision models: intelligence, time and cost per 1M tasks).

- `aa_decision_rows(page: str)` — 
- `source_aa_decision()` — 

## research/benchmarks/aa_evaluations.py

Artificial Analysis evaluations and domain indexes, one score per model x reasoning level: specialised domains (medical HealthBench,

- `_objects(page: str)` — Every model object (has a slug and at least one evaluation field) in the page's flight data.
- `_index_models(page: str)` — The initialModels list of an AA index page: weightedIndex, costPerTask.total, timePerTaskSeconds per model.
- `page_scores(page: str, key: str)` — The evaluation page's own leaderboard as model objects carrying the evaluation field (merge() reads them like any
- `_num(v: Any)` — 
- `merge(objects: list[dict[str, Any]])` — slug -> {name, slug, <key>: value} keeping the first non-null value of each evaluation.
- `source_aa_eval()` — 
- `versions(badges: dict[str, dict], intelligence: str | None)` — Board -> version label (analysis.changes never compares a board across labels): the domain indexes are built

## research/benchmarks/aa_media.py

Artificial Analysis media leaderboards: text-to-speech (provider voice), speech-to-speech, text-to-image,

- `now_iso()` — 
- `normalize_header(value: Any)` — Normalize a rendered table header for robust column matching.
- `clean_cell(value: Any)` — 
- `find_column(headers: list[str], aliases: tuple[str, ...])` — 
- `table_matches(rows: list[list[str]], spec: dict[str, Any])` — 
- `select_task_table(tables: list[list[list[str]]], spec: dict[str, Any])` — 
- `parse_number(value: Any)` — 
- `parse_percent(value: Any)` — 
- `parse_api_price(value: Any)` — 
- `_cell(row: list[str], index: int | None)` — 
- `_elo_rows(spec: dict[str, Any], table_rows: list[list[str]])` — 
- `_speech_to_speech_rows(spec: dict[str, Any], table_rows: list[list[str]])` — 
- `build_task_payload(spec: dict[str, Any], table_rows: list[list[str]], retrieved_at: str)` — 
- `build_multimodal_snapshot(raw_tables: dict[str, list[list[str]]], retrieved_at: str | None=None)` — 
- `source_mm(parts: set[str] | None=None)` — Every module, or only `parts` (module names).

## research/benchmarks/aa_stt.py

AA Speech-to-Text (WER, speed factor, price per model x host).

- `aa_stt_rows(page: str)` — One row per model x host of AA's Speech-to-Text page: the chart download tables (WER vs price, WER vs speed,
- `_host_model_rows(text: str)` — 
- `_table_rows(text: str)` — 
- `source_aa_stt()` — 

## research/benchmarks/agentset.py

Agentset rerankers and embeddings leaderboards (RAG retrieval ELO, latency, price).

- `agentset_board(page: str)` — Leaderboard entries embedded in an Agentset page (rank, name, ELO score, provider, licence, avgLatencyMs,
- `source_agentset()` — 

## research/benchmarks/arena.py

Arena.ai (LMArena) boards, read from the pages' embedded data.

- `_board_matches(key: str, board: dict | None)` — Keep each result attached to the declared public leaderboard identity.
- `arena_board(page: str)` — Leaderboard rows embedded in an Arena.ai page (Next.js flight data): pairwise boards carry 'entries'
- `_cli(engine: str | None)` — 
- `_close_browser(session: str, *, timeout: float=5, engine: str | None=None)` — Close only the dedicated public collection session, with a bounded wait.
- `_browser_text(url: str, *, timeout: float=BROWSER_TIMEOUT, session: dict | None=None)` — Read a public Arena page via the supported CLI, isolated session, no login or cookie export.
- `source_arena(parts: set[str] | None=None)` — Every board, or only requested keys. A challenged HTTP transport falls back for this collection only.

## research/benchmarks/bridgebench.py

BridgeBench leaderboard (behind Cloudflare: FlareSolverr).

- `bridgebench_rows(page: str)` — Model rows of the BridgeBench leaderboard page: {id, name, vendor, provisional, scores{overall, reasoning,
- `source_bridgebench()` — BridgeBench sits behind a Cloudflare challenge: fetched through the local FlareSolverr.

## research/benchmarks/design_arena.py

Design Arena (designarena.ai) human-preference leaderboards: models arena per design category (website, UI

- `normalize_slug(model_id: str)` — Design Arena ids use dots (gpt-5.6-sol), AA slugs hyphens: lowercase, dots/underscores -> hyphens.
- `leaderboard(category: str, arena_type: str='models')` — 
- `registry()` — 
- `source_da(parts: set[str] | None=None)` — Every category, or only `parts` (category keys; 'agents' = the agents arena).

## research/benchmarks/mteb.py

MTEB results: French retrieval of every embedding model OpenRouter serves.

- `source_mteb()` — MTEB French retrieval (MIRACL-HN fr, nDCG@10) of every embedding model OpenRouter serves that the MTEB results

## research/categories/__init__.py

Research by category (owner, 2026-10-22: « que le sous-module de recherche soit divisé par catégorie pour pouvoir en

- `get(name: str)` — 
- `plan(names: list[str])` — Sources to read for these categories (parts united; None = whole source) and whether plans are refreshed.

## research/categories/audio.py

🎧 Audio and music — Voice and music: AA text-to-speech, speech-to-speech, music (vocals, instrumental), AA speech-to-text.


## research/categories/decision.py

🧭 Decision — Decision models: AA Decision Index (intelligence, time and cost per task).


## research/categories/hosts.py

🏷️ Hosts — The hosts behind OpenRouter for the models in use: price, compression, reliability, speed.


## research/categories/image.py

🖼️ Image — Image generation and editing: AA text-to-image arena, Arena text-to-image and image edit, Design Arena graphic


## research/categories/memory.py

🔎 Memory and search — Embeddings and rerankers: Agentset leaderboards, MTEB French retrieval.


## research/categories/plans.py

💳 Subscriptions — Subscription plans: quota meters and the tokens each plan really carried (cost price per token).


## research/categories/prices.py

💲 Provider prices — Provider catalogues and prices: OpenRouter, Kie, Codex subscription catalogue, OpenAI-compatible providers,


## research/categories/text.py

📝 Text and specialised domains — Text models: AA Intelligence and every AA evaluation / domain index (medical, legal, engineering, finance…),


## research/categories/video.py

🎬 Video — Video generation: AA text-to-video and image-to-video arenas, Arena text-to-video, image-to-video, video edit.


## research/prices/__init__.py

Provider catalogues and prices: OpenRouter, Kie, Codex subscription catalogue, OpenAI-compatible providers, declared offers.


## research/prices/antigravity.py

Google AI Pro through the official Antigravity CLI: the account's model list, as offers the instance qualified.

- `settings()` — Runtime bindings live in the active instance's llm gateway settings.
- `_path(value: str)` — 
- `base_id(cli_id: str)` — Offer key of a CLI id: the reasoning level is a route parameter (same rule as walter-llm's adapter).
- `source_antigravity()` — `agy models` (the CLI's own read of the account); only instance-qualified models become executable offers.
- `read_usage()` — Live quota windows of the account (`agy usage --json`, the CLI's own read; no token is ever read here).

## research/prices/claude_pro.py

Read the subscription catalogue/quota through Walter Secrets' declared grant interface.

- `settings()` — Runtime bindings live in the active instance's llm gateway settings.
- `grant_of(conf: dict, account: str | None)` — The Walter Secrets grant of one Claude account (subscription id), from the gateway's own `accounts` setting.
- `account_json(endpoint: str, account: str | None=None)` — Fixed read-only Anthropic account endpoints; token is never returned in diagnostics. `account` = subscription
- `source_claude_pro()` — Only instance-verified models become executable offers; catalogue presence alone is not validation.
- `read_usage(account: str | None=None)` — Real five-hour/weekly meters of one account, without account identifiers, credit balances or token values.

## research/prices/codex.py

Models of the owner's ChatGPT/Codex subscription, read with W.Alter's own Codex session (2026-11-10: no longer

- `source_codex()` — Live Codex catalogue of the owner's ChatGPT account (read-only; token never printed).

## research/prices/declared.py

Offers no API lists (web UIs, direct keys), declared by the owner.

- `source_declared()` — 

## research/prices/kie.py

Kie.ai market prices.

- `source_kie()` — 

## research/prices/openrouter.py

OpenRouter catalogue, all modalities, media prices from each model page.

- `_or_interface(model: dict)` — 
- `display_pricing(page: str)` — The `displayPricing` array embedded in an OpenRouter model page (per-second / per-song / per-tier prices
- `source_openrouter()` — 

## research/prices/openrouter_endpoints.py

The hosts behind OpenRouter for each model of the active library: price, compression (quantization), reliability

- `_level_fallbacks()` — Models declared as tier fallbacks in the owner's knowledge (levels.*.fallback 'model/variant').
- `watched(conn)` — router model_id -> OpenRouter id, for every model the active library uses or proposes.
- `source_or_endpoints()` — 

## research/prices/providers.py

Live /models of OpenAI-compatible providers configured in Hermes (config/providers.json).

- `source_hermes_providers()` — Live /models catalogue of OpenAI-compatible providers configured in Hermes (config/providers.json).

## research/run.py

`walter-router research [CATEGORY…] [--source KIND] [--list] [--analyse]`: run research now — categories

- `main(args)` — walter-router research [CATEGORY…] [--source KIND] [--list] [--analyse]

## research/sources.py

The source registry: collect every source into models.snapshots (a failing source keeps its last good snapshot), retention.

- `arena_coverage(doc: dict)` — Coverage is distinct from snapshot age: retained boards remain usable, with their failures visible.
- `merge(kind: str, old: dict, new: dict)` — The last complete document with the freshly read parts replacing theirs.
- `collect_all(conn, store, only: list[str] | None=None, parts: dict[str, set | None] | None=None)` — Collect every source (or `only` these kinds, or `parts`: kind -> parts to read, None = whole source); a failing
- `prune(conn, keep_days: int=30)` — Delete snapshots older than keep_days, always keeping the latest one of each kind.

## research/web.py

Web access shared by every source: JSON / pages, FlareSolverr behind Cloudflare challenges, Next.js flight data.

- `now()` — 
- `fetch_json(url: str, payload: dict | None=None)` — 
- `_parse_time(value: str | None)` — 
- `fetch_text(url: str)` — A page, directly; through the local FlareSolverr when the site answers 403/503 (Cloudflare challenge —
- `_json_array(text: str, start: int)` — The JSON array starting at text[start] == '[' (string-aware bracket matching).
- `_json_object(text: str, start: int)` — The JSON object starting at text[start] == '{' (string-aware brace matching).
- `rsc_text(page: str)` — Concatenated Next.js flight payload (self.__next_f.push([1, "..."])) of a server-rendered page.
- `_github_json(url: str)` — 
- `post_json(url: str, payload: dict, attempts: int=4)` — POST a JSON body, polite backoff on rate limits / server errors (crowdsourced APIs such as Design Arena).
- `html_tables(page: str)` — Every top-level <table> of a server-rendered page as rows of cell texts (block children on their own line).

## serve/__init__.py

Serve: what Walter calls at run time — pick a model for a task, understand a request (decision model),


## serve/agent_view.py

What an agent sees of a routing decision: the choice, why, and every execution route with what a million tokens

- `view(d: dict)` — 
- `route_line(e: dict)` — One execution route as the agent needs it: who runs it, and what a million tokens costs there (in / out):

## serve/allocation.py

Centralized dynamic multi-subscription & multi-account resource allocation for Walter Router / walter-llm.

- `_cards()` — 
- `_dt(value)` — 
- `_route_key(route: dict)` — 
- `provider_cache_spec(provider: str)` — What a warm cache is worth in this subscription's quota; a provider without quota weights promises nothing.
- `record_success(session_key: str | None, route: dict, now_ts: float | None=None, *, prefix_tokens: int | None=None, cache_ttl_s: float | None=None, state: RuntimeState | None=None)` — Remember the provider/account & real cached prefix that served `session_key` within its provider cache TTL.
- `get_affinity_entry(session_key: str | None, now_ts: float | None=None, *, state: RuntimeState | None=None)` — 
- `get_affinity(session_key: str | None, now_ts: float | None=None, *, state: RuntimeState | None=None)` — 
- `marginal_cost_factor(route: dict, *, est_input_tokens: int | None=None, affinity_entry: dict | None=None)` — Compute effective marginal input-cost multiplier for the next call on `route`.
- `record_rate_limit(route: dict, *, exhausted: bool=False, now_ts: float | None=None, state: RuntimeState | None=None)` — Temporarily steer subsequent calls away from a subscription account that just refused for rate/quota limits.
- `cooldown_until(route: dict, now_ts: float | None=None, *, state: RuntimeState | None=None)` — 
- `reset_runtime_state(state: RuntimeState | None=None)` — Clear in-RAM cache affinity & rate-limit cooldowns (for tests).
- `_bg_policy(route: dict, reserved_rules: dict | None)` — Return effective background surplus policy for `route`, or None if strictly hard-reserved against background.
- `raised_ceiling(percent: float, sub: dict)` — A background limit while the vendor raises the plan's limits (`raised`: how many times further a point goes,
- `background_surplus_allowed(route: dict, rule: dict, now: datetime | None=None)` — Check if a reserved account with `background_surplus` policy currently has safe surplus for background work.
- `evaluate_subscription(route: dict, *, priority: str='interactive', agent: str='', correlation: dict | None=None, reserved_rules: dict | None=None, now: datetime | None=None, now_ts: float | None=None, state: RuntimeState | None=None)` — Evaluate one subscription route's live eligibility, surplus score, and next reset time.
- `order_routes(plan: list[dict], *, priority: str='interactive', access_policy: str='any', agent: str='', correlation: dict | None=None, reserved_rules: dict | None=None, session_key: str | None=None, est_input_tokens: int | None=None, paid_providers: set[str] | frozenset[str]=frozenset({'kie', 'openrouter', 'arnict'}), now: datetime | None=None, now_ts: float | None=None, state: RuntimeState | None=None)` — Dynamically reorder `plan` according to priority, access_policy, live surplus, and cache-aware marginal cost.

## serve/api.py

Versioned public API descriptions, used by schema output and maintained reference docs.

- `p(kind, description, default=None, **extra)` — 
- `tools()` — 
- `schema()` — 

## serve/brief.py

What an agent must know about Walter Router to use it: what it is for, how to call it, and the parameters that

- `_short(text: str | None)` — First sentence of a role description, without where it runs (« Via Flow… »: the router's business).
- `_tasks(rows: list[dict], interfaces: tuple[str, ...], only: tuple[str, ...]=(), skip: tuple[str, ...]=())` — 
- `_web_quick()` — The intents the owner's rule gives to a web chat service (knowledge.json web_services), as task keys.
- `text(conn, owner: str | None=None)` — Compact operational guidance, independent of current model names, prices and provider choices.
- `document(conn, owner: str | None=None)` — 
- `write(conn)` — Publish both representations from the same producer; keep unchanged bytes stable.

## serve/cards.py

The card of a model at a provider: how to use it (docs/PLAN.md lot 2, 22/12/2026).

- `_load(name: str)` — 
- `norm(model: str)` — `anthropic/claude-opus-5.5` and `claude-opus-5-5` are one model.
- `_put(out: dict, entry: dict, now: datetime)` — 
- `_media(model: str, provider: str)` — 
- `card(model: str, provider: str, now: datetime | None=None)` — 
- `text_card(c: dict)` — 
- `for_target(conn, target: str | None, poste: str | None)` — The card of `model@provider`, or of the route a poste is served by now, completed with the model's own limits.

## serve/choose.py

What the router (and the orchestrator) calls: pick the model for a task, the owner's preferences first.

- `latest_run(conn)` — 
- `routes_for(conn, model_id: str, interface: str, modes: list[str] | None=None)` — Every current route for one model: subscription first, then paid routes cheapest first.
- `_pinned_answer(conn, task: dict, pref: dict)` — 
- `_best_score(conn, snaps: dict, boards: list[dict], model_id: str)` — Score on the first board of the task that measures the model (primary first): boards are never mixed,
- `pick_required(conn, t: dict, require: str, limit: int=5)` — Best callable model satisfying a hard constraint (unrestricted / open weights / video input) for a task.
- `pick(conn, task: str, level: str | None=None, role: str | None=None, require: str | None=None)` — The owner's favourite for (task, role) first; otherwise the computed choice for the task's objective.
- `_level_answer(conn, t: dict, level: str | None=None)` — A background text poste (compression, extraction…) follows one of the owner's text tiers — their declared pin for
- `set_preference(conn, task: str, objective: str | None=None, pin: str | None=None, provider: str | None=None, note: str | None=None, role: str='default', watch: str | None=None)` — Record the owner's declaration. Pinning records every current challenger as 'baseline' (no alert for those).

## serve/engine.py

walter_run text jobs executed by Walter Engine (lot E5, 2026-11-10) — no second agent loop in the Router.

- `binding()` — 
- `enabled(d: dict)` — Text jobs go to the engine when the instance says so — a model NAMED by the owner too: the Router validated it
- `unavailable(d: dict, reason: str, detail: str | None=None)` — The structured refusal of a text job the engine cannot take (no binding, engine down): said, never retried by a
- `_token(b: dict)` — 
- `_post(b: dict, body: dict, timeout: float)` — 
- `engine_task(d: dict, spec: dict)` — 
- `speciality(conn, task: str | None)` — A specialised text task the engine can carry out: its own ranking, not a module's internal poste, not a task
- `run_text(d: dict, spec: dict, *, memory, persist, caller: str='walter_run')` — One delegation to the engine; the result has the shape of the former text path (ok, output, tools…).

## serve/execution.py

Ordered provider routes and execution metadata for Walter consumers.

- `kie_codex_models()` — GPT models Kie's Codex API serves, as its free model list last said (2026-11-22: the list written by hand on
- `_runnable(offer: dict)` — (Hermes provider, model id at that provider, status key) or None when Hermes cannot run this offer.
- `reliability_batch(conn, pairs: list[tuple[str, str]])` — Batched recent execution reliability across (provider, model) pairs (1 SQL query instead of N+1).
- `reliability(conn, provider: str, model: str)` — Recent real executions of this provider x model (models.exec_log, skipped attempts excluded: walter-llm logs a
- `quota_spent(r: dict)` — A subscription route whose weekly quota is spent (provider meter at 100 %), or whose session window is full.
- `subscription_exhausted(execution: list[dict])` — The model has subscription routes and every one of them is spent (all accounts).
- `subscription_accounts(conn)` — route provider -> its subscriptions, the one to use first ahead (account_order, else declaration order), each
- `unused_pace(c: dict, now: datetime | None=None)` — Weekly % still to use per hour before the reset; None without a live meter and reset time, 0 once spent.
- `account_order(subs: list[dict], now: datetime | None=None)` — subs in declaration order; the account that most needs using goes first (see ACCOUNT_SWITCH_GAIN).
- `subscription_costs(conn)` — route provider (codex) -> its first subscription: cost price, plan name, quotas (see subscription_accounts).
- `host_order(conn, model_id: str, usage: str='interactive')` — Usable hosts behind OpenRouter for this model, cheapest first (models.usable_endpoints); flex tier only for
- `routes(conn, model_id: str, variant: str='', preferred: str | None=None, usage: str='interactive', modes: list[str] | None=None)` — Every way Hermes can run this chat model, in the owner's order: subscription (while its weekly quota is not
- `_uuid(value)` — 
- `log(conn, entry: dict)` — One routed execution attempt (from the Hermes plugin or the media executor).
- `_kie_media(kie: str)` — Kie's media API (video, image, music tasks) is another service than its Claude chat API: usable when the
- `_refused(url: str, body: dict, headers: dict)` — Free liveness check of a paid chat endpoint (owner 2026-11-21: « la vérification du modèle et du provider doit
- `_get_json(url: str, headers: dict, data: bytes | None=None)` — 
- `_journal_provider(entry: dict)` — 
- `recent_failures(window_h: float=24, last: int=3, tail_bytes: int=4000000)` — Providers whose `last` most recent REAL calls (the gateway journal, within window_h) all failed: the free check
- `probe(conn, only: str | None=None, timeout: int=90)` — Free check per API provider: never a generation, never a billed token (owner 2026-11-21). Account and credit

## serve/intent.py

Intent classification by the decision model (OpenRouter's Decisions API, or Cloudflare Workers AI for Clef).

- `chain(conn)` — Decision models to try, in order. The best one comes from the 48 h cycle (task 'decision', AA Decision Index,
- `_native_pin(conn)` — The owner's pinned decision model when its provider is Liquid's own API (`pinned_provider = 'liquidai'`, not a
- `_typed(conn, best: str, decision: dict)` — Walter Decision 2.0 (17/11): the model whose routes carry d1.2's typed kinds (values read, estimates,
- `_cloudflare(model: str, payload: dict, timeout: float)` — Cloudflare Workers AI (Clef family, free daily allocation). Scoped token preferred; the global key only when
- `_nace(model: str, payload: dict, timeout: float)` — Nace systemone (Drex Max): the OpenRouter Decisions contract on Nace's own API (2026-11-13); Liquid's own
- `_criteria(conn)` — 
- `_decisions(conn, state: dict, questions: dict, timeout: float, models: tuple | None=None)` — One Decisions call along the chain (first model that answers) -> (answers, raw answer, ms, errors). Every
- `ask(conn, question: str, options: dict[str, str], context: str | None=None, timeout: float=8.0, models: tuple | None=None)` — The decision model for an agent's own quick choice (sort, yes/no, pick one of several options):
- `classify(conn, request: str, timeout: float=8.0, models: tuple | None=None, context: str | None=None)` — {'task', 'task_confidence', 'video_role', 'role_confidence', 'level', 'unrestricted', 'model', 'cost', 'ms'}.
- `classify_questions(conn, request: str, context: str | None=None)` — The routing decision's payload (state, questions): what `classify` asks, also asked by the decision bench.

## serve/media_exec.py

Direct media generation (image, video, music, voice) on the model the router picked.

- `_models(conn=None)` — The media executors: config/media_models.json (Kie paths, prompt styles, workflows), plus — given a DB
- `supports(cfg: dict, modes: list[str] | None)` — A configured executor keeps its own paths; a derived (OpenRouter-only) one runs only the modes it declares.
- `_schemas()` — 
- `_http(method: str, url: str, headers: dict, body: dict | None=None, timeout: int=60)` — 
- `_nearest(value: Any, allowed: list)` — Closest allowed value (case-insensitive for strings, numeric distance for numbers/durations).
- `coerce(path: str, params: dict)` — Keep only the fields the Kie model accepts, mapped to its allowed values (duration, resolution, ratio).
- `craft_prompt(conn, request: str, style: str | None)` — Rewrite the owner's request in the model's prompt style with the economic text tier (L1, walter-llm direct
- `openrouter_id(conn, model_id: str)` — 
- `chat_capable(conn, model_id: str)` — The model has a chat offer on OpenRouter (a chat model that hears audio, e.g. Gemini Flash-Lite), as opposed
- `choose_provider(conn, model_id: str, interface: str, resolution: str | None, has_kie_path: bool, or_id: str | None)` — The owner's order for paid media: Kie if it has the model and is not > 25 % dearer than OpenRouter at this
- `fallback_models(conn, task: str, role: str | None, model_id: str, mode: str | None=None, n: int=2, declared_only: bool=True)` — Other models to try when every provider of `model_id` failed. Since 2026-10-22 (owner: « le secours, c'est pas
- `_kie_key()` — 
- `run_kie(path: str, params: dict, kind: str)` — 
- `run_openrouter(or_id: str, kind: str, params: dict)` — 
- `test_run()` — A test run: the engine sets WALTER_RUN_CHANNEL=test for its test principals (benches, scenarios).
- `_image_ref(u: str)` — An input image for the Responses API: a URL as is, a local file as a data URL.
- `codex_driver(conn)` — The text model that calls the image tool: the Router's own general L1 pick, on its Codex execution entry.
- `run_codex_image(conn, prompt: str, image_urls: list[str] | None=None)` — One image through the Codex subscription's image tool. Returns {"b64": [...], "cost_usd": 0.0, ...}.
- `_download(urls: list[str], b64: list[str], folder: Path, stem: str, auth: dict | None)` — 
- `generate(conn, request: str, task: str | None=None, role: str | None=None, image_urls: list[str] | None=None, aspect_ratio: str | None=None, duration: int | None=None, resolution: str | None=None, paid_fallback: bool=False, craft: bool=True, _depth: int=0, model: str | None=None, _fallback: bool=True, voice: str | None=None, style: str | None=None, provider: str | None=None)` — 

## serve/named.py

A model named by the owner (« avec Opus 5.5 chez Kie ») runs as named, or the answer says why it cannot: never a

- `resolve(conn, name: str)` — (model_id, variant) of a name as the owner or an agent writes it, or None.
- `named(conn, model: str, provider: str | None=None, task: str | None=None)` — The decision for a named model (and provider): its task, and for text the execution routes at that provider

## serve/oneshot.py

One-shot answers for the Router's own needs (lot E6, 2026-11-10: no longer through Hermes).

- `_llm_token()` — 
- `complete(prompt: str, source: str, *, task: str=ECONOMIC, timeout: int=240, max_tokens: int=2000)` — One completion from walter-llm (task = a Router poste; `general/L1` = economic tier). None on any failure.
- `transcribe(path: str, source: str='walter-router', *, task: str='stt', timeout: int=180)` — One audio file → its transcript by the Router's `stt` poste through walter-llm (2026-11-11: the capability
- `delegate(prompt: str, source: str, *, timeout: int=900, task: str='general')` — One task for Walter Engine (Engine API `delegate`): tools, policy and run are the engine's.
- `ask_l1(conn, prompt: str, source: str, timeout: int=240, tools: str='memory', max_turns: int=1)` — Former Hermes one-shot, same signature: no tool use → economical direct path; tools (web…) → the engine.

## serve/routes.py

Ordered providers of the selected model, media provider routes, service poste ids and the free-text entry.

- `with_execution(conn, out: dict)` — Add the selected model's ordered providers; availability never authorises another model.
- `specialised(conn, out: dict)` — The owner's rule for specialised tasks when `out` is one: a text task of its own ranking. {} for a text tier, a
- `subscription_substitutes(conn, out: dict, level: str, usage: str, modes: list[str], special: bool=False)` — Routes of other models that do a text tier's work at least as well on a subscription with quota left (owner,
- `_subscription_routes(conn, out: dict, tier: dict, candidates: list[dict], level: str, usage: str, modes: list[str], max_models: int)` — The candidates' unspent subscription routes, in their order, at most `max_models` models.
- `route(conn, request: str, task: str | None=None, level: str | None=None, context: str | None=None, web_rules: bool=True)` — Free-text request -> intent by the decision model (task, video role, level, unrestricted) -> decision + routes.

## serve/run.py

Do the job on the chosen model — one entry for every runtime (Hermes plugin, walter MCP, the command).

- `default_toolsets()` — 
- `_memory(action: str, payload: dict)` — Walter Memory's Run Plane through its command (declared interface); never blocks the sub-agent.
- `_persist_observations(output: str, run_id: str | None, task_id: str | None, geo: dict | None)` — persist="observations": the answer's "observations" list becomes sourced observations of the run (Walter
- `decide(conn, spec: dict)` — 
- `_web(conn, d: dict, spec: dict)` — The owner's rule gave this intent to a web chat service: the user's own words go there (the request, else the
- `_run(conn, spec: dict)` — 
- `_dispatch(conn, d: dict, spec: dict)` — 
- `run(conn, spec: dict)` — Versioned result; existing fields remain compatible with every current adapter.

## serve/web.py

Conversational web services as a Router tool (walter_web): a message, optional files and model, the reply verbatim.

- `out_dir()` — Same place as the router's generated media (the agents already look there).
- `converse(spec: dict)` — 
- `_enabled()` — Services the gateway has enabled (its own rule table, the owner's switch).
- `commands()` — Chat command → web service, from the gateway's rule table (`/gpt` → chatgpt…), for the Telegram door.
- `route_for(task: str | None, level: str | None)` — The web service the owner's rule gives this classified intent, or None.

## store/__init__.py

Store: the router's database (schema models in PostgreSQL): connection, migrations, maintenance.


## store/db.py

Connection handling. Credentials come from ~/.pgpass (never from code or DSNs).

- `_host_dsn()` — 
- `connect()` — 
- `migrate()` — Apply every migrations/NNN_*.sql not yet recorded in models.schema_migrations (each file is one transaction).

