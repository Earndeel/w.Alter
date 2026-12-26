---
name: walter-memory-readonly-audit
description: Use when auditing Walter Memory on Monsieur's VM against live PostgreSQL, checking entity distributions, Silver/Gold processing, project hierarchy, working memory, or model consumption without modifying the system.
---

## Establish a read-only baseline

- Work from `/walter/cognition/memory`. Do not restart workers, resume paused processing, run migrations, rebuild projections or change configuration during an audit.
- Record the code revision and existing work without disturbing it:

```bash
cd /walter/cognition/memory
git --no-optional-locks status --short | head -30
git log -1 --oneline
ls migrations | tail -15
```

- Compare repository defaults in `config/` with deployed settings in `/user/Lucas/config/memory/`, especially `organic.toml` and `projects.toml`. Check configuration loading in the code before claiming which settings apply.

## Query live PostgreSQL without psql

`psql` was absent on this VM. Use `walter-python` and `psycopg` with the DSN read internally from `/etc/walter/database.url`. Never print the DSN. Use an inline helper so an audit requiring no file changes needs no scratch files.

```bash
cd /walter/cognition/memory
q() {
  timeout 90 walter-python -B -c '
import sys, psycopg
from pathlib import Path
dsn = Path("/etc/walter/database.url").read_text().strip()
with psycopg.connect(dsn, options="-c default_transaction_read_only=on -c statement_timeout=80000") as c:
    c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    assert c.execute("SHOW transaction_read_only").fetchone()[0] == "on"
    for sql in sys.stdin.read().split(";;"):
        if not sql.strip(): continue
        cur = c.execute(sql.strip())
        print(" | ".join(d.name for d in cur.description))
        for row in cur: print(" | ".join("NULL" if v is None else str(v) for v in row))
    c.rollback()
'
}
```

Pass only reviewed SELECT statements through `q`. Separate statements with `;;` outside SQL literals. Put all counts that must reconcile in the same invocation to share one snapshot. Each invocation starts a new snapshot. If `walter-python` is unavailable, verify `python3 -B -c 'import psycopg'` before substituting it.

## Discover schema before counting

```bash
q <<'SQL'
SELECT now(), current_database(), current_setting('transaction_read_only');;
SELECT schemaname, relname, n_live_tup FROM pg_stat_user_tables WHERE schemaname <> 'walter_logs' ORDER BY 1,3 DESC;;
SELECT table_schema,table_name,string_agg(column_name||':'||udt_name,', ' ORDER BY ordinal_position) FROM information_schema.columns WHERE (table_schema,table_name) IN (('core','entities'),('core','derived_items'),('core','relationships'),('core','events'),('views','view'),('views','version'),('system','model_calls')) GROUP BY 1,2 ORDER BY 1,2
SQL
```

- Treat `n_live_tup` and `pg_class.reltuples` as estimates for discovery only. Use `count(*)` for reported totals.
- Inspect live constraints and migrations to separate allowed values from values actually populated. Do not assume entity type, view kind, project tag and semantic domain are interchangeable.

## Establish counting populations

```bash
q <<'SQL'
SELECT entity_type,status,count(*) FROM core.entities GROUP BY 1,2 ORDER BY 3 DESC;;
SELECT generation,derived_by,kind,status,count(*) FROM core.derived_items GROUP BY 1,2,3,4 ORDER BY 5 DESC;;
SELECT horizon,status,count(*),count(embedding) AS embedded FROM views.view GROUP BY 1,2 ORDER BY 3 DESC;;
SELECT depth,builder,count(*) AS versions,count(DISTINCT view_key) AS distinct_views FROM views.version GROUP BY 1,2 ORDER BY 3 DESC;;
SELECT count(*) AS active_g1_extract FROM core.derived_items WHERE derived_by='l3.extract' AND generation='g1' AND status IN ('derived','verified') AND (valid_to IS NULL OR valid_to>now())
SQL
```

- The last query is the observed active G1 extraction population, not a universal definition of facts, episodes or profile points. Verify the current consumer predicates and item kinds before using it as a denominator.
- Inspect `walter_memory/understanding.py` and the relevant migrations for how the current synthesis and its points are represented. `views.version` is history: do not count every version as a current profile. Inspect the latest synthesis per `view_key` using `WHERE depth='synthesis' ORDER BY version DESC LIMIT 1` in a lateral join when that matches the consumer.
- Preserve missing subjects and untyped rows with LEFT JOINs. Check merged entities and status filters. Distinguish unique items from item-to-entity memberships; reconcile grouped totals against an independent count of unique IDs. Report overlaps rather than silently double counting.

