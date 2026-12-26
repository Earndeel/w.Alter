# Walter Router : synthèse et plan (22/12/2026)

> **Pour l'agent qui exécute :** suivre les lots dans l'ordre, tâche par tâche (`- [ ]` → `- [x]`), avec la compétence
> `superpowers:executing-plans`. Chaque lot se termine par ses vérifications et un compte rendu à Monsieur.

| | |
|---|---|
| **Rôle** | état réel du Router au 22/12/2026 et travail restant, décidé avec Monsieur |
| **Propriétaire** | Walter Router ; Context et Engine pour les tâches qui portent leur nom |
| **État** | § 1 et lots 1 à 3 `active` depuis le 22/12/2026 (non commités) ; lots 4 à 6 `planned`, sans accord |
| **Ne fait pas** | remplacer les références (README, TIERS.md, DATA.md), mises à jour à la fin de chaque lot |

**But (Monsieur) :** la meilleure intelligence au meilleur prix. Chaque abonnement sert au maximum ; chaque palier a son
utilité ; le modèle qui travaille peut monter de palier ou confier une partie à un modèle plus léger, plus fort ou
spécialisé ; le tableau des modèles s'appuie sur l'usage réel.

**Principe :** le Router choisit et connaît les modèles, Context prépare l'envoi, la passerelle (`llm/`) l'exécute, le
moteur (`core/engine`) conduit le travail. Un module n'en lit un autre que par une commande, le bus ou HTTP.

## 1. Ce qui est fait

| Sujet | Résultat |
|---|---|
| Opus 5.6 et Sonnet 5.6 | intégrés ; quota mesuré sur l'abonnement, niveau par niveau (`models.quota_runs`) |
| Rendement | `walter-router yield` : intelligence AA et tâches par mois pour chaque modèle × réflexion |
| Paliers en service | L1 Sonnet 5.6 low · L2 Opus 5.6 low · L3 Opus 5.6 high, un secours par abonnement, OpenRouter en dernier |
| Spécialistes | servis par les abonnements ; `coding` seulement pour une mission L3 |
| Offres et resets | `promotions.json`, rappel Telegram ; usage Claude compté moitié jusqu'au 04/01/2027 00:00 UTC |
| Banc privé | `benchmark/` (`ladder`), seulement là où Artificial Analysis ne note pas |
| Conseil d'abonnements | `plan-advice` : jamais « ajouter » avant 14 jours sur les paliers actuels |

## 2. Ce qui manquait (constaté le 22/12, avant les lots 1 à 3)

| Constat | Preuve |
|---|---|
| Le niveau de réflexion n'est pas dans le journal des appels | champ absent de `walter-llm.jsonl` et de `models.exec_log` |
| Aucun bilan par travail (sous-agents compris) ni de sa réussite | `turn.ended` porte `run_id` et `outcome`, le Router ne les lit pas ; `models.feedback` est vide |
| Le nouveau tableau n'a presque pas servi | depuis le 08/12 : Astra 6.3 18 appels, Sonnet 5.6 14, Opus 5.6 13 |
| Les règles de cache se contredisent | ChatGPT : 900 s et relecture 0,10 dans Context, 480 s et 0,15 dans `serve/allocation.py` ; Gemini : cache à 0,25 contre aucun cache |
| Context ne sait pas qui répond | le moteur lui annonce `walter/auto` ; le profil `walter/*` ignore l'écriture à 1,25 de Claude |
| Le tri vise trop bas | 25 demandes faites sur Opus choisi à la main avaient un avis : 22 en L1, dont une de 71 actions |
| Aucune montée en cours de travail | un plan par message, le même palier jusqu'à la fin |
| Un sous-agent est toujours baissé d'un cran | `SUBTASK_TIER` ; `subagent` n'a pas de paramètre de palier |

## 3. Plan

### Contraintes communes

