---
name: walter-postgres-restic-backup-validation
description: Use when Walter's nightly PostgreSQL restic backup uploads unexpectedly large increments, or when changing or validating the SQL dump used by that backup.
---

## Establish what changed

1. Read `/walter/ops/backup/scripts/walter-restic-backup`, `/walter/ops/backup/scripts/walter-pg-ordered-dump`, and the backup sections of `/walter/docs/RUNBOOK.md` and `/walter/docs/DECISIONS.md`. Compare **added bytes for the `pg` backup**, not total snapshot size or total Drive traffic. Record several comparable nights before changing anything.
2. Separate application churn from export churn. PostgreSQL updates can move rows in physical scan order even when logical values are unchanged. Conversely, sorting by a random primary key makes new rows land throughout an otherwise stable export. If Memory repeatedly marks already-dirty views or rewrites unchanged state, fix that separately: condition writes on a real state transition, add a regression test that fails on the old code, and check service health and write rates after rollout.
3. Reuse the existing ordered exporter. Preserve pg_dump's pre-data, data, and post-data phases on one exported snapshot, and keep the result restorable as plain SQL. Order by a stable arrival timestamp then primary key where available; fall back to primary-key order where no suitable arrival column exists. Do not substitute a last-modified timestamp. If editing the exporter's Python-formatted catalog SQL, preserve `pg_toast%%` in the format string so PostgreSQL receives `pg_toast%`.

## Measure the change

1. Run `df -h /var/tmp` before writing multi-GB exports. Use `umask 077; W=$(mktemp -d /var/tmp/walter-pg-check.XXXXXX)` and keep raw SQL and logs local. Take two samples roughly 12 minutes apart with `/walter/ops/backup/scripts/walter-pg-ordered-dump walter-pg walter walter > "$W/a.sql"`, then the same command to `"$W/b.sql"`. Require both commands to succeed. Stream each SQL file by `COPY ... FROM stdin;` block through its `\.` terminator, hashing and counting bytes per table; report only table names and aggregate sizes. Use this to locate churn, not to estimate restic transfer: a changed block hash does not mean the whole table will be uploaded.
2. For a fair restic A/B test, create two **local scratch** repositories, one per exporter. Recover the old dump command and flags from the previous revision of `backup/scripts/walter-restic-backup`. In each repo, back up the first sample and then, about 30 minutes later, replace the dump at the **same path** with the second sample and back it up again. Compare bytes added in the second backup, not first-snapshot sizes. Use matched sampling windows, the same restic options, and explicitly local repository paths; never use the production Drive repository for this benchmark.

## Require a real restore before accepting the change

Use a fresh, dedicated scratch database name. If `createdb` reports that it exists, stop and choose another name rather than dropping it blindly. Budget for a full database plus indexes in the Docker volume.

```bash
set -euo pipefail
umask 077
W=$(mktemp -d /var/tmp/walter-pg-restore.XXXXXX)
DB=walter_ordered_check
docker exec walter-pg createdb -U walter "$DB"
/walter/ops/backup/scripts/walter-pg-ordered-dump walter-pg walter walter --counts "$W/counts.json" |
  docker exec -i walter-pg psql -U walter -d "$DB" -X -q -v ON_ERROR_STOP=1 > /dev/null 2> "$W/psql.err"
```

Check both pipeline stages and review `psql.err`. Compare the restored table list and each table's exact `count(*)` with the exporter manifest from the **same snapshot**, not the live database after the restore. Verify the restored index inventory against the source schema. Only then drop the database you created (`docker exec walter-pg dropdb -U walter "$DB"`) and remove the named scratch files. Avoid wildcard or recursive deletion through shell variables.

Update `/walter/docs/RUNBOOK.md` and `/walter/docs/DECISIONS.md` if behavior changes. Keep the regular restore drill. Record the short-window A/B result separately from the next scheduled 05:10 UTC run; check that run's `pg` added bytes against the historical range before claiming an overnight improvement.
