-- 2026-12-22: what became of each work of Walter Engine, read from the bus (turn.ended). No text here, only counts.
begin;
create table if not exists models.work_results (
  root_run_id uuid primary key,
  last_event_id bigint not null,
  ended_at timestamptz not null,
  channel text,
  level_first text, level_last text, chosen boolean not null default false,
  raises int not null default 0, subagents int not null default 0,
  steps int not null default 0, tool_calls int not null default 0, tool_errors int not null default 0,
  outcome text not null, why text,
  redone boolean not null default false, corrected boolean not null default false);
create index if not exists work_results_ended on models.work_results (ended_at desc);
comment on table models.work_results is 'One row per work of Walter Engine (an owner''s turn and what continued it), written by plan/work.py from the bus event turn.ended; its calls are in exec_log under the same root_run_id. Counts only, no text.';
comment on column models.work_results.root_run_id is 'Run of the work.';
comment on column models.work_results.last_event_id is 'Last bus event counted: an event read twice changes nothing.';
comment on column models.work_results.ended_at is 'End of its last turn.';
comment on column models.work_results.channel is 'owner, machine, test…: tests never enter the usage table.';
comment on column models.work_results.level_first is 'Tier it started at (L1, L2, L3); null when the owner chose a model.';
comment on column models.work_results.level_last is 'Tier it ended at.';
comment on column models.work_results.chosen is 'True when the owner chose the model himself.';
comment on column models.work_results.raises is 'Tier rises during the work.';
comment on column models.work_results.subagents is 'Sub-agents it started.';
comment on column models.work_results.steps is 'Model steps of the main agent.';
comment on column models.work_results.tool_calls is 'Tool calls of the main agent.';
comment on column models.work_results.tool_errors is 'Tool calls that failed.';
comment on column models.work_results.outcome is 'ok, failed or cancelled, as the engine ended its last turn.';
comment on column models.work_results.why is 'Kind of the failure (http, transport: no model answered; budget…).';
comment on column models.work_results.redone is 'The owner asked the answer again.';
comment on column models.work_results.corrected is 'His next message corrected it (act « correct » of Walter Context).';
insert into models.schema_migrations (version) values ('055_work_results') on conflict do nothing;
commit;
