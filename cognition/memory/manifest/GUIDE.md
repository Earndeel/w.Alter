# Walter Memory — detailed guide (D3)

## Purpose
Keep the durable truth of {{owner.address}}'s life and make it usable by every agent: what happened (messages,
e-mails, calendar, conversations with W.Alter, files), what was learned from it, and who the people are. Success = a
correct, sourced answer, read at the depth the question needs.

## What it holds: the map
`module_index("memory")` lists the sections with their size; `module_index("memory", "<section>", offset, limit)`
pages one (50 entries at most). Sections: `owner` (his views and the computed ones: me, now, finances…),
`dimensions` (areas of his life), `people`, `projects`, `organizations`, `places`, `services`, `episodes`,
`periods` (range and key format), `sources` (events, last event, sync state). Each entry gives its `open` call.
Computed live by `walter-memory map` (SQL, no model, under a second), same privacy rule as `memory_view`.

## How to read it
Go from the consolidated to the original, and stop as soon as the answer is sourced:

1. **Prepared context** — `memory_context(query)`. On the engine, the turn's `<walter-context>` already holds it.
   A capable model may skip it and read directly with the tools below.
2. **Consolidated views** — `memory_view`: where things stand for a person, a project, a period, a dimension of
   life, or {{owner.address}} himself, each line dated with who says it.
3. **Search** — `memory_search`: knowledge and original evidence together, with source and date.
4. **Originals** — `memory_events`: the exact text of messages, e-mails, calendar entries, conversations; counts in
   SQL.
5. **Raw files** — `vault_search` / `vault_get` (module `raw-vault`): photos, documents, voice notes.

## Recipes per kind of question

| Question | Steps |
|---|---|
| « Where am I? », « what is going on now? » | `memory_view(key="me")` (= `owner` + `now`); `now` alone for place, agenda, open work, freshness of each source |
| {{owner.address}}'s rules, preferences, goals | `memory_view(key="owner")`; one area of life: `memory_view(dimension="<name>", entity="owner")`; the list of areas: `dimension="*"` |
| A relationship with someone | `person_lookup("<name>")` (Kardex card: accounts, measures, `thread_id`) → `memory_view(key="person:<name>")` (who they are, what is known by who says it, rhythm, commitments) → if needed `memory_events(person="<name>", limit=…)` |
| Several people share a name | `person_lookup` / `memory_view person:` list them, never merged: ask which one or use the entity id |
| A project | `memory_view(key="project:<name>", depth="state")` (goals, decisions in force, recent changes, next steps); as it was on a date: `at="YYYY-MM-DD"` |
| « When / who said X? » | `memory_search("<words>")` → each hit's `typed_ref`: `event:…` → `memory_events(event_id=…)`, `derived:…` → `memory_view(key="derived:…")`, `object:…` → `vault_get` |
| The very first / last time | `memory_events(text="<words>", order="oldest"|"newest", limit=1)` |
| « How many…? » | `memory_events(..., count=true, group_by="year,month")`: numbers computed in SQL, never count by reading |
| A whole conversation | `memory_events(thread_id="<id>")` (~100 messages per read, continue with `cursor`) |
| What happened on a day / week / month | `memory_view(key="period:day:2026-12-13")`, `period:week:2026-W50`, `period:month:2026-12` |
| An episode (a trip, an event) | `memory_view(query="<words>")` finds it; `episode:…` keys keep the status of each hypothesis |
| Money | `finance_totals(text="<name or merchant>", group_by="year")`; operations: `finance_query(...)`; overview `memory_view(key="finances")` |
| A file, a photo, a voice note | `vault_search(text=…, kind=…)`; the files of a conversation: `vault_search(thread=…)`; messages carry `attachments` with their transcript or text |
| A fact you just read in an original | `memory_learn(statement, proof=[event_id])` |

Check an important answer against its sources. A source that is not connected proves nothing by its absence:
`memory_view(key="now")` and `memory_events` (`freshness`) say which sources are late.

## Tools

### Read
- **`memory_context(query, include_profile=False, history=False)`** — a ready block for a request: rules in force,
  cards of the people named, relevant knowledge, pointers to views, original sources when the question is about
  who / when / what. Budgeted (~2k tokens). `history=True` also reads pre-V1 interpretations, marked as such.
