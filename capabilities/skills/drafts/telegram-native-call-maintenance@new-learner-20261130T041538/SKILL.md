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
