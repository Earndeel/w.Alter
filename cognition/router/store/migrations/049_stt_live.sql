-- 2026-12-12 (owner: « le système STT à la Claude… tu vois le streaming du STT » dans le Portal): live dictation is its
-- own poste. `stt` transcribes a finished recording (batch endpoint); `stt_live` streams the text while the owner
-- speaks (a live protocol through walter-llm /v1/realtime), so its candidates are only models with a live route.
-- No leaderboard is collected for live transcription: the owner's pin decides, like stt and embeddings.
begin;
insert into models.tasks (task, label, interface, quality_benchmark, quality_task, default_objective, description,
                          requirements, internal, consumers) values
  ('stt_live', 'Transcription en direct (dictée)', 'audio', null, null, 'best_available',
   'Transcrire la voix du propriétaire pendant qu''il parle (français), texte provisoire puis définitif : latence, fidélité, ponctuation.',
   '{"language": "fr", "realtime": true}', true,
   'Portal : dictée de la barre de saisie (engine /stt/live → walter-llm /v1/realtime?task=stt_live)')
on conflict (task) do update set label = excluded.label, interface = excluded.interface,
    default_objective = excluded.default_objective, description = excluded.description,
    requirements = excluded.requirements, internal = excluded.internal, consumers = excluded.consumers;
insert into models.schema_migrations (version) values ('049_stt_live') on conflict do nothing;
commit;
