---
name: sagora-account-localization
description: Use when provisioning an independent Sagora account, setting its language preferences, or fixing catalog labels that remain in the template language.
---

## Locate the live installation and supported routes

- If Codex Desktop fails to launch a shell in the inherited workspace, retry with `workdir=/tmp`, `shell=/bin/sh`, and `login=false`. Run `ls -ld /apps/sagora /opt/walter-core` and `hostname` before assuming the shell is on the production VM.
- Load W.Alter context and search skills first. If MCP tools are not exposed, try `walter-skills search 'Sagora compte indépendant préférences de langue' -k 5`. Read `/apps/sagora/docs/EXPLOITATION.md` and `/apps/sagora/code/packages/docs/content/docs/guides/config-profiles.mdx`.
- Use the production admin helper rather than extracting credentials: in Python, `sys.path.insert(0, '/apps/sagora/production/tools'); import aiostreams_dashboard as admin`. Check that `admin.login()` succeeds before using `admin.api(method, path)`. Print status only on auth failure, not login responses, tokens, or complete configs.
- Verify request methods, payloads, and response shapes against the installed source before writing: `cd /apps/sagora/code && rg -n 'router\.(get|post|patch|put)|Users/Configuration|DisplayPreferences|catalogModifications|aliasedConfigurations' packages/server/src/routes/api/{profiles.ts,user.ts,dashboard/index.ts} packages/server/src/routes/jellyfin/{users.ts,system.ts} packages/core/src/config/schema/api.ts`. Check `packages/web/src/lib/settings.ts` for the client settings format.

## Provision and set each language layer separately

1. Look up the requested alias in the profiles API before creating anything. Identify the approved template and verify the target profile resolves to its own configuration before making edits. If the alias already exists, inspect it before deciding whether to resume or stop; do not overwrite an unrelated account or edit the shared template. Take a restricted local backup before production writes. Supply the password through a secret channel or a non-echoing interactive prompt; never put it in a script, command argument, or report.
2. Configure source ranking and player defaults separately. For the Russian-first setup, prioritize Russian dub, then original audio and English; enable automatic subtitles and rank Russian before English. Verify the saved settings for both layers; a saved order does not guarantee that any particular source contains those tracks.
3. Set the TMDB metadata locale independently (for example `ru-RU` for Russian); inspect `packages/core/src/presets/tmdb.ts` for the current option. This changes catalog metadata, not the app menus or inherited custom labels.
4. Check which menu translations are shipped by the active web build: `cat /apps/sagora/production/web-dist/BUILD; rg -ao --no-filename '\./[a-zA-Z-]{2,9}\.po' /apps/sagora/production/web-dist/static/js | sort -u`. If the requested locale is absent, disclose that limitation and verify the fallback rather than claiming the interface was translated. The build checked in this session supported an English fallback but did not ship Russian menus.

## Fix and verify inherited catalog labels

- If only headings such as `Populaire` or `Année` remain French, inspect the target configuration's `catalogModifications` and the authenticated Jellyfin `Users/<id>/Views` response before changing the menu locale. Trace label resolution in `packages/core/src/main/setup.ts`, `packages/core/src/main/catalog.ts`, and `packages/server/src/routes/jellyfin/{context.ts,library.ts}`.
- Change only the matching name overrides in the target's independent configuration. For Russian, the observed mappings were `tmdb.top`: `Populaire` → `Популярное`; `tmdb.year`: `Année` → `Год`; `tmdb.language`: `Langue` → `Язык`; `tmdb.trending`: `В тренде`. Apply matches to both movie and series entries. Match by catalog ID and type rather than globally replacing text; preserve all other options. Abort on ambiguous or unexpected matches and make reruns no-ops when labels already match.
- Read the saved target config back, then authenticate as that account and verify the names returned by the live public Sagora service in the account's views, for both movies and series. Confirm login and player preferences too if provisioning the account. In Python use `urllib.request.urlopen(req, timeout=...)` or `opener.open(req, timeout=...)` with an opener from `urllib.request.build_opener()`; `urllib.request.open()` does not exist.
- If stored values are correct but live views are stale, poll the authenticated endpoint roughly every three seconds for up to 40 seconds before retrying any write. The Jellyfin gateway caches resolved configuration; do not restart production or overwrite again just because the first read is stale. Once the live views agree, ask the user to reload the page if their browser still shows the old labels.