- Sauvegarde avant modification dans `/user/Lucas/backups/changes/<date>-<lot>/`, un sous-dossier neuf par reprise.
- Pas de commit sans demande de Monsieur : le dépôt contient des changements d'autres sessions.
- Aucun modèle écrit en dur dans un module ; aucun secret ni texte de conversation dans les mesures, seulement des comptes.
- Tests payants : 2 € par 24 h au plus. Ne pas refaire ce qu'Artificial Analysis mesure déjà.
- Ne pas redémarrer `walter-llm` si une unité `walter-memory-initial-*` tourne, ni `walter-engine` pendant un tour actif.
- Un changement du tableau, l'ajout ou l'arrêt d'un abonnement : proposition, puis décision de Monsieur.

### Lot 1. Mesurer l'usage réel

**Tâche 1.1 : réflexion et travail racine sur chaque appel**
Fichiers : `store/migrations/054_exec_effort.sql` ; `llm/gateway.py` (`base`, `log`) ; `cli.py` `log-exec` et son
insertion ; `core/engine/walter_engine/llm.py` et `engine.py:_call_model` ; tests `test_gateway_telemetry.py` et
`core/engine/tests/test_native_engine.py`.
Produit : colonnes `exec_log.reasoning text` et `exec_log.root_run_id text` ; en-tête `X-Walter-Root-Run-Id`.

- [x] Tests : une route `{"reasoning": "low"}` donne `reasoning == "low"` au journal et dans la ligne `log-exec`, en appel simple, en flux et en échec ; un sous-agent envoie l'identifiant du travail de sa racine ; sans l'en-tête, `root_run_id` vaut `run_id`.
- [x] Migration, puis code. Les anciennes lignes restent à `null` : ne jamais deviner leur réflexion.
- [ ] Contrôle réel : un `walter_run` par palier, et la réflexion servie se retrouve en base. (22/12 : un seul travail réel retrouvé, sur `coding` ; la porte refuse un palier imposé hors conversation de Monsieur.)

**Tâche 1.2 : le résultat du travail**
Fichiers : `store/migrations/055_work_results.sql` ; `plan/work.py` ; abonnement au bus ; `tests/test_work.py`.
Produit : `models.work_results(root_run_id primary key, ended_at, level_first, level_last, raises, subagents, steps,
tool_errors, outcome, redone, corrected)` et `work.record(conn, event: dict) -> bool`.

- [x] Le moteur ajoute à `turn.ended` : `root_run_id`, `level_first`, `level_last`, `raises`, `subagents`, `steps`, `tool_errors`, `channel`.
- [x] `redone` vient de `turn/superseded` (réponse régénérée). `corrected` vient de l’acte `correct` que Context donne au message suivant, sinon `null`.
- [x] Réussi = `outcome` terminé, `redone` faux, `corrected` pas vrai, et aucune montée. « Inconnu » reste une valeur à part, jamais comptée comme un succès.
- [x] Tests : événement reçu deux fois = une ligne ; tour annulé par Monsieur = ni succès ni échec ; canal `test` exclu du bilan.

**Tâche 1.3 : le bilan**
Fichiers : `analysis/real_usage.py` ; `cli.py` (`usage`) ; `tests/test_real_usage.py`.
Produit : `real_usage.table(conn, days: int = 30) -> list[dict]` (modèle, réflexion, abonnement, palier, travaux, part
réussie, part inconnue, quota par travail réussi, cache, durée) et `walter-router usage [--days N] [--json]`.

- [x] Quota d'un travail = somme de ses appels, sous-agents compris, avec les poids de `plan/measure.py`. Un modèle sans quota mesuré affiche « non mesuré ».
- [x] Moins de 20 travaux terminés : `enough: false`, affiché « trop peu ».
- [x] Test : un travail Opus + deux sous-agents Astra donne une seule ligne de travail et trois coûts additionnés.

**Fini quand :** un travail réel avec sous-agent apparaît avec sa réflexion, son quota total et son résultat. *(22/12 : vu sans sous-agent ; avec sous-agent, tests seulement.)*

### Lot 2. Fiches des modèles, lues par Context

