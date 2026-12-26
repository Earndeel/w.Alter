---
name: beeper-contact-dossier
description: Use when Beeper conversations or media must supply evidence to build, refresh, or audit a Kardex contact dossier.
type: workflow
requires: [beeper-messages, contact-intelligence-systems]
---

# Beeper Contact Dossier

Orchestrate Beeper evidence collection followed by contact intelligence analysis. Use for requests that need both stages; ordinary message reading, sending, or verification-code retrieval belongs to beeper-messages alone.

## 1. Collect the scoped evidence

Load beeper-messages with skill_read.

Apply its contact-resolution, retrieval, chronology, and media procedures. Establish the requested contacts, time range, and dossier objective before collecting deeply. Resolve every requested contact; keep ambiguous matches separate and obtain clarification before analyzing an uncertain identity.

Hand the next step an evidence packet containing:
- Requested objective and resolved contact-to-chat mappings, with supporting identity evidence and unresolved candidates.
- Source message IDs, chat IDs, participants, direction, original timestamps, and normalized chronological text.
- Media references and linked transcripts or descriptions, distinguishing retrieved material from unavailable attachments.
- Retrieval time, covered interval, pagination completion or stopping reason, and known omissions.

### Handoff check

Verify that each record remains traceable to its source, chronology is consistent, and coverage supports the requested analysis. Do not present a bounded retrieval as full history. If identity is unresolved, pause that contact's analysis. If retrieval fails or coverage is partial, pass the limitation explicitly rather than treating missing evidence as an empty conversation.

## 2. Build, refresh, or audit the dossier

Load contact-intelligence-systems with skill_read.

Pass the validated evidence packet and requested objective. Apply its identity-resolution, episode-analysis, provenance, and dossier procedures; load only the supporting references needed for the task. Check the current architecture before persistence: historical implementation examples do not authorize retired services or direct Kardex writes. Persist only through the supported Walter Memory ingestion interface and processors when persistence is within the user's request.

Produce the requested dossier or audit, linked to the evidence packet. Preserve distinctions between established claims, interpretations, contradictions, and unresolved questions. For refreshes, distinguish new evidence from existing dossier material and avoid treating repeated ingestion as independent corroboration.

### Completion check

Verify that material claims have evidence references, uncertain identities remain unmerged, and current-state statements reflect the covered dates. Report coverage limitations and distinguish analysis produced from updates actually persisted. If more source evidence is needed, return to step 1 with a specific contact, interval, or media gap, then repeat the handoff check before revising the dossier.

Return the requested contact context with source references, relevant uncertainty, and any unresolved gaps. This workflow does not itself authorize outbound messages or expand an analysis request into a system rebuild.

## Auditer la fiche stockée et retrouver un fait absent dans Beeper

- Distingue trois niveaux : les lignes effectivement stockées dans Kardex, la synthèse Memory et les messages originaux. Pour « qu’y a-t-il dans son Kardex ? », prends les lignes Kardex comme source de vérité ; ne présente pas la synthèse Memory comme le contenu de la fiche.
- Résous le contact avec `person_lookup({"name":"<nom ou alias>"})`. Pour la synthèse et le détail Memory, utilise `memory_view({"key":"entity:<UUID>","depth":"synthesis"})`, puis `depth:"details"` si nécessaire. Ne confonds pas l’UUID d’entité avec l’identifiant numérique `kardex.contacts.id` ; vérifie l’identité avant de filtrer les tables.
- Sur la VM, inventorie les tables liées et les colonnes disponibles avant de supposer qu’un champ existe. Remplace `<ID_KARDEX_VÉRIFIÉ>` par l’identifiant numérique vérifié. Pour une date de naissance, vérifie aussi les faits et affirmations en texte libre :

```sh
CONTACT_ID='<ID_KARDEX_VÉRIFIÉ>'
docker exec -i walter-pg psql -X -U walter -d walter -v ON_ERROR_STOP=1 -v cid="$CONTACT_ID" <<'SQL'
BEGIN READ ONLY;
SELECT table_name, column_name FROM information_schema.columns
WHERE table_schema = 'kardex' AND column_name IN ('contact_id', 'entity_id')
ORDER BY table_name, column_name;
SELECT table_schema, table_name, column_name FROM information_schema.columns
WHERE table_schema IN ('kardex', 'core') AND column_name ~* 'birth|naiss|dob'
ORDER BY 1, 2, 3;
SELECT unnest(key_facts) FROM kardex.contacts WHERE id = :'cid'::integer;
SELECT category, count(*), min(created_at)::date, max(created_at)::date
FROM kardex.claims WHERE contact_id = :'cid'::integer
GROUP BY category ORDER BY category;
SELECT category, claim_type, claim FROM kardex.claims
WHERE contact_id = :'cid'::integer
  AND claim ~* 'birth|anniv|naiss|born|âge|\mage\M|zodiac';
ROLLBACK;
SQL
```

- Pour évaluer la fraîcheur, distingue les catégories rédigées de `auto_extract` et des métriques de `kardex.communication_patterns`. Les dates de création des affirmations ne prouvent ni leur date de dernière modification ni la fréquence de recalcul des métriques.
- Si le fait manque dans les lignes vérifiées, cherche avec `memory_events({"person":"<nom résolu>","text":"birthday","limit":20})` et `memory_search({"query":"<nom résolu> anniversaire date de naissance birthday","limit":8})`. Une fois le fil et le créneau repérés, relis le dialogue avec `memory_events({"thread_id":"<fil>","since":"<début ISO 8601>","until":"<fin ISO 8601>","order":"oldest","limit":40})`. Vérifie le fuseau avant d’interpréter « demain » et lis les messages adjacents pour rattacher correctement une réponse courte à sa question.
- Dis séparément ce qui figure dans Kardex, ce qui est dit dans le fil et ce qui est déduit. Ne déduis l’année de naissance par soustraction que si l’âge atteint à cet anniversaire est clair. Évite « enregistré nulle part » si seuls certains champs, tables ou résultats ont été vérifiés. Cite le message daté et ne modifie rien pendant un audit de lecture.
