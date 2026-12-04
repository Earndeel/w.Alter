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
| Liens entre entités | `core.relationships`, écrits par la porte `knowledge.Gate` (dits ou compris, avec source) | résolution, vues |
| Mesures de relation | `kardex.relationship_baselines`, `communication_deviations` | vues |
| Style observé | **calculé à la lecture** depuis `core.events` (`style.py`), mis en cache par entité et dernier message | vue `style` |
| Compréhension actuelle | vue `views.view` (clé `entity:…`, `relation:…`, `habit:owner`…), versions gardées, preuves = items et événements cités (jamais une autre compréhension) | Context, `memory_view`, vue `analysis` |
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

**Actualisation incrémentale** : extraction → liens vers les entités par le même résolveur → `mark_learned`. Les messages
bruts récents restent dans la vue (`recent`) : une information du jour sert avant sa consolidation.

**Compréhension commune** (`understanding.understand`, remplace l'analyse propre au Kardex) : un mécanisme, huit usages
(entité, relation, habitude, comportement, préférence, objectif, décision, problème). File `memory.understanding` ; le
code pèse les preuves nouvelles, Decision tranche une révision, le Router choisit le modèle ; chaque point cite des
preuves vérifiées par le code ; versions gardées, retour arrière par étiquette.

## 4. Journal des lots (02/12/2026)

| Lot | Fait | Mesure |
|---|---|---|
| Résolution (`resolve.py`) | exact, prénom, orthographe approchée, clé phonétique, rôle, description, entité de l'échange précédent ; statuts certain / probable / ambigu / impossible ; aucune écriture d'identité | recherche d'un nom 28 → 8 ms, résultats identiques sur 63 noms ; condensé (8 messages, à chaud) 779 → 328 ms |
| Decision | `memory.entity_ref`, `memory.entity_needs`, dans l'appel existant | registre f9b34459ffbf3e86 puis reformulé ; voir incident |
| Vues | `understanding.view` par dimensions, `entity_tokens` = 900 | Elie 411 à 901 jetons selon le besoin |
| Report d'entité | `_TURN_ENTITIES` (processus, 2 h, par session) | rejeu Elie : 7 messages sur 7 portent l'entité (avant : 1) |
| Bloc mémoire partiel | `get_context(partial=…)` ; sections prêtes livrées | vérifié avec un rerank ralenti |
| Style | mesuré à la lecture, jamais stocké | « frérot » : 0 sur 396 messages de Monsieur à Elie, 0 sur 380 d'Elie ; il ne vient donc pas de ces messages |
| Liens `involves` | déterministes, réversibles ; le soir même, retirés quand seul le nom du projet les fondait | 28 puis 9 (appuyés par des messages) |
| Consolidation (remplacée le soir par la compréhension commune) | file `understanding.entity`, déclenchée par `due()` | 7 analyses stockées (échantillon compris) |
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

## 5. État au 02/12/2026 au soir (mission « Assainissement et évolution organique »)

Le Kardex n'a plus d'intelligence ni de stockage propres : il lit Memory (ARCHITECTURE §8).

- **En service** : résolveur unique (messages, extraction, stock ancien), qualification des entités (nature puis
  statut), compréhension commune, domicile probable, tout par `knowledge.Gate` (étiquette + `knowledge.revert`).
- **Compris** : 166 (160 entités, 6 sur Monsieur), 915 points, 280 questions ouvertes ; 221 clés regardées, les autres
  n'avaient rien à dire ou plus rien en vigueur. 171 appels gpt-6.2-sol, 366 k jetons lus, 0 $ (Codex), 44 min.
- **Liens** : 49 compris (`part_of` 20, `works_with` 18, `works_on` 11), 9 `involves` ; à ma lecture, une douzaine des
  49 sont discutables (`works_on` surtout).
- **Stock ancien (g0)** : 11 711 / 55 609 reliées (21 %), plus 2 005 g1 ; les autres : aucun nom connu, ou ambigu.
- **Retirés** : vues de sujets (397 retirées), reconsolidation P1.2, `kardex_enrich`, `consolidate(entity)`, 13 anciennes
  analyses, 286 `works_on` et 19 `involves` sans preuve, `views run` du hook, bancs morts.
- **Limites** : connaissances mal reliées avant le 02/12 ; travaux finis (rien en vigueur) non analysés ; g0 reliées mais
  pas encore preuves d'une compréhension ; aucune relation analysée (aucune paire n'a 4 énoncés communs) ; qualité du
  texte final de Walter non mesurée ; report d'entité perdu au redémarrage.

