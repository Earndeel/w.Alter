-- 07/12/2026 (Monsieur, « généalogie et dépendances ») : a contradiction is a mark (attributes.contested, knowledge.py),
-- not a status; the bus message says when it is set so the knowledge resting on it is re-examined (dependents.py),
-- without a read of the item for every event. Same function as 031, two fields added.
begin;
create or replace function core.publish_derived() returns trigger language plpgsql as $$
begin
    if new.generation is distinct from 'g1' then
        return null;
    end if;
    if tg_op = 'UPDATE' and (new.content, new.status, new.attributes, new.valid_from, new.valid_to, new.privacy_class,
                             new.stage, new.epistemic, new.scope, new.source_event_ids, new.subject_entity_ids)
                            is not distinct from
                            (old.content, old.status, old.attributes, old.valid_from, old.valid_to, old.privacy_class,
                             old.stage, old.epistemic, old.scope, old.source_event_ids, old.subject_entity_ids) then
        return null;
    end if;
    insert into bus.events (type, source, subject, payload)
    values ('memory.derived', 'memory', new.item_id::text,
            jsonb_build_object('op', lower(tg_op), 'kind', new.kind, 'derived_by', new.derived_by,
                               'status', new.status, 'old_status', case when tg_op = 'UPDATE' then old.status end,
                               'epistemic', new.epistemic, 'privacy_class', new.privacy_class,
                               'at', coalesce(new.valid_from, new.created_at),
                               'old_at', case when tg_op = 'UPDATE' then coalesce(old.valid_from, old.created_at) end,
                               'end', new.attributes->>'end',
                               'owner_messages', new.attributes->>'owner_messages',
                               'contested', coalesce(new.attributes->'contested' = 'true'::jsonb, false),
                               'old_contested', case when tg_op = 'UPDATE' then coalesce(old.attributes->'contested' = 'true'::jsonb, false) end));
    return null;
end $$;
comment on function core.publish_derived() is 'publishes each meaningful change of a V1 (g1) knowledge item as bus memory.derived in the writing transaction; a no-op update publishes nothing';
commit;
