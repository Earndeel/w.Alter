# core/interfaces/voice — porte vocale : appels Telegram privés avec Walter

| | |
|---|---|
| **Rôle** | Les appels vocaux privés Telegram de Walter, depuis son propre compte utilisateur Telegram (numéro thaï de Monsieur) : recevoir les appels du propriétaire, l'appeler quand il le demande (« appelle-moi », « dans dix minutes », « réveille-moi à 8 h », « quand tu auras fini »), parler en duplex intégral (parole ↔ parole, interruption), et faire tout le reste par le moteur, comme un message. |
| **Propriétaire** | walter-core (interfaces). |
| **État** | Construit le 29/11/2026, service `walter-voice` ; interrupteur de l'instance **activé** (seul le propriétaire est décroché ; autonome et tiers coupés), compte **pas encore connecté** (`signed_out`) : rien ne sonne avant la connexion par Monsieur. Non déclaré opérationnel avant un premier vrai appel bidirectionnel validé. Tests unitaires et simulés verts ; aucun appel Telegram réel encore passé (voir « Tests »). |
| **Ne fait pas** | Pas de second moteur, de Soul, de mémoire ni de choix de modèle : la voix est le modèle du poste `speech_to_speech` de Router (via walter-llm), ses demandes sont des tours de la conversation Telegram du propriétaire dans le moteur. Pas de chaîne STT → LLM → TTS. Aucun audio gardé. N'appelle et ne répond à personne d'autre que le propriétaire ; appels autonomes coupés. Pas d'appels de groupe (un appel privé migré en conférence est refusé). Un seul appel à la fois. |
| **Contrats** | Engine API v1 (`turn.record`, `turn.submit` avec `via: "voice"`, `turn.result`, `turn.cancel`, `session.history`) ; Walter Realtime v1 (`cognition/router/llm/contracts/realtime.v1.json`) ; grant `telegram-walter-user` (lecteur `voice`) ; API de contrôle locale ; outils MCP `voice_call` et `task_create(remind_via="call")`. |

