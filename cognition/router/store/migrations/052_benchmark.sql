-- 2026-12-22 (owner): our own benchmark and our own controlled quota measurements.
begin;

create table models.quota_runs (
  run_id bigint generated always as identity primary key,
  measured_at timestamptz not null default now(),
  provider text not null, model_id text not null, reasoning text not null default '',
  points numeric not null check (points > 0), api_value_usd numeric not null check (api_value_usd > 0),
  note text not null default '',
  unique (provider, model_id, reasoning, measured_at));
comment on table models.quota_runs is 'Controlled quota measurements: weekly meter points moved by calls we made on purpose, and their API list value without cache reads (background use already deducted). Wins over the passive measurement of plan/measure.py.';

create table models.bench_runs (
  run_id bigint generated always as identity primary key,
  at timestamptz not null default now(), batch text not null, suite text not null,
  item_id text not null, item_hash text not null, family text not null,
  provider text not null, model_id text not null, reasoning text not null default '',
  answered boolean not null, passed boolean, detail text not null default '',
  steps int not null default 1, seconds numeric, input_tokens bigint, cached_tokens bigint, output_tokens bigint);
create index bench_runs_model on models.bench_runs (model_id, reasoning, provider, at desc);
comment on table models.bench_runs is 'Our private benchmark (benchmark/): one row per question asked to a model x reasoning level. answered = the provider replied (a refusal by the test reserve or an outage is false and never counts as a wrong answer); passed = the program''s verdict; item_hash changes when a question changes, so results are only compared on identical questions. No question or answer text here.';

insert into models.quota_runs (measured_at, provider, model_id, reasoning, points, api_value_usd, note) values
  ('2026-12-21 13:22:00+00', 'codex', 'gpt-6-3-astra', 'high', 7.67, 9.13, '30 calls, 8 weekly points of which 0.33 background');

insert into models.schema_migrations (version) values ('052_benchmark') on conflict do nothing;
commit;