**Tâche 2.1 : la fiche**
Fichiers : `config/model_cards.json` ; `serve/cards.py` (bibliothèque standard seule) ; `cli.py` (`card`) ; `tests/test_cards.py`.
Produit : `cards.card(model: str, provider: str, account: str | None = None) -> dict` et `walter-router card
(<modèle>@<fournisseur> | --poste general/L2) --json`.
Forme : `{model_id, provider, kind, cache: {mode, ttl_s, min_tokens, read_factor, write_factor}, context: {effective,
hard}, reasoning: [...], media: {...}, facts: {<champ>: {source, at, status}}}` ; `status` = `documented`, `measured`,
`assumed` ou `conflict`.

- [x] Ordre de recherche : modèle@fournisseur, puis fournisseur, puis famille, puis défaut prudent (aucun cache).
- [x] Distinguer le prix API du poids dans le quota de l'abonnement : `read_factor` et `quota_read_factor` sont deux champs. C'est une cause possible des écarts du § 2, à établir.
- [x] Reprendre chaque valeur dans la documentation officielle du fournisseur, lien et date à l'appui. Un fait non trouvé reste `assumed`.
- [x] Image, vidéo, voix, musique, 3D : la fiche assemble `media_models.json`, `kie_media_schemas.json` et `models.model_details`, sans les recopier.
- [x] Tests : modèle inconnu = défaut prudent sans erreur ; même modèle chez deux fournisseurs = deux fiches ; une vidéo rend durées, formats et style de demande.

**Tâche 2.2 : une seule source dans le Router**
Fichiers : `serve/allocation.py` (`provider_cache_spec` lit la fiche, `PROVIDER_CACHE_SPECS` disparaît) ; `tests/test_global_allocation.py`.

- [x] Test : à valeurs identiques, `order_routes` rend le même ordre qu'avant. Fiche illisible = défaut prudent, jamais une panne de la passerelle.

**Tâche 2.3 : Context lit la fiche**
Fichiers : `context/walter_context/config.py` (`Config.profile`) ; `compress/window.py`, `compress/live.py` ;
`core/engine/walter_engine/engine.py` (`_window`, `_live_observe`) ; tests `test_window.py`, `test_live_observe.py`.
Contrat : le moteur envoie `poste` (`general/L2`) et `route` (la dernière qui a répondu) ; Context appelle
`walter-router card`, gardé `router_ttl_s` (600 s). Les `[[model]]` de `walter-context.toml` restent le secours.

- [x] Test : palier inchangé et cache encore chaud = la fiche de `route` ; palier changé = celle de `poste`, cache froid.
- [x] Test : Router absent ou lent (> 2 s) = profil actuel, même décision qu'aujourd'hui.
- [x] Rejouer les fenêtres récentes avec `context/bench/replay.py` avant activation : moins de jetons facturés, aucune consigne ni réponse récente perdue.

**Tâche 2.4 : la fiche se corrige**

- [x] `real_usage` compare cache attendu et cache lu par modèle × fournisseur sur les conversations d'au moins 3 appels. Écart de plus de 20 points : fait en `conflict`, signalé au gardien (`cache_drop` existe). Aucune correction silencieuse.
- [x] Expliquer les 0 % de cache des appels Codex de Memory (681 appels depuis le 18/12) : demandes indépendantes, ou texte stable mal placé.

**Fini quand :** les règles de cache ne sont plus qu'à un endroit et Context cite la fiche utilisée dans sa décision.

### Lot 3. L'escalier par prix (à appliquer avant le 04/01/2027)

| Palier | Au moins | Modèle | AA | Tâches/mois | Secours |
|---|---|---|---|---|---|
| L1 | 1 000 | Astra 6.3 low | 39 | 1 270 | Sonnet 5.6 low, Neon low |
| L2 | 500 | Sonnet 5.6 medium | 49 | 656 | Astra 6.3 medium, Neon medium |
| L3 | 250 | Opus 5.6 high | 61 | 272 | Astra 6.3 high, Neon high |

Jusqu'au 04/01/2027 00:00 UTC, L1 = Sonnet 5.6 low (≈ 1 750 tâches équivalentes, 46 AA), secours Astra low puis Neon low.

