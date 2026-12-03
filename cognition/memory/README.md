# walter-memory

| | |
|---|---|
| **Rôle** | Walter Memory : événements et objets canoniques, leur provenance, les connaissances dérivées, leur compréhension (dont la lecture par entité, le Kardex) et l'index de recherche. Héberge aussi le bus Walter et walter-logs. |
| **Propriétaire** | walter-memory (`/walter/cognition/memory`). |
| **État** | **active** (constat du 09/11/2026) : `walter-memory-gateway` (:8890), `walter-logs-watch`, timers des connecteurs ; génération g0 active, g1 lue aussi. Nettoyage : phases 0, 1 et 2 faites le 09/11/2026 ([docs/NETTOYAGE-2026-11.md](docs/NETTOYAGE-2026-11.md)). |
| **Ne fait pas** | Garder les octets bruts (Raw Vault, [vault/](vault/README.md)) ; choisir un modèle (Router) ; décider ce qui entre dans le contexte (Context) ; recopier l'exécution des agents dans `core.events` (elle vit dans `walter_logs` ; `tool.called`/`skill.used` sont des types retirés, refusés à l'écriture — `walter_memory/observability.py`). |
| **Contrats** | [contracts/memory.json](contracts/memory.json), [bus.json](contracts/bus.json), [logs.json](contracts/logs.json), [data-classes.json](contracts/data-classes.json), [maintenance.json](contracts/maintenance.json) ; [migrations/](migrations/) ; MCP `memory_*`, `logs_*`, `vault_*` ; passerelle 127.0.0.1:8890 ; `walter-memory logs digest <session> [--after-seq N] [--max-chars N] --cloud-safe --json` = condensé d'une session pour un lecteur (messages du propriétaire, dernière réponse de chaque tour, fichiers écrits, résumés de compaction ; par tranches, reprise par `to_seq` ; lecteur : ops/devboard, 2026-11-14). |

Walter Memory core (spec and decisions: `/walter/docs/` — ARCHITECTURE, DECISIONS, PLAN, RUNBOOK).

- `migrations/` — SQL, applied in order by `walter-memory migrate` (each file recorded in `core.schema_migrations`).
- `event_types/v1.json` — seed of the extensible taxonomy (`walter-memory types sync`).
- `walter_memory/` — library: `events` (append-only canonical store), `objects` (single Raw Vault registry,
  clear/secure zones; `search(thread_id=, event_id=)` = the files of a conversation or a message), `media` (A5: every object's derived text — audio → transcript by the Router poste `stt`, document → local extraction, image → OCR/caption by poste `vision` (off); driven by the bus `memory.object` inside the assimilation, switches `[media]` in `config/organic.toml`; failures retried with backoff, never recorded as final; `walter-memory media status|derive|backfill|search`; messages show their files at read time through `core.object_links`: `events.attachments` / `compact` / `render_messages`), `privacy` (classes, detectors, redaction), `llm` (the only door to external models:
  privacy + budget guard + accounting), `ingestion` (connectors, checkpoints, SKIP LOCKED queue), `purge`
  (break-glass : base active + registre hors base, `reapply`/`verify` après restauration, sauvegardes jamais modifiées
  automatiquement), `observability` (preuve contre `walter_logs` et retrait tracé des copies), `gateway` (HTTP 127.0.0.1:8890 ; pour le moteur, lot E2 : `POST /v1/runs/start|end`, `/v1/bus/emit` limité à `turn.started|turn.ended|session.ended` sans observation, `/v1/privacy/classify`, `cloud_safe` sur `/v1/context` ; socle A3/A4 : `/v1/tasks/list|update`, `/v1/experience`, `outcome` sur `/v1/runs/end`), `runs` (Run Plane : runs, sous-tâches déléguées et **objectifs** du propriétaire `runs.tasks` kind `objective` — ouverts / rattachés au fil par `runs.update` (un message que le preflight juge être une reprise — `requested.resume` — poursuit la tâche du fil quel que soit son acte ; la carte d'un sujet candidat dit la tâche qu'il porte ; un plan dégradé, qui n'a rien jugé, poursuit une tâche ouverte mais n'en ouvre aucune), suspendus sans activité, jamais perdus ; `walter-memory tasks`), `episodes` (épisode de tout run significatif, échecs compris, avec `outcome` {status, errors, lessons, solutions, pending}, publié en dérivé g1 `experience` ; `walter-memory experience`), `cli` (`walter-memory`).
