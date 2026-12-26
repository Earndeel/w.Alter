-- 2026-12-17: Cognitive internal postes for Walter Memory (Living Dossier understanding & deep cross-entity synthesis).
-- Each cognitive stage expresses its cognitive requirement (tier, context window, structured output) via Router,
-- never hardcoding models or accounts inside Memory or Skills.
begin;

insert into models.tasks (task, label, interface, quality_benchmark, quality_task, default_objective, description,
                          requirements, internal, consumers) values
  ('memory_understanding', 'Compréhension et dossiers vivants', 'chat', 'aa_intelligence', 'intelligence', 'level',
   'Synthétiser et patcher différentiellement les dossiers vivants (entités, relations, projets) avec preuves et incertitudes.',
   '{"level": "L2", "min_context": 128000, "structured_output": true}',
   true, 'walter-memory understanding@2 (living dossiers, delta patches)'),
  ('memory_synthesis', 'Synthèse cognitive transversale', 'chat', 'aa_intelligence', 'intelligence', 'level',
   'Raisonnement approfondi multi-entités : détection de tensions, synergies, angles morts et enquêtes cognitives.',
   '{"level": "L3", "min_context": 128000, "structured_output": true}',
   true, 'walter-memory investigate (clusters transversaux S3B, enquêtes)')
on conflict (task) do update set label = excluded.label, interface = excluded.interface,
    quality_benchmark = excluded.quality_benchmark, quality_task = excluded.quality_task,
    default_objective = excluded.default_objective, description = excluded.description,
    requirements = excluded.requirements, internal = excluded.internal, consumers = excluded.consumers;

insert into models.schema_migrations (version) values ('050_cognitive_postes') on conflict do nothing;
commit;