## 6. Compréhension vivante (03/12/2026)

| Sujet | Règle en vigueur |
|---|---|
| Preuves anciennes (g0) | `derived` = preuve ; `legacy_derived` = indice (seul : hypothèse) ; transcriptions, résumés et conjectures psychologiques jamais lus (`_older`, `_noted`) |
| Sujets | entité `topic` (extraction : `sujet`), candidate aux fils (`views.THREAD_KINDS`), comprise si ≥ 4 énoncés sur ≥ 2 jours |
| Relation | `_relation_evidence` : énoncés communs, messages qui nomment l'autre, événements, engagements ; à partir de 3 |
| Déclencheurs | extraction (`mark_learned`), modification ou invalidation d'une preuve (`mark_changed`), vécu mesuré (`mark_lived`), question ouverte, 30 min de calme |
| Filtre | poids des nouveautés (code) → Decision `understanding_due` (révision seulement) → modèle du poste `memory_extraction` → vérification des preuves (code) |
| Réécriture | règles changées, ou ≥ 12 preuves nouvelles et ≥ 1/3 : relue sans les anciens points, ancêtres retrouvés par preuves communes |
| Questions ouvertes | Q… montrées au modèle et à Decision, fermées avec preuve (`answered`), données à la réponse (« à poser si elle change la réponse ») |
| Lecture | `privacy.cloud_readable` (règle du 03/11) ; projet reconnu en toutes casses ; propriétaire qui parle de lui (`resolve.OWNER_SELF` → `_owner_view`) ; personne sans analyse = relation mesurée |

Mesures (03/12) : réponses avant/après sur 10 demandes, jugées à l'aveugle ; rapport `/root/reports/2026-12-03-memory-comprehension-vivante.md`.


## 7. Qualité cognitive (03/12/2026, règles v4)

| Sujet | Règle en vigueur |
|---|---|
| Qui propose | `label` : une proposition est à son auteur (« proposé par Monsieur », « par un tiers », « par Walter, non validé ») ; une proposition de Walter de plus de 14 jours dit « sans suite depuis… » |
| Indépendance | énoncés tirés des mêmes messages, ou aux mêmes mots = une preuve montrée une fois, « même source ×n » ; les autres restent ses preuves (`more`) |
| Messages | un message livré deux fois est lu et compté une fois (`occurred_at`, type, contenu) ; 16 derniers + 6 moments de 6 sur toute la conversation |
| Choix des preuves | au-delà de la limite : 1/4 le plus récent, puis mois après mois sur tout le passé (le décisif d'abord) ; facettes du propriétaire : domaines et sujets à tour de rôle (`_spread`) ; frise « preuves lues par mois » donnée au modèle |
| Profondeur | nombre de points selon les preuves (`_room`, 4 à 16) ; `text` = la ligne injectée par Context ; `detail` (fondement, nuances, implications) stocké à part (profondeur `details`) |
| Nature et durée | kind : fait, régularité, évolution, interprétation, tension, hypothèse ; duration : durable, récurrent, tendance, état, ponctuel, contextuel |
| Temps | le récent ne remplace l'ancien que sur la même chose ; le durable ne s'efface pas ; un état sans preuve récente est passé ; une proposition de Walter sans suite, différée ou tranchée n'oriente plus rien |
| Questions ouvertes | chacune appuyée sur des preuves (`question_refs`) ; sans preuve, pas de question ; ses preuves tombées, elle tombe |
| Compléments | le modèle peut demander une fois au plus 2 périodes ou sujets (`more`) ; 12 preuves chacun ; puis il répond pour de bon (au plus 2 appels) |
| Decision | un seul rôle : une révision vaut-elle la peine (`understanding_due`) ; ni Kardex, ni relations, ni profil n'ont de mécanisme propre |

Cause du biais vers le développement de W.Alter : la couverture de l'extraction (vie personnelle extraite seulement depuis
novembre 2026), pas la consolidation. Mesures avant/après : rapport `/root/reports/2026-12-03-memory-qualite-cognitive.md`.