**Tâche 3.1 : palier daté.** `analysis/knowledge.py` : `levels.general.Lx.next = {"at", "pin", "provider", "fallbacks",
"description"}`, appliqué à la lecture dès `at`, sans minuterie.
- [x] Tests : une seconde avant et à l'instant exact ; date illisible = niveau actuel + alerte ; le gardien et le cycle ne reviennent pas en arrière.

**Tâche 3.2 : la règle.** `analysis/tiers.py` : `price_steps(points: list[dict], floors={"L1": 1000, "L2": 500, "L3":
250}) -> dict` = le meilleur score AA au-dessus du nombre de tâches, à égalité le plus de tâches. Elle propose seulement.
- [x] Test : les points du 22/12 rendent exactement le tableau ci-dessus ; un modèle non mesuré n'est jamais retenu.

**Tâche 3.3 : mise en service.** `knowledge.json` de l'instance, dossiers rafraîchis avant l'épinglage, puis un appel réel par palier.

**Tâche 3.4 : code.** Comparer Opus 5.6 high, Opus 5.5 et Astra 6.3 sur les classements de code déjà suivis, puis
proposer. Les cadenas `coding` et frontend ne changent que sur réponse de Monsieur.

### Lot 4. Le tri et la montée automatique

**Tâche 4.1 : le tri.** `manifest/decisions.json` (signal `tier`) et sa copie de secours dans le preflight.
L1 = vérification, question simple, petite modification. L2 = travail en plusieurs étapes. L3 = difficile ou à fort enjeu.
- [x] Banc : reprendre `tier_bench.py` (25 cas du 10/12) et y ajouter les demandes récentes, avec leur nombre réel d'actions. Étiquettes posées par le Builder, notées comme telles.
- [x] Accepté si aucun ancien cas ne recule et si aucune demande de plus de 20 actions ne reste en L1.

**Tâche 4.2 : la montée.** `core/engine/walter_engine/raise_level.py` : `next_level(level, stats, asked) -> str | None` ;
appel entre deux étapes de `_steps` ; `_model_for` sert alors `general/<palier>` ; événement `model/raised` au journal.
- [x] Déclencheurs de départ, à recaler avec le lot 1 : 3 erreurs d'outil de suite ; plus de 15 étapes en L1 ou 40 en L2 ; le modèle le demande (outil `raise_level`, avec sa raison).
- [x] Un cran à la fois, jamais de baisse pendant le tour, rien n'est refait. Le tour suivant repart du tri.
- [x] Un modèle ou un palier choisi par Monsieur n'est jamais changé.
- [x] Coût pris en compte : contexte à relire × `write_factor` de la fiche. Pour un point isolé, le modèle est invité à consulter un sous-agent plus fort.
- [x] Tests : chaque déclencheur ; L3 reste L3 ; erreurs dues à un service en panne = pas de montée ; redémarrage du moteur = palier gardé.

### Lot 5. La délégation libre

Fichiers : `core/engine/walter_engine/tools/agents.py`, `engine.py` (`spawn_child`, `_model_for`), `context/.../preflight/__main__.py` ; test `test_subagent_level.py`.
Contrat : `subagent(level="L1"|"L2"|"L3", model=<spécialité>)` ; le palier demandé est servi tel quel, au-dessus ou
au-dessous du parent. Sans `level`, le jugement actuel et `SUBTASK_TIER` restent.

- [x] Tests : parent L1 → enfant L3 ; parent L3 → trois enfants L1 en parallèle ; `medical` + `L3` ; `coding` sans palier attend toujours L3 ; un enfant n'a jamais plus de droits que son parent.
- [x] La description de l'outil dit quand déléguer : partie indépendante et de plusieurs étapes, ou point difficile. Une ou deux actions : le faire soi-même. Le parent vérifie le résultat.
- [x] Le début stable du contexte des sous-agents est identique entre frères, pour partager le cache quand la fiche le permet.
- [x] Essai réel : une demande avec trois vérifications indépendantes et un point difficile, quota comparé au même travail sans délégation.

### Lot 6. Le tableau vivant

Fichiers : `analysis/plan_advice.py`, `analysis/real_usage.py`, page Modèles du Portal.

