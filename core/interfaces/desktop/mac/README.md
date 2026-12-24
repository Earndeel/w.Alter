# core/interfaces/desktop/mac — W.Alter pour le Mac

| | |
|---|---|
| **Rôle** | L'app Mac de Walter : le Portal dans une fenêtre native, plus ce qu'un onglet ne sait pas faire — barre rapide façon Spotlight, raccourcis globaux (barre rapide, fenêtre, dicter de n'importe où), icône dans la barre des menus, notifications où l'on répond à Walter et où l'on accorde ou refuse une autorisation, pastille du Dock (notifications en attente du Portal), fichiers déposés sur l'icône du Dock joints au message, téléchargements directement dans ~/Téléchargements, page « injoignable » qui réessaie seule. |
| **Propriétaire** | walter-core (interfaces). |
| **État** | Étape 1 en service depuis le 16/12/2026 sur le Mac de Monsieur (MacBook Pro Intel, macOS 15) : `/Applications/W.Alter.app`, Electron 45, signature ad hoc ; v1.1 (même jour) : barre rapide, réponse et autorisations depuis les notifications ; v1.2 (même jour) : notifications de Dot ; v1.3 (même jour) : couper les notifications, fichiers ouverts dans l'app du Mac ; v1.3.1 (24/12) : réponse depuis une notification dans le mode Obliterated. Étape 2 (le Mac comme module de Walter : écran, apps, fichiers locaux) non commencée. |
| **Ne fait pas** | Aucune interface à elle : tout ce qui s'affiche est le Portal servi par l'engine (`../../../engine/walter_engine/ui`), donc chaque amélioration du Portal arrive aussi dans l'app sans la reconstruire. Pas de boucle, de session ni de modèle : pour l'engine, c'est la porte web. Ne lit ni n'extrait de cookie ; la connexion est celle de Cloudflare Access (code par e-mail), gardée dans l'app. Pas de mise à jour automatique : on reconstruit et on réinstalle. |
| **Contrats** | La porte web de l'engine (Portal) derrière Cloudflare Access, dont son mode intégré `?pane=` (barre rapide) et l'Engine API du Portal (`POST /v1` : `turn.submit`, `approval.list`, `approval.answer`, depuis la page, avec sa session) ; quelques identifiants du DOM du Portal : `#composer[data-dict]`, `#mic`, `#dict-ok`, `#new-chat`, `#attach-file`, `#input`, `#title`, `#thread`, `#welcome`, `#working`, `#messages`, `#model-name`, `#model-menu` (refermé par le Portal à chaque redimensionnement), `#notif-count`, `#topbar`, classe `busy` sur `<body>`, `body[data-route]`, `#/c/<session>` dans l'adresse, `window.walterChat` (`open`, `fresh`, `current`, `refresh`). Les renommer dans le Portal casse la fonction correspondante de l'app. |

## Utilisation

- **⌥⇧Espace** : la barre rapide, par-dessus n'importe quelle app (même en plein écran) : une saisie seule, qui
  s'agrandit quand Walter répond. Échap ou un clic ailleurs la cache ; rouverte dans les 10 minutes, elle reprend la
  même conversation, ensuite une nouvelle. Bandeau : « Nouvelle » (⌘N) et « Ouvrir dans W.Alter » (⌘O, continue dans
  la grande fenêtre). Le choix du modèle (Auto, Opus, Obliterated, GPT web, Dot) est celui du Portal, commun aux deux fenêtres.
- **⌥⇧W** : afficher / masquer la grande fenêtre.
- **⌥⇧D** : dicter. Grande fenêtre au premier plan : la dictée s'y fait ; sinon dans la barre rapide. Un 2e appui la
  termine (✓), le texte reste dans la saisie, rien ne part sans Entrée.
- **Notifications** : fin d'un tour pendant qu'on est ailleurs → « Répondre » envoie directement la réponse dans cette
  conversation (sans toucher à ce qui est en cours d'écriture dans la saisie) ; clic = la conversation. Autorisation
  demandée par Walter (vérifiée toutes les 8 s) → « Autoriser une fois » / « Refuser » dans la notification (retirée
  si on a répondu ailleurs). Dot qui écrit pendant que W.Alter n'est pas au premier plan (engine `dot.status`, lu
  toutes les 10 s) → notification « Dot » avec « Répondre à Dot… » (la réponse part à Dot, route `dot`) ; clic = l'onglet
  Dot ; rien quand il a écrit à Dot dans l'app ChatGPT il y a moins de 10 min (`owner_at`). **Couper** : menu de l'icône
  « W » ou menu W.Alter → Notifications : pause 1 h, pause jusqu'à demain 8 h, ou par sorte (réponses de Walter,
  messages de Dot, autorisations) ; gardé dans settings.json (`notify`, `muteUntil`). Pour garder les boutons affichés : Réglages Système → Notifications → W.Alter → style
  « Alertes ».
