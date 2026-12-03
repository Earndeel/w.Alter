-- 03/12/2026 (mission « Assimilation globale ») : Monsieur's ChatGPT data export in the canonical journal
-- (connectors/chatgpt_export.py, one-shot and idempotent). An external assistant, read like an agent conversation.
begin;
insert into core.sources (source, kind, description, privacy_default) values
  ('chatgpt', 'agent', 'ChatGPT data export of Monsieur (conversations → core.events): his messages and ChatGPT''s visible answers', 'cloud_allowed')
on conflict (source) do nothing;
commit;