## 8. Le Kardex de Monsieur, cas de référence (mission du 03/12/2026 « Assimilation personnelle et compréhension cognitive »)

**Vision (Monsieur).** Monsieur est l'entité centrale de son univers et la plus documentée. Son Kardex doit devenir la
représentation cognitive la plus complète, détaillée, évolutive et multidimensionnelle que Memory sache produire. C'est
le premier démonstrateur, généralisé ensuite à son entourage, et à terme la base de son jumeau numérique dans LifeOS.

**Principes (aucun système propre à Monsieur).**
- Monsieur est **une entité comme les autres** : son portrait (`entity:owner`) passe par le même mécanisme que celui
  d'une personne, d'un projet ou d'un lieu (`understanding.py`, usage `entity`). Il n'a de plus que ce que ses données
  lui donnent : **la résolution suit la quantité de preuves** (lecture jusqu'à `DEEP × ITEMS`, points jusqu'à
  `MAX_POINTS`), jamais une règle « propriétaire ».
- **Les dimensions émergent** : chaque point porte un `aspect` choisi par le modèle d'après les preuves (aucune
  taxonomie). Les compréhensions spécialisées existantes (préférences, habitudes, façon de travailler, objectifs,
  décisions, difficultés) restent des facettes du même mécanisme.
- **Une assimilation, toutes les entités** : un segment de conversation est lu une fois (`extract2`) ; ses énoncés
  portent leur sujet, leur locuteur et les entités qu'ils concernent ; ils alimentent ensuite, sans relecture, le
  portrait de Monsieur, celui de l'interlocuteur, leur relation, les projets et lieux cités (file `memory.understanding`).
- **Le passé passe par la même porte que le présent** : le rattrapage historique (`extract2.backfill`) lit une
  conversation humaine exactement comme le direct (1:1, qui parle, notes vocales), par échanges entiers ; une phase
  pilote s'écrit dans une génération à part (`g1p-*`, illisible) et se retire avec `backfill_revert`.
- **Le stockage ne dépend pas du contexte** : la compréhension persistante est aussi riche que les preuves ; Context
  et Decision choisissent la résolution utile à chaque intention.
- **Faits, déclarations, observations, mesures, interprétations, hypothèses** restent distincts (épistémique des
  connaissances, `kind` des points, comptages faits par le code, indices = hypothèses).

**Résolutions (du plus large au plus précis), toutes déjà dans Memory.**
| Échelle | Où |
|---|---|
| Vision globale de Monsieur et de sa trajectoire | `entity:owner` (portrait, points par aspect, overview) |
| Une dimension approfondie | aspects du portrait (details) + facettes `preference/habit/behaviour/objective/decision/problem:owner` |
| Une période, un événement | vues `periods`, épisodes (`episodes.py`, `runs.episodes`), flows (visites, conversations) |
| Une personne, une relation | `entity:<id>`, `relation:<a>+<b>`, mesures `kardex.*` |
| Une information précise | `core.derived_items` (sourcée, datée) → `core.events` (texte exact) → Raw Vault |

**Ce que l'audit a montré (03/12/2026).**
- *Sources* (`core.events`) : Beeper 162 653 messages (2018 → 2026, 150 365 en 1:1 sur 475 fils), dont **2 % lus par
  l'extraction** (vie personnelle extraite seulement depuis le 20/11/2026) ; sessions d'agents (Hermes 45 k, Claude Code
  8,2 k, Codex 8,2 k) largement lues ; Gmail 4 117 (1 175 envoyés par Monsieur, 864 fils où il écrit) **0 lu** ; agenda 413
  **0 lu** ; documents 781 sections ; localisation 72 k points mais seulement depuis le 28/10/2026 ; export ChatGPT jamais
  importé (connecteur prêt) ; 5 218 images sans texte dérivé ; `kardex_legacy` = 88 % de doublons de Beeper.
- *Représentation* : Monsieur n'existait que par 6 facettes (≈ 67 points), presque toutes sur la construction de W.Alter ;
  aucun portrait de lui comme entité ; les faits le concernant (`subject = owner`) n'étaient lus par aucune facette.