- [ ] Le cycle compare chaque palier à ses candidats : AA pour l'intelligence, usage réel pour le quota, la réussite et le cache.
- [ ] Proposition seulement avec au moins 20 travaux comparables pour le modèle en place ; un candidat jamais servi garde ses chiffres AA et son quota mesuré, présentés comme tels.
- [ ] Carte Telegram : ancien et nouveau modèle, trois faits, le gain, ce que fait chaque bouton. Un refus n'est pas reproposé sans fait nouveau.
- [ ] Alertes sur les paliers : part des demandes, taux de montée, quota. Beaucoup de montées depuis L1 = tri trop bas.
- [ ] À chaque échéance d'abonnement : garder, ajouter ou arrêter, preuves à l'appui.

## 3 bis. Compte rendu des lots 1 à 3 (22/12/2026)

- **Service** : L1 Sonnet 5.6 low, puis Astra 6.3 low le 04/01/2027 00:00 UTC ; L2 Sonnet 5.6 medium ; L3 Opus 5.6 high.
- **Non prouvé en réel** : le rattachement d'un sous-agent à son travail racine (tests seulement ; la délégation est refusée
  à la porte `walter_run`). Un seul travail au bilan : il faut 20 travaux par ligne pour conclure.
- **Écart Mémoire / ChatGPT** : 0 % de cache sur ses extractions, car ChatGPT refuse les marques de cache et ne partage pas un
  début commun suivi de textes différents. Le même texte suivi d'un petit échange fixe est relu à 99 %. Pas appliqué à
  Mémoire : décision de Monsieur.
- **Coûts fictifs** : la passerelle donnait un prix en dollars aux appels d'abonnement Claude (26 $ en décembre), ce qui a rempli
  le budget de 30 $ de Mémoire et l'a arrêtée le 22/12 à 07:30 UTC. Corrigé dans la passerelle (`_priced`). Les lignes déjà
  écrites comptent encore : le correctif côté Mémoire attend Monsieur (gardien, 08:58 UTC).
- **Journal trompeur, non corrigé** : l'événement `selection` montre l'ordre d'avant `allocation.order_routes` ; `chosen` se lit
  dans l'ordre d'après. Les gardiens ont Astra en L2 parce que Claude est réservé à Monsieur et au moteur (`gateway.json`, `reserved`).

## 3 ter. Compte rendu du lot 4 (23/12/2026, Monsieur : « Lance le lot 4 »)

- **Tri en service.** Question du signal `tier` réécrite (Router et copie du preflight ; un test compare les deux). Mesuré sur la
  question seule, avec 25 anciens cas et 42 vraies demandes (étiquettes du Builder) :

  | Question | Anciens cas | Vraies demandes |
  |---|---|---|
  | avant | 22/25 | 35/42 |
  | en service | 22/25 | 41/42 |

  Par le vrai chemin du preflight : 23/25, 40/42 et 12/12 demandes jamais vues. Aucun ancien cas ne recule : le seul écart nouveau
  nomme « L3 », et `named_tier` le règle sans modèle.
- **Critère non tenu à 100 %** : des 6 demandes de plus de 20 actions, une reste en L1 par le vrai chemin (46 étapes, des
  précisions données pour un formulaire), alors que la question seule la met en L2. La montée la rattrape à la 17e étape.
- **Montée en service** (`core/engine/walter_engine/raise_level.py`, réglages `[dsh.budget.raise]`). Précisions sur le plan :
  - Le plafond d'étapes de L2 (36) tombe avant le seuil de 40 : au plafond, le tour monte au lieu d'être coupé et reçoit les
    plafonds du nouveau palier. Le plafond de temps, lui, fait toujours conclure.
  - Contexte lourd (relecture > 150 000 jetons pondérés) : le seuil de 15 étapes attend le plafond, et le modèle est invité une
    fois à confier le point isolé à un sous-agent plus fort.
  - Un sous-agent monte depuis le palier qui le sert vraiment (Context le demande un cran sous son jugement).
  - Ne montent pas : un poste nommé, un module ou un gardien, un palier ou un modèle choisi par Monsieur.
  - Un tour de réveil et une reprise après redémarrage gardent le palier atteint.