- **Fichiers de Walter** (liens `/files/…`) : « ouvrir » les récupère avec la session du Portal dans un dossier temporaire
  et les ouvre avec l'app du Mac pour ce type (au lieu d'une fenêtre vide) ; le bouton Télécharger du Portal les met dans
  ~/Téléchargements. Les images s'ouvrent dans la visionneuse du Portal.
- `open -n -a W.Alter --args --quick|--dictate|--test-notify` : même chose depuis Raycast, Keyboard Maestro ou un test.
- Fermer la fenêtre la cache seulement : Walter reste dans la barre des menus (icône « W »). ⌘Q pour quitter.
- Barre des menus : ouvrir, nouvelle conversation, dicter, ouvrir au démarrage du Mac (alors sans passer devant),
  recharger, quitter. ⌘N = nouvelle conversation.
- Liens extérieurs → navigateur par défaut ; seuls le Portal et la connexion Access restent dans la fenêtre.

## Réglages

- Construction : `@instance/config/interfaces/desktop-mac.json` (`url` du Portal, `shortcuts.quick`,
  `shortcuts.toggle`, `shortcuts.dictate`, accélérateurs Electron), copié dans l'app en `src/config.json`.
- Sur le Mac : `~/Library/Application Support/W.Alter/settings.json` surcharge les mêmes clés (et garde la taille de la
  fenêtre) ; relancer l'app après modification. Un raccourci déjà pris par une autre app est signalé par une
  notification et dans le journal.
- Journal : `~/Library/Logs/W.Alter/main.log` (démarrages, pannes de chargement, raccourcis refusés, erreurs).

## Construire et installer (depuis la VM)

```bash
scripts/build.sh          # dist/W.Alter-darwin-x64.tar.gz (ARCH=arm64 pour un Mac Apple)
scripts/install-mac.sh    # par SSH (alias « mac ») : /Applications, xattr, codesign ad hoc, relance
```

La connexion et les réglages survivent à une réinstallation. La 1re dictée fait demander l'accès au micro par macOS,
la 1re notification l'autorisation des notifications. Comme la signature est ad hoc, macOS peut redemander le micro
après une reconstruction.

Débogage : `open -a /Applications/W.Alter.app --args --remote-debugging-port=9333` sur le Mac (port local au Mac),
puis un tunnel SSH et Playwright `connect_over_cdp` ; relancer ensuite l'app normalement pour refermer le port.

## Fichiers

- `src/main.js` — fenêtre, barre rapide, menus, raccourcis, notifications (réponse, autorisations), fichiers du Dock,
  téléchargements, permissions (micro et notifications pour le Portal seulement).
- `src/preload.js` — lit le DOM du Portal (fin de tour, pastille), joint les fichiers venus du Dock, et dans la barre
  rapide : bandeau, hauteur demandée à l'app, Échap, ⌘O ; n'expose rien au Portal.
- `src/quick.css` — mise en page de la barre rapide (pilule vide, carte avec conversation).
- `src/mac.css` — place des boutons de la fenêtre et bande de déplacement, insérées seulement dans l'app.
- `src/offline.html` — Walter injoignable, nouvel essai toutes les 10 s.
- `assets/` — icônes (`icon.svg`, `tray.svg` → PNG et `icon.icns` par `scripts/icons.py`).
