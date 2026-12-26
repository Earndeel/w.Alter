# La documentation de Walter devient la carte des agents externes — conception

| | |
|---|---|
| **Rôle** | Conception à valider : faire de la documentation par niveaux de détail (D1–D3, index de module) la carte qui permet à un agent externe d'utiliser Walter au niveau du moteur, sans dépendre des décisions du préflight. |
| **Propriétaire** | walter-core (présentation, serveur MCP, porte externe) ; Walter Memory pour sa carte et son guide. |
| **État** | **en cours** — conception du 13/12/2026 ; lot 1 fait le 13/12 (commits core 20a8f95, memory 6e68076), lot 2 fait le 13/12 (memory f1d22d6, core 6c058a7), lots 3–5 à faire. |
| **Ne fait pas** | Ne change pas le moteur, son socle ni son préflight. Ne crée pas de seconde documentation : tout part des fichiers `manifest/` et des contrats existants. |
| **Contrats** | `walter_platform/presentation.py` (D1–D3, index, socle), blocs `presentation` des contrats de modules, `config/toolsets.toml` profil `external`, `bin/walter-dot`. |

## 1. Intention (paroles de Monsieur, 13/12/2026)

- Walter garde son propre cerveau : moteur natif, runtime, Telegram, Portal. Rien ne change de ce côté.
- Pour des raisons économiques, il est souvent plus intéressant de faire réfléchir un agent externe dont les tokens
  sont inclus dans un abonnement, mais qu'on ne peut utiliser qu'en le pilotant directement (pas d'API, pas d'OAuth).
  Exemple : Dot lance un sous-agent Astra qui utilise Walter → raisonnement de haut niveau, coût très faible.
- Ces agents doivent accéder à Walter **au même niveau** que le moteur. Tout ce qu'ils font est journalisé, avec
  l'origine de chaque entrée.
- Comme ils n'ont pas de limite de tokens et sont de gros modèles, le préflight et les systèmes de décision ne sont
  peut-être pas utiles pour eux : un gros modèle bien informé fait de meilleurs choix lui-même.
- La documentation par niveaux de détail (Walter en tant qu'entité, puis ses modules et composants, leurs
  interactions, leur rôle) était justement pensée pour ça : savoir quoi appeler, comment l'appeler.

- **Principe Unharnessed (Monsieur, 13/12/2026)** : faire confiance à un modèle intelligent comme Astra. Un prompt
  système le plus concis possible, qui donne seulement les chemins et l'usage des outils ; pas de prompt système
  énorme. Tout le reste se lit à la demande (même idée que le moteur 100 % Unharnessed depuis le 27/11 et l'essai
  Lab `/walter/lab/harnesses/unharnessed`).

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
1. Un agent externe sait, dès l'ouverture, ce que Walter sait faire, ce que sa mémoire contient, et comment s'en
   servir pour chaque type de demande.
2. Il atteint la profondeur qu'il veut sans passer par un modèle de décision côté Walter.
3. Le moteur et les agents externes lisent la même documentation : une amélioration profite aux deux.
4. La documentation suit les outils réels : elle ne peut pas annoncer un outil absent ni en oublier un.
5. Une mesure tranche, sur de vraies questions, entre « carte + accès direct » et « préflight ».

**Non-objectifs**
- Modifier le moteur, son préflight ou son socle (il pourra profiter de la carte mémoire plus tard, décision séparée).
- Documenter les modules purement internes (bus, llm, runtime, lab, colab) au-delà de leur D1/D2 actuel.
- Ouvrir une porte HTTPS distante (étape 4 du plan de la porte, hors de ce document).

**Anti-objectifs** (échec même si « ça marche »)
- Un prompt système gonflé : portrait, état, recettes et catalogue poussés d'office dans le contexte au lieu
  d'être lus à la demande.
- Une variante « externe » de la documentation ou de la mémoire, bridée ou copiée : la parité vient du code partagé.
- Une carte qui coûte des appels de modèle côté Walter à chaque session.
- Une carte qui expose ce qu'un lecteur cloud n'a pas le droit de voir (plafond `privacy.cloud_ceiling()`, secrets
  masqués), ou au contraire plus restrictive que pour le moteur.
- Une doc qui dérive : texte affirmant un comportement faux (aujourd'hui : « ailleurs, memory_context donne le même
  bloc »).

## 3. État constaté (13/12/2026, sur la VM)

- `module_guide(path, depth)` sert D1/D2/D3 pour `walter`, chaque module et chaque composant ; `module_index` sert
  l'index vivant d'un module. Source : `walter_platform/presentation.py`, fichiers `manifest/` de chaque module.
