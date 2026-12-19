"""Telegram call transport: Walter's own Telegram user account (MTProto, Telethon) and its private calls (NTgCalls
through py-tgcalls; the call is end-to-end encrypted by Telegram's own key exchange, never by us).

Audio crosses this layer as raw PCM s16le 48 kHz mono, 10 ms frames, both ways (external media source / sink): no
file, no ffmpeg, nothing recorded. The transport knows nothing of models, the engine or the policy — the service
decides; it only reports calls (incoming, ended) and moves frames.

Same interface as `FakeTransport` (tests, simulated calls): start, stop, accept, decline, dial, send_audio, hangup,
and the callbacks on_incoming(user_id), on_audio(user_id, frame), on_ended(user_id, reason)."""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger("walter-voice.transport")

RATE, CHANNELS = 48000, 1


class NotAuthorized(Exception):
    """The account's session is missing, revoked or expired: a new sign-in is needed."""


class CallFailed(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class TelegramTransport:
    def __init__(self, api_id: int, api_hash: str, session: str):
        self.api_id, self._api_hash, self._session = int(api_id), api_hash, session
        self.on_incoming = self.on_audio = self.on_ended = None
        self.client = self.calls = None
        self.me = None
        self.active: set[int] = set()

    @staticmethod
    def client_for(api_id: int, api_hash: str, session: str = ""):
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        return TelegramClient(StringSession(session), int(api_id), api_hash, device_model="W.Alter (serveur)",
                              system_version="Linux", app_version="walter-voice 1.0", lang_code="fr",
                              system_lang_code="fr", receive_updates=True)

    async def start(self) -> dict:
        from pytgcalls import PyTgCalls
        from pytgcalls.types import ChatUpdate, StreamFrames
        from pytgcalls.types.stream import Direction

        self.client = self.client_for(self.api_id, self._api_hash, self._session)
        self._api_hash = self._session = None              # kept by the client only, never printed
        await self.client.connect()
        if not await self.client.is_user_authorized():
            await self.client.disconnect()
            raise NotAuthorized("session not authorised")
        self.me = await self.client.get_me()
        try:   # the session string keeps no peer cache: relearn the access hashes (needed to dial him) from the
            # account's contacts (kept even if he archives or deletes the chat) and its known chats
            from telethon.tl.functions.contacts import GetContactsRequest
            await self.client(GetContactsRequest(hash=0))
            await self.client.get_dialogs(limit=100)
        except Exception as e:  # noqa: BLE001
            log.warning("peers not loaded: %s", type(e).__name__)
        self.calls = PyTgCalls(self.client)

        @self.calls.on_update()
        async def _update(_, update):
            try:
                if isinstance(update, StreamFrames):
                    if update.direction == Direction.INCOMING and self.on_audio:
                        for f in update.frames:
                            self.on_audio(update.chat_id, f.frame)
                elif isinstance(update, ChatUpdate):
                    st = update.status
                    if st & ChatUpdate.Status.INCOMING_CALL:
                        if self.on_incoming:
                            await self.on_incoming(update.chat_id)
                    elif st & ChatUpdate.Status.DISCARDED_CALL or st & ChatUpdate.Status.BUSY_CALL:
                        self.active.discard(update.chat_id)
                        if self.on_ended:
                            await self.on_ended(update.chat_id, "busy" if st & ChatUpdate.Status.BUSY_CALL else "remote_hangup")
                    elif st & ChatUpdate.Status.MIGRATE_TO_CONFERENCE_CALL:
                        log.warning("a private call migrated to a conference call: not supported, ended")
                        if self.on_ended:
                            await self.on_ended(update.chat_id, "conference_unsupported")
            except Exception:  # noqa: BLE001 — one bad update never stops the transport
                log.exception("transport update")

        await self.calls.start()
        return {"user_id": self.me.id, "first_name": getattr(self.me, "first_name", None) or "",
                "username": getattr(self.me, "username", None) or "", "phone": getattr(self.me, "phone", None) or ""}

    async def rename(self, first: str, last: str = "") -> dict:
        """The account's own profile name (what anyone without it in their contacts sees)."""
        from telethon.tl.functions.account import UpdateProfileRequest
        me = await self.client(UpdateProfileRequest(first_name=first, last_name=last))
        self.me = me
        return {"first_name": me.first_name or "", "last_name": me.last_name or ""}

    async def keep_contact(self, user_id: int, name: str) -> bool:
        """Save him in the account's contacts once he is known, so a hidden or deleted chat never makes him unreachable."""
        from telethon.tl.functions.contacts import AddContactRequest
        try:
            peer = await self.client.get_input_entity(user_id)
            user = await self.client.get_entity(peer)
        except (ValueError, TypeError):
            return False
        if getattr(user, "contact", False):
            return True
        await self.client(AddContactRequest(id=peer, first_name=name, last_name="", phone="",
                                            add_phone_privacy_exception=False))
        return True

    async def greet(self, user_id: int, text: str) -> None:
        """A first text message from the account, so its private chat (and its call button) shows on his side."""
        try:
            peer = await self.client.get_input_entity(user_id)
        except (ValueError, TypeError):
            raise CallFailed("unknown_peer") from None
        await self.client.send_message(peer, text)

    def _stream(self):
        from pytgcalls.types import MediaStream
        from pytgcalls.types.raw import AudioParameters
        from pytgcalls.types.stream import ExternalMedia
        return MediaStream(ExternalMedia.AUDIO, AudioParameters(RATE, CHANNELS), video_flags=MediaStream.Flags.IGNORE)

    async def _media(self, user_id: int, timeout: int) -> None:
        from pytgcalls.types import CallConfig, RecordStream
        from pytgcalls.types.raw import AudioParameters
        await self.calls.play(user_id, self._stream(), CallConfig(timeout=timeout))
        await self.calls.record(user_id, RecordStream(audio=True, audio_parameters=AudioParameters(RATE, CHANNELS)))
        self.active.add(user_id)

    async def accept(self, user_id: int) -> None:
        try:
            await self._media(user_id, 30)
        except Exception as e:  # noqa: BLE001
            raise CallFailed(_reason(e)) from None

    async def decline(self, user_id: int) -> None:
        try:
            await self.calls.leave_call(user_id)
        except Exception:  # noqa: BLE001 — already gone
            pass

    async def dial(self, user_id: int, ring_timeout: int) -> None:
        """Ring him; returns when he picked up and media flows, raises CallFailed(declined|busy|no_answer|…)."""
        try:
            await self._media(user_id, ring_timeout)
        except Exception as e:  # noqa: BLE001
            raise CallFailed(_reason(e)) from None

    async def send_audio(self, user_id: int, frame: bytes) -> None:
        from pytgcalls.types import Device
        await self.calls.send_frame(user_id, Device.MICROPHONE, frame)

    async def hangup(self, user_id: int) -> None:
        self.active.discard(user_id)
        try:
            await self.calls.leave_call(user_id)
        except Exception:  # noqa: BLE001
            pass

    async def stop(self) -> None:
        for uid in list(self.active):
            await self.hangup(uid)
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass

    async def connected(self) -> bool:
        return bool(self.client and self.client.is_connected() and await self.client.is_user_authorized())


def _reason(e: Exception) -> str:
    name = type(e).__name__
    return {"CallDeclined": "declined", "CallBusy": "busy", "TimedOutAnswer": "no_answer",
            "CallDiscarded": "remote_hangup"}.get(name, name)


class FakeTransport:
    """A simulated Telegram (tests, `walter-voice simulate`): the far end is a script."""

    def __init__(self, answer: str = "answer"):
        self.on_incoming = self.on_audio = self.on_ended = None
        self.sent: list[bytes] = []
        self.answer = answer
        self.events: list[tuple] = []
        self.active: set[int] = set()

    async def start(self) -> dict:
        return {"user_id": 1, "first_name": "Walter", "username": ""}

    async def rename(self, first: str, last: str = "") -> dict:
        self.events.append(("rename", first, last))
        return {"first_name": first, "last_name": last}

    async def keep_contact(self, user_id: int, name: str) -> bool:
        self.events.append(("contact", user_id))
        return self.answer != "unknown_peer"

    async def greet(self, user_id: int, text: str) -> None:
        if self.answer == "unknown_peer":
            raise CallFailed("unknown_peer")
        self.events.append(("greet", user_id))

    async def accept(self, user_id: int) -> None:
        self.events.append(("accept", user_id))
        self.active.add(user_id)

    async def decline(self, user_id: int) -> None:
        self.events.append(("decline", user_id))

    async def dial(self, user_id: int, ring_timeout: int) -> None:
        self.events.append(("dial", user_id))
        if self.answer != "answer":
            raise CallFailed(self.answer)
        self.active.add(user_id)

    async def send_audio(self, user_id: int, frame: bytes) -> None:
        self.sent.append(frame)

    async def hangup(self, user_id: int) -> None:
        self.events.append(("hangup", user_id))
        self.active.discard(user_id)

    async def stop(self) -> None:
        self.events.append(("stop",))

    async def connected(self) -> bool:
        return True

    # the far end
    async def ring(self, user_id: int) -> None:
        await self.on_incoming(user_id)

    def speak(self, user_id: int, frame: bytes) -> None:
        self.on_audio(user_id, frame)

    async def remote_hangup(self, user_id: int) -> None:
        self.active.discard(user_id)
        await self.on_ended(user_id, "remote_hangup")
