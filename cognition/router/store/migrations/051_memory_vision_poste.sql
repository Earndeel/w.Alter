-- 2026-12-17: Multimodal vision support on verified subscription transports (claude-pro, antigravity gemini/claude, codex)
-- and dedicated internal poste `memory_vision` so Walter Memory media_albums uses Router dynamic multi-subscription allocation.
begin;

update models.offers
set modes = array['text', 'image']
where access = 'subscription'
  and (
    provider in ('claude-pro', 'codex')
    or (provider = 'antigravity' and (model_id like 'gemini-%' or model_id like 'claude-%'))
  );

insert into models.tasks (task, label, interface, modes, quality_benchmark, quality_task, default_objective, description,
                          requirements, internal, consumers) values
  ('memory_vision', 'Analyse multimodale d''albums mémoire', 'chat', array['image'], 'aa_intelligence', 'intelligence', 'level',
   'Lire des albums photos/captures/vidéos avec contexte conversationnel et en extraire légendes, OCR et connaissances durables en JSON.',
   '{"level": "L1", "min_context": 128000, "structured_output": true}',
   true, 'walter-memory media_albums (multimodal album assimilation)')
on conflict (task) do update set label = excluded.label, interface = excluded.interface, modes = excluded.modes,
    quality_benchmark = excluded.quality_benchmark, quality_task = excluded.quality_task,
    default_objective = excluded.default_objective, description = excluded.description,
    requirements = excluded.requirements, internal = excluded.internal, consumers = excluded.consumers;

insert into models.schema_migrations (version) values ('051_memory_vision_poste') on conflict do nothing;
commit;
