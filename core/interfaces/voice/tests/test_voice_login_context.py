"""Unit — the one-time sign-in (values never echoed, never kept; the session goes only to the store) and the call's
opening context (Soul, communication profile, call rules, memory, recent messages)."""
import asyncio

import aiohttp
import pytest

from walter_voice import context, login


class FakeMe:
    first_name, username, id = "W.Alter", "walter_test", 7


class FakeSession:
    def save(self):
        return "1SESSION-STRING"


class FakeClient:
    def __init__(self, need_password=False):
        self.need_password = need_password
        self.session = FakeSession()
        self.calls = []
        self.connected = False

    async def connect(self):
        self.connected = True

    async def disconnect(self):
        self.connected = False

    async def qr_login(self):
        raise RuntimeError("no qr in tests")

    async def send_code_request(self, phone):
        self.calls.append(("code_request", phone))

    async def sign_in(self, phone=None, code=None, password=None):
        from telethon.errors import SessionPasswordNeededError
        self.calls.append(("sign_in", bool(code), bool(password)))
        if code and self.need_password:
            raise SessionPasswordNeededError(request=None)

    async def get_me(self):
        return FakeMe()


def test_code_then_2fa_stores_the_session_and_never_echoes_values():
    async def go():
        stored, done = [], []
        client = FakeClient(need_password=True)
        flow = login.LoginFlow(lambda: client, expires_min=1, store=lambda v, update: stored.append((v, update)),
                               on_done=lambda: _append(done))
        await flow.open()
        runner = await login.serve(flow, "127.0.0.1", 0)
        port = runner.addresses[0][1]
        base = f"http://127.0.0.1:{port}"
        async with aiohttp.ClientSession() as s:
            assert (await s.get(f"{base}/wrong-token")).status == 404
            page = await (await s.get(f"{base}/{flow.token}")).text()
            assert "Numéro du compte" in page
            r = await s.post(f"{base}/{flow.token}/phone", data={"phone": "+66 81 234 5678"})
            page = await r.text()
            assert "Code reçu" in page and "81 234" not in page and "+6681" not in page
            page = await (await s.post(f"{base}/{flow.token}/code", data={"code": "12345"})).text()
            assert "deux étapes" in page and "12345" not in page
            page = await (await s.post(f"{base}/{flow.token}/password", data={"password": "s3cr3t-pw"})).text()
            assert "Compte connecté : W.Alter (@walter_test)" in page and "s3cr3t" not in page
            r = await s.get(f"{base}/{flow.token}")
            assert r.headers["Cache-Control"] == "no-store" and "frame-ancestors" not in r.headers.get("CSP", "")
        assert client.calls[0] == ("code_request", "+66812345678")
        assert stored == [("1SESSION-STRING", True)] and done == [1] and not client.connected
        await runner.cleanup()
    asyncio.run(go())


async def _append(lst):
    lst.append(1)


def test_expired_page_offers_nothing():
    flow = login.LoginFlow(lambda: None, expires_min=0)
    flow.expires = 0
    assert "Lien expiré" in login.render(flow, "/x") and "<form" not in login.render(flow, "/x")


def test_context_build_uses_every_part(monkeypatch, tmp_path):
    monkeypatch.setattr(context, "soul_parts", lambda: [("engine", "Je suis Walter."), ("engine-conduct", "Conduite.")])
    monkeypatch.setattr(context, "memory", lambda q: f"mémoire pour: {q[:30]}")
    (tmp_path / "config" / "interfaces").mkdir(parents=True)
    (tmp_path / "config" / "interfaces" / "voice.md").write_text("Ajout de l'instance.")

    class E:
        async def history(self, sid, n):
            return [{"role": "user", "text": "rappelle-moi le dentiste"}, {"role": "assistant", "text": "C'est noté."}]

    ins, hist = asyncio.run(context.build(E(), "s", direction="out", reason="Rappel : dentiste", history_n=4,
                                          instance_root=str(tmp_path)))
    for part in ("Je suis Walter.", "Conduite.", "Ajout de l'instance.", "Appel vocal en cours", "stop_walter",
                 "C'est toi qui appelles Monsieur. Raison : Rappel : dentiste", "mémoire pour: Rappel : dentiste"):
        assert part in ins
    assert "<!--" not in ins and hist[0]["role"] == "user"


def test_first_page_renders_the_qr_code():
    # 29/11: the QR branch was never rendered in tests and raised in production (segno writes SVG as bytes)
    flow = login.LoginFlow(lambda: None, expires_min=15)
    flow.qr_url = "tg://login?token=AAAA"
    page = login.render(flow, "/x")
    assert '<div class="qr"><svg' in page and "Option 2" in page and "tg://login" not in page


def test_memory_context_never_waits_long_on_a_dead_gateway():
    import time
    t = time.monotonic()
    assert context.memory("rendez-vous demain", url="http://127.0.0.1:9", timeout=1, token=lambda: "t") == ""
    assert context.memory("x", token=lambda: "") == ""           # no credential: skipped, not an error
    assert time.monotonic() - t < 2


def test_an_incoming_call_carries_the_open_questions_and_an_outgoing_one_does_not(monkeypatch, tmp_path):
    monkeypatch.setattr(context, "soul_parts", lambda: [("engine", "Je suis Walter.")])
    monkeypatch.setattr(context, "memory", lambda q: "")
    monkeypatch.setattr(context, "questions", lambda: ["- [famille · essentielle] Qui compte le plus pour vous ?"])

    class E:
        async def history(self, sid, n):
            return []
    ins, _ = asyncio.run(context.build(E(), "s", direction="in", reason="", history_n=4, instance_root=str(tmp_path)))
    assert "Ce que Walter cherche encore à comprendre" in ins and "Qui compte le plus pour vous ?" in ins
    out, _ = asyncio.run(context.build(E(), "s", direction="out", reason="Rappel", history_n=4, instance_root=str(tmp_path)))
    assert "Qui compte le plus" not in out


def test_questions_are_the_open_life_questions_of_the_memory_view(monkeypatch):
    import io
    import json as _json
    view = ("# Questions\n## Déjà connu (ne pas redemander)\n- famille : 3 points\n"
            "## Questions ouvertes sur sa vie (…)\n- [famille · essentielle] A ?\n- [santé · utile] B ?\n"
            "## À lui faire confirmer\n- [x · hypothèse] C\n")

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(context.urllib.request, "urlopen", lambda req, timeout: R(_json.dumps({"content": view}).encode()))
    assert context.questions(token=lambda: "t") == ["- [famille · essentielle] A ?", "- [santé · utile] B ?"]