- **Prouvé en réel** (compte de test) : montée demandée par le modèle ; montée après 3 erreurs ; question suivante revenue en L1 ;
  `models.work_results` reçoit `level_first`, `level_last`, `raises`. **Par tests seulement** : seuils d'étapes, montée jusqu'à L3,
  sous-agents, redémarrage.
- **Défaut trouvé en réel et corrigé** : une cellule Python en erreur était notée comme réussie (77 en 30 jours). Le noyau dit
  désormais lui-même comment elle a fini (`tools/python.py`).
- **À recaler** avec `walter-router usage` : les seuils, et la part de travaux montés.

## 3 quater. Compte rendu du lot 5 (23/12/2026, Monsieur : « oui fait »)

- **En service** : `subagent(level="L1|L2|L3", model=<spécialité>)`. Le palier demandé est servi tel quel ; il est gardé dans l'en-tête
  de la session du sous-agent et survit à un redémarrage. Sans `level`, rien ne change. Une spécialité n'a qu'un modèle : demandée en
  L1 (ou `coding` en L2), la mission va au palier général. `preflight/__main__.py` n'a pas eu besoin de changer.
- **Cache entre frères** : lancés ensemble sur un même modèle, ils attendent le premier mot du premier (20 s au plus), si la fiche dit que
  le début se partage. En réel : 21 700 unités écrites par le premier, 1 700 et 400 par les deux suivants.
- **Même travail, même palier de départ (L3), un essai de chaque** (équivalent abonnement, 0 € payé) :

| | Coût | Durée |
|---|---|---|
| Seul | 0,48 $ | 49 s |
| Délégué (trois L1 et un L3) | 0,97 $ | 104 s |

  Les deux réponses se valent. Pour des lectures courtes, déléguer coûte donc deux fois plus. Laissé libre, Walter n'a pas délégué.
  La consigne de l'outil le dit désormais : longue partie indépendante (une dizaine d'étapes), ou point au-dessus de son palier.
  **Non mesuré** : le gain sur un long travail.
- **Défauts trouvés en réel et corrigés, test en échec d'abord** :
  - montée inutile au plafond d'étapes du palier général, et « repasse en auto » qui bloquait la montée du message (lot 4) ;
  - un tour arrêté repartait seul, relancé par la fin de son propre sous-agent (`Engine.interrupt`) ;
  - trois préparations de contexte ou plus à la même seconde étaient toutes dégradées (diagnostic du gardien de Context) : le travail de
    fond prépare désormais son contexte un par un, un message de Monsieur n'attend jamais (`Engine._machine_intake`).
- **À surveiller** : beaucoup de sous-agents lancés ensemble démarrent l'un après l'autre (quelques secondes chacun). La lenteur de fond
  relevée par le gardien (mémoire d'échange pleine, 8 connexions PostgreSQL pour Memory, coût écrit avant la réponse) n'est pas traitée.

## 4. À surveiller (chaque ligne a son test dans le lot indiqué)

1. Un abonnement épuisé en plein travail : le secours du même palier répond, sans compter comme une montée (lot 4).
2. Une panne de fournisseur lue comme une faiblesse du modèle : les appels sans réponse sortent du taux de réussite (lot 1).
3. Une fiche fausse : jamais une panne, au pire un cache moins bien exploité (lot 2).
4. Un sous-agent plus fort qui redélègue : profondeur maximale 3, déjà en place, à vérifier avec le palier demandé (lot 5).
5. Le changement du 04/01 pendant une conversation : le tour en cours garde son modèle (lot 3).

## 5. Décisions de Monsieur

| Question | Proposé |
|---|---|
| Tableau du lot 3, dont L2 | Sonnet 5.6 medium (autre choix : Opus 5.6 low) |
| Modèle de code | à décider avec la comparaison de la tâche 3.4 |
| Frontend | cadenas actuel sur Opus 5.5 ; Astra 6.3 est mieux classé |
| Retour du Portal en « auto » | après le lot 4 |