- *Causes* : couverture de l'extraction (cause n° 1) ; facettes sélectionnées par requêtes étroites ; le rattrapage
  historique ne savait pas lire une conversation humaine (graines limitées aux runtimes, pas de locuteur).

**Mécanismes réutilisés / améliorés (branche `assimilation-2026-12-03`, fusionnée et en service le 03/12 au soir).**
Réutilisés tels quels : `extract2` (segments, porte `knowledge.Gate`, réconciliation par le poste décision),
`backfill` / `backfill_revert` (registre par tag, génération séparée), `understanding` (file `memory.understanding`,
Decision `understanding_due`), Context. Améliorés : le rattrapage lit les contacts comme le direct (`contact_messages`, un
segment = un échange jusqu'à 24 000 caractères, coupé sur une pause de 4 h) ; portrait `entity:owner` par l'usage
`entity` commun ; champ `aspect` libre sur chaque point ; profondeur proportionnelle aux preuves (`_depth`,
`MAX_POINTS = 30`).

**Expérience limitée (03/12, génération `g1p-assim`, illisible, annulable par `backfill_revert("assimilation-pilote-2026-12-03")`).**
Échantillon : 2 054 messages 1:1 (12 contacts × 4 journées réparties sur leur histoire + tout le 1:1 d'avant 2023).
Résultat : 30 segments, 1 691 messages lus (181 écartés), 505 connaissances (232 sur Monsieur, 273 sur 29 personnes ;
267 rapportées par un tiers, 231 dites par Monsieur, 7 inférées), 9 min 11 s à 4 workers ; Codex 118 k jetons entrée +
86 k sortie (abonnement, 0 €), réconciliation 58 appels D1.2 Ultra 0,027 $ ; charge ≤ 3,0 (moy. 1,5), RSS 1,2 Go.
Banc (juge Claude Opus à l'aveugle, /35) : Monsieur 15 → 29 (mécanisme seul) → **33** (avec l'essai) ; Annie 7 → 25 → 28 ;
Alexandre Akar 15 → 23 → 29 ; Slim 19 → 19 → 20 ; Elie 23 → 24 → 24. Défauts restants : famille et santé, goûts
utilisables pour un cadeau, personnes au portrait trop court (Slim : 3 points pour 85 preuves).

**Stratégie historique retenue (mesurée ; lancée en tâche de fond, voir 8.1).** Unité = l'échange (conversation 1:1 découpée par pauses), pas le
message ni la période : c'est ce qui donne le contexte (qui parle, à qui, quand) au moindre coût ; épisodes, périodes et
relations se construisent ensuite depuis les connaissances, sans relecture. Écriture directement en `g1` sous un tag par
tranche (annulable : `knowledge.revert` défait création, supersession et contestation). Priorité : 30 contacts = 71 %
des messages non lus ; puis 31-100 ; puis le reste ; ensuite e-mails où Monsieur écrit, agenda, export ChatGPT, images.
Estimation pour les 146 109 messages 1:1 non lus (8,2 M caractères) : 12–20 M jetons Codex (≈ 1–1,5 % d'une semaine
d'abonnement), ≈ 2,5 $ de réconciliation, ≈ 44 k connaissances, 10–12 h de machine à 4 workers (de nuit, reprenable).

### 8.1 Mise en service et assimilation globale (03/12/2026 au soir, mission « Assimilation globale et compréhension cognitive personnelle »)

Monsieur : « Je valide les résultats de l'expérimentation et la mise en service des améliorations de Memory. » Essai
`assimilation-pilote-2026-12-03` retiré (505 connaissances, 28 restaurées) : le passé sera relu en `g1` par le rythme de fond.

**Sources (état au 03/12, événements / textuels / indexés / extraits).** Beeper 174 k / 156 k / 133 k / 5,2 k ; ChatGPT
16,8 k / 15,1 k / 15,1 k / 0 (export importé le 03/12, avril → novembre 2026, ~6 500 messages de Monsieur ; ses réponses
lues comme « rapporté par ChatGPT ») ; Hermes 54 k / 45 k / 45 k / 14,5 k ; Claude Code et Codex ≈ 8,2 k chacun, largement
extraits ; Gmail 4,1 k indexés, 0 extrait ; agenda 413, 0 extrait ; GPS 72 k (flows déterministes) ; documents 783. Hors
Memory : Drive (≈ 10 k images, 1 070 vidéos, 356 PDF personnels ; quota réel 18,3 Go pour 125 Go utilisés — le forfait
5 To a disparu, restic hors site et Raw Vault en panne), Notion 720 objets sans connecteur, Photos sans accès, autres
boîtes Gmail sans consentement OAuth.

**Modèles (banc aveugle, 2 juges Opus + Sol, /30, 4 extraits ChatGPT + 4 Beeper).** Sol 24,0 / 25,9 ; Opus 5.5 24,0 /
échecs JSON (3 sur 4 : sorties coupées au plafond `max_tokens=7000` du banc, pas un refus du modèle) ; Terra 22,2 / 21,0 ; Luna 17,9 / 17,9 ; Gemini indisponible (solde OpenRouter au plancher).
Opus écrit deux fois plus et son quota Claude est saturé par le développement. « Opus ≈ 0,0016 $/M » = valeur ModelDial
d'une semaine dominée par des lectures de cache ; pour de l'extraction ≈ 0,025 $/M — et sans marge de quota. **Décision :
Sol sur l'abonnement Codex, sans cascade** (aucun bénéfice mesuré à en ajouter une).

**Lecture de fond (aucun nouveau routage).** Étape `[stages] history` + section `[history]` d'`organic.toml` (sources
`chatgpt` puis `beeper` 1:1, 160 événements par tranche, 3 workers, abonnement `openai-plus`, plafond 75 %, marge 5 depuis le 03/12 au soir, 10 avant).
Quand la fenêtre des runtimes est vide, `catchup_messages` (timer `walter-memory-catchup`) appelle
`extract2.history_slice` : une tranche ne part que si le compteur de l'abonnement est lisible, a moins de 3 h, et si
`utilisé < min(plafond, 100 × part de semaine écoulée − marge)` (`quota.background`) — le fond ne prend que le mou de la
semaine et laisse passer le développement. Ordre : ChatGPT du plus ancien au plus récent, puis 1:1 Beeper antérieurs aux
contacts en direct, conversations les plus riches d'abord. Chaque tranche est un `backfill` taggé `historique-<source>-<date>`
(annulable). Pause : `[stages] history = "paused"` ; état : `walter-memory extract2 past`. Estimation : ChatGPT ≈ 1 800
segments ≈ 25 % d'une semaine Codex ; Beeper tranche 1 ≈ 26 % ; donc plusieurs semaines au rythme de la marge.

**Aspects approfondis (même mécanisme).** Un aspect porté par ≥ 2 points d'un portrait riche devient sa propre
compréhension `entity:owner/<aspect>` (preuves = items cités + voisins par le sens + plein texte) ; règle v6 : un aspect =
une grande dimension, partagée mot pour mot. Au 03/12 : portrait 22 points (235 éléments), 7 aspects approfondis
(parcours, activité professionnelle, création numérique, organisation, mobilité, délégation, mémoire personnelle ; 118
points). Context y descend quand la demande en parle.

**Vue de Monsieur dans Context.** Chaque point dit d'où viennent ses preuves (dit par lui, observé, dit par un tiers,
rapporté par un agent, déduit, confirmé par lui) ; une rubrique « Ce que Walter ne sait pas encore » donne les questions
ouvertes de ce qui est montré et l'historique pas encore lu (« une absence ici n'est pas une preuve »).

