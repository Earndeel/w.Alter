# Walter Browse

| | |
|---|---|
| **Rôle** | Moteur commun de recherche, d'extraction et de navigation web pour tous les harnesses : sessions de navigateur, sorties réseau, validation des requêtes. Hermes et le MCP en sont des adaptateurs minces. |
| **Propriétaire** | walter-browse (`/walter/capabilities/browse`). |
| **État** | **active** (constat du 09/11/2026) : services `camoufox-max`, `cloakbrowser-max`, `walter-browse-display`, sorties `walter-exit-*`. |
| **Ne fait pas** | Montrer un secret : cookies et identifiants restent côté serveur, l'agent ne reçoit que des métadonnées. Décider de la tâche ou des permissions (le harness appelant). Conserver les pages (Memory, Raw Vault). |
| **Contrats** | [contracts/browse.json](contracts/browse.json), [contracts/maintenance.json](contracts/maintenance.json) ; MCP `walter_browse`, `walter_web`, `browser_session` ; CLI `walter-browser`. |

Shared extraction/search engine, session manager and request validation. Hermes is a thin adapter in ports/hermes; MCP calls walter_browse.browse from the same package. No core import from Hermes. The runtime uses its existing isolated Scrapling Python environment, declared as a dependency.

State: WALTER_BROWSE_STATE_DIR (default: the active instance's `state/browse`, from `walter instance path`); shared across harnesses. Search credentials: WALTER_BROWSE_ENV_FILE (default: the instance's `bootstrap/browse-search.env`, mode 0600). Scrapling interpreter: WALTER_SCRAPLING_PYTHON (default `~/.venv/scrapling/bin/python`). Secrets stay server-side. Engines: plain HTTP, static HTML, Scrapling, Camoufox, Chromium (CloakBrowser) and Webtop; extraction must satisfy the same semantic contract on every path.

Compatibility: old skill scripts and universal-scraper wrapper point here. hermes_adapter.py is a legacy diagnostic adapter and is excluded from the runtime-independent import boundary; normal calls do not import it. Existing fallback and extraction behavior is preserved.

Test: python -m pytest runtime/test_*.py tests -q. Set WALTER_BROWSE_STATE_DIR to an isolated test directory. No real account needed.

## Network exits

`network/wg-exit/`: scoped WireGuard exits (container + loopback HTTP proxy) for browser sessions, `walter-wg-exit` on the PATH. See its README.

Since 2026-11-11 the same tool also opens **NordVPN exits per country** (`nordvpn-<cc>`, connectivity from
`/services/nordvpn-proxy`, token through the Walter Secrets grant `nordvpn`, reader `browse`). Browse alone chooses the
route: `walter-browser -s S exit nordvpn-jp`, `walter_browse(exit_country="jp")`, `universal-scraper --network vpn
--country jp`. Never a default, never a fallback: an exit that cannot open (no token, unknown country, tunnel not
protected, tunnel down) is a clear refusal. A NordVPN session gets its own Camoufox process (identity from the exit
IP, fresh fingerprint, no owner cookies — `/session/cookies` answers 409 —, WebRTC proxy-only, no DNS outside the
proxy), stays bound to its exit (a change is refused, even after expiry), and its page reads leave by the same exit. Closing or
reopening an exit (`walter-wg-exit`) first closes the sessions on that port (`POST /exits/reset`): they report it on
their next call and never continue with the previous tunnel's identity (exit IP also rechecked at most every 60 s).
Owner exits are declared to the browsers (`CAMOFOX_OWNER_EXITS`, `ops/camoufox-max-owner-exits.conf`); Chromium
refuses third-party exits; `network=proxy` and `vpn` without a country are refused.

## Écran du navigateur de Walter (Selkies)

