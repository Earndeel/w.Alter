"""Tests for preflight HTTP Bearer auth, graceful shutdown, /v1/window & /v1/live-observe bridge parity, and v4 schema."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import jsonschema
import pytest

from walter_context import bridge
from walter_context.config import STATE_DEFAULTS
from walter_context.plan import ContextPlan, ModelProfile, ThreadChoice
from walter_context.preflight import service
from walter_context import state as S

ROOT = Path(__file__).resolve().parents[1]
CFG = {**STATE_DEFAULTS, "coalesce_ms": 10}


def _http_call(base: str, method: str, path: str, body: dict | None = None, headers: dict[str, str] | None = None):
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            return r.status, dict(r.headers), (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = None
        return exc.code, dict(exc.headers), parsed


@pytest.fixture
def authed_server(tmp_path, monkeypatch):
    tok = "test-secret-token-xyz-123456"
    monkeypatch.delenv(service.ALLOW_UNAUTH_ENV, raising=False)
    monkeypatch.delenv(service.TOKEN_ENV, raising=False)
    monkeypatch.setenv(service.TOKEN_FILE_ENV, str(tmp_path / "context-preflight.token"))
    monkeypatch.setattr(service, "_router", lambda: {"chain": ["fake/decider"]})
    m = S.Manager(S.Store(tmp_path / "working"), dict(CFG))
    monkeypatch.setattr(S, "_MANAGER", [m])
    srv = service.PreflightHTTPServer(("127.0.0.1", 0), service.Handler, auth_token=tok)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        yield base, tok, srv
    finally:
        srv.shutdown()
        srv.wait_idle(timeout=5.0)
        srv.server_close()
        thread.join(timeout=5.0)


# ── Token file loader & auth enforcement ─────────────────────────────────────────────────────────────────────────

def test_load_token_creates_0600_file_and_env_overrides(tmp_path, monkeypatch):
    tok_file = tmp_path / "bootstrap" / "context-preflight.token"
    monkeypatch.delenv(service.TOKEN_ENV, raising=False)
    monkeypatch.setenv(service.TOKEN_FILE_ENV, str(tok_file))

    assert service.load_token(create=False) is None
    assert not tok_file.exists()

    created = service.load_token(create=True)
    assert created and len(created) >= 32
    assert tok_file.exists()
    assert stat.S_IMODE(os.stat(tok_file).st_mode) == 0o600
    assert service.load_token(create=True) == created
    assert service.load_token(create=False) == created

    monkeypatch.setenv(service.TOKEN_ENV, "env-override-token")
    assert service.load_token(create=False) == "env-override-token"


def test_health_is_unauthenticated_and_minimal(authed_server):
    base, _, _ = authed_server
    code, _, body = _http_call(base, "GET", "/health")
    assert code == 200
    assert body == {"ok": True, "router_cached": True}


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/preflight", {"message": "combien font 2+2 ?"}),
    ("GET", "/v1/state?session_id=s1", None),
    ("POST", "/v1/state/event", {"session_id": "s1", "kind": "observation", "payload": {"text": "ok"}}),
    ("POST", "/v1/reassess", {"session_id": "s1", "trigger": {"kind": "info.arrived", "text": "x"}}),
    ("POST", "/v1/window", {"messages": []}),
    ("POST", "/v1/live-observe", {"messages": [], "step": 1}),
])
def test_protected_endpoints_reject_missing_and_wrong_tokens(authed_server, method, path, body):
    base, tok, _ = authed_server

    # Missing token -> 401
    code, headers, out = _http_call(base, method, path, body)
    assert code == 401 and out == {"error": "unauthorized"}
    assert headers.get("WWW-Authenticate") == "Bearer"

    # Wrong token -> 401
    code, _, out = _http_call(base, method, path, body, headers={"Authorization": "Bearer wrong-token"})
    assert code == 401 and out == {"error": "unauthorized"}

    # Non-Bearer scheme -> 401
    code, _, _ = _http_call(base, method, path, body, headers={"Authorization": f"Basic {tok}"})
    assert code == 401

    # Valid token -> 200
    code, _, out = _http_call(base, method, path, body, headers={"Authorization": f"Bearer {tok}"})
    assert code == 200 and isinstance(out, dict)


def test_fail_closed_when_no_token_configured_and_allow_unauth_opt_in(tmp_path, monkeypatch):
    monkeypatch.delenv(service.ALLOW_UNAUTH_ENV, raising=False)
    monkeypatch.delenv(service.TOKEN_ENV, raising=False)
    monkeypatch.setenv(service.TOKEN_FILE_ENV, str(tmp_path / "missing.token"))
    monkeypatch.setattr(service, "_router", lambda: {"chain": []})

    srv = service.PreflightHTTPServer(("127.0.0.1", 0), service.Handler, auth_token=None)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert _http_call(base, "GET", "/health")[0] == 200
        assert _http_call(base, "POST", "/v1/window", {"messages": []})[0] == 401

        monkeypatch.setenv(service.ALLOW_UNAUTH_ENV, "1")
        assert _http_call(base, "POST", "/v1/window", {"messages": []})[0] == 200

        monkeypatch.setenv(service.ALLOW_UNAUTH_ENV, "0")
        assert _http_call(base, "POST", "/v1/window", {"messages": []})[0] == 401
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=5.0)


def test_cli_bin_and_python_client_authenticate_automatically(authed_server, tmp_path, monkeypatch):
    base, tok, srv = authed_server
    port = srv.server_address[1]
    tok_file = tmp_path / "context-preflight.token"
    tok_file.write_text(tok + "\n", encoding="utf-8")
    os.chmod(tok_file, 0o600)

    # 1) bin/walter-context-preflight shell wrapper reads WALTER_CONTEXT_TOKEN_FILE
    env = {
        **os.environ,
        "WALTER_CONTEXT_PREFLIGHT_PORT": str(port),
        "WALTER_CONTEXT_TOKEN_FILE": str(tok_file),
    }
    env.pop("WALTER_CONTEXT_TOKEN", None)
    env.pop("WALTER_CONTEXT_ALLOW_UNAUTH", None)
    proc = subprocess.run(
        [str(ROOT / "bin" / "walter-context-preflight")],
        input=json.dumps({"message": "combien font 6 * 7 ?"}),
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert plan["fast_path"] == "trivial" and "42" in (plan.get("answer") or "")

    # 2) Python service.post_json helper reads WALTER_CONTEXT_TOKEN_FILE automatically
    monkeypatch.delenv(service.TOKEN_ENV, raising=False)
    monkeypatch.setenv(service.TOKEN_FILE_ENV, str(tok_file))
    code, body = service.post_json("/preflight", {"message": "combien font 3 + 4 ?"}, port=port)
    assert code == 200 and body["fast_path"] == "trivial" and "7" in (body.get("answer") or "")


# ── Server resilience & graceful shutdown ────────────────────────────────────────────────────────────────────────

def test_server_flags_and_graceful_inflight_shutdown(monkeypatch):
    assert service.PreflightHTTPServer.daemon_threads is True
    assert service.PreflightHTTPServer.allow_reuse_address is True
    assert "os._exit" not in (ROOT / "walter_context" / "preflight" / "service.py").read_text(encoding="utf-8")

    started = threading.Event()
    release = threading.Event()

    def slow_handle(d, shadow, want_pack=False, warm=False):
        started.set()
        release.wait(5.0)
        return {"turn_id": "t-slow", "ok": True}, {}

    monkeypatch.setattr(service, "handle", slow_handle)
    tok = "shutdown-test-token"
    srv = service.PreflightHTTPServer(("127.0.0.1", 0), service.Handler, auth_token=tok)
    server_thread = threading.Thread(target=srv.serve_forever, daemon=True)
    server_thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    result = {}

    def do_slow_req():
        result["resp"] = _http_call(base, "POST", "/preflight", {"message": "slow"},
                                    headers={"Authorization": f"Bearer {tok}"})

    req_thread = threading.Thread(target=do_slow_req)
    req_thread.start()
    assert started.wait(timeout=5.0)

    # Trigger shutdown while request is in flight: shutdown stops accepting, wait_idle waits for response.
    shutdown_thread = threading.Thread(target=srv.shutdown)
    shutdown_thread.start()
    assert not srv.wait_idle(timeout=0.05)

    release.set()
    assert srv.wait_idle(timeout=5.0)
    shutdown_thread.join(timeout=5.0)
    req_thread.join(timeout=5.0)
    server_thread.join(timeout=5.0)
    srv.server_close()

    assert result["resp"][0] == 200
    assert result["resp"][2] == {"turn_id": "t-slow", "ok": True}


# ── /v1/window & /v1/live-observe HTTP parity against bridge.py ──────────────────────────────────────────────────

def _sample_window_messages():
    now = 1_800_000_000_000
    day = 86_400_000
    return [
        {"turn": 1, "visible": True, "role": "user", "src": "user", "content": "request 1", "at": now - 2 * day, "tok": 10},
        {"turn": 1, "visible": True, "role": "assistant", "content": "", "at": now - 2 * day + 1000, "tok": 20,
         "tool_calls": [{"id": "call-1", "type": "function", "function": {"name": "read", "arguments": "{}"}}]},
        {"turn": 1, "visible": True, "role": "tool", "tool_call_id": "call-1", "content": "x" * 1000,
         "at": now - 2 * day + 2000, "tok": 25_000},
        {"turn": 1, "visible": True, "role": "assistant", "content": "answer 1", "at": now - 2 * day + 3000, "tok": 10},
    ]


def _sample_live_messages():
    big = "\n".join(f"item-{i} https://example.org/p/{i} val {i * 31}" for i in range(400))
    msgs = [{"role": "user", "content": "Analyse ce projet."}]
    for k, (tool, out) in enumerate([("walter_browse", big), ("python", "ok"), ("python", "ok"),
                                     ("python", "ok"), ("python", "ok"), ("python", "ok")]):
        msgs.append({"role": "assistant", "content": f"step {k}",
                     "tool_calls": [{"id": f"c{k}", "type": "function",
                                     "function": {"name": tool, "arguments": "{}"}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{k}", "content": out})
    return msgs


def test_http_window_matches_bridge_dispatch_exactly(authed_server):
    base, tok, _ = authed_server
    payload = {
        "messages": _sample_window_messages(),
        "model": "walter/auto",
        "budget_tokens": 200_000,
        "measured_tokens": 48_000,
        "now_ms": 1_800_000_000_000,
        "plan": {"thread": "subject:a"},
        "live_turn": 2,
    }
    expected = bridge.dispatch({"version": 1, "op": "window", **payload})

    # Without explicit version/op
    code, _, got = _http_call(base, "POST", "/v1/window", payload, headers={"Authorization": f"Bearer {tok}"})
    assert code == 200 and got == expected

    # With explicit version/op
    code, _, got2 = _http_call(base, "POST", "/v1/window", {"version": 1, "op": "window", **payload},
                               headers={"Authorization": f"Bearer {tok}"})
    assert code == 200 and got2 == expected

    # Validation errors
    assert _http_call(base, "POST", "/v1/window", {"op": "live_observe", "messages": []},
                      headers={"Authorization": f"Bearer {tok}"})[0] == 400
    assert _http_call(base, "POST", "/v1/window", {"version": 99, "messages": []},
                      headers={"Authorization": f"Bearer {tok}"})[0] == 400
    assert _http_call(base, "POST", "/v1/window", {"messages": "not-a-list"},
                      headers={"Authorization": f"Bearer {tok}"})[0] == 400


def test_http_live_observe_matches_bridge_dispatch_exactly(authed_server):
    base, tok, _ = authed_server
    payload = {
        "messages": _sample_live_messages(),
        "model": "walter/auto",
        "step": 8,
        "max_steps": 30,
        "prefix_tokens": 12_000,
        "ratio": 0.25,
        "idle_s": 900.0,
    }
    expected = bridge.dispatch({"version": 1, "op": "live_observe", **payload})

    code, _, got = _http_call(base, "POST", "/v1/live-observe", payload, headers={"Authorization": f"Bearer {tok}"})
    assert code == 200 and got == expected

    code, _, got2 = _http_call(base, "POST", "/v1/live-observe", {"version": 1, "op": "live_observe", **payload},
                               headers={"Authorization": f"Bearer {tok}"})
    assert code == 200 and got2 == expected

    # Mismatched op -> 400
    assert _http_call(base, "POST", "/v1/live-observe", {"op": "window", "messages": []},
                      headers={"Authorization": f"Bearer {tok}"})[0] == 400


def test_bridge_endpoints_accept_large_conversations_over_256kb(authed_server):
    base, tok, _ = authed_server
    large_msgs = [{"turn": 1, "visible": True, "role": "user", "src": "user",
                   "content": "a" * 350_000, "at": 1_800_000_000_000, "tok": 87_500}]
    code, _, got = _http_call(base, "POST", "/v1/window",
                              {"messages": large_msgs, "live_turn": 2, "now_ms": 1_800_000_000_000},
                              headers={"Authorization": f"Bearer {tok}"})
    assert code == 200 and got["engine"] == "walter-context" and got["version"] == 1


# ── ContextPlan v4 schema validation ─────────────────────────────────────────────────────────────────────────────

def test_plan_with_properties_and_location_validates_against_v4_json_schema():
    schema = json.loads((ROOT / "contracts" / "schemas" / "context-plan.v4.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    plan = ContextPlan(
        turn_id="t-schema-1",
        thread=ThreadChoice(id="subject:sophie", confidence=0.92),
        act="new",
        level="L3",
        domains=["relations", "profile"],
        horizons=["stable", "day"],
        capabilities=["tools", "memory"],
        model_profile=ModelProfile(task="general", level="L2"),
        personal=["location", "people"],
        assessment={"urgency": "normal", "clarity": "clear"},
        observations={"people": [{"text": "Sophie", "found": 0.96}]},
        entities=[
            {
                "ref": "Sophie",
                "kind": "name",
                "status": "certain",
                "entity_id": "ent-sophie",
                "name": "Sophie Martin",
                "type": "person",
                "by": "memory",
                "needs": ["identity", "properties", "location", "recent"],
                "confidence": 0.98,
            }
        ],
        decision={"effort": "L2", "work": 0.2},
    )
    payload = plan.to_dict()
    errors = list(validator.iter_errors(payload))
    assert errors == [], [e.message for e in errors]

    # Schema rejects unknown entity needs
    bad = json.loads(json.dumps(payload))
    bad["entities"][0]["needs"].append("nonexistent_dimension")
    assert list(validator.iter_errors(bad))