**Questions écrites à Monsieur (aucun stockage nouveau ; il n'y a pas d'entretien vocal, Monsieur 03/12/2026).**
`understanding.interview()` / vue `memory_view("questions")` (alias `entretien`) : ce qui est déjà su (ne pas
redemander), tensions / hypothèses / lectures sur une seule preuve à faire confirmer, questions ouvertes (vie d'abord,
pratiques en passant), famille de l'arbre (échanges mesurés ou non, homonymes à trancher), années sans source ou pas
encore lues. Il répond par **notes vocales Telegram**, simplement transcrites (poste Router `stt`) : la transcription
est son message dans une conversation `walter`, lu par l'extraction en direct, qui révise la compréhension et ferme les
questions par le mécanisme existant (vérifié : les notes vocales de novembre-décembre sont dans `core.events` et extraites).

**Évaluation (juge Opus aveugle, 10 demandes réelles sur Monsieur, /250).** Ancien mécanisme (6 facettes) 97 → portrait +
aspects 141 → avec provenance et lacunes **180** ; pertinence 1,6 → 3,1, profondeur 1,7 → 3,2, justesse 3,7 → 4,2,
vie entière 1,6 → 3,4, lacunes 1,1 → 4,1 (coût juge 0,88 $ d’équivalent, abonnement Claude, 0 €). Relations (banc
précédent) : Annie 7 → 25, Alexandre Akar 15 → 23, Slim 19 → 19, Elie 23 → 24. **Limites restantes** : le portrait reste
dominé par W.Alter tant que l'historique n'est pas lu (famille, santé, formation, goûts pour un cadeau : absents) ;
certains portraits courts malgré beaucoup de preuves (Slim) ; multimodal non mesuré (Gemini indisponible) ; Claude non
utilisé en fond (quota saturé). Résultats : `/user/Lucas/cache/assimilation/eval10*.json` (0600).

