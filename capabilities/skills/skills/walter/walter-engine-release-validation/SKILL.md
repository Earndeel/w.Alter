---
name: walter-engine-release-validation
description: Use when applying Walter Engine runtime changes, reloading its production configuration, deploying Portal assets, or validating persistent Python kernel behavior on Monsieur's VM.
---

# Validate a Walter Engine release

## Establish the live runtime and rollback

Read the current engine README, release/migration notes and rollback record before acting. Resolve the core path with `walter path core`. Verify the actual systemd unit and process; do not infer production from old documentation. Since the native-engine switch of 2026-11-17, the observed production unit is `walter-engine.service` (`walter-python -m walter_engine serve`); `dsh-web.service` is masked. Never unmask or resurrect a retired runtime for a visual deployment.

Back up affected files under the instance's backups/changes directory. Record hashes and reject concurrent edits. Parse the effective instance TOML and check selected nonsecret settings: duplicate tables can cause a silent fallback to neutral configuration. Keep other agents' changes.

## Decide whether a restart is necessary

Native Portal assets live under `core/engine/walter_engine/ui`. The native web server reads them with FileResponse for each request; index uses no-store and assets no-cache. Pure HTML/CSS/JS updates need a browser reload, not an engine restart. Preserve app.js when the change is only presentation. Verify the current server implementation before relying on this behavior.

If runtime/config changes require a restart, identify idle state first: unit start time, current engine activity, open-run state, active `walter-python-*` kernel units, and recent lifecycle events. On the native engine, aggregate journal `turn/start`/`turn/end` and session principal metadata without printing message contents. An unclosed turn may be a technical test awaiting approval; distinguish it from a real owner workload. A running service alone is not evidence that it is idle. Do not kill a real user turn or kernel workload merely to finish validation; defer or coordinate the interruption.

## Apply and verify the intended behavior

Reload only the active unit if required. Verify active/running and its current start timestamp, then the actual web/API endpoints. Keep authorization enabled: an anonymous 401 may prove the host fence accepts the expected Host; it does not prove an authenticated UI works.

For public Portal QA, use `browser_session(site, session, engine)` and `walter-browser` to drive the approved authenticated browser. Never extract cookies/signing keys or forge sessions. Test desktop/mobile, actual controls and errors without exposing private conversation contents. A theme check does not require sending a real user message.

For kernel/PATH changes, test through the documented Engine API or production conversation interface, not a host-shell substitute. An explicit technical test can ask the python tool to run `bash('python --version && which python pip')`. Inspect the execution trace and interpreter paths. For persistence/recovery claims, test across turns or a controlled restart separately; one successful call does not establish recovery.

## Clean up and record

If an end-to-end test creates durable tasks, compare tasks_list before/after and close only positively identified technical-test tasks with task_update and a note. Do not assume labels such as test or e2e isolate tasks on every historical runtime; verify the live implementation. Never close real mission follow-up as test cleanup.

Record the changed files, backup, restart (if any), browser/HTTP results, actual kernel output when relevant, test-task cleanup and limitations. Keep service availability, UI validation and model/tool execution as separate claims. For a failure, follow the documented rollback without restoring unrelated state or reviving a retired engine.

## Qualifier la production réelle sur la VM et résorber les services périmés

1. Lire `/walter/docs/V1.md` pour les critères de mise en production, puis `/walter/docs/RUNBOOK.md` et `/walter/core/GUARDIANS.md` pour les procédures de réparation. Relever `systemctl --failed --no-pager`, `df -h / /user`, `timeout 300 walter check`, `timeout 200 walter-guardians status` et `timeout 60 walter-ops backup status`. Lire les champs JSON et conserver les codes de sortie : un `| tail` seul peut masquer un échec.
2. Distinguer sauvegarde et restauration. Vérifier `systemctl list-timers --all --no-pager`, `systemctl show walter-offsite-restore-test -p ExecMainExitTimestamp -p Result -p ExecMainStatus` et `journalctl -u walter-offsite-restore-test --no-pager -n 30`. Sans résultat récent attestant une restauration réussie, noter « restauration non prouvée », même si la sauvegarde est verte ou le timer armé.
3. Exécuter `walter deploy check --json`. Lire `stale`, les entrées `services` marquées `stale` (`unit`, `newest`, `behind_s`) et `repair_plan`. Une unité active peut encore tourner sur l'ancien code : ne pas conclure à partir de `systemctl` seul.
4. Avant toute relance, consulter `walter-memory runs list --limit 20` et confirmer l'absence de tour moteur, d'appel vocal et de traitement mémoire long. Si l'activité est inconnue, différer. Suivre le plan courant plutôt qu'une liste d'unités copiée d'une ancienne session. Utiliser `walter deploy restart <unit>` pour la réparation ciblée, moteur en dernier : la commande revérifie l'état, diffère `dsh-web` et `walter-telegram` pendant un tour moteur et limite la relance à une fois par unité et par heure. Ne pas activer la réparation automatique sans accord explicite ; retrouver sa configuration avec `walter instance config core deploy.toml`.
5. Après relance, exiger zéro service périmé dans `walter deploy check --json`, puis vérifier `walter_health`, `curl -fsS http://127.0.0.1:8895/v1/health` (et non `/health`) et `curl -fsS http://127.0.0.1:3080/ -o /dev/null`. Si la logique de déploiement ou des gardiens a changé, lancer `cd /walter/core && timeout 300 walter-python -m pytest -q tests/test_deploy.py tests/test_guardian*.py`. Distinguer ces tests ciblés des suites plus larges non vertes : une erreur de collecte (`mcp` absent) n'est ni un test passé ni une preuve de régression.
6. Consigner dans `/root/reports/` les preuves de validation, les échecs encore ouverts et les décisions attendues. Ne pas confondre « services à jour » et « feu vert production » si le disque, une connexion requise ou la preuve de restauration restent en défaut.
