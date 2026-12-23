"""browser_auth: a live session is kept, a login is only reported on proof, a failure says why. A fake browser engine
(HTTP, same routes) stands in for the real ones; Brave, the Mac and the vault are replaced: no real cookie, no network."""
import importlib.util
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("browser_auth_under_test", ROOT / "browser_auth.py")
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)

HOME = "https://account.example/personal-info"
SITES = {
    "settings": {"brave_key_vault_entry": "test/none"},
    "sites": {
        "example": {"domains": ["example"], "required_cookies": ["sid"],
                    "check": {"url": HOME, "signed_out_url": ["login.example", "/intro"], "settle_s": 0}},
        "texted": {"domains": ["example"], "check": {"url": HOME, "signed_in_text": ["My account"], "settle_s": 0}},
        "bare": {"domains": ["example"], "check": {"url": HOME, "settle_s": 0}},
    },
}


class Engine:
    """Answers like server-max.js: /tab/navigate echoes the requested address, /tab/snapshot gives no address."""

    def __init__(self):
        self.live, self.injected, self.closed = set(), [], 0
        self.addresses, self.text, self.fail = [HOME], "page", {}
        self.on_inject = lambda: None

    def handle(self, path, body):
        if path in self.fail:
            return 500, {"error": self.fail[path]}
        if path == "/sessions":
            return 200, {"ok": True, "sessions": [{"userId": u} for u in self.live]}
        if path == "/session/cookies":
            self.live.add(body["userId"]); self.injected.append(body["userId"]); self.on_inject()
        if path == "/tab/new":
            return 200, {"tabId": "t1"}
        if path == "/tab/navigate":
            return 200, {"ok": True, "url": body["url"], "snapshot": self.text}
        if path == "/tab/evaluate":
            address = self.addresses.pop(0) if len(self.addresses) > 1 else self.addresses[0]
            return (200, {"ok": True, "result": address}) if address else (500, {"error": "context destroyed"})
        if path == "/tab/snapshot":
            return 200, {"ok": True, "snapshot": self.text, "refs": {}}
        if path == "/tab/close":
            self.closed += 1
        return 200, {"ok": True}


@pytest.fixture
def engine(monkeypatch, tmp_path):
    fake = Engine()

    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            size = int(self.headers.get("content-length") or 0)
            status, out = fake.handle(self.path, json.loads(self.rfile.read(size) or b"{}"))
            data = json.dumps(out).encode()
            self.send_response(status); self.send_header("content-length", str(len(data))); self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = _reply
        def log_message(self, *a): pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    config = tmp_path / "sites.json"; config.write_text(json.dumps(SITES))
    fake.url, fake.brave_reads, fake.audit = f"http://127.0.0.1:{server.server_port}", 0, tmp_path / "audit.log"

    def rows(domains, settings):
        fake.brave_reads += 1
        return {"version": 24, "rows": [["account.example", "sid", "VALUE-NEVER-SHOWN", "", "/", 0, 1, 1, 1]]}
    monkeypatch.setattr(B, "CONFIG", config)
    monkeypatch.setattr(B, "ENGINES", {"camoufox": fake.url, "chromium": fake.url})
    monkeypatch.setattr(B, "AUDIT_LOG", fake.audit)
    monkeypatch.setattr(B, "_fetch_rows", rows)
    monkeypatch.setattr(B, "_brave_key", lambda entry: b"0" * 16)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    yield fake
    server.shutdown(); server.server_close()


def test_a_session_still_signed_in_is_kept_and_brave_is_not_read(engine):
    engine.live.add("mine")
    out = B.login("example", "mine")
    assert out["authenticated"] is True and out["reused"] is True and out["cookies_injected"] == 0
    assert engine.injected == [] and engine.brave_reads == 0 and engine.closed == 1


def test_a_new_session_gets_the_cookies_once(engine):
    out = B.login("example", "mine")
    assert out["authenticated"] is True and out["reused"] is False and engine.injected == ["mine"]


