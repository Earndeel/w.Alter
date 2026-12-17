---
name: walter-memory-preflight-debugging
description: Use when tracing a Walter Telegram turn that missed or misused memory, diagnosing context preflight latency, or verifying a Walter Memory fix on Monsieur's VM.
---

## Trace the original turn before changing anything

1. Find the engine session and event sequence. Set `DAY` to the incident date (`YYYY-MM-DD`), `QUERY` to a short search term, `S` to the returned session ID, and `SEQ` to the relevant event number. Keep raw transcripts and event payloads local; report only the evidence needed for the diagnosis.

```bash
walter-memory logs search "$QUERY" --limit 30
walter-memory logs sessions --since "$DAY" --limit 30
walter-memory logs timeline "$S" --seq "$SEQ" --before 60 --after 40 --max-chars 700
walter-memory logs get "$S" --seq "$SEQ" --max-chars 9000
```

Use `--json` on `timeline` or `get` when text truncation hides fields. Inspect specific intake, prepared-context, model, and turn-end events rather than reading the session as a single transcript. Distinguish what was retrieved from what was actually packed into the model's input.

2. Correlate the timeline with the VM's structured traces. Start with the shadow preflight record; if correlation is unclear, follow the engine's intake and payload traces. Match by session ID, turn ID or message hash where available, and check timestamps and their offsets. The VM journal is supplementary: a sparse journal does not mean preflight did not run.

```bash
ENGINE=/user/Lucas/state/core/engine/native
PREFLIGHT=/user/Lucas/state/context/shadow/preflight-$DAY.jsonl
rg -nF -- "$S" "$PREFLIGHT" "$ENGINE/intake/observations-$DAY.jsonl" "$ENGINE/payload/trace-$DAY.jsonl"
journalctl -u walter-engine -u walter-context-preflight --since "$FROM" --until "$TO" --no-pager
```

Set `FROM` and `TO` to the incident window with the appropriate timezone. Inspect the selected record's retrieval timings, pack notes, and deadline status. Distinguish a late source from an empty result or an entity-resolution miss. A source finishing after the cutoff does not establish that the model saw it. Do not assume a later turn used the same pack.

## Isolate the slow or wrong source

```bash
cd /walter/cognition/context
rg -n 'deadline|late|timeout|people_in|strip_markers' walter_context/{assembly,retrieval,media}.py walter_context/preflight
cd /walter/cognition/memory
rg -n 'def (get_context|people_in|person_card)|target_event_id|event\.retracted' walter_memory
```

- For Telegram voice or photo inputs, separate the owner's words from the transport marker. Check whether the raw marker or path reaches `people_in()` or another name detector. Use a synthetic marker with a path under `/user/Lucas/` to test the false positive; verify that the marker and path do not generate mentions and that legitimate text after the marker still does. Cover URLs if the same detector receives them. Clean text for entity detection without removing attachment metadata from the media-reading path. Treat a transcription spelling mismatch as a separate issue; do not infer a permanent alias from one replay.
- Time `walter_memory.social.person_card` and `walter_memory.context.get_context(message, include_profile=False)` with `walter-python` and `time.perf_counter()`. Compare the first and repeated calls, without printing cards or context bodies. A spurious person card can consume the entire context budget even when the intended contact resolves correctly.
- If PostgreSQL retraction checks dominate, audit every `target_event_id` predicate. Compare the existing JSONB containment form with equality on `r.payload->>'target_event_id'` only after verifying the existing expression index and retraction semantics, including typed or missing values and any scope filters. Check plans and equivalent results before applying the rewrite to matching sites. Do not raise the deadline to mask a slow query.

## Validate and reload an authorized fix

1. Inspect `git status --short` in `/walter/cognition/memory` and copy touched files with `cp -p` to a dedicated directory under `/user/Lucas/backups/changes/` before editing. Add a regression test for marker cleaning and run it with the affected suites. Preserve the pytest exit status (do not let `| tail` hide it). If failures appear unrelated, run the exact failing node IDs against an isolated pre-change baseline before calling them pre-existing. Do not stash someone else's work.

```bash
cd /walter/cognition/memory
walter-python -m pytest -q tests/test_owner_words.py
walter-python -m pytest -q tests -k 'context or social or retract or search or working or flows or events'
git diff --check
```

2. With restart authorization, reload consumers of the changed code. Inspect `open-runs.json` and `active.json` under `$ENGINE` before restarting the engine; defer if work is active or the state is unclear. Do not restart Telegram merely to check it.

```bash
systemctl restart walter-context-preflight walter-memory-gateway walter-memory-pipeline
systemctl is-active walter-context-preflight walter-memory-gateway walter-memory-pipeline
curl -fsS -m 5 http://127.0.0.1:8895/health
# Only when the engine is idle and needs to reload changed code:
systemctl restart walter-engine
systemctl is-active walter-engine walter-telegram
```

3. Replay a sanitized Telegram-shaped message directly through the real preflight, not by sending a Telegram message. Find the live request contract in the preflight service/source and engine caller rather than guessing an endpoint or payload. Use a distinct replay runtime and the engine's actual deadline (7 s in the observed run). Replay twice and inspect the returned pack: require the expected memory block, no path-derived person, and completion within budget. Service health and warm direct-call timings alone do not prove the engine's preflight path works.

4. Check post-change memory health. Run the autopilot unit only when authorized to execute it; confirm the report is fresh. Read `summary.score` and `summary.warnings`, not top-level score fields. The `snapshots/` directory can contain PostgreSQL `.dump` files, not historical JSON reports; identify report files by type before parsing.

```bash
systemctl start memory-autopilot
walter-memory health
walter-python -c "import json; d=json.load(open('/user/Lucas/logs/memory-autopilot/latest.json')); s=d['summary']; print(d.get('generated_at') or d.get('ts'), s.get('score'), s.get('warnings'))"
```

Report the failing stage, before/after timings, replay outcome, baseline test failures, service state, and whether changes were committed. Omit third-party identifiers and raw conversation content.