- `connectors/` — source connectors (P2).
- `manifest/decisions.json` — Memory's decision signals (Walter Decision 2.0, 2026-11-17), asked by occasion through
  `llm.decide(..., occasion=, facts=, focus=, now=)`: `turn` (work, resume — read by the preflight for the Run Plane),
  `incoming` (triage: action, urgency, category, needs_reply; readings on a cue only: deadline, amount →
  `triage.observed`, rules « deadline within a day » → today, « amount to pay or receive: kept » instead of ignore),
  `outgoing` (disclosure: commits, and the days and amount committed to, said in `check()` reasons). Dates are read
  against the day the message was received. `context.resolve_people` / `people_cards`: names read in a message → one
  person (exact name, alias or unique first name among people with ≥ 20 messages) or « N people carry this name »,
  never the candidates. Readings are never written as memory by themselves.
- **Understanding and entities** (02/12/2026, `docs/KARDEX-ORGANIQUE.md`; the Kardex is a reading of Memory, it has no
  intelligence of its own): `resolve.py` (one resolver for messages, extraction and old knowledge: exact name, first
  name, approximate spelling, sound key, role, description, previous exchange → certain / probable / ambiguous /
  impossible), `entities.py` (qualification of an entity: nature, then standing; `link_stock` links old knowledge),
  `understanding.py` (ONE mechanism for entities, relations, habits, preferences, behaviour, objectives, decisions,
  problems: `understand(key)`, every point citing its evidence, through the queue `memory.understanding`;
  `view(entity, needs)` composes what a reader asks, the owner's dimensions included; older knowledge is proof or clue,
  rewriting from the evidence, open questions: `docs/KARDEX-ORGANIQUE.md` § 6), signals `entity_ref` / `entity_needs` in
  `manifest/decisions.json`, `style.py` (measured, never stored). Links and points are written through the knowledge
  gate: tagged and reversible.
- `tests/` — `venv/bin/python -m pytest -q tests/`.

- `ops/` — authoritative offsite backup/restore and maintenance scripts; installed entrypoints are symlinks.
- `walter_memory.backup_bundle` — discover module sources and integration dependencies; versioned
  SHA-256/mode/link manifest, Python package inventories and mandatory entrypoint checks.
  PG (all schemas) and existing Raw Vault objects are separate payloads. Verification does
  not yet prove a complete install on a clean VM. See the operational runbook for encrypted restore commands.

- `walter_memory.overland` — restricted Overland GPS ingress, separate systemd unit on loopback :3010; see `docs/OVERLAND.md`. Raw samples stay local_only.
- `walter_memory.whereabouts.current()` (2026-11-18) — where the owner is, read-only, no model: the last
  `location.sample` with its time (`recent` under 2 h, `old`, `absent`), coordinates rounded to ~110 m, the known
  place it falls in and the probable home (Memory V1 flows). Read only when the reader may read `local_only` (the
  cloud ceiling of organic.toml), else `withheld`. Consumer: walter-context's `position` block, when the preflight
  says the answer depends on where the owner is.

## Beeper Server natif (16/11/2026)

Le connecteur Beeper utilise le client public `walter_beeper.BeeperClient` de core et le grant Secrets nommé. Aucun accès Mac dans la configuration active. `walter-memory-beeper-watch` reçoit les événements WS et les remet dans `ingestion.jobs` ; les événements canoniques, médias et curseurs sont transactionnels et dédupliqués. La bascule reprend au dernier ordre connu du connecteur Mac, sans backfill historique. Les IDs API locaux sont rapprochés des IDs canoniques par conversation/ordre/date/sens/expéditeur ; les alias restent dans les checkpoints existants. La reconnexion programme un rattrapage HTTP ; le timer existant récupère les messages récents depuis la bascule (un jour maximum) et les médias. Le WS amont est sans replay : une modification ancienne absente de cette fenêtre ne peut être garantie pendant une coupure. Les points de reprise Mac sont conservés ; les curseurs du nouveau profil sont dans `endpoints.oracle-server`. Tests : `tests/test_beeper_gap.py`, `tests/test_beeper_native.py` (base jetable 5440). Le transport ne peut pas envoyer en tant que lecteur Memory ; les envois appartiennent au canal du moteur.
