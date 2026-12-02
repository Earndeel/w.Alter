# Kardex organique — compréhension des entités (chantier du 02/12/2026)

Rôle : faire passer Walter de « retrouver des informations » à « comprendre durablement les entités de l'univers de
Monsieur » (personnes, projets, organisations, lieux, services…), sans nouvelle architecture : tout se fait dans
Walter Memory (Kardex = sa couche entités), Walter Decision (besoins déclarés), Walter Context (préflight) et le moteur.
Mission de Monsieur : son message du 02/12/2026 (texte intégral dans `core.events`, source `claude_code`,
thread `6bf4521b-835d-4382-9a34-24c81169e79d`, « Mission — Évolution organique et cognitive du Kardex »).

## 1. Audit de l'existant (mesuré le 02/12/2026)

| Fonction demandée | État avant | Preuve |
|---|---|---|
| Registre des entités | **présent** : `core.entities` 2 497 (1 896 personnes, 299 projets, 152 services, 99 groupes, 21 lieux, 18 agents, 12 bots), alias, `identity_links` (2 034 confirmés par identité unique, 182 par téléphone, 1 069 rapprochements par nom **proposés**, jamais fusionnés) | requêtes `core.*` |
| Connaissances sourcées et typées | **présent** : `core.derived_items` g1 (extraction l3 v4) avec nature (`attributes.act`), portée (`reach`), étape (`stage`), statut épistémique (`epistemic` : stated_owner / stated_third_party / agent_reported / observed / inferred), citations exactes, supersession, contestation | `extract2.py`, `nature.py`, `knowledge.py` |
| Suggestion de Walter ≠ décision de Monsieur | **présent** : proposition = `act=proposal`, `stage=proposed`, rendue « proposé, non validé » ; promue `stated_owner` seulement sur sa parole | `knowledge.py:474,635`, `working.py:458` |
| Hypothèse ≠ fait | **partiel** : `act=hypothesis` / `epistemic=inferred` existent ; la section « Mémoire pertinente » du contexte ne dit pas qui l'affirme | `context.py` lignes de connaissance |
| Apprentissage des corrections (portée tâche / personne / domaine / universelle) | **présent** (nature × portée 25–28/11) | `nature.py` |
| Projections multidimensionnelles | **présent mais non mobilisé par intention** : `relation.state` (qui, relation par qui le dit, changements, échanges, engagements, suivis, contextes, rythme, historique), `projection` (projet) ; le contexte du préflight sert une **fiche fixe** (`context._card_lines`) quelle que soit l'intention | `relation.py`, `retrieval.people` |
| Résolution des références | **partielle** : nom ou alias **exact**, prénom unique, référence implicite (pronom → échange précédent ou dernier contact entrant, certain / probable / ambigu), projets par alias exact ; **absents** : orthographe approchée, phonétique (« Eli »), rôle (« mon client »), description (« le client pour la joaillerie »), autres types que personne/projet | `context.people_in`, `digest.implicit_reference`, `entities.anchors` |
| Decision voit les candidats | **partiel** : le condensé (`digest`) donne au préflight une ligne par personne **exactement** nommée et « ambigu, N personnes » ; aucune question ne permet à Decision de **choisir** un candidat | `digest.py`, `preflight._decide_turn` |
| Liens personne ↔ projet | **absent** : 9 paires seulement ; les projets d'Elie sont une dizaine d'entités projet sans lien vers sa fiche | requête co-occurrence |
| Analyse approfondie d'une entité | **absente** (seul `kardex_enrich` : affirmations d'un contact sur lui-même, à l'arrêt depuis le 16/11, 12 contacts) | `kardex.claims` |
| Style rédactionnel par interlocuteur | **absent** (`kardex.style_profiles` : 1 ligne d'août) | cas Elie « frérot » : 0 sur 717 messages de Monsieur |
| Fraîcheur avant extraction | **partiel** : l'extraction (IDLE 20 min) laisse l'état de travail en retard ; les messages bruts récents d'une personne ne sont servis que pour « qu'est-ce que X m'a dit » | `context` evidence |
| Bloc lent ⇒ perte | **présent (défaut)** : `memory` en retard = bloc entier perdu (14 / 521 tours Walter du 24/11 au 02/12, p90 2,8 s) ; corrigé en partie le 01/12 (requête des retraits 13,8 s → 0,8 s, chemins de fichiers lus comme prénoms) | journaux `context/shadow` |

Cycle de vie d'une information (avant) : source → connecteur → `core.events` (append-only) → bus `memory.event` →
assimilation (index, triage, flows, plans, épisodes, périodes) et extraction l3 (segments après 20 min de calme) →
`core.derived_items` (+ `entities.link_items` → `subject_entity_ids`, `works_on`) → au message suivant : préflight
(Decision + condensé) → `retrieval.gather` (mémoire, fiche, état de travail…) → moteur (outils `person_lookup`,
`memory_events`, `memory_view`).

## 2. Autorité de chaque information (aucune duplication)

| Information | Fait autorité | Lu par |
|---|---|---|
| Ce qui s'est passé | `core.events` (+ Raw Vault) | tout, en dernier recours |
| Identité d'une entité, alias, comptes | `core.entities`, `identity_links`, `source_identities` | résolution, vues |
| Ce que Walter a appris (faits, décisions, engagements, consignes…) | `core.derived_items` g1, une lignée par énoncé | vues, contexte |
| Liens entre entités | `core.relationships` (`works_on`, `member_of`, `exchanged_with`, **`involves`** nouveau) | résolution, vues |
| Mesures de relation | `kardex.relationship_baselines`, `communication_deviations` | vues |
| Style observé | **calculé à la lecture** depuis `core.events` (`style.py`), mis en cache par entité et dernier message | vue `style` |
| Compréhension actuelle (analyse) | `core.derived_items` kind **`understanding`**, une lignée par entité, `epistemic=inferred`, preuves = items et événements cités (jamais une autre analyse) | vue `analysis` |
| Résolution d'une référence dans un message | éphémère (plan du préflight) ; arbitrages de Decision mémoïsés par leurs entrées | Context, moteur |

## 3. Flux cibles

**Résolution** (`walter_memory/resolve.py`, déterministe, < 50 ms) : références du message (noms propres, noms connus,
rôles « mon client / ma comptable », descriptions « le client pour la joaillerie », pronoms existants) → candidats de
tous types par alias exact, prénom, **orthographe approchée (pg_trgm) et clé phonétique**, rôle (connaissances de
l'entité qui le disent), description (projets liés `involves`), activité récente, fil en cours → statut **certain /
probable / ambigu / impossible**. Jamais d'écriture d'identité : une résolution probable n'est jamais confirmée.

**Préflight** : le condensé envoie à Decision les candidats des références non certaines ; le signal déclaré
`memory.entity_ref` (choix parmi les candidats, « aucun ») n'est posé **que** si un candidat est incertain, dans le
**même appel** ; le signal `memory.entity_needs` (dimensions utiles) n'est posé que si une entité est en jeu. Le plan
porte `entities` [{ref, entity_id, status, needs}] ; Context compose la vue de l'entité par dimensions
(`understanding.view`) au lieu de la fiche fixe. Sans réponse de Decision : statut déterministe et dimensions par
défaut selon l'acte (répondre / écrire → récent, engagements, style).

**Actualisation incrémentale** : inchangée pour les connaissances (extraction, liaison) ; ajout du lien `involves`
projet ↔ personne (déterministe) et des messages bruts récents dans la vue (`recent`) : une information du jour est
utilisable avant sa consolidation.

**Consolidation profonde** (`understanding.consolidate`) : déclenchée par significativité (nouvelles connaissances
pondérées depuis la dernière analyse, contradictions, changement d'étape, ancienneté), via la file `processing` de
l'assimilation ; modèle choisi par le Router (poste `memory_extraction`) ; chaque point d'analyse cite ses preuves,
vérifiées par le code ; l'ancienne analyse est remplacée (historique conservé).

## 4. Journal des lots (02/12/2026)

| Lot | Fait | Mesure |
|---|---|---|
| Résolution (`resolve.py`) | exact, prénom, orthographe approchée, clé phonétique, rôle, description, entité de l'échange précédent ; statuts certain / probable / ambigu / impossible ; aucune écriture d'identité | recherche d'un nom 28 → 8 ms, résultats identiques sur 63 noms ; condensé (8 messages, à chaud) 779 → 328 ms |
| Decision | `memory.entity_ref`, `memory.entity_needs`, dans l'appel existant | registre f9b34459ffbf3e86 puis reformulé ; voir incident |
| Vues | `understanding.view` par dimensions, `entity_tokens` = 900 | Elie 411 à 901 jetons selon le besoin |
| Report d'entité | `_TURN_ENTITIES` (processus, 2 h, par session) | rejeu Elie : 7 messages sur 7 portent l'entité (avant : 1) |
| Bloc mémoire partiel | `get_context(partial=…)` ; sections prêtes livrées | vérifié avec un rerank ralenti |
| Style | mesuré à la lecture, jamais stocké | « frérot » : 0 sur 396 messages de Monsieur à Elie, 0 sur 380 d'Elie → inventé par le modèle |
| Liens `involves` | déterministes, réversibles | 28 actifs, 5 retirés |
| Consolidation | file `understanding.entity`, déclenchée par `due()` | 7 analyses stockées (échantillon compris) |
| Objectifs | `runs._goal` sans marqueur de porte | 1 objectif ouvert réparé |
| Caches tenus à jour | `digest.refresh`, boucle du service préflight (45 s) | 50 à 74 ms par tour de boucle, 121 ms toutes les 6 min ; message 1 d'Elie après ~7 min de silence : avant, condensé perdu (1 essai) ; après, 231 ms (première version, 1 essai) puis 107, 98 et 129 ms (version finale, 3 essais), entité reconnue à chaque fois |

**Tests** : suite mémoire sur base neuve, 611 réussis et 4 échecs ; le code d'avant la mission (HEAD 07ee4b1) donne les
**4 mêmes** échecs sur base neuve (`test_many_telemetry`, `test_backfill_dry_run`, `test_mcp_cloud_facades`,
`test_context_injects_the_rules`). Les échecs en plus vus sur la base partagée (7) viennent de ce qu'elle garde depuis
le 26/11. Contexte : 267 réussis.

**Incident (06:20–06:25 UTC)** : un critère unique dans `entity_ref` faisait répondre 422 aux deux routes ; le rejeu est
passé dégradé. Corrigé par « none » + « unclear ». Un seul tour réel dans la fenêtre (06:21, L0), planifié normalement.

**Retard du condensé** (antérieur au chantier : 19 à 38 % des tours les jours calmes, 26/11–01/12) : le message qui suit
un silence reconstruisait les caches dans ses 300 ms, et le plan partait sans entités. Le swap de la VM, plein, n'est ni
confirmé ni écarté comme cause aggravante.

## 5. Réel / théorique
- **En service** : résolution, choix par Decision, vues, report, bloc partiel, style, `involves`, consolidation au fil de
  l'eau (seuil `due()`, budget `recurring`).
- **Pas fait** : analyse de toutes les entités (340 éligibles ; échantillon : ~2 600 jetons lus, 450 écrits, 7–15 s, 0 €
  Codex ; total ~0,9 M / 150 k, ~1 h) — attend le feu vert de Monsieur.
- **Prouvé par rejeu seulement** : le cas Elie est rejoué dans le préflight de production (réponses remplacées par un texte
  fixe, rien envoyé) ; aucune réponse de Walter n'a été régénérée, donc la qualité du texte final n'est pas mesurée.
- **Limites** : le report vit dans le processus (perdu au redémarrage) ; 1 choix d'entité par message ; Decision peut
  hésiter sur un suivi ambigu (reste « probable »).