## Chaîne

    appel Telegram privé ⇄ MTProto / VoIP chiffré de bout en bout (Telethon + NTgCalls, transport.py)
      ⇄ PCM 48 kHz, trames de 10 ms ⇄ call.py (machine d'états, rééchantillonnage, lecture cadencée, interruption)
      ⇄ walter-llm /v1/realtime (poste speech_to_speech de Router : aujourd'hui Gemini 3.8 Live)
      ⇄ outil `walter` → Engine API : tour réel de la conversation telegram/<compte>/chat-<id> (via voice)

- **Transport** (`transport.py`) : le compte utilisateur de Walter, connecté en permanence ; ne connaît ni modèle ni
  moteur. Audio brut en mémoire seulement (pas de fichier, pas de ffmpeg). Le chiffrement est celui de Telegram.
- **Appel** (`call.py`) : `ringing|dialing → preparing → connecting → active → ending → ended` (ou `failed`). La voix
  est prête pendant que ça sonne (session realtime ouverte avant de décrocher). Interruption : dès que le modèle signale
  `interrupted`, l'audio pas encore joué est jeté. File d'entrée bornée (2 s, les plus anciennes trames tombent),
  lecture bornée (60 s). Durée max 45 min, silence 3 min → « tu es toujours là ? » puis raccroche.
- **Ce que la voix sait** (`context.py`) : Soul + conduite (`walter-soul path engine|engine-conduct`), profil
  `COMMUNICATION.md` + ajouts de l'instance (`@instance/config/interfaces/voice.md`), règles d'appel, contexte mémoire
  (passerelle Walter Memory `POST /v1/context`, 4 s au plus, sinon sans), derniers messages de la conversation
  Telegram (`session.history` de l'Engine API, ouvert en lecture sur `/v1` le 29/11). Prêt en ~1–2 s pendant que ça sonne.
- **Ce que Walter fait pendant l'appel** : outil `walter` → `turn.submit` (via voice) dans sa conversation Telegram,
  avec toute la machinerie du moteur (mémoire, outils, skills, sous-agents, envoi de documents et liens dans le chat).
  La réponse écrite arrive dans le chat ; la voix la résume quand elle revient réellement (jamais avant). Une demande
  longue continue en arrière-plan ; interrompre la voix ne l'annule jamais, seul « arrête / annule » (outil
  `stop_walter` → `turn.cancel`) le fait.
- **Ce qui a été dit** : journalisé dans la même conversation par `turn.record` (tours « enregistrés », sans appel de
  modèle, clés idempotentes) : la mémoire, le contexte et les messages suivants le connaissent ; le bot ne le renvoie
  pas en texte. Les reformulations de la voix vers le moteur ne sont pas comptées comme les paroles de Monsieur.

## Politique d'appel (`policy.py`, `[policy]` de `config/voice.toml`)

- Entrant : seul l'identifiant Telegram numérique du propriétaire (`[owner] ids`) est décroché ; tout autre appel est
  refusé et noté (identifiant haché). Occupé → refus.
- Sortant : `owner_request` (il le demande maintenant : bouton du bot, « appelle-moi »), `scheduled` (heure qu'il a
  choisie, via un rappel Walter Memory `remind_via = "call"`) — **jamais limités** (ni plafond, ni heures calmes, ni
  règle des appels ignorés ; Monsieur, 29/11) ; `autonomous` (initiative de Walter, **coupé**) : seul concerné par les
  plafonds 3/h et 10/jour, les heures calmes (22:30–07:30, fuseau de l'instance) et l'arrêt après 2 appels sans
  réponse. Tiers **interdits**. Un appel programmé sans réponse retombe sur le rappel écrit ; un appel demandé sans
  réponse est signalé par le bot.

## Exploitation

- `walter-voice status` (état, compte, métriques du dernier appel), `walter-voice login` (lien de connexion unique
  envoyé par le bot), `walter-voice logout`, `walter-voice call --reason …`, `walter-voice hangup`, `walter-voice hello` (le compte écrit au
  propriétaire ; s'il ne l'a jamais rencontré, le bot lui envoie le lien du compte). Un bot Telegram ne peut pas être
  appelé : le bouton d'appel est dans la conversation avec **le compte** de Walter, pas avec le bot. Au démarrage, la
  porte recharge les conversations connues (la session ne garde pas les identifiants d'accès des contacts).
- **Connexion** : page unique sur le tailnet (`100.x:3095/<jeton>`, 15 min, fermée dès la connexion) : QR code à
  scanner depuis un appareil où le compte est ouvert, ou numéro → code Telegram → mot de passe 2FA. Rien n'est
  journalisé ni écrit ; la session part directement dans Bitwarden (« W.Alter Telegram user session ») par
  `walter-secret store`. Valeur `signed-out` = pas de session.
- **Révoquer** : `walter-voice logout` (ferme la session chez Telegram et efface l'élément), ou dans Telegram →
  Paramètres → Appareils → « W.Alter (serveur) ». **Reconnecter / récupérer** : `walter-voice login`. Session révoquée
  détectée au démarrage ou par la boucle de santé (60 s) → état `signed_out`, un seul message au propriétaire.
- **Interrupteur** : `[voice] enabled` dans `@instance/config/core/voice.toml`, puis `systemctl restart walter-voice`.
  Désactivé, le service reste connecté et refuse tout appel (et le dit au propriétaire quand c'est lui qui appelle).
- **Retour arrière** : `enabled = false` ; ou `systemctl disable --now walter-voice` (le reste de Walter ne dépend pas
  de cette porte). Sauvegardes des fichiers modifiés : `@instance/backups/changes/2026-11-29-telegram-calls/`.
- État (sans contenu) : `@instance/state/core/voice/` — `calls/<id>.json` (états, durées, latences, CPU/RAM),
  `outgoing.json` (heure, déclencheur, répondu). Journaux : `journalctl -u walter-voice` (ids, états, raisons, jamais
  de paroles ni de secrets).

## Tests

Trois niveaux, à ne pas confondre :

1. **Unitaires** (`tests/test_voice_policy.py`, `test_voice_audio.py`, `test_voice_login_context.py`) : politique, rééchantillonnage,
   détection de parole, lecture cadencée / interruption / bornes, page de connexion (aucune valeur renvoyée ni gardée),
   contexte d'appel.
2. **Simulés** (`tests/test_voice_call_simulated.py`) : appels complets à travers le service avec un Telegram simulé
   (`FakeTransport`), une session parole simulée et un moteur simulé — décroché, outils, journalisation, interruption,
   erreur fatale du modèle, refus des inconnus, occupé, interrupteur, appels sortants (réponse, sans réponse, refus,
   programmé), idempotence, session révoquée, libération des ressources. Ils prouvent le câblage, **pas** la latence
   réelle.
3. **Bout en bout réels** : un vrai appel Telegram privé entre le téléphone de Monsieur et le compte de Walter, mesuré
   par `walter-voice status` (p50/p95 de la réponse après sa parole, de l'interruption, CPU/RAM, durée). À faire après
   la connexion ; la fonction n'est pas déclarée opérationnelle avant.

Lancer 1 + 2 : `cd /walter/core/interfaces/voice && venv/bin/python -m pytest -q tests`.

## Dépendances

Environnement `/services/python/voice` (lien `venv`, verrou `requirements.lock`) : Telethon 1.46, py-tgcalls 3.0.1 /
NTgCalls 3.0.7 (aarch64), numpy, scipy, websockets, aiohttp, segno.
