"""Google AI Pro through Antigravity's own login: the Gemini protocol, tools, images and streaming (2026-12-16).

Monsieur's go (16/12/2026, DECISIONS): the gateway calls Antigravity's model service directly with the official CLI's
login instead of running the CLI text-only. The CLI stays installed and stays the single writer of its session;
Walter Secrets hands out its access token (grant `antigravity-subscription`, renewer `vendor:antigravity`).

    LiteLLM (Gemini protocol: messages, tools, thought signatures, images, SSE)
        └─▶ this loopback bridge (127.0.0.1, ephemeral port, per-process key)
              └─▶ https://daily-cloudcode-pa.googleapis.com/v1internal:{generateContent|streamGenerateContent}
                  body {project, model, requestId, userAgent, requestType, request: <Gemini request>},
                  answers {response: <Gemini response>} — unwrapped back here

Measured 16/12 (the CLI's own request captured on a local proxy): project `aicode-consumers` for a consumer login,
the reasoning level carried twice (model id suffix `gemini-4-neon-high` + generationConfig.thinkingConfig.thinkingLevel).
A spent quota (429 RESOURCE_EXHAUSTED with the model's remaining fraction at 0) is answered 503 so the gateway moves
on to the next route at once instead of waiting out a burst limit. Nothing here logs prompts, answers or tokens.
"""
from __future__ import annotations

import hmac
import json
import re
import secrets
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GRANT = "antigravity-subscription"
UPSTREAM = "https://daily-cloudcode-pa.googleapis.com/v1internal:"
PROJECT = "aicode-consumers"
LEVELS = ("low", "medium", "high", "xhigh")
EFFORT_OF = {"none": "low", "non-reasoning": "low", "minimal": "low", "low": "low", "medium": "medium",
             "high": "high", "xhigh": "xhigh", "max": "xhigh"}
_PATH = re.compile(r"^/models/([A-Za-z0-9._-]+):(generateContent|streamGenerateContent)(\?.*)?$")


def serves(route: dict, config: dict) -> bool:
    """This transport runs the route: switch `transport = "oauth"` and a Gemini model (others keep the CLI)."""
    return config.get("transport") == "oauth" and str(route.get("model") or "").startswith("gemini-")


def wire_model(model: str, effort: str | None, verified: list[str]) -> str:
    """The service's model id for a router model + reasoning level (the closest level the account offers)."""
    if model in verified:
        return model
    want = EFFORT_OF.get(effort or "", "high")
    have = [lv for lv in LEVELS if f"{model}-{lv}" in verified]
    if not have:
        raise ValueError("model_not_verified")
    return f"{model}-{min(have, key=lambda lv: abs(LEVELS.index(lv) - LEVELS.index(want)))}"


class _State:
    lock = threading.Lock()
    server: ThreadingHTTPServer | None = None
    key = ""
    quota: dict = {"at": 0.0, "models": {}}
    user_agent = ""


def _token() -> str:
    from walter_secrets import grants
    return grants.access(GRANT, consumer="llm")


