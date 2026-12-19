-- 07/12/2026 (Monsieur, « Dimensions et sous-dimensions ») : the 22 dimensions are a common base, not a limit. The
-- hierarchy is organic: a dimension born from the evidence is tied to the ones it details (several parents, any depth),
-- or recorded as another name of one (same_as). Knowledge is attached to a dimension without being copied: through the
-- understanding points that name it (views.version.source_refs) and through the kinds that belong to it by nature —
-- both read when asked (walter_memory/dimensions.py), nothing duplicated here.
begin;
create table if not exists views.dimension (
    name        text primary key check (name = lower(btrim(name)) and name <> ''),
    label       text not null,
    parents     text[] not null default '{}',
    same_as     text references views.dimension (name),
    kinds       text[] not null default '{}',
    origin      text not null check (origin in ('base', 'free')),
    attached_by text,
    attached_at timestamptz,
    created_at  timestamptz not null default now(),
    check (same_as is null or same_as <> name),
    check (not (name = any (parents)))
);
comment on table views.dimension is 'dimensions of understanding (07/12/2026): the common base (origin base) and the ones born from the evidence (origin free), tied to the dimensions they detail (parents: several, any depth) or named as another name of one (same_as); kinds = knowledge kinds that belong to it by nature (LIKE patterns). attached_by null = a free dimension not tied yet. Knowledge attachments are read from understanding points, never copied here.';
commit;
