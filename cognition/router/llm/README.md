# Walter LLM

| | |
|---|---|
| **Rôle** | Passerelle de modèles compatible OpenAI sur loopback (127.0.0.1:8894) pour les consommateurs autorisés : transporte les messages et outils de l'appelant vers le poste choisi par le Router. |
| **Propriétaire** | Walter Router (module `llm`, `/walter/cognition/router/llm`). |
| **État** | **active** (constat du 09/11/2026) : service `walter-llm`. |
| **Ne fait pas** | Choisir le modèle (Router) ; garder les clés fournisseur (Secrets) ; créer une autre boucle d'agent. |
| **Contrats** | [contracts/llm.json](contracts/llm.json) ; API `/v1` compatible OpenAI, `model` = un poste du Router, jeton local révocable par consommateur. |

Gateway de modèles des consommateurs autorisés, compatible OpenAI sur loopback. Le Router possède les choix et
leurs routes ; Secrets fournit les accès fournisseur ; chaque consommateur détient un jeton local révocable.
Le gateway transporte les messages et outils de l'appelant. Il ne crée pas une autre boucle d'agent.

## Interfaces et dépendances

- HTTP `/v1/chat/completions`, `/v1/models` ; `/health` ne certifie aucun fournisseur ; il dit `warm` (décisions prêtes, temps de lecture de chaque clé, jamais leur valeur).
- HTTP `/v1/decisions` et `/v1/rerank` (SOCLE A6, 2026-11-11 ; code `structured.py`) : décisions typées sur la chaîne
  de décision du Router (`walter-router decision-chain`, en cache comme les routes), `samples` > 1 = appels parallèles
  moyennés (`structured.merge_answers`, seule implémentation) ; rerank sur le poste `rerank` du Router. Un `model`
  demandé doit être proposé par le Router (sinon 400). Adaptateurs : API Decisions d'OpenRouter, Workers AI de
  Cloudflare (Clef ; `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_AI_TOKEN` lues sous le lecteur `llm`), rerank OpenRouter.
  Chaque appel physique va dans `models.exec_log` (tâche `decision` / `rerank`, run de l'appelant par
  `X-Walter-Run-Id`). Échec de toute la chaîne = 502 (503 si le Router ne répond pas) avec la liste des tentatives
  (fournisseur/modèle + raison courte), jamais de repli codé en dur. `paid_floor_usd` (corps) ou l'en-tête
  `X-Walter-Paid-Floor-USD` (chat) : une route OpenRouter payante est sautée quand le crédit est sous ce plancher.
  `GET /v1/balance` : crédit OpenRouter restant (cache 5 min), pour la santé de Memory.
  `samples` > 1 : appels parallèles du même modèle, moyennés ; dès qu'une majorité a répondu, les retardataires ont
  `straggler_s` (0,4 s par défaut, `null` = tous attendus) puis sont écartés (`skipped: straggler`, la moyenne est
  faite des présents) — un échantillon lent ne retient plus la décision d'un message (13/11/2026).
  Une route qui ne peut pas répondre pour une raison qui lui est propre — modèle disparu chez le fournisseur
  (HTTP 404 / 410), pas d'autorisation ou de clé — est **mise de côté dix minutes** (`skipped: route_unavailable`,
  avec sa raison dans `attempts`) au lieu d'être redemandée à chaque décision ; un échec passager (délai, 5xx,
  crédit) ne met jamais une route de côté (13/11/2026 : crédit vide, chaque décision perdait 4,4 s sur deux routes mortes).
