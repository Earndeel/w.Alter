# core/interfaces/telegram — porte Telegram du moteur

| | |
|---|---|
| **Rôle** | Le bot Telegram propre à Walter (lot E7) : recevoir et répondre, sur le moteur Walter, avec l'identité (Soul), la mémoire, le contexte, Router, les outils et les sous-agents du moteur ; interruption, erreurs, approbations, suivi de la tâche. |
| **Propriétaire** | walter-core (interfaces). |
| **État** | En service depuis le 10/11/2026 (`walter-telegram.service`), bot du grant `telegram-walter-bot` ; scénario `../../scenarios/v1/telegram_door.py`. Le bot historique tenu par Hermes reste à Hermes jusqu'à sa sortie (E6). |
| **Ne fait pas** | Aucune boucle, session, choix de modèle ni permission à lui : tout passe par l'Engine API (`../api`). Ne sert que les comptes Telegram du propriétaire (`owner_ids`), en conversation privée ; tout autre message est ignoré et journalisé. Les notes vocales sont transcrites par le poste `stt` du Router, sans renvoyer la transcription à Monsieur (sa demande du 30/11) ; depuis le 18/11 le message transmis dit aussi où est l'audio (« [note vocale de Telegram, transcrite ; audio : <chemin>] »), pour que le préflight de Context le lise lui-même. |
| **Contrats** | Engine API v1 (`../../engine/contracts/engine-api.v1.json`) ; Bot API Telegram (long polling). |

## Fonctionnement

- Une conversation privée du propriétaire = une conversation du moteur `telegram/<compte>/chat-<id>` (persistante, y
  compris après redémarrage ; `/nouveau` passe à `chat-<id>-<n>`).
- Chaque message → `turn.submit` avec l'id du message Telegram comme clé d'idempotence : une mise à jour livrée deux
  fois (redémarrage, réseau) ne s'exécute qu'une fois. Les messages envoyés pendant un tour sont mis en file.
- Le flux d'événements de la session (SSE, reprise au dernier `seq` vu) pilote l'affichage : « écrit… », une ligne
  d'état discrète avec les outils au travail (supprimée à la fin), la réponse (Markdown → HTML Telegram, découpée à
  4 096 caractères), ou la fin d'un tour interrompu / en échec / au budget atteint, dite explicitement.
- Approbations : une demande `ask` du moteur (y compris d'un sous-agent) devient un message à deux boutons
  (« Autoriser une fois » / « Refuser ») ; la réponse part par `approval.answer` au nom du propriétaire. Sans réponse
  en 10 min : refus (règle du moteur).
- Photos et documents : enregistrés dans l'instance (`state/core/telegram/inbox/<chat>/`, 0600) et nommés au moteur,
  qui les lit avec ses outils.
- Appel vocal (29/11) : un bot ne peut pas être appelé ; `/appel`, en tête du bouton « Menu » du bot (à gauche du champ
  de saisie ; le clavier « 📞 Appeler Walter » essayé le 29/11 prenait trop de place et a été retiré), demande à la porte vocale (`walter-voice call`,
  déclencheur `owner_request`, clé idempotente par message) de faire sonner Monsieur depuis le compte de Walter ;
  jamais un tour du moteur. Menu des commandes posé par `setMyCommands` au démarrage.
- Commandes : `/appel`, `/stop` (interrompt le tour, `turn.cancel`), `/nouveau`, `/etat` (tâche en cours, autorisations en
  attente), `/aide`.
- Services web de Router (`/gpt [modèle] …`, lot E6) : servis par la porte sans tour du moteur — `[web] list`
  (`walter-router web-commands`) donne les commandes, `[web] run` (`walter-router web`) l'échange ; réponse telle
  quelle, photo ou document en légende transmis, images et fichiers produits renvoyés (envoi multipart).
- Boutons des modules (`[callbacks]`, ex. alertes Router `wr:`) : la porte lance la commande du module, qui décide.
- `walter-telegram send` : un message au propriétaire par ce bot (avis des modules, à la place du bot Hermes).
- Expérience native (01/12/2026, `docs/NATIVE-UX.md`, interrupteurs `[ux]`) : réponse et citation natives transmises au
  moteur (`reply_to`, Context décide du fil), réponse native au bon message (et résultat tardif d'une mission en réponse
  à sa demande), brouillon animé avec bouton d'arrêt, réponse finale en message riche (repli HTML), albums regroupés,
  corrections jointes au tour en cours, messages édités pris en compte sans doublon, 👀 sur un message en attente,
  réactions de Monsieur transmises comme signal. Table des messages `ledger.py` (`state/core/telegram/messages.db`, 0600).

## Fichiers

| Fichier | Contenu |
|---|---|
| `bot.py` | le service (Bot API, client Engine API, état durable, porte) ; `--check` vérifie bot, propriétaire, moteur |
| `tgformat.py` | Markdown → HTML Telegram, découpage, libellés d'outils |
| `ledger.py` | table des messages (message Telegram ↔ échange du moteur), index de routage |
| `docs/NATIVE-UX.md` | matrice des écarts, architecture, interrupteurs, retour arrière de l'expérience native |
| `tests/` | `test_bot.py` (porte) et `test_native_ux.py` (expérience native), Telegram et moteur simulés : `walter-python -m pytest core/interfaces/telegram/tests` |

Réglages : `core/config/telegram.toml` (défauts neutres), surchargés par `@instance/config/core/telegram.toml`
(grant du bot, `owner_ids`, compte). État : `@instance/state/core/telegram/state.json` (offset Telegram, numéros de
conversation, dernier événement vu ; 0600). Unité : `core/systemd/walter-telegram.service` (copiée dans
`/etc/systemd/system`). Aucun secret dans le code, la configuration ou l'unité : jeton du bot par
`walter-secret grant access`, jeton du moteur lu dans l'instance ; aucune URL contenant le jeton n'est journalisée.

## Retour arrière

`systemctl disable --now walter-telegram` : le bot ne répond plus, rien d'autre ne change (les conversations restent
dans le moteur, l'état dans l'instance).
