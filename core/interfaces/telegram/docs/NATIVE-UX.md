# Telegram — expérience conversationnelle native (2026-12-01)

| | |
|---|---|
| **Rôle** | Faire de la porte Telegram une conversation naturelle : zéro commande nécessaire, un seul flux, des fils invisibles, les mécanismes natifs de Telegram d'abord (réponse, citation, brouillon animé, bouton d'arrêt, message riche, réactions). |
| **Propriétaire** | walter-core (interfaces/telegram), avec deux points d'appui dans le moteur (`reply_to`, origine des missions) et un dans Context (préflight). |
| **État** | Construit et testé hors ligne le 01/12/2026 ; méthodes Bot API vérifiées sur le vrai bot (`sendRichMessage`, `sendMessageDraft`, `sendRichMessageDraft`, `setMessageReaction` existent) ; rendu iOS à valider par Monsieur. |
| **Ne fait pas** | Pas de classification de sujets dans la porte (Decision/Context reste la seule autorité du rattachement des fils), pas de second système de tâches, pas de Mini App, de topics visibles, de Guest ou d'Inline Mode ; appels vocaux non touchés. Aucun appel de modèle ajouté. |
| **Contrats** | Engine API v1 (ajout `message.reply_to`, `turn.started.request_id/origin_request_id`) ; Bot API 10.5. |

## Matrice des écarts (audit du 01/12, doc Bot API officielle)

| Besoin du cahier | Avant | Natif Telegram | Fait | Reste |
|---|---|---|---|---|
| Reply-to / citation | ignorés | `reply_to_message`, `quote` | → `reply_to` {request_id, quote, extrait} ; Context : signal fort, sauf changement de sujet net ; marqueur court pour le modèle | — |
| Réponse au bon message | jamais | `reply_parameters` | réponse native quand une autre réponse s'est intercalée, et toujours pour un résultat tardif (mission) | — |
| Table des messages | aucune | — | `ledger.py` (SQLite 0600, 90 j), index de routage, pas un journal | — |
| Regroupement / albums | moteur groupe la file ; albums = N tours | `media_group_id` | album = un message (attente bornée 1 s) ; la file du moteur regroupe le reste, sans délai ajouté | — |
| Corrections, réorientation | file seulement | — | correction (« non… », « plutôt… », réponse au message en cours) pendant le début du tour → `turn.steer` | — |
| Interruption | `/stop` | bouton d'arrêt des brouillons (`stopped_message_generation`) | bouton natif + « stop » / « arrête » seuls → `turn.cancel` ; le texte déjà écrit est gardé | — |
| Messages édités | ignorés | `edited_message` | correction mineure = rien ; sinon steer (tour en cours) ou tour avec marqueur « ne refais pas une action externe » ; une clé par édition (jamais de doublon) | messages antérieurs au déploiement : ignorés |
| Streaming | statut édité / 2,5 s | `sendMessageDraft` (aperçu 30 s, animé) | brouillon natif ≥ 1 s, rafraîchi / 20 s, recul sur 429, repli sur l'ancien statut | brouillon riche (`sendRichMessageDraft`) non utilisé : un Markdown partiel le casserait |
| Messages riches | sous-ensemble HTML, « jamais de tableau » | `sendRichMessage` (Markdown GFM, 32 768 car.) | réponse finale riche ; repli HTML puis texte brut ; consignes `COMMUNICATION.md` mises à jour | médias / cartes riches non générés par la porte |
| Sources et liens | liens HTML | idem + notes | liens libellés en fin de réponse (consigne) | — |
| Retour d'exécution | outils au travail | — | idem, dans le brouillon ; rien d'inventé (événements réels du moteur) | — |
| Missions concurrentes | une à la fois | — | résultat livré en réponse native à la demande d'origine (`meta.origin` des jobs) | **le moteur sert un tour par session** : pas de vraie concurrence, 👀 signale l'attente |
| Boutons, approbations | 2 boutons | `style` | boutons colorés (success / danger) | boutons contextuels autres que l'approbation : non |
| Réactions | aucune | `message_reaction`, `setMessageReaction` | 👀 sur un message en attente (retiré quand son tour commence) ; réactions de Monsieur = signal joint à son message suivant | réception dans un chat privé à confirmer en vrai (la doc parle d'admin) |
| Régénération, livraison intelligente, navigation | — | — | — | non construits (aucun mécanisme natif sans bouton ou commande en plus) |

## Architecture

```
Telegram ──getUpdates──▶ bot.py ──turn.submit / steer / cancel (reply_to)──▶ Engine API ──▶ engine._intake
   ▲                       │  ledger.py (message ↔ requête)                        │        └─ _exchange_of(reply_to)
   │                       │                                                       │           → préflight Context
   └─sendMessageDraft / sendRichMessage / reply_parameters ◀── SSE (turn.started{request_id, origin_request_id}, deltas…)
```

- Composants réutilisés : file et regroupement du moteur, `turn.steer`, `turn.cancel`, jobs et notices de réveil,
  préflight (`Exchange`, fenêtres), idempotence par clé `tg-<chat>-<message>`.
- Fichiers : `bot.py`, `ledger.py` (nouveau), `tgformat.py` (inchangé), `COMMUNICATION.md`, `core/config/telegram.toml`
  (`[ux]`) ; moteur `api.py` (`reply_ref`), `engine.py` (`_exchange_of`, origine), `jobs.py` ; Context
  `preflight/__init__.py`, `__main__.py`, `decision_state.py`. Aucune dépendance ajoutée (SQLite de la bibliothèque standard).

## Interrupteurs

`[ux]` de `core/config/telegram.toml` (surcharge d'instance possible) ; chaque clé à `false` rend le comportement
d'avant. Les méthodes absentes (404) se coupent seules pour le processus (`rich_ok`, `drafts_ok`).

## Tests

- Unitaires hors ligne : `walter-python -m pytest core/interfaces/telegram/tests` (26 d'avant, tous interrupteurs
  coupés = comportement identique ; 16 nouveaux dans `test_native_ux.py`), `core/engine/tests/test_reply_reference.py`
  (6), `cognition/context/tests/test_explicit_reply_2026_12_01.py` (4).
- Vrai bot : existence des méthodes sondée sur un chat inexistant (aucun message envoyé à Monsieur).
- Ce qui reste à valider par Monsieur sur iOS : rendu des messages riches (tableau, détails), brouillon animé et son
  bouton d'arrêt, réactions reçues.

## Mesures

Journal `WALTER_TG` de `walter-telegram` (une ligne par tour : durée, `first_visible_s`, brouillons, réponse native,
riche) et par message entrant (réponse, citation, steer, file, parties d'album).

## Retour arrière

Couper la fonction dans `[ux]` et redémarrer `walter-telegram` ; retour complet : fichiers d'avant dans
`/user/Lucas/backups/changes/2026-12-01-telegram-ux/` (porte, moteur, contrat, préflight), redémarrer
`walter-telegram`, `walter-engine`, `walter-context-preflight`. `messages.db` peut être supprimé sans perte (index).