### 8.2 Enrichissement global du Kardex (03/12/2026, mission « Enrichissement global du Kardex personnel et relationnel »)

Aucune table, aucun pipeline, aucun stockage nouveau : tout passe par la porte documents, la porte des connaissances
(`knowledge.Gate`) et le mécanisme de compréhension existants.

**Généalogie (GEDCOM).** `connectors/gedcom.py` lit l'arbre de façon déterministe (fichier tronqué toléré), calcule la
parenté de chaque personne avec Monsieur (côté paternel/maternel, génération), écrit une fiche familiale par personne dans
`@instance/state/memory/genealogie/<arbre>.md` (source `genealogie` de `documents.toml`, local_only) et qualifie les
entités : `attributes.genealogy` (arbre, xref, naissance, décès, parenté, `possible_matches`), relations `family_of`
`derived_by=genealogy`. Une personne est reconnue par arbre + xref, puis par alias de Monsieur, puis par **un seul**
homonyme exact ; sinon une entité inactive est créée avec ses homonymes possibles — **jamais de fusion automatique**. La
parenté est dite comme déclarée par l'arbre, jamais comme une proximité (fiche, carte, vue de Monsieur « Sa famille »
quand la question parle de famille, `person_card.kin_to_owner`). Ré-exécution idempotente ; annulation
`knowledge.revert('genealogie-<arbre>-<date>', confirm=True)`. Arbre importé le 03/12 : extrait tronqué (Monsieur, père,
mère, grands-parents maternels) — l'export complet MyHeritage reste à faire.

