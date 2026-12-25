---
name: sagora-webapp-operations
description: Use when debugging, building, deploying or verifying Sagora's web frontend, iPhone standalone installation, TV player or automatic playback source selection on Monsieur's VM.
---

# Sagora webapp operations

## Locate the actual production layers

```bash
cd /apps/sagora
git status -sb
git log -5 --oneline
sed -n '150,175p' docs/EXPLOITATION.md
cat production/web-dist/BUILD production/web-dist/BASE_COMMIT
docker ps --format '{{.Names}} {{.Image}} {{.Status}}' | grep -iE 'sagora|aio|front'
```

- Public origin: `https://sagora.walter-ai.cloud`.
- Reverse proxy and branding: `production/front/nginx.conf`, `production/front/brand/manifest.json`, `production/front/brand/make.py`.
- Frontend sources: `code/packages/web/src/`; compiled output: `code/packages/web/dist/`.
- Live frontend: `production/web-dist/`; dated releases: `production/web-builds/`.
- Playback backend: `code/packages/core/src/jellyfin/`; server routes: `code/packages/server/src/routes/jellyfin/`.
- Family configuration reference: `production/config/famille.json`. Do not assume editing this file alone updates the running configuration.
- Browser regression tests: `production/tests/`.

Read `docs/EXPLOITATION.md` before changing production. Back up affected files under `/user/Lucas/backups/changes/` in a dated task-specific directory. Preserve unrelated working-tree changes.

## Diagnose iPhone standalone mode

Inspect the manifest actually linked by the public HTML, not just conventional root manifest URLs.

```bash
O=https://sagora.walter-ai.cloud
curl -fsS "$O/" | grep -ioE '<(link|meta)[^>]*(manifest|apple-mobile-web-app)[^>]*>'
curl -fsS "$O/jellyfin/web/manifest.json" | python3 -m json.tool
for p in / /jellyfin/web/ /jellyfin/web /web/; do
  echo "== $p"
  curl -sS -D - -o /dev/null "$O$p" | grep -iE '^HTTP|^location|^content-type|^cache-control'
done
cd /apps/sagora
grep -nE 'manifest|jellyfin/web|return 30' production/front/nginx.conf
grep -nE 'start_url|scope|display' production/front/brand/{manifest.json,make.py}
```

Sagora historically linked `/jellyfin/web/manifest.json` while redirecting `/jellyfin/web/` to `/`. A manifest scoped to the old directory puts the actual application outside its installed scope, bringing Safari controls back. Verify `start_url` and `scope` cover `/`, and `display` is `standalone` or the intended installed-app mode. Check both the served manifest and its generator so regeneration cannot revert the fix. Confirm nginx serves the intended branded artifact rather than an upstream manifest.

For individually bind-mounted files, preserve the inode when editing: use Python `open(path, 'w').write(updated)` after asserting the expected old text occurs exactly once. Avoid replacement-by-rename editors on these mounts. Inspect `production/compose.yaml` for mounts and the running container name. Validate nginx configuration before any required reload, then repeat the public HTTP checks.

Ask Monsieur to remove the old Home Screen icon, open the public origin in Safari, use Share → Add to Home Screen, leave « Ouvrir comme app web » enabled if offered, and launch from the new icon. Existing installations can retain old manifest settings. Do not claim real-device verification from HTTP checks alone.

## Trace incorrect automatic source or audio choices

Inspect the selection chain before changing ranking or UI code.

```bash
cd /apps/sagora/code/packages
grep -rnE 'DefaultAudioStreamIndex|ORIGINAL_LANGUAGE|startingAudioLanguage' core/src/jellyfin web/src | head -60
cat web/src/lib/playback/version-languages.ts
sed -n '1,180p' web/src/lib/playback/play.ts
sed -n '85,150p' core/src/jellyfin/track-defaults.ts
grep -nE 'digitalRelease|daysSinceRelease|tolerance' core/src/streams/filterer.ts
grep -nE 'remove|rankedStreamExpressions' core/src/variants/language.ts | head -30
```