- `walter-llm call` : une route exacte, JSON sur stdin/stdout, sans repli de modèle implicite.
- HTTP `/v1/web/converse` (2026-11-08) : services web conversationnels. Règle déterministe de la table
  `web_services` (config, relue à chaud : service → recette Browse hôte/capacité, session moteur, site de connexion,
  `enabled`) ; exécution par le client public de Browse (`walter_browse.converse`, dans ce processus, sans
  sous-processus) ; réponse rendue telle quelle avec ses métadonnées (statut, mode `replay|discovery|repair|log`,
  version de recette, conversation, `request_id`, temps `external_ms` / `walter_ms` / `router_ms`). Un service
  désactivé est refusé (403) avant toute action navigateur. Journal : `kind=web`, `provider=web:<service>`, jamais le
  message ni la réponse. Jeton d'agent `hermes` (commande Telegram `/gpt` du plugin Router). Champs facultatifs :
  `model` (absent = modèle déjà choisi dans le service, rien n'est cliqué), `files: [{name, data}]` (base64, 10 au
  plus, 50 Mo chacun, écrits dans un dossier temporaire supprimé après l'appel) ; fichiers produits rendus en base64
  dans `files` (budget 100 Mo). Le journal garde seulement `model_choice`, `files_in`, `files_out`.
  `walter-llm web` (JSON sur stdin) fait le même échange dans le processus, pour les appelants locaux (`walter-router
  web`, outil `walter_web`) ; sans `service`, le seul service activé est pris (sinon 400 avec la liste).
- Router et Secrets requis ; Memory optionnel pour retrouver le run ouvert d'une session DSH via sa CLI publique.
- Configuration et état personnels dans l'instance ; aucune clé fournisseur dans une requête du modèle.

## Sessions vocales temps réel (Walter Realtime v1, 2026-11-29)

`ws://127.0.0.1:8894/v1/realtime?task=speech_to_speech` (`realtime.py`, contrat `contracts/realtime.v1.json`) : une
session parole ↔ parole en continu pour une porte vocale (aujourd'hui `core/interfaces/voice`, appels Telegram). Le
modèle et la route sont ceux du poste `speech_to_speech` de Router (épinglé `gemini-3-8-live` le 29/11) ; la porte ne
nomme jamais de modèle ni de fournisseur et n'a pas de clé (jeton d'agent `walter-voice`). Adaptateur actuel : Gemini
Live API ; un choix de Router qu'aucun adaptateur ne parle passe à la route suivante déclarée, sinon `no_realtime_route`
(fatal) — jamais de bascule silencieuse vers STT → LLM → TTS. Les fermetures amont (~10 min chez Gemini) sont reprises
avec le jeton de reprise du fournisseur. Journal sans contenu : une ligne `models.exec_log` par session.

**Dictée par ChatGPT (Monsieur, 14/12/2026 : « directement connecté à ChatGPT », pas Gemini).** Règle de l'instance
`web_services.chatgpt.dictation = true` (`@instance/config/llm/gateway.json`) : le poste `stt_live` (dictée du Portal,
`/stt/live` du moteur) passe par la transcription de ChatGPT dans le compte de Monsieur (`web_dictation_rule` /
`realtime_pick`, fournisseur `chatgpt-web`, adaptateur `WebDictation`), sans route Router derrière ; retirer la clé rend
le poste au Router. La page chatgpt.com n'a pas de flux en direct (sondé le 14/12 : elle enregistre tout puis envoie une
fois à `/backend-api/transcribe`). L'adaptateur découpe donc la voix aux pauses (VAD d'énergie sur le PCM 16 kHz, pause
600 ms, coupe forcée à 25 s), encode chaque phrase en WebM/Opus (ffmpeg) et la fait transcrire par Browse
(`walter_browse.converse.transcribe`, onglet léger connecté) dès qu'elle finit : finals dans l'ordre parlé, et pendant
une phrase un aperçu toutes les 2 s. Après `audio.end`, le reste part en aperçus puis en UN seul final (le Portal se
pose sur le premier final après `audio.end`). Mesuré le 14/12 : ~1,3 s par phrase, final 0,7–1,2 s après la fin de la
parole ; rien n'est envoyé sans voix. ChatGPT garde l'audio 30 jours dans le compte (`asset_ttl`). Le filet du Portal
(enregistrement entier → `POST /stt`, poste `stt`) reste celui du Router. Retour arrière :
`/user/Lucas/backups/changes/2026-12-14-dictee-chatgpt/`.

## Abonnement Google AI Pro : transport OAuth (16/12/2026)

La route `antigravity` sert les modèles Gemini par la connexion de la CLI officielle (grant `antigravity-subscription`)
et un pont local au protocole Gemini (`antigravity_oauth.py`) : outils, images, JSON, streaming ; quota épuisé = 503,
route suivante sans attente. Réglage `antigravity_subscription.transport = "oauth"`, sinon la CLI texte seul.
Détails et retour arrière : `../docs/ANTIGRAVITY-SUBSCRIPTION.md`.

## Cache des prompts : un payload, deux protocoles (24/11/2026)