camoufox-max dessine ses fenêtres sur l'écran X :101 fourni par le conteneur `walter-browse-display` (image
linuxserver baseimage-selkies) : le propriétaire voit et pilote le navigateur de Walter (clavier, souris) depuis un
navigateur, sur l'adresse Tailscale port 3011 (HTTPS). Fichiers : `ops/browse-display-container.sh` (création du
conteneur), `ops/walter-browse-display.service` (démarrage, lien `/tmp/.X11-unix/X101`),
`ops/camoufox-max-display.conf` (complément de l'unité camoufox-max). Remplace Xvfb + x11vnc + noVNC (20/10/2026).

## Sortie réseau et identité par défaut du navigateur

Une session sans route propre sort par le sélecteur `walter-exit-default` (SOCKS `127.0.0.1:1083`, valeurs de
l'instance : `config/browse/network.toml [default]`), commun à tous les moteurs (26/10). Il choisit toutes les 20 s :
la machine du propriétaire (`walter-exit-mac` : tunnel SOCKS `127.0.0.1:1082` par `ssh mac`) tant que son VPN
WireGuard désigné (`primary_requires_vpn`, sortie France) y est connecté ; sinon la sortie WireGuard `fallback_exit`
(`network/wg-exit`), démarrée automatiquement et arrêtée dès que la machine revient sur son tunnel (même clé : jamais
les deux à la fois ; le VPN de la machine n'est jamais touché). Les deux sortent par la même IP, le changement est donc
invisible des sites ; il ne touche que les nouvelles connexions. Aucune des deux disponible : connexion refusée (jamais
l'IP du serveur). État : `walter-exit-default status`, journal `/var/log/walter-exit-default.log`.
Le navigateur garde le système du propriétaire (`/etc/walter/browse-identity.env`) ; fuseau, langues (langue
principale du pays, puis anglais), position et IP WebRTC sont déduits de l'IP de sortie, et le navigateur est relancé
avec la bonne identité quand cette IP change (contrôle toutes les 5 minutes, seulement sans session ouverte). Une
session peut toujours choisir une autre sortie (`walter-browser exit`). Fichiers : `network/exit-default/`,
`ops/walter-exit-default.service`, `ops/walter-exit-mac.service`, `ops/camoufox-max-identity.conf`.

Appareil et comportement : l'empreinte matérielle (processeur, écran, GPU, polices, graines canvas) est générée une
seule fois d'après la machine du propriétaire et figée (`device-fingerprint.json` dans le dossier de données du
navigateur) : un relancement ne ressemble jamais à un nouvel appareil. La frappe est humaine (vraies touches,
intervalles variables, hésitations ; effacement au clavier, jamais de remplissage programmatique) ; les trajectoires
de souris viennent de l'humanisation de Camoufox. Les cookies du propriétaire ne sont acceptés que par une session qui
sort par sa sortie réseau (refus sinon).


## Moteur Chromium (CloakBrowser), à côté de Camoufox

Camoufox (Firefox, `camoufox-max`, :9377) reste le navigateur par défaut. Quand un site a besoin de Chromium
(fonctions propres à Chrome, site qui refuse Firefox, accès aux internes React…), `cloakbrowser-max` (127.0.0.1:9378)
offre la même API HTTP avec CloakBrowser : un Chromium dont l'empreinte est modifiée dans le code C++ (MIT pour
l'enveloppe ; binaire gratuit v146, 58 patchs, sans clé ni compte, sur linux-arm64). Un seul serveur pour les deux
(`~/.hermes/camoufox-max/server-max.js`, choix par `CAMOFOX_ENGINE=chromium`) : mêmes règles de sortie (par défaut
`walter-exit-default`), identité réseau tirée de l'IP de sortie (fuseau, langues de la région puis anglais, IP
WebRTC, passés en options du binaire, sans émulation CDP), cookies du propriétaire refusés hors de sa sortie, même
écran :101.

Appareil : persona macOS (`--fingerprint-platform=macos`) ; une graine d'empreinte tirée une fois et figée
(`~/.cloakbrowser-max-data/device-fingerprint.json`), d'où le binaire dérive un appareil cohérent (GPU, écran,
cœurs, canvas…). Ne pas forcer de valeur isolée : la cohérence vient de la graine. Polices : celles du Mac du
propriétaire (`~/.cloakbrowser/fonts/macos`), visibles de ce seul service (`FONTCONFIG_FILE=~/.cloakbrowser/fonts.conf`).
Comportement humain : `humanize` de CloakBrowser (souris, clavier, défilement).

Usage : `walter-browser -e chromium -s <session> login SITE|new` (la session retient son moteur), MCP
`browser_session(site, session, engine="chromium")`. Fichiers : `ops/cloakbrowser-max.service` (copie dans
`/etc/systemd/system/`), binaire `~/.cloakbrowser/chromium-146.0.7680.177.3/`, journal `/var/log/cloakbrowser-max.log`.
Version la plus récente (Chromium 155, 87 patchs) : gratuite avec une connexion GitHub, une session simultanée
(`cloakbrowser login`) ; non activée.

## Sorties réseau par type de trafic (décision du propriétaire, 28/10/2026)

Aucune sortie Browse par l'IP nue du serveur. Trois sorties, chacune fermée par défaut (plus, sur demande explicite seulement, une sortie NordVPN par pays : voir « Network exits ») :

| Trafic | Sortie | Port |
|---|---|---|
| Chromium (CloakBrowser) : profil des démarches lancées en France | IP résidentielle de la sortie France de l'instance (`walter-exit-default` : machine sur son tunnel France ou la sortie WireGuard France, même IP) | `:1083` |
| Camoufox + lectures sans navigateur de `walter_browse` (sonde HTTP, HTML statique, Scrapling) | IP réelle locale du propriétaire (machine **hors** de son tunnel France) ; refus si la machine est sur son tunnel France, endormi ou hors ligne ; budget par site (`[local]` de `network.toml`) | `:1084` (`walter-exit-local`, SOCKS5 + proxy HTTP) |
| Recherche par API authentifiée par clé (Brave) | serveur (pas d'antibot, l'IP du propriétaire reste hors du volume de recherche) | — |

Le facade pose le proxy dans l'environnement du sous-processus de lecture (`_router_env`) et Scrapling le reçoit
explicitement (`WALTER_BROWSE_PROXY`, fixé à la création de sa session). Le repli Webtop (qui sort par le serveur)
est désactivé sauf `WALTER_BROWSE_WEBTOP=on`. Le nom du site est résolu en IPv4 avant de passer par la machine du
propriétaire (2026-12-23 : son `sshd` essayait d'abord l'IPv6, en panne sur son réseau, et les pages expiraient). Contrôle :
`walter-exit-local probe` (JSON, code 1 en cas d'écart) ;
état : `walter-exit-local status`, journal `/var/log/walter-exit-local.log`. Fichiers : `network/exit-local/`,
`ops/walter-exit-local.service`, `ops/camoufox-max-local-exit.conf`, `/etc/walter/browse-identity-camoufox.env`.

## Capacités conversationnelles (2026-11-08)

Une interface web de conversation (chat) utilisée comme un service : un message entre, la réponse de ce message sort.
La recette est une capacité ordinaire du registre (`ProfileIndex`, `implementation.kind = "conversation"`) : page de
départ, moteur, site de connexion éventuel (`browser_sites`), sélecteurs structurels de la saisie, des tours
utilisateur, des réponses, de l'indicateur « en cours » et du signal d'erreur ; versionnée, notée (confiance),
réparée par `bump_capability_version`. Code : `runtime/conversation.py` (stdlib), client public in-process
`walter_browse.converse` / `cancel_conversation` / `close_conversation` ; `CapabilityEngine.execute` aiguille aussi
une capacité conversationnelle vers lui.

Chemin d'une recette validée, sans LLM ni processus (hors presse-papiers) : verrou de la conversation → idempotence
par `request_id` (une réponse déjà obtenue est rendue telle quelle ; après un envoi, une relance reprend l'attente
sans renvoyer) → onglet réutilisé (vérification 2 ms ; recréé à l'URL de la conversation si la session du moteur a
expiré, avec la connexion du site) → collage clavier réel Ctrl+V sous verrou du presse-papiers (contenu précédent
restauré ; secours : frappe clavier rapide, jamais au rythme humain) → `MutationObserver` armé avant l'envoi → envoi
→ attente événementielle (fin = indicateur « en cours » disparu puis 150 ms sans mutation ; sans indicateur connu,
2 s de calme) → réponse = premier tour du service qui suit l'écho exact du message. Sans recette, ou si elle ne
correspond plus, la même observation apprend les sélecteurs (découverte → v1, réparation → version suivante).
État des conversations : `state/browse/conversations/` (0600 ; URL de conversation, onglet, 20 dernières requêtes ;
aucun cookie). Délai, annulation (clic sur l'élément « en cours »), réponse incomplète, erreur du service : statuts
`done | incomplete | cancelled | error | failed`, jamais de renvoi sous le même `request_id`.

**Onglet permanent pré-chargé (2026-11-29, Monsieur).** Pour un service de chat utilisé souvent (chatgpt.com), un
onglet déjà chargé et connecté attend la prochaine conversation : `conversation.py keepalive --host <hôte>` (état
`_warm` dans `state/browse/conversations/`), lancé toutes les 10 min par `walter-chat-warm@<hôte>.timer`
(`ops/walter-chat-warm@.{service,timer}`, session lue dans `@instance/config/browse/chat-warm-<hôte>.env`). Chaque passage
touche la session du moteur (fermée après 30 min d'inactivité), vérifie la connexion (`/api/auth/session`, une
reconnexion avec les cookies du propriétaire sinon), recharge l'onglet après 6 h, et ne garde que l'onglet de
conversation le plus récent (`--keep 1` ; les autres sont fermés, leur URL reste : la conversation reprend). Avec
`--model` (variable `CHAT_WARM_MODEL` du fichier d'instance ; ChatGPT : « GPT-6.2 high »), le modèle est choisi dès la
création ou le rechargement de l'onglet, et le remplaçant relancé reprend le même. Une nouvelle
conversation adopte cet onglet (≈ 35 ms au lieu de ≈ 30 s) puis en relance un autre en arrière-plan. Telegram
seulement après 3 échecs de suite (une fois par série). Coût mesuré : ≈ 1 Go pour le serveur Chromium entier.
Retour arrière : `systemctl disable --now walter-chat-warm@chatgpt.com.timer` (le code ne sert alors plus que s'il
reste un état `_warm`, qui expire de lui-même).

**Garde mémoire des navigateurs (2026-12-01, Monsieur : « gérer ces problèmes de saturation navigateur »).** Un moteur qui
atteint son `MemoryHigh` de cgroup (2,5 Go) est freiné dans le swap et ses onglets gèlent (cloakbrowser-max l'a touché
323 465 fois en 12 h le 30/11 ; le serveur Node de camoufox-max tenait 1,7 Go après 18 jours). Quatre changements :
(1) `/tab/new` accepte `capture: false` (les onglets de conversation le passent : la capture réseau gardait jusqu'à
80 réponses JSON par onglet dans le serveur, que seul `universal_router` lit) ; un onglet fermé ou planté est oublié
avec ses captures ; (2) `/health` donne `memory` (Node rss + swap, cgroup current/high/max, onglets, requêtes en cours,
secondes sans requête) et `/restart {"process": true}` relance le processus serveur (systemd `Restart=always`) ;
(3) `keepalive --idle-close-min 30` ferme aussi l'onglet de conversation le plus récent après 30 min sans usage (il
reprend à son URL) ; un onglet pré-chargé remplacé après un redémarrage du moteur n'est plus refermé à tort ;
(4) `conversation.py guard` (`walter-browser-guard.timer`, toutes les 5 min, sans modèle) : au-delà de 75 % du
`MemoryHigh`, il ferme les onglets que personne n'utilise, fait recharger l'onglet pré-chargé par son keepalive, puis,
si cela ne suffit pas et que rien n'est en cours (aucune requête depuis 2 min, aucun verrou de conversation), relance
le navigateur, ou le processus serveur au-delà de 700 Mo (rss + swap) ; l'onglet pré-chargé est recréé aussitôt.
Le redémarrage `engine_unresponsive` du gardien reste le dernier recours. Retour arrière :
`systemctl disable --now walter-browser-guard.timer` ; fichiers d'avant dans
`@instance/backups/changes/2026-12-01-navigateur-saturation/`.

**Réponse riche en Markdown (2026-11-29, mode GPT web du Portal).** En plus de `reply` (texte affiché), une conversation
rend `reply_markdown` : la réponse convertie depuis le DOM (titres, listes imbriquées, tableaux, code avec langage,
citations, gras/italique, images `![alt](src)`). Les sources de ChatGPT deviennent une mention discrète `*(Source +1)*`
(le nom affiché à côté de la pastille n'est pas répété) ; les noms de lieux cliquables restent du texte. Les widgets
sans contenu textuel utile (carte, graphique, canvas) sont capturés en image (`/tab/screenshot` avec `clip`, moteur
`server-max.js`) et rendus comme fichiers `widget-N.png` référencés `wc-shot:N` dans le Markdown. Version du script de
page : `const V` (à augmenter à chaque modification du JS, sinon un onglet ouvert garde l'ancienne version).

**Réponse vivante et interactive (2026-11-29, « la carte est pas interactive… on est encore loin de l'expérience de
réponse continue »).** `converse(on_progress=…)` lit la réponse pendant qu'elle s'écrit (`wc.live`, toutes les
`LIVE_S` = 0,7 s : Markdown sans images, ou la ligne de progression « Réflexion… ») ; la porte web de walter-llm la
diffuse en NDJSON (`/v1/web/converse` avec `stream: true` : lignes `{"live"}` puis `{"done", "result"}`) et le moteur
l'affiche dans le Portal (`message.live`, jamais journalisé). `wc.snapshotOf` joint à la réponse figée ce que le Portal
rend interactif : les lieux de chaque carte (`data-wc-map` : lat, lng, nom, note, lus sur les marqueurs du widget) et les
sources de chaque pastille (`data-wc-src` : site, titre, résumé ; `wc.pillSources` ouvre chaque popover par les mêmes
événements qu'un clic puis le referme ; le lien = celui de la réponse vers ce site, sinon la racine du site — ChatGPT ne
met aucune adresse dans le popover). Les `div` posées par React dans un `<p>` deviennent des `span` (relu en HTML, le
paragraphe se fermait et les pastilles sortaient vides). Côté Portal (`ui/app.js`, `richFrame`) : visionneuse d'images
(flèches, glisser, Échap ; 512 px = la plus grande taille servie par ChatGPT), vraie carte **Google Maps** depuis le 2026-11-30
(claire, coins arrondis, sans boutons de zoom ni bandeau gris de crédits — logo Google gardé —, repères de la réponse ; un clic sur un lieu l'ouvre directement dans Google Maps, sa fiche, sans bulle ; plein écran ; clé navigateur du projet Google
Cloud « Genai » servie au Portal connecté par `/ui/config`, accès `google-maps`), repli automatique sur Leaflet 1.9.4
(copié dans `ui/`, tuiles OpenStreetMap assombries) si la clé manque ou si Google la refuse, popover des sources (feuille en
bas sur téléphone). La page figée ne lance toujours aucun code : le Portal l'écoute de l'extérieur.

**Fiche d'un élément souligné (2026-11-30, Monsieur : « Oui, construis »).** Sur chatgpt.com, un clic sur un mot
souligné en pointillés (`<Entity value category/>` dans la conversation) ouvre une fiche à droite. Browse la demande
directement au site, sans ouvrir la fiche dans la page : `conversation.entity(host, capability, name, conversation=,
category=, message_id=, extra=)` (client public `walter_browse.converse.entity`) exécute `_ENTITY_JS` dans un onglet
léger du même site (`/robots.txt`, mêmes cookies, sans l'application ; état `conversations/entity-tabs/`, fermé après
15 min sans usage par le keepalive) : jeton de `/api/auth/session` (gardé 20 min), entités lues dans
`/backend-api/conversation/<id>` (nom normalisé : exact, préfixe, contient), puis `POST /backend-api/sidebar/conversation`
(`generic_entity`). Le flux SSE (delta v1 : messages entiers, `patch`/`append`/`remove`, suites nues) est rejoué par
`_sse_message` ; `_entity_panel` en tire texte (Markdown avec jetons ⟦cN⟧ pastille, ⟦gN⟧ galerie, ⟦vN⟧ vidéo), citations,
galeries d'éléments liés (image, nom, sous-titre, catégorie + désambiguïsation pour ouvrir leur propre fiche), vidéos
YouTube, sources. Images téléchargées côté serveur (jamais liées à distance, ≤ 48). Fiche en cache chez ChatGPT : ≈ 1 s ;
fiche générée à la demande : 14–22 s. Fiche vide = `empty_panel` (jamais mise en cache). Portes : walter-llm
`POST /v1/web/entity`, moteur op `gpt.entity` (cache disque 7 jours par session, demandes simultanées fusionnées), Portal
`#gpt-entity` (panneau 420 px, superposé ≤ 1180 px, feuille en bas sur téléphone ; retour, Échap ; éléments liés
préchargés à l'ouverture et au survol).
**Fiche d'un lieu (2026-12-01, Monsieur : « ça n'a pas fonctionné la fiche »).** Les lieux (restaurants…) sont des
références `turnXbusinessN` : `<Entity ref value={…name}/>` sans valeur littérale, ou `\ue200entity\ue202["turn…business7","Nom"]`
(référence d'abord). `_ENTITY_JS` reconnaît les deux formes et lit dans les métadonnées de la réponse l'action
`open_entity_detail` (requête, catégorie `local_business`, `extraParams`, envoyés comme le fait l'interface avec
`genui_place`). La fiche d'un lieu arrive en deux messages : `_sse_messages` les lit tous, `_panel_side` prend dans le
premier `entity_metadata` → `panel.place` (`_place_facts` : note, avis, prix, adresse, téléphone, site, lien Maps,
horaires lundi → dimanche) et ses photos pour le carrousel. Le Portal affiche « ouvert / fermé · ferme à… » à l'heure de
celui qui regarde, Itinéraire / Appeler / Site web, adresse et téléphone en clair, horaires dépliables.
**Fiche complétée (2026-11-30, « on y est loin encore… vidéos YouTube, carrousel, deep black, vitesse »).** ChatGPT ne
met une bande-annonce et un carrousel d'ouverture que dans certaines versions d'une fiche (vérifié en faisant défiler sa
propre fiche GTA VI : aucune vidéo). `_entity_enrich` complète : carrousel d'ouverture = l'`image_group` du début
(`images[].image_result`, `panel.hero`), sinon ses requêtes, sinon le nom de l'élément (+ désambiguïsation), cherchés par
`search_lite.media_images` (page d'images Bing en grand format paysage, sans clé ni quota, copie Bing 1280×720 ; Brave
images en secours, 2 000 requêtes par mois) ; pour une œuvre (catégorie jeu, film, série, musique) sans vidéo, la
bande-annonce ou le clip par `search_lite.media_videos` (page de résultats YouTube, vidéos longues ; Brave vidéos en
secours), placée après la première section (« Bande-annonce » / « Clip »). Cadences partagées `youtube` 0,5 s, `bing` 0,4 s.
Mesuré : fiche complète 1,4–3,5 s côté Browse (ChatGPT 0,7–2,6 s, compléments ≈ 0,5 s en parallèle, images ≈ 0,1 s).
Portal : panneau noir, en-tête flottant (titre visible une fois le titre de la fiche passé), carrousel avec points et
flèches (visionneuse au clic), vidéo lue sur place (lecteur youtube-nocookie chargé seulement au clic), fiches d'une
réponse préchargées dès qu'elle est à l'écran (12 au plus, 3 à la fois). Cache du moteur en v2 (fichiers 0600).

**Réponse figée, fidèle au site (2026-11-29, « on est quand même loin »).** Le Markdown perd les cartes de lieux,
notes, vignettes et pastilles de sources ; `wc.snapshot` fige donc la réponse telle que le service l'affiche : son DOM
copié dans un document inerte (ni script, ni formulaire, ni gestionnaire ; liens ouverts à part), entouré de coquilles
vides de ses ancêtres (leurs classes portent les règles descendantes, remises à plat par `SNAPSHOT_CSS`), avec les seules
règles CSS qui la touchent (≈ 180 Ko au lieu de 4 Mo ; variables et `@property` réduites à celles utilisées), prises
sous le thème sombre (y compris les blocs internes en `data-theme="light"`). Icônes de sprite incorporées, polices des
formules (KaTeX) embarquées, images → `wc-img:N` lues par `_snapshot` (celles déjà lues par `_collect` reçoivent un
`ref`), widgets → `wc-shot:k`. Fichier `reply.html` (kind `html`, `src` = `wc-snapshot`). Une réponse faite seulement
d'une image générée n'a rien à figer. Une réponse réduite à une ligne de progression (« Thinking », « Recherche sur le
web… ») n'est jamais rendue comme terminée (`PROGRESS`).

**Mémoire de Chromium.** `cloakbrowser-max` tient l'onglet permanent et un onglet de conversation : plafond porté à
`MemoryHigh=2560M` / `MemoryMax=3584M` (drop-in `20-memory.conf`, 29/11). À 1 G, le service était repoussé en swap
(pression 96 % dans son cgroup) et les onglets ne répondaient plus.

Le routage (quel service, quelle recette, quelle session) appartient au Walter Router : passerelle walter-llm
`POST /v1/web/converse` (table `web_services`), commande Telegram `/gpt` du plugin Router. Tests réels :
`tests/test_conversation_live.py` (Camoufox réel, interface de chat locale `tests/fixtures/chat_fixture.py` à
génération progressive) — ils valident le mécanisme, pas un service externe. ChatGPT : recette apprise et rejouée sur le
vrai site (activé par le propriétaire malgré l'interdiction d'extraction des conditions d'OpenAI, DECISIONS 2026-11-08).
L'écho est toujours un élément apparu après l'armement, jamais un comptage : les interfaces démontent les anciens tours.
La réponse rendue est ce qui reste affiché à la fin : tous les éléments réponse visibles entre l'écho et le tour
utilisateur suivant (un tour avec outil de ChatGPT affiche d'abord un message d'étape, replié une fois la réponse écrite
dans un second élément).

Contrôles facultatifs déclarés dans la recette (une recette sans eux reste valide ; chaque champ est conservé par la
découverte et la réparation) :
- `model` = `{open, option, effort, effort_attr}` : choix du modèle et du niveau de réflexion. **Facultatif à l'appel** :
  sans `model=`, rien n'est cliqué et le modèle déjà sélectionné dans le service est utilisé. Avec `model="<mots>"`,
  les mots trouvés dans le nom d'une option choisissent le modèle, le reste nomme le niveau (atteint par de vraies
  flèches clavier sur le curseur `effort`, confirmé quand valeur ET libellé ont changé). Nom inconnu ou ambigu :
  erreur listant les modèles et niveaux, niveau de départ remis en place, aucun message envoyé. Le choix persiste
  dans le compte du service.
- `attach` : champ fichier général de la page (jamais une entrée caméra). `files=[chemins]` : octets transmis par
  tranches base64 de 3 Mo (limite 50 Mo par fichier), posés par `DataTransfer` après le collage du texte ; envoi
  quand les boutons désactivés et barres de progression nouvelles ont disparu. Le temps de téléversement du service
  compte comme externe (`upload_ms`).
- `download` : contrôle de téléchargement d'un fichier produit. La page télécharge elle-même (son propre
  `a.click` / `window.open` / `URL.createObjectURL` interceptés le temps de l'appel) ; les images produites (≥ 128 px)
  sont lues directement. Résultat `files = [{name, mime, size, path, kind}]`, écrits en 0600 sous
  `state/browse/conversations/files/<conversation>/<request_id>/`, purgés après 7 jours ; une réponse faite d'une
  image seule est une réponse valide. Le temps où la page attend que le service livre un fichier (`download_ms`) compte
  comme externe. Limite : sur ChatGPT ce contrôle n'a pas d'attribut stable, la recette retient
  son libellé `aria-label` dans la langue de l'empreinte (thaï) ; si elle change, déclarer le nouveau libellé.


## Transcription du service (dictée ChatGPT, 2026-12-14)

`conversation.transcribe(host, capability, audio, mime=, duration_ms=, session=)` (client public
`walter_browse.converse.transcribe`) fait l'appel de la dictée de chatgpt.com (`POST /backend-api/transcribe`, multipart
`file` + `duration_ms` → `{text}`) depuis l'onglet léger de la session (le même que les fiches d'entités, jeton de
`/api/auth/session`), comme la page connectée de Monsieur. `audio=None` prépare seulement l'onglet et la connexion.
WebM/Opus et WAV acceptés ; ≤ 4 Mio par enregistrement. Utilisé par la dictée en direct du Portal via walter-llm
(adaptateur `WebDictation`, README de `cognition/router/llm`). Après une modification : redémarrer walter-llm (il importe
Browse dans son processus).

## Dot, l'agent ChatGPT persistant de Monsieur (2026-12-14)

`runtime/dot.py` (client public `walter_browse.converse.dot(op, …)`, ops `info`, `messages`, `file`, `send`, `answer`) :
Dot est un salon de messagerie (chatgpt.com/dots/…), pas un échange question/réponse. Lecture = API JSON de la session
connectée, depuis l'onglet léger (`/backend-api/tbo` → `messaging_room_id`, `/backend-api/messaging/rooms/<salon>/messages
?limit=N[&before=id]`, les N derniers dans l'ordre ; N ≤ 30 sinon 422, et le « ~ » de l'id encodé dans `before`, vérifié 16/12 ; les choix numérotés de Dot sont dans `message_metadata.option_picker.options` → `choices`) : messages normalisés (auteur owner|dot, Markdown, pièces jointes
`file`/`link`, autorisation `approval` avec ses choix). Envoi = seulement par la page (le POST porte un
`OpenAI-Sentinel-Token` que la page calcule) : le texte est collé dans la saisie de la page Dot puis Entrée, et confirmé
dans l'API. Autorisation = clic sur son bouton dans la page (« Allow once », « Allow for this session », « Always
allow » + confirmation, « Deny »). L'onglet Dot se ferme après 15 min sans usage. Une requête au service prend ~1 s
quelle que soit sa taille (mesuré le 14/12). Utilisé par walter-llm `POST /v1/web/dot` (règle `web_services.dot`) et
le moteur (`walter_engine/dot.py`, conversation Dot du Portal).

## Choix de la voie par intention et ressource (2026-11-27)

`runtime/universal_router.py`, sans modèle. La sonde HTTP décide d'abord. Pour une lecture, elle lit jusqu'à 2 Mo, au lieu de 256 Ko pour une extraction.

**Servi par la sonde :**
- le JSON ;
- le HTML statique qui a au moins 120 caractères de texte. Le texte d'un `<noscript>` compte quand la page n'a pas le sien : ai.google.dev met toute la page en Markdown dans `<noscript><pre>` ;
- le Markdown, le texte brut, `llms.txt` et le XML (`TEXT_CONTENT_DIRECT`).

**Coquille d'application.** Quand le texte est court dans une page lourde en scripts, ce sont des menus et non le contenu : le navigateur rend la page.

**Ordre des tentatives :**
- Une **lecture** (`content_only`) ne commence pas par Scrapling, qui attend jusqu'à 30 s une réponse JSON du site : elle passe directement par Camoufox. Camoufox s'arrête dès que le texte rendu est présent et stable.
- Une **extraction** garde Scrapling en premier, puisque son rôle est de capter les API.

**Erreurs :**
- **404 et 410** sans marque anti-robot, sur une page jamais lue : réponse immédiate « page not found » (`NOT_FOUND`). `mode="camoufox"` force quand même une lecture.
- **5xx** (sauf 503, traité comme un défi anti-robot) : une seule tentative de navigateur (`SERVER_ERROR_ONE_ATTEMPT`).

**Apprentissage par domaine** (`ProfileIndex.observe_route` / `domain_hint`) :
- Il est tenu par type d'opération (`read` / `extract`) et par voie, avec les chemins distincts.
- Une voie qui a marché sur au moins 2 pages du domaine passe en tête.
- Une voie qui a échoué sur au moins 2 pages, sans jamais réussir, passe en dernier, sans être retirée.
- Les observations de plus de 30 jours sont oubliées.
- Le profil de la page elle-même reste prioritaire.

**Temps :**
- `elapsed_s` donne l'accès complet ;
- `last_attempt_s` donne la dernière tentative ;
- chaque tentative a son `elapsed_s` ;
- `probe.probe_s` donne la durée de la sonde.

**Texte libre (27/11) :**
- une demande dont tous les champs sont du texte libre (faits, conclusions, citations, résumé, liens, références…) est acquise comme une lecture, par la voie qui convient à la ressource, sans Scrapling ni attente JSON ;
- l'appelant tire les champs du contenu (`records[0].content`) ; les liens demandés viennent des ancres de la page (`records[0].links`) ;
- restent des extractions structurées : un champ de donnée (prix, note, sku…), une liste (`min_records` > 1), un profil, une capacité, un moteur explicite.

**Recherches simultanées (27/11, `runtime/search_pace.py`) :**
- une cadence par fournisseur, partagée par tous les appels (conversations, portes, sous-agents) au moyen d'un verrou de fichier dans `state/browse/search-pace/` ; pas de service ;
- la cadence suit les limites déclarées par le fournisseur (`X-RateLimit-*`) ; le plan Brave actuel est d'une requête par seconde et de 2 000 par mois, et un quota mensuel épuisé ferme le fournisseur jusqu'à sa remise à zéro ;
- les départs sont espacés, mais les requêtes restent en vol en parallèle ; au-delà de 20 s d'attente, la recherche prend le secours (DuckDuckGo, avec sa propre cadence) ;
- les erreurs temporaires (429, 5xx, délai dépassé) donnent au plus 3 tentatives ; chaque nouvelle tentative reprend un tour dans la file, après la remise à zéro annoncée, donc jamais en rafale ;
- `pacing` (`waited_s`, `retries`) figure dans le résultat.
