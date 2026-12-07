-- 07/12/2026 : a dimension may also own the knowledge cited by relations of some predicates (the Notion inventory: owns /
-- wants an object → patrimoine et possessions), read through the relations' evidence, never copied.
begin;
alter table views.dimension add column if not exists predicates text[] not null default '{}';
comment on column views.dimension.predicates is 'relation predicates whose cited knowledge belongs to this dimension (owns, wants → patrimoine et possessions): read through core.relationships.source_event_ids';
commit;