- Separate backend candidate filtering and ranking from the browser's final version and audio-track choice. Compare Jellyfin `POST /Items/{id}/PlaybackInfo?userId={uid}` results across relevant profiles and client/device identities. Use authorized local credentials without printing them. The observed local Jellyfin base was `http://127.0.0.1:18085/jellyfin`; verify current port mappings first.
- Do not equate French subtitles with French audio. Test VOSTFR-only releases, explicitly dubbed releases, multi-audio files, default versus first audio tracks, and missing language metadata. Inspect `web/src/lib/playback/{play,show-tracks,track-picks,fallback}.ts` and `web/src/components/version-picker.tsx`.
- Device variants apply before profile variants. Do not clear all `rankedStreamExpressions` to change a language preference: that can erase device-specific rules. Inspect current scores and remove only the inherited language ranks, e.g. `remove rankedStreamExpressions[score=8000]`. The observed VF ranks were 8000, 4000, 2000 and 1000; recheck before reuse.
- Inspect digital-release filtering when otherwise valid sources disappear. The session used `daysSinceRelease >= 60 ? passthrough(quality(streams, 'BluRay REMUX', 'BluRay', 'WEB-DL'), 'digitalRelease') : []` to limit a quality-specific exception to older releases rather than bypassing release checks globally. Treat the age threshold as a configuration decision, not a universal default.
- Keep the running configuration and the repository's sanitized configuration reference consistent. Never commit raw API responses, session state or credentials.

## Build and regression-test before publishing

```bash
set -e
cd /apps/sagora/code/packages/web
pnpm -s typecheck
npx eslint src/lib/playback src/lib/languages.ts
pnpm -s build
test -s dist/index.html
```

Adjust lint targets to the files actually changed. Inspect existing Playwright patterns in `/apps/sagora/production/tests/browser_versions_button.py`. For playback selection, use mocked versions and playback responses so tests neither start real media nor alter viewing history. Run the same regression against the current frontend and the candidate `dist`; establish failure before and success after. For TV menu latency, simulate a slow client during playback, measure key-to-selection latency and verify that eight rapid directional presses advance exactly eight rows. Check whether high-frequency playback progress updates rerender the entire player/menu tree.

## Publish the static frontend

Only after production deployment is authorized and checks pass:

```bash
set -e
cd /apps/sagora/production
OLD=$(cat web-dist/BUILD)
printf 'Previous release: %s\n' "$OLD"
test -d "web-builds/$OLD"
B=$(date -u +%Y%m%d-%H%M%S)
mkdir "web-builds/$B"
cp -a /apps/sagora/code/packages/web/dist/. "web-builds/$B/"
echo "$B" > "web-builds/$B/BUILD"
git -C /apps/sagora rev-parse --short HEAD > "web-builds/$B/BASE_COMMIT"
cp -a "web-builds/$B/." web-dist/
cat web-dist/BUILD web-dist/BASE_COMMIT
curl -fsSL https://sagora.walter-ai.cloud/ -o /dev/null -w '%{http_code} %{url_effective}\n'
```

This deployment copies the build into the existing live directory; rebuilding the whole backend is not required for frontend-only changes. Preserve the previous release ID. `BASE_COMMIT` records HEAD, not uncommitted changes. Repeat browser regressions against the public frontend and check that referenced assets load. If rollback is needed, verify the saved release directory and copy its contents back with `cp -a "web-builds/$OLD/." web-dist/`, then recheck the live site.

## Close out

Update applicable `docs/HISTORIQUE.md`, `docs/EXPLOITATION.md`, `docs/DECISIONS.md` and `docs/ARCHITECTURE.md`. Run the repository scanner on changed configuration and documentation:

```bash
cd /apps/sagora
python3 -I production/secret_scan.py files production/config/famille.json docs/EXPLOITATION.md docs/HISTORIQUE.md docs/DECISIONS.md docs/ARCHITECTURE.md
git diff --check
git status -sb
```

Remove temporary browser authentication state. Report separately whether the change is deployed, committed, browser-tested, simulated on TV, or confirmed on physical hardware. Deployment is not permission to commit or push. Ask Monsieur to close and reopen installed clients to pick up new frontend assets.