Les appelants rangent leur payload du plus stable au moins stable (outils, texte système commun, lignes de la
session, historique, contexte du tour) et peuvent marquer la fin d'une partie stable par `cache_control` sur une partie
de contenu (convention OpenAI-compatible de LiteLLM et OpenRouter). `cache_layout()`, appelé par `provider_completion`
pour tout appel fournisseur, adapte ensuite la mise en page au protocole de la route :
- **Claude** (`anthropic_protocol` : abonnement, Kie /claude, OpenRouter `anthropic/*`) : cache seulement jusqu'aux
  marqueurs (4 au plus). Le marqueur système de l'appelant est gardé (sinon un sur le texte système) ; un marqueur sur
  le dernier message seulement pour une conversation (plusieurs messages ou des outils), jamais sur un appel ponctuel.
  Dès que l'appelant a marqué quelque chose, LiteLLM retire tous les points d'injection configurés : le marqueur du
  dernier message est donc écrit par la passerelle elle-même, sur une copie (18/12 ; du 24/11 au 18/12 il manquait, et
  chaque étape d'une conversation Claude repayait tout). Le gardien du Router surveille la relecture (`cache_drop`).
- **Protocoles OpenAI** (Codex, Kie GPT, autres) : cache automatique de tout début répété ; marqueurs retirés, blocs
  système recollés avec une ligne vide en l'exact texte d'avant.
- Codex : texte système en 1er message `developer` et clé `prompt_cache_key` = session hachée (`codex_prompt_cache`).
- Codex : champ `instructions` vide (`codex_prompt_cache.base_instructions = "empty"`, 25/11 ; S2 validé définitivement
  par Monsieur le 26/11) au lieu du texte Codex CLI de LiteLLM (~1 600 jetons) ; la clé de cache ne hache que la partie
  marquée commune (socle), pas les lignes propres à la session. Retour arrière : `"litellm"` puis redémarrer walter-llm.
Interrupteur `cache_layout.enabled` dans `gateway.json` ; décisions dans `DECISIONS.md` (2026-11-24).

## Corrélation et coût

Les headers locaux `X-Walter-Run-Id` et `X-Walter-Task-Id` sont des UUID de corrélation par requête. Ils ne donnent
aucune permission et ne sont jamais transmis aux fournisseurs. Une valeur invalide est refusée sans être affichée.

DSH transmet déjà sa session native à pi-ai. Sur sa seule route locale Walter, les options publiques
`cacheRetention: long` et `compat.supportsLongCacheRetention: true` transportent cette identité dans
`prompt_cache_key`. Le gateway la consomme comme `dsh/vm/<session>` et appelle
`walter-memory runs find --session <session> --open-only`. L'identifiant de session n'est jamais traité comme un
identifiant de run. La résolution est locale à la requête ; pas de dernière session globale ni de modification
des requêtes immuables du harness. `prompt_cache_key` et `prompt_cache_retention` sont retirés avant le fournisseur :
cette convention locale ne promet aucune rétention de cache de 24 heures en amont.

Dès qu'un identifiant de run ou une session DSH est fourni, le gateway exige un run ouvert résolu par la CLI
Memory. Pour un run explicite : `walter-memory runs find <run_id> --open-only`. Une résolution absente, ambiguë,
fermée ou indisponible bloque cet appel ; les identifiants explicite/session contradictoires sont refusés. Seule
la classe `cloud_allowed` est acceptée : `local_only`, `redacted_cloud` et une classe inconnue sont refusées, car ce
gateway n'a pas d'étape de pseudonymisation. Un identifiant de tâche seul exige aussi un run résolu.

Les appels historiques sans aucun identifiant restent possibles et non attribués ; cette compatibilité ne prouve
pas leur conformité aux politiques Memory. Les headers sont de la corrélation, pas une permission. Un contrôle
du contexte identifiable ne transforme pas le gateway en moteur complet de politique des données. Le hook DSH
annonce seulement `configured:true, applied:false` ; seule une observation de transport doit établir la route
réellement appliquée.

Chaque requête possède sa corrélation propre, même quand les réponses se terminent dans un autre ordre. Le writer
Router n'utilise `WALTER_RUN_ID`/`WALTER_TASK_ID` que si la clé correspondante est absente de l'entrée. Un `null`
explicite reste inconnu et ne peut hériter du run d'un autre appel.

Le JSON de télémétrie et `models.exec_log` conservent les UUID, les tokens mesurés, le coût quand disponible et
`cost_status` : `reported` (usage fournisseur), `estimated` (calcul du transport), `legacy` (ancienne valeur sans
provenance), `unknown` (absent). Un zéro explicitement fourni dans l'usage fournisseur est conservé. Un zéro
caché dans les métadonnées LiteLLM reste inconnu : la bibliothèque peut le synthétiser sans prix disponible.
Un coût caché strictement positif est une estimation, pas une facture. En streaming, le dernier usage reçu est
conservé ; une interruption sans usage reste inconnue. Ces valeurs portent sur les tentatives enregistrées et ne
prouvent pas l'exhaustivité de la facturation. Aucun prompt ni réponse n'entre dans cette télémétrie.

Un stream ne devient réussi qu'à l'épuisement normal de son itérateur fournisseur. Annulation, fermeture anticipée
et erreur pendant le flux restent des échecs ; aucun repli fournisseur ne rejoue une réponse déjà commencée.
La fermeture est bornée à cinq secondes et la journalisation se fait aussi quand elle échoue. Les diagnostics de
la télémétrie conservent des types d'erreur, jamais les messages bruts des exceptions fournisseur.

## Abonnement d'abord, essais plafonnés (2026-10-30)

- Un abonnement qui a encore du quota (Claude Pro, Codex) passe toujours avant toute route payante, même après des
  échecs récents (`serve/execution.py`). Un refus « rate limit » d'un abonnement est attendu puis réessayé
  (`RATE_LIMIT_WAITS`, 4 puis 12 s) avant tout repli payant ; il est journalisé `skipped='rate_limit'` et ne rend pas
  l'abonnement « non fiable ».
- Les runs ouverts par `walter-scenario` (donc aussi `walter-lab`) sont du canal `test` (`WALTER_RUN_CHANNEL`).
  **Sont aussi des essais les runs demandés par un compte de test du moteur** (`test_budget.accounts`, `e2e` : les
  scénarios `core/scenarios/` passent par les vraies portes, sur le chemin du propriétaire, canal `owner`) et les
  sous-agents de ces runs : la passerelle le lit dans la conversation de porte du run (`engine_session` rendu par
  `walter-memory runs find`) et note le canal `test` au journal (13/11/2026 : ces passes échappaient au plafond).
  Leur dépense chez les fournisseurs payants (Kie, OpenRouter, Arnict, Venice) est plafonnée à `test_budget.paid_limit_eur`
  (2 €) sur 24 h glissantes ; au-delà, chaque route payante leur est refusée (`skipped='test_budget'`) et le propriétaire
  reçoit un message Telegram par fenêtre. Lui seul valide un montant de plus :
  `walter-llm test-budget approve <EUR> [note]` (valable 24 h) ; `walter-llm test-budget` = état.
  Journal : `@instance/state/llm/test-spend.jsonl` (coût fournisseur, sinon estimé depuis l'usage ou la taille).
- **Réserve de production (26/11/2026, Monsieur : « les tests ne doivent pas épuiser les quotas ou crédits nécessaires
  à Walter en production »).** La production va jusqu'à la vraie limite de chaque abonnement et jusqu'au dernier cent
  d'OpenRouter ; les essais s'arrêtent avant. Un appel du canal `test` (run de test, ou en-tête
  `X-Walter-Channel: test`, que `walter_memory.llm` pose quand le processus tourne avec `WALTER_RUN_CHANNEL=test` :
  bancs, juges, rejeux) :
  - laisse un abonnement à la production dès que son compteur hebdomadaire atteint
    `test_budget.subscription_stop_weekly_percent` (75 %) ou sa fenêtre de session
    `subscription_stop_session_percent` (70 %), et pendant `limit_hold_minutes` (60) après qu'un essai a rencontré sa
    vraie limite (429), les compteurs n'étant relus que toutes les 30 min (`skipped='test_reserve:…'`) ;
  - laisse OpenRouter sous `openrouter_reserve_usd` (2 $, environ 8 jours de la production mesurée du 19 au 26/11) ;
  - compte aussi ses appels structurés (décisions, rerank : Liquid, Nace, OpenRouter) dans le budget payant des
    essais, et s'arrête avec lui (HTTP 429 `test_budget`).
  L'étiquette ne fait que resserrer : aucune autre valeur n'est lue. Nuit du 25 au 26/11 : des bancs avaient vidé le
  quota hebdomadaire Codex (la mémoire de production est passée sur Kie payant) et les derniers cents d'OpenRouter
  (rerank sans route pendant 7 h). Retour arrière : valeurs à 100 % / 0 $ dans `test_budget` de `gateway.json`.

## Maintenance et validation

Migration Router `036_exec_telemetry` avant activation des producteurs et lecteurs de ces colonnes. En cas de
retour arrière, rétablir les lecteurs/producteurs avant toute intervention sur le schéma ; conserver les colonnes
additives est compatible avec les versions précédentes. Aucun coût historique n'est recalculé silencieusement.

Tests : `tests/test_gateway_telemetry.py` du Router (HTTP/streaming factices, confidentialité, corrélation et
écriture de télémétrie, annulations, fermeture en erreur, isolation de trois requêtes simultanées et null explicite).
Les lookups des fixtures sont exécutés inline pour éviter le blocage du pool dans le sandbox ; les requêtes ASGI
et attentes des fournisseurs restent asynchrones et se chevauchent. Ces tests n'utilisent ni DB, socket réseau,
secret ou fournisseur réel. Une sonde réelle est nécessaire pour attester qu'un harness donné fournit sa session.
Redémarrer uniquement `walter-llm` après installation, puis vérifier `/health` et une requête corrélée via le banc.
Les processus DSH déjà lancés conservent leur configuration chargée ; les nouveaux lancements prennent le port.