**Images (Decision d'abord, mesuré).** Métadonnées et déduplication avant tout modèle : 5 241 images au Raw Vault, toutes
distinctes par sha256 (dédup à l'ingestion), 702 de moins de 20 Ko, aucune avec EXIF au registre. Essai sur 16 images
(12 Beeper, 4 Gmail) : Decision (`llm.decide` avec média, d1.2-ultra) contre le poste `vision` du Router (Fable 5) sur
les mêmes questions. Accord : nature 12/16, nombre de personnes 14/16, texte lisible 14/16, analyse utile 13/16, action
10/16, valeur 8/16 (désaccords presque tous voisins : enrichir/décrire, moyenne/forte). Coût : Decision 0,000054 $ et
≈ 1 s par image (≈ 0,28 $ pour tout le stock), vision 0,018 $ et ≈ 115 s (≈ 95 $). La confiance de Decision ne signale
pas ses erreurs (0,55 sur les désaccords, 0,59 sur les accords). Conséquence : Decision trie (nature, personnes, texte,
ignorer/décrire) ; la **valeur** se juge avec le contexte de la conversation (relation suivie, épisode), pas sur les
pixels ; la description par le poste vision est réservée aux images que Decision garde **et** dont le contexte est
significatif. Decision ne décrit pas (ses questions `text` lisent l'état, pas l'image). Rien de massif n'est lancé.
Une personne sur une photo n'est jamais une identité confirmée.

**Carte relationnelle (déterministe).** 402 personnes mesurées depuis `kardex.relationship_baselines` : 51 suivies et
actuelles, 14 suivies en pause, 3 suivies autrefois, 58 régulières, 17 régulières autrefois, 259 ponctuelles ; 11
relations à sens unique ; les 30 premières font 73 % des messages ; 25 ont une compréhension écrite. Fréquence ≠
importance : le profil mesuré est le rythme ; la place d'une personne vient de sa compréhension et de ce que Monsieur
en dit (aucun lien déclaré au 03/12 → questions écrites).

**Audit PostgreSQL (où est quoi).** Portrait de Monsieur = `views.view` clé `entity:owner` (22 points) + 7 aspects
`entity:owner/<aspect>` (`views.version` = versions, `views.evidence` = preuves). Une autre personne = une vue
`entity:<id>` (5 à 14 points), rarement des aspects (12 au total) : la représentation multidimensionnelle existe par le
même mécanisme, elle n'est développée que pour les relations riches. Tables dormantes (aucune écriture depuis ≥ 16/11) :
`kardex.claims/messages/relationships/contacts/evidence`, `user_model.*`, `legacy.*` — candidates au nettoyage phase 3+
(go de Monsieur requis).

**Documents officiels (03/12).** 360 candidats Drive (« 📂 Documents » + dossiers Médical/Parents/Perso/Pro/Identité/DTV
de la sauvegarde du Mac), 254 distincts (md5), 241 fiches masquées dans `@instance/state/memory/officiels/<catégorie>/`
(texte lu localement : pdftotext, tesseract fra+eng, export Docs ; octets effacés après lecture ; IBAN, MRZ, n° de
sécurité sociale, téléphones, identifiants, toute suite de ≥ 9 chiffres et mots de passe masqués), source `officiels`
de `documents.toml` (split file, local_only) : 240 `doc_section` (10 refusées par le détecteur de secrets). L'original
Drive reste la source, référencé dans chaque fiche. Extraction des faits et réconciliation : par la lecture de fond,
après ChatGPT, sur décision de Monsieur.

## 9. Enquêtes de compréhension du Builder (04/12/2026, mission « Évolution de la stratégie de compréhension cognitive »)

**Ce qui ne change pas.** Extraction organique (GPT-6.2 Sol bas), typage, réconciliation (D1.2 Ultra), résolution des
entités, vectorisation, traitements déterministes, assimilation historique.

**Ce qui s'ajoute.** `walter_memory/investigate.py` : une **enquête** sur une compréhension (Monsieur, ses aspects, une
personne, une relation, un projet) menée par le Builder = Claude Code sans interface (`claude -p`, CLI épinglé du Router),
**Claude Opus 5.5, effort high, sur l'abonnement Claude Pro de Monsieur** (jeton OAuth lu dans la carte Walter Secrets
`claude-subscription[-2]`, consommateur déclaré). Pas d'OpenRouter, pas d'API facturée. Vérifié par une sonde locale
(`--probe`) : chaque requête porte `model claude-opus-5-5`, `effort high`, `thinking adaptive`.
- **Lecture seule, bornée comme un lecteur cloud** : outils MCP du jeu `understanding` (`/walter/core/config/toolsets.toml`,
  client `builder-understanding`) : memory_search, memory_events, memory_view, memory_context, memory_recall, person_lookup,
  vault_search — tous `--cloud-safe`. Aucun outil d'écriture, de tâche, d'octets du coffre, de navigation, de délégation ;
  `finance_query` exclu (lignes bancaires brutes). Les lignes brutes de `raw_local_sources` (Revolut) restent invisibles et
  refusées comme preuve. Aucun outil intégré (fichiers, shell) : une enquête ne peut pas modifier le code de W.Alter.
- **Point de départ** (`brief`) : la compréhension en vigueur (P…, Q…, preuves en références typées), le paysage chiffré de
  ce que Memory sait (par année, nature, source ; conversations par personne), toutes les sources et où elles vivent.
- **Deux étapes** : (1) l'enquête explore librement (recherche, lecture des originaux, histoire, croisements, contradictions,
  connexions, manques, questions) ; (2) la **vérification** relit chaque point et chaque connexion contre le texte de ses
  propres preuves (même borne de lecture) et garde / reformule / affaiblit / retire. Rien de non vérifié n'est stocké.
- **Stockage = porte existante** : `understanding._checked/_store` (preuves existantes et lisibles, versions `views.version`,
  preuves `views.evidence`, annulation par le tag du gate, `decided_by=model:builder`, `by=builder`, trace de l'enquête dans
  `investigated` : modèle, effort, compte, tours, outils, jetons, méthode, ce qui a été lu, verdicts de vérification).
