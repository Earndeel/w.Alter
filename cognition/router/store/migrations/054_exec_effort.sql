-- 2026-12-22 (owner: « des vraies données concernant les modèles »): the reasoning level of each call, and the whole
-- work a call serves (a turn with its sub-agents), so usage is judged per finished work, not per call.
begin;
alter table models.exec_log add column if not exists reasoning text;
alter table models.exec_log add column if not exists root_run_id uuid;
create index if not exists exec_log_root_run on models.exec_log (root_run_id, at) where root_run_id is not null;
comment on column models.exec_log.reasoning is 'Reasoning level sent to the provider (low, medium, high…); null when none was sent, and for calls before 2026-12-22 (never guessed).';
comment on column models.exec_log.root_run_id is 'Run of the whole work this call serves: the owner''s turn, sub-agents included (the call''s own run when it has no parent work).';
insert into models.schema_migrations (version) values ('054_exec_effort') on conflict do nothing;
commit;
