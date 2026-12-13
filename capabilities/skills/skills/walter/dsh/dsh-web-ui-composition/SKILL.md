---
name: dsh-web-ui-composition
description: Use when customizing W.Alter’s DSH web interface, removing interface controls, or preserving UI changes through harness regeneration.
---

## Locate the running interface and its composition

Read the relevant Walter procedure before infra changes. Inspect live state rather than assuming the installed package or generated profile is authoritative:

```bash
systemctl cat dsh-web.service
cat /opt/dsh/package.json
cat /opt/dsh/home/profiles/web/package.json
cat /opt/dsh/home/profiles/web/cordis.yml
cat /opt/dsh/home/profiles/web/cordis.patch.yml
```

The observed installation uses `/opt/dsh/node_modules/.bin/dsh`, `DSH_HOME=/opt/dsh/home`, and profile `web`. The production service listens on loopback; Tailscale exposes port 3080. Preserve that access arrangement.

`cordis.yml` is an empty root composed from bundles and patches. Customize through the composition and patch mechanisms, not by editing that root or installed package bundles.

## Separate generated settings from instance settings

Inspect the `# walter:dsh-web` managed fence before changing the web profile. Find the generator through the module interface:

```bash
walter path core
```

Within that returned directory, locate the implementation:

```bash
rg -n 'DSH_WEB_OFF|_dsh_web_profile|walter:dsh-web' .
```

Shared UI disables belong in the Walter core composition. Instance-specific display name and greeting belong in instance configuration. Do not add permanent duplicates outside the managed fence: regeneration can overwrite managed edits, and duplicate rows obscure ownership.

The session’s final integration placed shared disables in `DSH_WEB_OFF` in the core composition, commit `5880a06`. The generated profile retained the connection row and the instance-specific `walter-ui` insertion outside the fence. Verify current ownership before changing it.

## Inspect plugin dependencies before removing controls

Use installed READMEs, package manifests, and client registrations to identify the plugin responsible for a control:

```bash
cd /opt/dsh/node_modules/@deepseek-ai
rg -n 'ui-model-selection|ui-agent-preset|ui-plugin-manager' --glob package.json
rg -n 'register|panellist|conversation.composer' dsh-client-ui-sidebar/lib/client.js dsh-client-ui-model-selection/lib/client.js
```

Inspect whether matches represent runtime requirements or development dependencies. Disable the responsible plugin in the composition rather than merely hiding its DOM with CSS. Check related settings pages and required services before disabling anything.

The verified lean interface disabled these ten plugin IDs:

- `ui-brand-official`
- `ui-model-selection`
- `ui-agent-preset`
- `ui-plugin-manager`
- `ui-settings-plugin-inventory`
- `ui-settings-plugins`
- `ui-settings-shell`
- `ui-settings-agent-loop`
- `ui-settings-subagent`
- `ui-settings-web-search`

Treat this list as an observed working preset, not a requirement for every customization.

For large minified bundles, use narrow `rg` searches or a small Python parser. Complex contextual regular expressions hit the installed grep implementation’s complexity limit during this session.

## Validate in isolation, then verify production

Back up affected files under the instance’s `backups/changes` directory before modifying them. Use a per-session scratch directory and a copied DSH home for staging. Inspect copied patches for absolute references to the production home before launching the copy.

Run staging through a systemd unit, with its own `DSH_HOME`, loopback address, and unused port; this session used unit `walter-ui-dev` on port 3091. Stop staging before applying the reviewed composition to production.

After applying through the current harness procedure:

```bash
systemctl restart dsh-web
systemctl is-active dsh-web
journalctl -u dsh-web --since '-2 minutes' --no-pager
```

Verify the real tailnet endpoint on port 3080 in an authenticated browser. Check the home view, an existing conversation, settings, and the composer. Confirm requested controls disappeared, the French W.Alter branding remains, and typing enables the send button. Clear test text afterward; testing button activation does not require sending a message.

Repeat browser verification after harness regeneration. A successful service restart alone does not establish that generated configuration preserved the UI changes. Coordinate ownership when another session is editing the same profile or composition.

## Modifier le compositeur Portal : Bitwarden et pièces jointes

