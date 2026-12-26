-- Command center (owner request, 2026-12-14): the board follows every project in development, not only Walter. A project
-- is a folder of the instance's project roots (/projects/<client>/<projet>) or Walter itself; a card (mission) belongs
-- to one project and carries the steps the agents announced, for its progress bar. Existing cards are Walter's.
begin;
create table if not exists devboard.projects (
  slug text primary key,                    -- 'walter' or '<client>/<projet>' (folder under a project root)
  name text not null,
  client text,
  path text,
  description text,
  origin text not null default 'folder' check (origin in ('walter', 'folder', 'owner')),
  removed_at timestamptz,                   -- folder gone: kept, hidden
  created_at timestamptz not null default now());
comment on table devboard.projects is 'Projects followed by the command center: Walter + the instance project folders.';
insert into devboard.projects (slug, name, client, origin) values ('walter', 'Walter', 'Walter', 'walter')
  on conflict do nothing;

alter table devboard.cards add column if not exists project text references devboard.projects(slug) on update cascade;
alter table devboard.cards add column if not exists steps jsonb not null default '[]';
update devboard.cards set project = 'walter' where project is null;
create index if not exists cards_project on devboard.cards (project);
comment on column devboard.cards.steps is 'Steps the agents announced: [{title, state: done|current|todo}], ≤ 8.';

insert into devboard.migrations (version) values ('004_projects') on conflict do nothing;
commit;
