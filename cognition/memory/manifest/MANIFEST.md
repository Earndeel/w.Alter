# Walter Memory

**Role.** The durable truth of {{owner.address}}'s life, usable by every agent: what happened (events from every
source), what was learned from it (knowledge linked to its evidence), its understanding of people, projects, habits
and decisions (Kardex = its reading by person) and durable tasks. Answers who / when / what with sources and dates.

**Organisation.** Append-only history (`core.events`); derived knowledge with provenance; consolidated views
(person, project, period, dimension); relationship measures (`kardex`); full-text + semantic index; connectors
(Beeper, Google, agent sessions…); one write door. Privacy classes `cloud_allowed`, `redacted_cloud`, `local_only`;
credentials are always masked.

**Which tool for which need**
- Prepared context for a request: `memory_context(query)` (on the engine, the turn's `<walter-context>` holds it).
- Where things stand, already consolidated: `memory_view(key, depth)`: `me`, `now`, `owner`, `person:<name>`,
  `project:<name>` (depth `state`), `period:day|week|month:…`; `dimension=` (`*` = the tree); `query=` finds a view.
- Who / when / what was said: `memory_search(query)` (knowledge + evidence), then `memory_events(event_id=…)`.
- Exact history, a conversation, a count: `memory_events` (`source="people"|"agents"`, `person`, `thread_id`,
  `order`, `count=true` + `group_by`).
- A person: `person_lookup(name)` (Kardex card), then `memory_view("person:<name>")`.
- Money: `finance_totals` (aggregates) / `finance_query`, computed on the VM; overview `memory_view("finances")`.
- Synthesis: `memory_recall` (facts) / `memory_reflect` (sourced synthesis, costs a model call).
- Write: `memory_learn(statement, proof)` (a fact read in an original, its event id as proof); `memory_retain`
  (a durable note); `memory_correct(said, correction, target)` ({{owner.address}}'s own correction, verbatim).
  Never a secret.
- Tasks: `tasks_list`, `task_create`, `task_update` (a task follows its thread across doors; a draft is never sent).

What it holds now (people, projects, areas of life, sources…): `module_index("memory")`, then a section.
Recipes per kind of question and every parameter: `module_guide("memory", depth="D3")`. Recalled memories are dated
snapshots: check the live state before asserting it. Health: `walter_health`.