- **`memory_view(key, query, depth, max_tokens, at, dimension, entity)`** — consolidated views.
  - Keys: `me`, `now`, `owner`, `person:<name or id>`, `project:<name>`, `period:day:YYYY-MM-DD`,
    `period:week:YYYY-Www`, `period:month:YYYY-MM`, `episode:…`, `g1:subject:…`, `finances`, `derived:<id>` (one
    knowledge item with its evidence).
  - Depths: `index` (one line), `overview` (default, budgeted current state), `synthesis` (how it evolved),
    `details` (every item with stage and id), `sources` (what it is built from, with event ids), `state` (a
    project's state; `at` = the state on a past date).
  - `query=` instead of `key` finds the closest views. `dimension=` gives the knowledge of an area of life and
    everything below it (`*` = the hierarchy); `entity=` keeps what is about `owner`, an id or a name.
  - Local-only views are never returned to a cloud reader.
- **`memory_search(query, limit=10, source, since, until, evidence_only=False, history=False)`** — full-text +
  semantic + rerank over knowledge and evidence; each result has `typed_ref`. `evidence_only=True` = raw history
  only. Dates ISO.
- **`memory_events(text, source, event_type, thread_id, since, until, order, event_id, limit, cursor, person,
  direction, count, group_by)`** — the canonical record.
  - `source`: one source (`beeper`, `gmail`, `calendar`, `vault`, `walter`, `claude_code`, `codex`…) or a group:
    `people` = {{owner.address}}'s exchanges with humans (never agents, bots or services: see `actor_kind`),
    `agents` = his conversations with W.Alter and other agents.
  - `event_type`: exact (`message.received` = written to him, `message.sent` = by him, `email.received`…) or a
    family (`message.*`); an unknown type answers the valid names.
  - `person` = a name or entity id (their messages and his in their direct conversations); `direction` = `sent` |
    `received`; `order` = `newest` (default) | `oldest`.
  - `event_id` (or `event:<id>`) = one event in full, with `typed_ref` and the replied message when readable.
  - `count=true` = numbers only, same filters, per `group_by` (comma list of year, month, week, day, source, type,
    thread, direction, author).
  - A truncated answer gives `cursor`: pass it back as is.
- **`person_lookup(name)`** — Kardex card (name, alias, handle or phone): accounts across networks, relationship
  measures (volume, who initiates, reply latencies, first / last contact), measured changes, shared groups, recent
  interactions, media counts. Measures and stated facts only; a deviation is an observation, never a cause.
- **`memory_recall(query, budget="mid", max_tokens=2048)`** — synthesised facts with source references, local
  hybrid search; `budget` = low | mid | high.
- **`memory_reflect(question, budget="mid")`** — a sourced synthesis written by a model through Walter Router (a
  paid call; no call when there is no evidence). An agent that reasons well can do this itself from the reads above.
- **`finance_totals(...)`** — bank aggregates only: totals per currency and groups (`group_by` = month | year |
  category | merchant | currency | nature); filters merchant, category, text, since, until, nature, currency,
  min/max amount.
- **`finance_query(...)`** — the same filters, plus the matching operations when a filter narrows the question;
  never the whole statement. The statement itself stays on the VM.
- **`tasks_list(status, thread_id, limit)`** — {{owner.address}}'s durable tasks (`open`, `suspended`, `done`,
  `failed`, `cancelled`, `all`).

### Write (one door: Memory's library or gateway)
- **`memory_learn(statement, proof, kind="fact")`** — a durable fact read in an original: one sentence that stands
  alone, `proof` = the event ids it was read in, `kind` = fact | preference | commitment | decision | goal |
  constraint. Reconciled with what is known (an identical fact becomes a confirmation). Recorded as reported by the
  calling agent, never as {{owner.address}}'s word. Never a credential, a guess or an interpretation.
- **`memory_retain(content, context, tags)`** — a durable note recorded once; indexing is asynchronous.
- **`memory_correct(said, correction, target, kind)`** — applies a correction {{owner.address}} makes in the
  conversation: `said` = his words verbatim (checked against his messages), `correction` = what is true now,
  `target` = `item:<id>`, `event:<id>` or `<view key>#P<n>`. Nothing is erased; what rests on it is reconsidered.
- **`task_create(goal, entity_id | person, due_at, remind_at, draft, source, remind_via)`**,
  **`task_update(task_id, status, progress, result, note)`** — a task follows its thread, not the session; a draft
  is kept, never sent.

## Organisation
| Part | Role |
|---|---|
| `core.events` | Canonical append-only history, idempotent, privacy-classed |
| `core.objects` | Registry of raw files (Raw Vault, module `raw-vault`) |
| `core.derived_items`, `core.provenance` | Extracted knowledge (generations g0 and g1), always linked to its evidence; superseded items keep their history |
| `views.*` | Understandings (`entity:…`, `relation:…`, `habit:owner`…), episodes, periods: versions kept, each point cites its evidence |
| `kardex.*` | Relationship measures and communication deviations, computed from events; no knowledge of its own |
| `search.chunks` | Multilingual full-text index + local vectors; rebuildable |
| `processing.*` | Event-driven assimilation state (queue, memoised model decisions) |
| Connectors (`walter-memory-*` timers, bus consumers) | Beeper, Google (Gmail, Calendar), agent sessions (Claude Code, Codex, engine), index, social, extraction, triage |
| `walter_memory.llm` | The only door to models: refuses `local_only` where required, pseudonymises `redacted_cloud`, budgets |
| Gateway `:8890`, library | The only write doors |

The agent logs (`walter_logs`, module `logs`) and the event bus (module `bus`) live in the same repository but are
separate modules.

## Command line (on the VM)
| Need | CLI |
|---|---|
| Context for a request | `walter-memory context` |
| Views | `walter-memory views read|find`, `walter-memory dimensions tree|show` |
| Search / events | `walter-memory search`, `walter-memory events` |
| Person | `walter-memory social person` |
| Learn / correct | `walter-memory learn`, `walter-memory correct` |
| Recall / reflect / retain | `walter-memory agent-memory` (JSON on stdin) |
| Tasks | `walter-memory tasks` |
| Health | `walter-memory health` |

## Privacy and limits
- Classes `cloud_allowed`, `redacted_cloud`, `local_only` can only be tightened; MCP tools return what the
  client's ceiling allows. Credentials are always masked.
- Real deletion only through `walter-memory purge` (break-glass, dry run by default).
- Operations and plan: `/walter/cognition/memory/docs/` (PLAN, STRUCTURE, RUNBOOK sections), README of the module.
