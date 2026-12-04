---
name: telegram-native-call-maintenance
description: Use when troubleshooting or changing W.Alter's native Telegram calls, including /appel refusals, owner reachability after chat deletion, and safe redeployment of the voice service and Telegram bot.
---

## Locate the failing layer

1. Run `walter-voice status`. Inspect only relevant, redacted excerpts from `journalctl -u walter-voice -u walter-telegram --since '-10 min' --no-pager`. Do not dump session strings, secret values, or caller identifiers.
2. Keep the two Telegram interfaces separate: `/walter/core/interfaces/telegram/bot.py` provides the visible text bot and Menu → `/appel`; the dedicated Telegram user account handles native call signaling in `/walter/core/interfaces/voice/walter_voice/transport.py`. Inspect `service.py` for call lifecycle and `policy.py` for outgoing decisions. A bot refusal message can reflect local policy, not a Telegram rate limit. Check `grep -n -A8 'CALL_REFUSALS =' /walter/core/interfaces/telegram/bot.py` and match the refusal to the actual decision before changing anything.

## Preserve the owner contact and call policy

- Keep Monsieur saved as a contact on the dedicated calling account. A serialized Telegram session does not preserve the peer cache; relying on the dialog list to relearn the owner's access hash makes outgoing calls fragile after chat deletion. Inspect the contact refresh in `service.py` and peer resolution in `transport.py`. Verify reachability after reconnect without depending on the chat being visible. Do not merge the calling account with the text bot. Use the existing Secrets integration for credentials.
- Preserve the trigger distinction in `walter_voice/policy.py`: `owner_request` and owner-created `scheduled` calls bypass frequency caps, quiet hours, and suppression after unanswered calls. Keep owner authorization, service enablement, and busy checks. Autonomous calls remain disabled; autonomous-only policy must not count owner-requested or owner-scheduled calls against its limits. Check `/walter/docs/DECISIONS.md` before changing policy. Do not invent a replacement numeric guard for owner calls.
- Update matching refusal text in `bot.py` when a reason changes. Inspect the whole dictionary when removing a key: a source line may contain multiple mappings. Update both decision tests and simulated service tests so they agree about whether a call is placed or refused.

## Test and deploy

1. Run `(cd /walter/core/interfaces/voice && venv/bin/python -m pytest -q tests)` and `(cd /walter/core/interfaces/telegram && walter-python -m pytest -q tests)`. The session passed 30 voice and 26 bot tests. Cover repeated owner requests, scheduled calls during quiet hours or after missed calls, and stranger rejection before any realtime model session opens. To check the rejection event, search by kind rather than asserting it is the last event: background owner-contact maintenance can append an event concurrently. Also assert that the stranger ID is absent from the serialized event log.
2. Immediately before restarting, check `walter-voice status` for an active call (`en appel`) and run `(cd /walter/core && walter-python -c 'from walter_platform import deploy; print(deploy.turns_in_flight())')`. Treat `None` as busy. For a nonzero count, inspect `walter-memory runs list --limit 20` locally and distinguish internal runs from user-facing Telegram turns; do not restart during an active call or while an affected turn is in flight. Do not assume a turn survived a restart just because the service came back.
3. Restart only the affected unit(s): `systemctl restart walter-voice` and, if the bot changed, `systemctl restart walter-telegram`. Check `systemctl is-active walter-voice walter-telegram` and poll `walter-voice status` until it reports `ready`. Recheck recent service logs. With Monsieur's agreement, verify Menu → `/appel`, an incoming native call, and two-way audio. Report any untested case separately; a ready status or simulated test does not prove long-call stability.

## Verify caller identity, repair realtime setup, and lock the voice model