def _user_agent(config: dict) -> str:
    """The CLI's own client string (its version read once from the binary's --version)."""
    if not _State.user_agent:
        import platform
        import subprocess
        version = "0"
        try:
            out = subprocess.run([config["cli"], "--version"], capture_output=True, text=True, timeout=20).stdout
            version = (re.search(r"\d+\.\d+\.\d+", out) or [version])[0]
        except (OSError, subprocess.SubprocessError, KeyError):
            pass
        arch = {"aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine(), platform.machine())
        _State.user_agent = f"antigravity/cli/{version} (aidev_client; os_type=linux; arch={arch}; auth_method=consumer)"
    return _State.user_agent


def _remaining(model: str, headers: dict) -> float | None:
    """The model's remaining quota fraction (fetchAvailableModels, re-read at most once a minute), None = unknown."""
    import httpx
    now = time.time()
    if now - _State.quota["at"] > 60:
        try:
            r = httpx.post(UPSTREAM + "fetchAvailableModels", json={"project": PROJECT}, headers=headers, timeout=20)
            if r.status_code == 200:
                _State.quota = {"at": now, "models": r.json().get("models") or {}}
        except httpx.HTTPError:
            return None
    info = (_State.quota["models"].get(model) or {}).get("quotaInfo") or {}
    value = info.get("remainingFraction")
    return float(value) if isinstance(value, (int, float)) else (0.0 if info and "resetTime" in info else None)


def _wrap(model: str, request: dict) -> dict:
    level = model.rsplit("-", 1)[-1]
    gen = dict(request.get("generationConfig") or {})
    thinking = {k: v for k, v in (gen.get("thinkingConfig") or {}).items() if k != "thinkingBudget"}
    if level in LEVELS:
        thinking["thinkingLevel"] = level.upper()
    thinking.setdefault("includeThoughts", True)
    gen["thinkingConfig"] = thinking
    request = {**request, "generationConfig": gen}
    if "system_instruction" in request:             # LiteLLM's AI Studio spelling; the service takes camelCase
        request["systemInstruction"] = request.pop("system_instruction")
    return {"project": PROJECT, "model": model, "requestId": f"agent/{uuid.uuid4()}", "userAgent": "antigravity",
            "requestType": "agent", "request": request}


def _handler(config: dict):
    import httpx

    class Bridge(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):   # no request line, no body, ever
            pass

        def _reply(self, status: int, body: bytes, kind: str = "application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):  # noqa: N802
            if not hmac.compare_digest(self.headers.get("x-goog-api-key", ""), _State.key):
                return self._reply(401, b'{"error":{"code":401,"status":"UNAUTHENTICATED"}}')
            match = _PATH.match(self.path)
            if not match:
                return self._reply(404, b'{"error":{"code":404,"status":"NOT_FOUND"}}')
            model, method = match.group(1), match.group(2)
            try:
                request = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                headers = {"Authorization": f"Bearer {_token()}", "Content-Type": "application/json",
                           "User-Agent": _user_agent(config)}
            except Exception as exc:  # noqa: BLE001  (grant refused, malformed body): type only
                return self._reply(502, json.dumps({"error": {"code": 502, "status": type(exc).__name__}}).encode())
            url = UPSTREAM + method + ("?alt=sse" if method == "streamGenerateContent" else "")
            timeout = httpx.Timeout(float(config.get("timeout") or 600), connect=20)
            try:
                with httpx.stream("POST", url, json=_wrap(model, request), headers=headers, timeout=timeout) as up:
                    if up.status_code != 200:
                        body = up.read()
                        status = up.status_code
                        if status == 429 and _remaining(model, headers) == 0.0:
                            status, body = 503, b'{"error":{"code":503,"status":"QUOTA_EXHAUSTED"}}'
                        return self._reply(status, body)
                    if method == "generateContent":
                        up.read()
                        return self._reply(200, json.dumps(up.json().get("response") or {}).encode())
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    for line in up.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        inner = json.loads(line[5:]).get("response")
                        if not inner or not inner.get("candidates") and not inner.get("usageMetadata"):
                            continue                      # the service's trailing safety/metadata event
                        chunk = f"data: {json.dumps(inner)}\n\n".encode()
                        self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                        self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
            except Exception as exc:  # noqa: BLE001  (network, malformed answer): type only, never the body
                try:
                    self._reply(502, json.dumps({"error": {"code": 502, "status": type(exc).__name__}}).encode())
                except OSError:
                    pass

    return Bridge


def bridge(config: dict) -> tuple[str, str]:
    """(api_base, key) of this process's loopback bridge, started on first use."""
    with _State.lock:
        if _State.server is None:
            _State.key = secrets.token_urlsafe(32)
            _State.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(config))
            _State.server.daemon_threads = True
            threading.Thread(target=_State.server.serve_forever, name="antigravity-oauth", daemon=True).start()
        return f"http://127.0.0.1:{_State.server.server_address[1]}", _State.key


_MIN_OUTPUT_TOKENS = {"low": 6000, "medium": 8192, "high": 12000, "xhigh": 32768}


def litellm_kwargs(route: dict, kwargs: dict, config: dict) -> dict:
    """The LiteLLM call for one route on this transport: Gemini protocol to the bridge, the level in the model id."""
    effort = kwargs.pop("reasoning_effort", None) or route.get("reasoning")
    if isinstance(effort, dict):
        effort = effort.get("effort")
    model = wire_model(route["model"], effort, list(config.get("verified_models") or []))
    base, key = bridge(config)
    out = {k: v for k, v in kwargs.items() if k not in ("api_base", "api_key", "model", "extra_headers")}
    # Gemini 4 Neon counts internal thinking tokens inside max_tokens; enforce a safe floor so structured JSON
    # outputs never truncate mid-object when callers request a small max_tokens designed for non-thinking models.
    level = model.rsplit("-", 1)[-1]
    floor = _MIN_OUTPUT_TOKENS.get(level)
    if floor:
        for tk in ("max_tokens", "max_completion_tokens"):
            if isinstance(out.get(tk), int) and 0 < out[tk] < floor:
                out[tk] = floor
    return {**out, "model": f"gemini/{model}", "api_base": base, "api_key": key}