- 17 modules ont SUMMARY + MANIFEST ; 10 ont un GUIDE ; seuls **router** et **skills** ont un index.
- Le moteur reçoit le socle de documentation (`presentation.socle("s2")`, ~3,9 k caractères).
- Guide mémoire (`/walter/cognition/memory/manifest/GUIDE.md`) en retard : ne décrit ni `memory_view` (clés
  `person:`, `project:`, `owner`, `now`, `me`, profondeurs, `dimension`), ni `memory_learn`, `memory_correct` à jour,
  `finance_totals`, les comptages de `memory_events` ; affirme à tort que `memory_context` hors moteur donne le
  même bloc. La liste `tools` du bloc `presentation` mémoire (12 outils) est ancienne.
- Porte externe : `walter-dot` (commits 1dfc192, 52b64be, 573f170 dans /walter/core ; 0c14bc9 dans Memory),
  profil `external` scellé, `memory_context` par le préflight chaud avec parité vérifiée (PARITE.md, sauvegarde v4).

## 4. Conception, en cinq lots

### Lot 1 — Guides à jour et générés depuis les outils réels
- Réécrire le GUIDE mémoire : chaque outil, quand l'utiliser, ses paramètres clés, ses limites.
- Ajouter des **modes d'emploi par type de demande** (dans le GUIDE mémoire, section dédiée), par exemple :
  relation avec une personne (`person_lookup` → `memory_view person:<nom>` → `memory_events person=…`) ;
  état d'un projet (`memory_view project:<nom>` depth `state`) ; « quand / qui a dit » (`memory_search` puis
  `memory_events event_id`) ; « combien » (`memory_events count=true group_by=…`) ; une dimension de la vie
  (`memory_view dimension=…`) ; apprendre un fait (`memory_learn` avec preuve).
- La liste `tools` de chaque bloc `presentation` est produite ou contrôlée à partir des outils réellement exposés
  par le serveur MCP (leurs schémas), comme les cartes de capacités du 27/11. `walter check` signale tout écart.