def test_a_dead_session_is_signed_in_again(engine):
    engine.live.add("mine")
    engine.addresses = ["https://login.example/signin"]
    engine.on_inject = lambda: setattr(engine, "addresses", [HOME])
    out = B.login("example", "mine")
    assert out["authenticated"] is True and out["reused"] is False and engine.injected == ["mine"]


def test_force_copies_brave_over_a_live_session(engine):
    engine.live.add("mine")
    assert B.login("example", "mine", force=True)["reused"] is False and engine.injected == ["mine"]


@pytest.mark.parametrize("addresses", [
    ["https://account.example/intro/personal-info"],                       # the signed-out page of the same host
    [HOME, "https://login.example/x", "https://login.example/x"],          # the redirect comes after the page is ready
    [HOME, "", "https://login.example/x", "https://login.example/x"],      # and the page is unreadable while moving
])
def test_a_refused_copy_is_never_reported_as_a_login(engine, addresses):
    """2026-12-23: the tool answered authenticated=true on Google's signed-out page (requested address compared)."""
    engine.addresses = addresses
    out = B.login("example", "mine")
    assert out["authenticated"] is False and "signed-out page" in out["reason"]
    assert "sign in again" in out["action"] and "Brave" in out["action"]


def test_a_pass_through_the_login_page_is_not_a_refusal(engine):
    engine.addresses = ["https://login.example/silent", HOME, HOME]
    assert B.login("example", "mine")["authenticated"] is True


def test_no_proof_is_said_not_guessed(engine):
    assert B.login("bare", "a1")["authenticated"] is None                  # no criterion configured
    engine.addresses = ["https://account.example/welcome"]
    assert B.login("example", "a2")["authenticated"] is None               # moved elsewhere
    assert B.login("texted", "a3")["authenticated"] is False               # required text missing
    engine.text = "… My account …"
    assert B.login("texted", "a4")["authenticated"] is True


def test_an_unreachable_check_page_leaves_a_live_session_alone(engine):
    engine.live.add("mine")
    engine.fail["/tab/navigate"] = "page.goto: Timeout 30000ms exceeded"
    with pytest.raises(B.CheckUnreachable, match="login is unknown"):
        B.login("example", "mine")
    assert engine.injected == [] and engine.closed == 1


def test_no_cookie_taken_is_not_a_login(engine):
    engine.fail["/session/cookies"] = "refused VALUE-NEVER-SHOWN"
    out = B.login("example", "mine")
    assert out["authenticated"] is False and out["cookies_injected"] == 0 and "exit" in out["reason"]


def test_no_cookie_value_in_the_answer_the_errors_or_the_audit(engine):
    out = B.login("example", "mine")
    engine.fail["/session/cookies"] = "invalid VALUE-NEVER-SHOWN"
    with pytest.raises(RuntimeError) as refused:
        B._camoufox("/session/cookies", {}, base=engine.url)
    said = json.dumps(out) + engine.audit.read_text() + B.explain(refused.value)
    assert "VALUE-NEVER-SHOWN" not in said and "HTTP 500" in said


def test_explain_says_the_cause_without_the_command():
    late = subprocess.TimeoutExpired(["ssh", "mac", "python3 -c long-program"], 90)
    assert "ssh did not answer in 90 s" in B.explain(late) and "long-program" not in B.explain(late)
    assert B.explain(ValueError("unknown site 'x'")) == "unknown site 'x'"


def test_every_configured_site_can_prove_or_refuse_a_login():
    for name, site in json.loads((ROOT / "browser_sites.json").read_text())["sites"].items():
        check = site["check"]
        assert B._judge(check, check["url"], " ".join(check.get("signed_in_text", [])))["authenticated"] is \
            (True if len(check) > 1 else None), name
        for part in check.get("signed_out_url", []):
            away = f"https://{part}/x" if "." in part.split("/")[0] else f"https://x.example{part}/x"
            if not part.startswith("/") and "." not in part.split("/")[0]:
                away = f"https://x.example/{part}"
            assert B._judge(check, away, "")["authenticated"] is False, (name, part)