## Trace actual processing and consumption

```bash
cd /walter/cognition/memory
grep -nE '^(def|class|[A-Z_]{3,} ?=)' walter_memory/understanding.py
sed -n '1,65p' walter_memory/working.py
sed -n '1,65p' walter_memory/projection.py
grep -n 'def expire' -A18 walter_memory/consolidate.py
grep -rnE 'communities_and_bridges|projects\.toml|def (parent|children|hierarchy|_parents|lineage|family)' --include='*.py' walter_memory
```

- Trace raw events, extraction, derived items, synthesis and actual retrieval separately. A schema field or allowed status does not establish that a worker populates it or that a consumer reads it.
- `working.py` describes conversation state as a projection rebuilt from Memory, not a second independent store. Verify its current implementation before proposing new storage.
- Distinguish implemented behavior, observed usage, dormant capabilities and proposed changes. Do not turn proposed active-memory formats or links into claims about the live schema.

## Audit nested projects independently of the entity graph

```bash
cd /walter/cognition/memory
sed -n '/^\[parents\]/,$p' /user/Lucas/config/memory/projects.toml | head -100
grep -niE 'kardex|cardex' /user/Lucas/config/memory/projects.toml
```

Inspect `projection.catalog` first to confirm it is read-only, then resolve the effective hierarchy rather than relying solely on TOML or name prefixes:

```bash
cd /walter/cognition/memory
timeout 60 walter-python -B - <<'PY'
from pathlib import Path
import psycopg
from walter_memory import projection as p
with psycopg.connect(Path('/etc/walter/database.url').read_text().strip(), options='-c default_transaction_read_only=on -c statement_timeout=50000') as c:
    assert c.execute('SHOW transaction_read_only').fetchone()[0]=='on'
    cat=p.catalog(c)
    print('catalog',len(cat),'with parent',sum(bool(v.get('parent')) for v in cat.values()))
    for key in cat:
        if not any(s in str(key).lower() for s in ('kardex','cardex','walter-memory')): continue
        chain=[key]
        while True:
            parent=cat.get(chain[-1],{}).get('parent')
            if not parent: break
            if parent in chain:
                print('cycle',chain,parent); break
            chain.append(parent)
        print(' -> '.join(map(str,chain)))
    c.rollback()
PY
```

Compare the catalog with active extraction tags:

```bash
q <<'SQL'
SELECT lower(attributes->>'project') AS project,count(*) FROM core.derived_items WHERE derived_by='l3.extract' AND generation='g1' AND status IN ('derived','verified') AND (valid_to IS NULL OR valid_to>now()) AND lower(attributes->>'project') ~ 'walter|kardex|cardex|memory|memoire' GROUP BY 1 ORDER BY 2 DESC
SQL
```

- Separately inspect `core.relationships` by joining `subject_id` and `object_id` to `core.entities.entity_id`. Check predicate, direction and status. Do not infer graph edges from the projection catalog or vice versa.
- Monsieur clarified the intended semantics: Walter is the overall digital symbiote project; Walter Memory is its PostgreSQL-backed memory module; Kardex/Cardex is the social view of Memory. A catalog parent chain is not evidence that Kardex is an independent subproject. Distinguish aliases, containment, views and associations. Flag conflicts for confirmation rather than silently changing records.

## Audit token consumption when requested

After confirming the live columns, use explicit half-open date ranges and provider/status filters. Example for the historical audit window, replacing dates for a new request:

```bash
q <<'SQL'
SELECT processor,count(*) AS calls,sum(input_tokens) AS input_tokens,sum(cached_tokens) AS cached_tokens,sum(output_tokens) AS output_tokens FROM system.model_calls WHERE at>='2026-11-20' AND at<'2026-12-26' AND status='ok' AND provider ILIKE '%codex%' GROUP BY 1 ORDER BY 3 DESC
SQL
```

- Verify provider labels and database timezone. Separate cached, input and output counts; do not add cached tokens to input without checking accounting semantics.
- For source-level JSON usage, inspect the available keys and handle `input_tokens` versus `prompt_tokens` with `coalesce`. Distinguish genuinely empty extraction calls from reuse. Do not equate token shares with billed costs or subscription consumption without supporting accounting data.
- Return dated counts, filters, denominators, discrepancies and code references. Avoid exposing raw private content. Leave paused jobs and ongoing work untouched.