1. Travailler dans `/walter/core/engine`. Examiner `walter_engine/ui/{index.html,app.js,style.css}` pour le compositeur, `walter_engine/{server,devtools,api,engine}.py` pour le transport et la soumission. Partir de `git -C /walter/core/engine status --short` et préserver les changements existants.
2. Pour ignorer Bitwarden, poser `data-bwignore` sur le champ de saisie et les autres champs Portal concernés. Regrouper le bouton `+` (sélecteur multiple), le collage de fichiers et le glisser-déposer dans la même file de pièces jointes. Laisser le collage de texte natif, afficher les fichiers en attente avec retrait individuel et ne pas soumettre le message avant la fin de leurs transferts. Un dossier doit être compressé avant l'envoi.
3. Réutiliser `POST /tools/upload` pour les fichiers, par morceaux de 16 Mio, plutôt que d'encoder les fichiers dans le JSON de soumission (`MAX_BODY = 1 << 20` dans `server.py`). Vérifier que les fichiers restent sous `/user/Lucas/state/core/engine/native/web/uploads`, avec permissions `0600`, et que la soumission n'accepte que des références à des fichiers finalisés et autorisés. Vérifier séparément les deux routes : W.Alter doit pouvoir lire l'image via les racines média de Context ; `gpt-web` doit joindre le vrai fichier au navigateur distant, pas lui transmettre seulement son chemin VM.
4. Après chaque modification d'un asset versionné, rafraîchir son hash dans `index.html`. Pour `style.css` : `cd /walter/core/engine/walter_engine/ui; h=$(sha256sum style.css | cut -c1-10); sed -i -E "s#/ui/style.css\?v=[0-9a-f]+#/ui/style.css?v=$h#" index.html`. Faire de même pour chaque JS modifié dont l'URL porte `?v=`. Demander ensuite un rechargement du Portal.
5. Pour un changement Python, attendre que `/user/Lucas/state/core/engine/native/active.json` soit `[]` sur deux lectures espacées de cinq secondes. Si le moteur reste occupé, différer plutôt que couper un tour. Puis lancer `systemctl restart walter-engine`, contrôler `systemctl show walter-engine -p ActiveState -p ActiveEnterTimestamp` et consulter `journalctl -u walter-engine -n 30 --no-pager`. Vérifier le nouveau timestamp, pas seulement l'état `active`.
6. Avec un principal de test, téléverser une image synthétique et soumettre un tour par route. Exiger une réponse qui prouve la lecture de l'image (par exemple reconnaître un triangle vert), pas seulement un HTTP 200. Un timeout client ne prouve pas l'échec du tour : vérifier `active.json`, puis le journal correspondant sous `/user/Lucas/state/core/engine/native/sessions/` avant de relancer. Dans les JSONL, sauter les entrées dépourvues de `time`. Supprimer seulement les uploads créés pour le test. Distinguer ces essais moteur d'un essai `+`/collage/dépôt dans le Portal de Monsieur ; faire confirmer Bitwarden dans son navigateur, où l'extension est présente.

## Maintain and verify Portal live dictation

1. Work in `/walter/core/engine/walter_engine`: the composer is in `ui/index.html`, `ui/app.js`, and `ui/style.css`; the authenticated browser routes are in `server.py`. Back up the four files before editing. Inspect the existing routes with `grep -nE 'WebSocketRoute|/stt|def fenced' server.py`. Keep `/stt/live` for streaming through the Router's `stt_live` poste and `/stt` for recorded-audio fallback through `stt`. Reuse the Portal's authentication and same-origin fencing for the relay; keep provider credentials in `walter-llm`, never in browser JS. For fallback format handling, compare the existing Telegram implementation in `/walter/core/interfaces/telegram/bot.py` and test both Chromium WebM/Opus and Safari MP4/AAC.
2. Keep the textarea visible. Snapshot the exact original draft before recording; append dictation to it and replace only the active interim suffix when a partial is revised. Cancel or Escape must restore the exact original draft; confirm or Enter must keep the transcription without sending the message. Render the waveform and timer in part of the composer row. Hide `#attach-btn` with `visibility:hidden`, not `display:none`, during dictation so the textarea does not jump horizontally.
3. Run `cd /walter/core/engine && walter-python -m pytest -q tests/test_native_engine.py`. After the final JS or CSS edit, refresh the asset versions: `cd /walter/core/engine/walter_engine/ui && for f in style.css app.js; do h=$(sha256sum "$f" | cut -c1-10); sed -i -E "s#/ui/${f}\?v=[0-9a-f]+#/ui/${f}?v=${h}#" index.html; done`. Static files are served directly; a CSS or JS fix does not require a service restart.
4. Before restarting for backend changes, check `ss -tn state established '( sport = :8894 )'` and inspect engine sessions via authenticated `POST http://127.0.0.1:8895/v1` with `{"version":1,"op":"session.list"}`. Read the token from `/user/Lucas/bootstrap/engine/api.token` without printing it or enabling shell tracing. Validate the response shape before inspecting session states: the earlier idle check failed by calling `.get()` on a string. A parse failure is not evidence of idleness. Once idle, restart only the services whose backend changed (`systemctl restart walter-llm walter-engine` when both changed). Check `systemctl is-active` for the restarted services, HTTP 200 at `http://127.0.0.1:8894/health`, and HTTP 401 at `http://127.0.0.1:3080/` without a Portal login.
5. Exercise the authenticated HTTPS Portal in real Chromium with Playwright and a simulated mic. Convert an approved local speech sample with `ffmpeg -loglevel error -y -i "$SAMPLE" -ar 48000 -ac 1 /tmp/portal-dictation.wav`; use Chromium flags `--use-fake-ui-for-media-stream`, `--use-fake-device-for-media-stream`, and `--use-file-for-fake-audio-capture=/tmp/portal-dictation.wav`. Start with a nonempty draft. Verify text appears before Stop, interim revisions do not duplicate text, the waveform does not shift the textarea, confirm keeps text without sending, and cancel restores the draft. Test a second dictation and the batch fallback separately. For device validation, reload `https://portal.walter-ai.cloud`; microphone capture requires a secure context, and the fake-mic test does not validate the user's device permissions.
6. Verify the provider actually used rather than inferring it from a model name or Router ranking: `grep '"stt_live"' /user/Lucas/logs/walter-llm.jsonl | tail -n 3 | walter-python -c 'import json,sys; [print(d.get("ts"),d.get("model_id"),d.get("provider"),d.get("ok")) for d in map(json.loads,sys.stdin)]'`. The deployed live path observed in this session was `gemini-transcribe-live-1` via `google-ai-studio`; MAI Transcribe 2.5 via OpenRouter was the batch fallback, not the live provider.