1. Separate a wrong caller label from a failed call. From `/walter/core/interfaces/voice`, run `walter-voice status`, then check only the voice account's profile name with `venv/bin/python -c 'from walter_voice import __main__ as m, settings; print(m._ctl(settings.load(), "GET", "/status").get("account", {}).get("first_name"))'`. Use the authenticated CLI helper rather than a bare curl to the control port. If the account already says `W.Alter`, do not rename or reauthenticate it: check the recipient's Telegram contact and synced phone address book for a saved label that overrides the profile name.
2. If the last outgoing call ended `failed:no_realtime_route` before ringing, correlate `journalctl -u walter-voice -u walter-llm --since '<start>' --until '<end>' --no-pager` with `walter-router route speech_to_speech`. Inspect `/walter/cognition/router/llm/realtime.py` before changing the Telegram login or voice service. A signed-in Telegram account and a valid Router selection do not prove that the provider accepts the WebSocket setup. If isolating the provider, use `/walter/cognition/router/llm/venv/bin/python3` with the gateway adapter and resolve the secrets module path with `walter path secrets` before importing `walter_secrets`; the bare venv could not import it. Read `GEMINI_API_KEY` via `grants.env_value('GEMINI_API_KEY', 'llm')` in memory and never print it. Probe session setup only, not a phone call.
3. For the Gemini Live setup error, keep thinking settings model-specific. Extended Thinking rejected both an omitted thinking level and `MINIMAL` with WebSocket close 1007; `LOW`, `MEDIUM`, and `HIGH` opened successfully. Plain Gemini 3.8 Live rejected the thinking setting. If repairing the adapter, back up `llm/realtime.py` and `tests/test_realtime.py` from `/walter/cognition/router`; set `LOW` for the thinking variant only, preserve the plain model's setup without a thinking level, and test both branches with `cd /walter/cognition/router && walter-python -m pytest -q tests/test_realtime.py`. Do not treat adapter compatibility as authorization to switch the selected model.
4. When Monsieur explicitly requests the Model Library lock, first save the current `models.preferences` row for `task='speech_to_speech'` to a restricted change backup. Read `/etc/walter/database.url` inside `walter-python` with `psycopg`, not by echoing the URL or passing it on the command line. Apply the pin and lock in that order: `walter-router prefer speech_to_speech --pin gemini-3-8-live --note 'Choix de Monsieur : Gemini 3.8 Live pour les appels Telegram' && walter-router lock speech_to_speech on && walter-router route speech_to_speech`. Verify the route selects `gemini-3-8-live`, not the Extended Thinking variant. Do not add a fallback without authorization.
5. Verify the effective model through the same authenticated gateway client as the voice service. From `/walter/core/interfaces/voice`, run the following setup-only probe; it does not dial Telegram:

```bash
timeout 60 venv/bin/python - <<'PY'
import asyncio
from walter_voice import settings
from walter_voice.clients import Realtime

async def main():
    cfg = settings.load()['llm']
    rt = Realtime(cfg['url'], settings.read_token(cfg['token_file'], 'WALTER_LLM_TOKEN'))
    try:
        ready = await rt.open({'instructions': 'test'})
        model = ready.get('model')
        print('Gateway model:', model)
        if model != 'gemini-3-8-live':
            raise SystemExit('Gateway did not select the pinned model')
    finally:
        await rt.close()

asyncio.run(main())
PY
```

If the Router shows the new pin but the gateway still opens the old model, account for the gateway's 10-minute decision cache. Wait for expiry or, when a gateway restart is appropriate, run `systemctl restart walter-llm`, poll `curl -fsS http://127.0.0.1:8894/health`, confirm `systemctl is-active walter-llm`, and rerun the probe. Do not change the pin repeatedly to fix a stale gateway decision.
6. After the route and gateway agree, run `timeout 300 walter-router publish-library` and verify the Portal « Modèles » tab (page `@instance/state/router/portal/index.html`; the public library site was removed 2026-12-04) shows Gemini 3.8 Live with the padlock closed. Report the Router selection, the gateway session result, and the published state separately. A setup-only probe is not evidence that a real Telegram call rang or carried audio.
