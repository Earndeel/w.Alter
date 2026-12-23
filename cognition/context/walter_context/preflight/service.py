"""walter-context-preflight service: the preflight kept warm in one process (127.0.0.1:8897, systemd unit
walter-context-preflight). A one-shot process pays ~0.4 s per message before the decision model is even called
(Python start, imports, the OpenRouter balance check); here they are paid once and the Router answers stay cached.

    POST /preflight            JSON request (same as the CLI's stdin) → 200 ContextPlan, 422 error row
    POST /preflight?shadow=1   plan recorded in the instance (lot 4 shadow), 204
    POST /preflight?inject=1   {plan, text (the pack to inject), pack (its summary), degraded}, recorded too; production
                               path of the engine's native intake. degraded = the decision failed and the plan is the
                               prudent default (SOCLE A2): the engine records it on its run
    GET  /health               {"ok": true, "router_cached": bool}  (unauthenticated, status only)

Living state (2026-11-17, walter_context.state / reassess):
    POST /v1/state/event       {session_id, thread_id?, run_id?, kind, at?, payload} → {"ok": true, "version": n}; queued
                               and applied in batches (answers in well under 20 ms); 400 unknown kind / bad body
    GET  /v1/state?session_id=…[&thread_id=…]   {version, updated_at, state, text}: `text` = French block ≤ 2500 chars
    POST /v1/reassess          {session_id, run_id?, trigger: {kind, …}, facts?} → {asked, reason, decision_state,
                               decisions, text}: a targeted decision on the new state, memoised, never a full preflight

In-process compaction bridge (same JSON contract as `python -m walter_context.bridge`):
    POST /v1/window            bridge op `window` (returns exact `window.decide` payload)
    POST /v1/live-observe      bridge op `live_observe` (returns exact `live.observe` payload)

Authentication (loopback + Bearer token, fail-closed):
    All endpoints except GET /health require `Authorization: Bearer <token>`.
    Token source: `WALTER_CONTEXT_TOKEN` env var, else `WALTER_CONTEXT_TOKEN_FILE` env var, else
    `@instance/bootstrap/context-preflight.token` (auto-created with mode 0600 on service startup if absent).
    `WALTER_CONTEXT_ALLOW_UNAUTH=1` disables auth ONLY for isolated unit tests (default False, fail-closed).
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import _router
from .__main__ import handle

HOST = "127.0.0.1"
PORT = int(os.environ.get("WALTER_CONTEXT_PREFLIGHT_PORT") or 8897)
MAX_BODY = 256 * 1024
MAX_BRIDGE_BODY = 16 * 1024 * 1024

TOKEN_ENV = "WALTER_CONTEXT_TOKEN"
TOKEN_FILE_ENV = "WALTER_CONTEXT_TOKEN_FILE"
ALLOW_UNAUTH_ENV = "WALTER_CONTEXT_ALLOW_UNAUTH"
TOKEN_RELPATH = Path("bootstrap") / "context-preflight.token"

_INSTANCE_ROOT: list[Path | None] = []


def _instance_root() -> Path | None:
    if not _INSTANCE_ROOT:
        try:
            root = subprocess.run(["walter", "instance", "path"], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return None
        _INSTANCE_ROOT.append(Path(root) if root else None)
    return _INSTANCE_ROOT[0]


def token_path() -> Path | None:
    """Path to the dedicated preflight Bearer token file (`@instance/bootstrap/context-preflight.token`)."""
    override = (os.environ.get(TOKEN_FILE_ENV) or "").strip()
    if override:
        return Path(override)
    root = _instance_root()
    return (root / TOKEN_RELPATH) if root is not None else None


def allow_unauth() -> bool:
    """Transitional opt-out ONLY for unit tests (`WALTER_CONTEXT_ALLOW_UNAUTH=1`). Fail-closed by default."""
    return os.environ.get(ALLOW_UNAUTH_ENV) == "1"


def load_token(*, create: bool = False) -> str | None:
    """Load the preflight Bearer token from `WALTER_CONTEXT_TOKEN` or `@instance/bootstrap/context-preflight.token`.

    When `create=True` and the token file does not exist yet, atomically creates it with mode 0600.
    Returns None if unavailable (callers must fail closed unless `allow_unauth()` is explicitly enabled).
    """
    env_tok = (os.environ.get(TOKEN_ENV) or "").strip()
    if env_tok:
        return env_tok
    path = token_path()
    if path is None:
        return None
    if path.exists():
        try:
            tok = path.read_text(encoding="utf-8").strip()
            return tok or None
        except OSError:
            return None
    if not create:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tok = secrets.token_urlsafe(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        try:
            existing = path.read_text(encoding="utf-8").strip()
            return existing or None
        except OSError:
            return None
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(tok + "\n")
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return tok


def auth_headers(*, token: str | None = None) -> dict[str, str]:
    """Authorization header dict for local callers targeting `:8897`."""
    tok = token if token is not None else load_token(create=False)
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def post_json(path: str, body: dict, *, host: str = HOST, port: int | None = None,
              timeout_s: float = 60.0, token: str | None = None) -> tuple[int, dict | None]:
    """Authenticated HTTP POST helper for local CLI/Python callers talking to `walter-context-preflight`."""
    target_port = int(port if port is not None else (os.environ.get("WALTER_CONTEXT_PREFLIGHT_PORT") or PORT))
    headers = {"Content-Type": "application/json", **auth_headers(token=token)}
    req = urllib.request.Request(
        f"http://{host}:{target_port}{path}",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = {"error": f"http {exc.code}"}
        return exc.code, parsed


class _trace_run:
    """The run this message opened, as the trace label of Memory's calls made for it (payload plan lot 0,
    2026-11-23); without a run or without Memory's client, nothing."""

    def __init__(self, run_id):
        self.run_id, self.token, self.var = run_id, None, None

    def __enter__(self):
        if self.run_id:
            try:
                from walter_memory.llm import TRACE_RUN
                self.var, self.token = TRACE_RUN, TRACE_RUN.set(str(self.run_id))
            except Exception:  # noqa: BLE001 — a label, never a reason to fail the plan
                self.var = None
        return self

    def __exit__(self, *exc):
        if self.var is not None:
            self.var.reset(self.token)
        return False