- **Connexions** (seule limite réelle trouvée : une compréhension ne savait pas dire *pourquoi* deux choses sont liées) :
  dans le point lui-même, `connects = [{to (point/entité/vue/connaissance), label, nature (relation factuelle | association |
  régularité | interprétation | hypothèse causale), why, explains, basis (solide | partielle | fragile), items, events}]`,
  chacune avec ses propres preuves, sinon refusée. Aucune table nouvelle. Rendu dans la vue (« ↔ … (nature, fondement) »).
- **Manques** (`gaps`) et jusqu'à 6 questions personnelles (au lieu de 3) ; la vue « questions » les reprend.
- **La routine ne réécrit jamais une enquête** : un appel Sol révise point par point (jamais de réécriture d'ensemble) et
  pose la question d'une nouvelle enquête.
- **Quand** : code d'abord (≥ 25 connaissances pour une première enquête ; ensuite ≥ max(10, 25 % de ce qu'elle citait) de
  nouveau), puis **Walter Decision** (signal `investigation_due`, état grossier, décidé une fois par état), file
  `processing` `memory.investigation`. Candidats : Monsieur d'abord, puis personnes par durée de relation, ce que Monsieur en
  dit et la famille — **jamais par le seul volume d'échanges** ; projets seulement si Monsieur en est propriétaire/client.
- **Capacité** : semaine de l'abonnement sous son rythme linéaire (plafond 80 %), fenêtre de 5 h ≤ 35 % (une enquête en prend
  ~57 %), compte de développement seulement si aucune session Claude Code n'a écrit depuis 45 min ; au plus 4 par jour.
  Réglages : `organic.toml [investigation]`. CLI : `walter-memory investigate brief|run|verify|consider|candidates|due|status`.
  Réveil `walter-memory-investigate.timer` (horaire) **installé, non activé** : attend la validation de Monsieur.

**Comparaison sur le portrait de Monsieur (mêmes données ; 04/12).** Sol bas en appel direct, Opus 5.5 high en appel
direct (même entrée de 239 connaissances, 54 k caractères), enquête agentique du Builder (Opus 5.5 high).

| | Sol direct | Opus direct | Builder brut | Builder vérifié |
|---|---|---|---|---|
| Points / aspects | 25 / 12 | 30 / 12 | 39 / 20 | 39 / 20 |
| Années couvertes | 5 (2022→) | 5 (2022→) | 7 (2019→) | 7 |
| Producteurs de connaissances cités | 1 | 2 | 5 (+ documents, finances) | 5 |
| Sources originales lues directement | — | — | 8 (ChatGPT, Gmail, documents…) | 8 |
| Connexions typées | 0 | 0 | 12 | 2 |
| Questions / manques | 2 / 0 | 3 / 0 | 6 / 7 | 6 / 7 |
| Juge Sol : soutenus / surinterprétés | 8/10 · 2 | 4/10 · 6 | 2/12 · 10 | 5/8 · 3 |
| Juge Opus : soutenus / surinterprétés | 6/10 · 3 | 7/10 · 3 | 3/12 · 5 | 5/8 · 1 |
| Coût | ~18 k jetons, 84 s, ChatGPT | 0,45 $ équiv., +2 % fenêtre 5 h | 3,56 $ équiv., 59 tours, 13 min, **~57 % fenêtre 5 h, +3 % semaine** | + 60 k jetons, 2 min |

Lecture : l'enquête apporte l'ampleur (temps long, sources croisées, manques, questions) ; **brute, elle extrapole** et ses
connexions sont surtout séduisantes (aucune jugée « fondée » par les deux juges) ; **vérifiée**, elle rejoint la fidélité
des appels directs mais ne garde que 2 connexions sur 12. Les réponses de W.Alter (3 questions sur Monsieur, juge aveugle)
sont meilleures après sur 2 sur 3 (profondeur, connexions, temps long), moins bonnes sur « ce que tu ne comprends pas de
moi » — échantillon trop petit pour conclure. Ces essais ont coûté ~40 appels Opus du compte n°1 (le moteur répond en Opus).
