-- 2026-12-02 (owner: « Memory doit posséder une intelligence organique commune » ; « Les assertions concernant
-- l'identité, la classification ou les relations doivent passer par la porte commune de Memory »): the write gate of
-- knowledge (walter_memory/knowledge.py) also records what is asserted about entities — created, qualified, merged,
-- linked to an identity, related — in the same append-only history, undone by the same knowledge.revert.
-- And a consolidated understanding (views) may be about any kind of target, not only subjects, episodes and periods.
-- Additive, idempotent. Back: drop the two columns' uses (older code ignores them) and put the previous checks back.
begin;
alter table core.derived_changes add column if not exists target_table text not null default 'derived_items';
alter table core.derived_changes add column if not exists change_group text;   -- one decision made of several changes (a merge)
alter table core.derived_changes drop constraint if exists derived_changes_target_check;
alter table core.derived_changes add constraint derived_changes_target_check
    check (target_table in ('derived_items', 'entities', 'identity_links', 'relationships', 'views'));
alter table core.derived_changes drop constraint if exists derived_changes_op_check;
alter table core.derived_changes add constraint derived_changes_op_check
    check (op in ('create', 'evidence', 'supersede', 'contest', 'advance', 'expire', 'link', 'restore', 'reconcile',
                  'attribute', 'qualify', 'merge', 'identify', 'relate'));
create index if not exists derived_changes_group_idx on core.derived_changes (change_group) where change_group is not null;
comment on column core.derived_changes.target_table is 'what the change is about: derived_items (item_id = item) · entities (item_id = entity) · relationships (item_id = relationship) · identity_links (item_id = identity; before/after = its links) · views';

alter table views.view drop constraint if exists view_kind_check;
alter table views.view add constraint view_kind_check check (kind in
    ('subject', 'episode', 'person', 'project', 'place', 'period', 'run',
     'organization', 'service', 'group', 'relation', 'habit', 'preference', 'behaviour', 'objective', 'decision', 'problem'));

-- what identifies an account: the same id of a network reached through another account of the owner is the same one
create index if not exists source_identities_external on core.source_identities (source, external_id);
-- the knowledge about an entity before V1 (g1 has its own index, derived_g1_subject_entities)
create index if not exists derived_g0_subject_entities on core.derived_items using gin (subject_entity_ids)
    where generation = 'g0';
commit;