class PreflightHTTPServer(ThreadingHTTPServer):
    """Threaded loopback HTTP server with daemon worker threads, address reuse, and in-flight tracking."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, *, auth_token: str | None = None):
        self.auth_token = auth_token
        self._active_lock = threading.Lock()
        self._active_cond = threading.Condition(self._active_lock)
        self._active_requests = 0
        super().__init__(server_address, RequestHandlerClass)

    def process_request(self, request, client_address) -> None:
        with self._active_lock:
            self._active_requests += 1
        try:
            super().process_request(request, client_address)
        except BaseException:
            with self._active_lock:
                self._active_requests -= 1
                if self._active_requests == 0:
                    self._active_cond.notify_all()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._active_lock:
                self._active_requests -= 1
                if self._active_requests == 0:
                    self._active_cond.notify_all()

    def wait_idle(self, timeout: float = 10.0) -> bool:
        """Wait up to `timeout` seconds for all in-flight HTTP requests to complete."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._active_lock:
            while self._active_requests > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._active_cond.wait(remaining)
            return True


class Handler(BaseHTTPRequestHandler):
    server_version = "walter-context-preflight"
    timeout = 60

    def _send(self, code: int, body: dict | None, *, extra_headers: dict[str, str] | None = None) -> None:
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else b""
        self.send_response(code)
        if data:
            self.send_header("Content-Type", "application/json")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self) -> bool:
        if allow_unauth():
            return True
        expected = getattr(self.server, "auth_token", None)
        if expected is None:
            expected = load_token(create=False)
        if not expected:
            return False
        auth = self.headers.get("Authorization") or ""
        if not auth.startswith("Bearer "):
            return False
        provided = auth[7:].strip()
        return bool(provided) and hmac.compare_digest(provided, expected)

    def _require_auth(self) -> bool:
        if self._authorized():
            return True
        self._send(401, {"error": "unauthorized"}, extra_headers={"WWW-Authenticate": "Bearer"})
        return False

    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/health":
            return self._send(200, {"ok": True, "router_cached": bool(_router().get("chain"))})
        if not self._require_auth():
            return
        if url.path == "/v1/state":
            return self._get_state(parse_qs(url.query))
        self._send(404, {"error": "not found"})

    def _get_state(self, q: dict) -> None:
        from ..state import manager, render
        sid = (q.get("session_id") or [""])[0]
        if not sid:
            return self._send(400, {"error": "session_id is required"})
        try:
            st = manager().get(sid, (q.get("thread_id") or [None])[0])
            self._send(200, {"version": st["version"], "updated_at": st["updated_at"], "state": st, "text": render(st)})
        except Exception as exc:  # noqa: BLE001 — a state read never takes the service down
            self._send(500, {"error": f"{type(exc).__name__}: {str(exc)[:160]}"})

    def _body(self, max_bytes: int = MAX_BODY) -> dict | None:
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._send(400, {"error": "invalid Content-Length"})
            return None
        if size < 0:
            self._send(400, {"error": "invalid Content-Length"})
            return None
        if size > max_bytes:
            self._send(413, {"error": "request too large"})
            return None
        try:
            d = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(d, dict):
                raise ValueError("a JSON object is expected")
            return d
        except ValueError as exc:
            self._send(400, {"error": f"invalid request: {exc}"[:200]})
            return None

    def _post_state(self, path: str) -> None:
        d = self._body()
        if d is None:
            return
        from ..state import UnknownEvent, manager
        try:
            if path == "/v1/state/event":
                ev = {k: d[k] for k in ("session_id", "thread_id", "run_id", "kind", "at", "payload") if k in d}
                return self._send(200, {"ok": True, "version": manager().submit(ev)})
            from ..reassess import reassess
            self._send(200, reassess(d))
        except (UnknownEvent, ValueError) as exc:
            self._send(400, {"error": str(exc)[:200]})
        except Exception as exc:  # noqa: BLE001
            self._send(500, {"error": f"{type(exc).__name__}: {str(exc)[:160]}"})

    def _post_bridge(self, op: str) -> None:
        d = self._body(max_bytes=MAX_BRIDGE_BODY)
        if d is None:
            return
        if "op" in d and d["op"] != op:
            return self._send(400, {"error": f"invalid op for endpoint: expected {op}"})
        req = {"version": 1, **d, "op": op}
        from .. import bridge
        try:
            self._send(200, bridge.dispatch(req))
        except (ValueError, TypeError) as exc:
            self._send(400, {"error": f"invalid request: {type(exc).__name__}: {str(exc)[:160]}"})
        except Exception as exc:  # noqa: BLE001
            self._send(500, {"error": f"{type(exc).__name__}: {str(exc)[:160]}"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._require_auth():
            return
        url = urlparse(self.path)
        if url.path in ("/v1/state/event", "/v1/reassess"):
            return self._post_state(url.path)
        if url.path == "/v1/window":
            return self._post_bridge("window")
        if url.path == "/v1/live-observe":
            return self._post_bridge("live_observe")
        if url.path != "/preflight":
            return self._send(404, {"error": "not found"})
        d = self._body()
        if d is None:
            return
        shadow = parse_qs(url.query).get("shadow") == ["1"]
        inject = parse_qs(url.query).get("inject") == ["1"]      # real injection trials (owner, 2026-10-27/28)
        with _trace_run(d.get("run_id")):
            plan, row = handle(d, shadow, want_pack=inject)
        if shadow:
            return self._send(204, None)
        if inject:
            return self._send(200, {"plan": plan, "text": row.get("pack_text"), "pack": row.get("pack"),
                                    "degraded": bool(row.get("degraded")), "error": row.get("error")})
        self._send(200, plan) if plan is not None else self._send(422, row)

    def log_message(self, *args) -> None:       # message text never reaches the journal
        pass


def serve(*, host: str = HOST, port: int | None = None, warm: bool = True,
          shutdown_timeout_s: float | None = None) -> int:
    token = load_token(create=not allow_unauth())
    if not token and not allow_unauth():
        raise RuntimeError(
            "walter-context-preflight: unable to load or create Bearer token "
            "(set WALTER_CONTEXT_TOKEN or ensure @instance/bootstrap/context-preflight.token is writable)"
        )
    _router()                                   # Router answers loaded (or fetched) before the first message
    try:
        from walter_memory import llm
        llm.account_balance()                   # warm the 5-minute balance cache and the imports
    except Exception:  # noqa: BLE001 — checked again on the first call
        pass

    bind_port = int(port if port is not None else (os.environ.get("WALTER_CONTEXT_PREFLIGHT_PORT") or PORT))
    timeout_s = float(shutdown_timeout_s if shutdown_timeout_s is not None
                      else (os.environ.get("WALTER_CONTEXT_SHUTDOWN_TIMEOUT_S") or 10.0))
    srv = PreflightHTTPServer((host, bind_port), Handler, auth_token=token)
    stop_event = threading.Event()

    def _shutdown_async() -> None:
        try:
            srv.shutdown()
        except Exception:  # noqa: BLE001
            pass

    def _on_signal(*_) -> None:
        if stop_event.is_set():
            return
        stop_event.set()
        threading.Thread(target=_shutdown_async, name="preflight-shutdown", daemon=True).start()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _on_signal)
        signal.signal(signal.SIGINT, _on_signal)

    if warm:
        threading.Thread(target=_warm, args=(stop_event,), name="preflight-warm", daemon=True).start()

    try:
        srv.serve_forever()
    finally:
        stop_event.set()
        srv.wait_idle(timeout=timeout_s)
        try:
            from ..state import manager
            manager().flush()
        except Exception:  # noqa: BLE001
            pass
        srv.server_close()
    return 0


def _warm(stop_event: threading.Event | None = None) -> None:
    """One plan and one pack at start, so the first owner message does not pay for what a fresh process loads
    (embeddings, Memory views, retrieval, connections): measured 7.0 s cold against 1.5 s warm on 12/11/2026, the
    host's whole preflight budget — the first turn after every restart was answered on a degraded context.
    Nothing is recorded or signalled; a failure here changes nothing (the first message pays, as before)."""
    if stop_event is not None and stop_event.is_set():
        return
    try:
        handle({"message": "Démarrage du service : où en sont les sujets en cours et que reste-t-il à faire ?",
                "runtime": "warmup", "privacy_class": "cloud_allowed"}, shadow=False, want_pack=True, warm=True)
    except Exception:  # noqa: BLE001
        pass
    if stop_event is not None and stop_event.is_set():
        return
    try:                                    # Cognitive V2: warm in-RAM S0+S1 matrices & graph so first turn is < 1 s!
        from walter_memory import cognitive_index, context as _mc, search as _ms, working as _mw
        ci = cognitive_index.index()
        if ci.is_prod_db():
            ci.ensure_vectors()
            ci.ensure_graph()
            qv = _ms.embed(["warmup"])[0]
            ci.search_records_fast(qv, doc_sources=_mc._record_sources(), limit=5)
            ci.search_g0_fast(qv, limit=5)
            ci.search_experience_fast(qv, limit=5)
            _mw.owner_rules("warmup", exclude_universal=True)
    except Exception:  # noqa: BLE001
        pass
    if stop_event is not None and stop_event.is_set():
        return
    try:                                    # the situation digest's projections (a cold big project: ~1 s, warm ~60 ms)
        from . import DIGEST
        if DIGEST["enabled"]:
            from walter_memory import digest
            digest.warm()
    except Exception:  # noqa: BLE001
        pass
    _keep_fresh(stop_event)


FRESH_S = 45                  # under the catalog's 60 s; the names (10 min) every NAMES_EVERY rounds
NAMES_EVERY = 8


def _keep_fresh(stop_event: threading.Event | None = None) -> None:
    """The warm-up thread then keeps the digest's caches renewed between messages (digest.refresh), so a message that
    follows a silence does not pay for them inside its own budget. A failed round is retried at the next."""
    from . import DIGEST
    if not DIGEST["enabled"]:
        return
    n = 0
    while True:
        if stop_event is not None:
            if stop_event.wait(FRESH_S):
                return
        else:
            time.sleep(FRESH_S)
        n += 1
        try:
            from walter_memory import digest
            digest.refresh(names=n % NAMES_EVERY == 0)
        except Exception:  # noqa: BLE001
            pass
        try:
            from walter_memory import cognitive_index
            ci = cognitive_index.index()
            if ci.is_prod_db():
                ci.ensure_vectors()
                if n % NAMES_EVERY == 0:
                    ci.ensure_graph()
        except Exception:  # noqa: BLE001
            pass