- **Fait le 13/12** : D2 mémoire (`manifest/MANIFEST.md`, 2,2 k car.) = « quel outil pour quel besoin » ; D3
  (`manifest/GUIDE.md`, 10,8 k car.) = ordre de lecture, 15 recettes par type de question, chaque outil et ses
  paramètres, organisation, CLI, confidentialité. `walter check` (présentation) **bloque** si un module présente un
  outil que le serveur n'expose pas, **avertit** pour un outil présenté par aucun module (lecture statique des
  `@…tool`, `registry.presented_tools_check`, test `tests/test_presentation_tools.py`). Restent en avertissement :
  `memory_learn`, `memory_correct`, `finance_totals`, `walter_call`, `voice_call` — les déclarer dans les contrats
  exige une carte de capacité et une classe dans `security/policy.json` (aujourd'hui `unknown` pour quatre
  d'entre eux) : décision de sécurité, hors lot 1. Sauvegarde : `/user/Lucas/backups/changes/2026-12-13-doc-lot1/`.

### Lot 2 — La carte de la mémoire (index du module memory)
- Déclarer `presentation.index` pour memory, sur le modèle de skills : une commande sur le PATH
  (`walter-memory map`, paginée, avec sections), lue par `module_index("memory", section)`.
- Sections proposées : `dimensions` (arbre, nombre d'éléments, dernière mise à jour), `people` (personnes
  importantes : volume d'échanges, dernière interaction, clé de vue), `subjects` (sujets actifs g1), `projects`,
  `views` (familles de clés disponibles et profondeurs), `sources` (chaque source, dernière synchronisation,
  fraîcheur), `periods`. Sans section : un résumé d'une page.
- Calcul déterministe, sans modèle, depuis les tables et vues existantes ; rapide (cible < 2 s) ; filtré au
  plafond cloud comme les autres lectures MCP.
- Optionnel : `manifest_command` pour un résumé vivant de 5 lignes dans le D2 mémoire.
- **Fait le 13/12** : `walter-memory map` (`walter_memory/memory_map.py`), déclaré `presentation.index` du contrat
  memory. Sans section : les 10 sections et leur taille. Sections : `owner` (vues de Monsieur + vues calculées me,
  now, finances, inventaire, questions), `dimensions` (22 dimensions de base, sous-dimensions), `people` (347),
  `projects` (129, catalogue de `projection`, ouvrables en depth `state`), `organizations`, `places`, `services`,
  `episodes`, `periods` (plage et format de clé), `sources` (événements, dernier événement, état de synchro).
  Chaque entrée donne son appel `open` (vérifiés : personne, épisode, période, vue owner, projet, dimension).
  SQL seul, < 1 s par section, 50 entrées par page. Filtré au plafond cloud (vérifié : plafond strict → 1 personne
  au lieu de 347) ; **limite** : la section `projects` vient du catalogue de projets, non filtré par classe (sans
  effet au plafond actuel `local_only`). Choix du rédacteur : `subjects` et `views` remplacés par les sections par
  nature d'entité (les sujets g1 actifs sont 4 ; les familles de clés sont dans le D3) ; pas de `manifest_command`.
  Lu par la porte Dot (mission de test 96eb5c79…). Sauvegarde `/user/Lucas/backups/changes/2026-12-13-doc-lot2/`.

### Lot 3 — Un prompt système minimal (Unharnessed)
- Les instructions que le serveur renvoie au profil `external` sont **le seul texte permanent** : la définition
  D1 de Walter, une ligne D1 + chemin par module (`presentation.socle("s2")`, ~1 k tokens), comment descendre
  (`module_guide(path, D2|D3)`, `module_index(module, section)`), et une ligne sur le journal à tenir. Rien d'autre.
- Tout le reste est **lu à la demande, par pointeur** : consignes en vigueur et état (`memory_view owner|me|now`),
  catalogue de la mémoire (`module_index("memory")`), modes d'emploi (D2/D3 du module concerné).
- Mesurer aussi le poids des **descriptions d'outils** (certaines font plusieurs centaines de mots, ex.
  `memory_events`) : si elles dominent le contexte, raccourcir la description et renvoyer le détail vers
  `module_guide`, pour tous les clients ou seulement le profil `external`, selon la mesure.
- Pas d'outil de briefing tant que le banc (lot 5) ne montre pas qu'il manque quelque chose.

### Lot 4 — Ressources MCP (si le client les gère)
- Exposer les guides D1–D3, les sections d'index et les modes d'emploi comme ressources MCP
  (`walter://doc/<path>/<D>`, `walter://index/<module>/<section>`), à partir des mêmes fonctions de
  `presentation.py`. Profite à Claude Code et Codex ; Dot y accède par les outils.

### Lot 5 — Banc de comparaison
- 30 questions réelles : 20 sur la vie de Monsieur et ses proches, 10 sur ses projets.
- Trois bras : (a) le moteur Walter avec préflight ; (b) l'agent externe avec le prompt minimal + carte + accès
  direct, sans préflight ; (c) l'agent externe avec préflight. Noter aussi la taille du contexte permanent de
  chaque bras.
- Mesures : justesse et sources citées (grille par question), nombre d'appels d'outils, durée, et **coût côté
  Walter** (journal de walter-llm : préflight, modèle de décision, rerank, `memory_reflect`).
- Décision attendue : préflight par défaut ou en option pour le profil `external`. Budget de test : 2 €/24 h.

- **Test de départ fait le 13/12** (Dot, mission 9179459a…, 8 questions, 29 appels) : 8 réponses justes et sourcées,
  bons paramètres presque toujours du premier coup avec les fiches longues → lot 3 non urgent. Défauts trouvés et
  corrigés le même jour : limite SQL de 5 s de la porte héritée par les outils (parité cassée), erreur masquée en
  `upstream_rejected` (raison courte masquée transmise), `memory_view(dimension="*")` à 116 k caractères (borné par
  max_tokens), fiche `memory_events` fausse sur `people`, erreur « no view » sur un projet hors depth `state`.
  Reste : regroupements par semaine en UTC sans fuseau (6 appels de plus pour Dot).

- **13/12, accès de Dot** : Monsieur décide que Dot n'est pas limité (« avec les secrets ») : preset `dev`, tous les
  outils, comme Claude Code / Codex ; profil scellé gardé pour un futur agent. Les restrictions « à trancher » de §6
  (logs, browse, skill_read) sont donc levées pour Dot.

## 5. Contraintes

- Règles de la VM (/root/CLAUDE.md) : sauvegarde avant modification dans `/user/Lucas/backups/changes/`, pas de
  chemin de module en dur (`walter path`), interconnexion par interface déclarée, en-tête standard de
  documentation, `walter check` sans nouvelle erreur, tests (`bin/walter-core-test`, tests de Memory).
- Ne redémarrer ni `walter-engine` ni `walter-telegram` sans accord.
- Les guides sont rendus avec `{{owner.address}}` : aucune donnée de l'instance en dur dans le logiciel neutre.
- Ordre : lot 1 → lot 2 → lot 3 → lot 5 ; lot 4 quand un client en a l'usage.

## 6. Décidé par Monsieur / choix du rédacteur / à trancher

**Décidé par Monsieur** : moteur inchangé ; accès externe au même niveau ; journal complet et origine de chaque
entrée ; la documentation par niveaux de détail est la base de la carte ; on ne remplace une capacité qu'après un
test de qualité.

Principe Unharnessed : prompt système le plus concis possible, chemins et usages des outils, le reste à la
demande.

**Choix du rédacteur** (à contester) : pas d'outil de briefing au départ ; sections de la carte ; 30 questions et
trois bras ; préflight conservé en option jusqu'au banc ; mesure du poids des descriptions d'outils.

**À trancher par Monsieur** : les restrictions propres au profil `external` encore en place — `logs_search`
limité aux sessions de l'agent, `walter_browse` limité à la recherche publique, `skill_read` sans réactivation.

## 7. Laissé au constructeur

Le format exact de la sortie de `walter-memory map`, la pagination, les seuils de « personne importante » et de
« sujet actif », la grille de notation du banc, et l'emplacement des tests.
