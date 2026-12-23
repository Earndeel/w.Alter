from __future__ import annotations

import argparse
from pathlib import Path
import asyncio
import os
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from universal_extractor import (
    ExtractionResult,
    ExtractionSpec,
    ResponseCandidate,
    UniversalExtractor,
    finalize_extraction_result,
    meets_spec,
    normalize_token,
    score_payload,
)
from profile_index import ProfileIndex, _PROMOTE_MIN_SUCCESSES, profile_key
from webtop_client import DEFAULT_WEBTOP_CDP_URL, WebtopCdpClient

try:
    from browse_session import BrowseSession, SessionError  # noqa: F401
except ImportError:  # pragma: no cover - older deployments without Lot 2
    BrowseSession = None  # type: ignore[assignment,misc]
    SessionError = RuntimeError  # type: ignore[assignment,misc]


DEFAULT_CAMOUFOX_URL = "http://127.0.0.1:9377"
DEFAULT_CHROMIUM_URL = "http://127.0.0.1:9378"   # CloakBrowser, same tab API, leaves by the default (France) exit
DEFAULT_USER_ID = "universal-extractor"
_CAPTURE_WAIT_SECONDS = 8.0
_MAX_CAPTURE_ITEMS = 80
_MAX_CAPTURE_CHARS = 1_200_000

# Signal-aware routing (Lot 1): cheap pre-flight probe and API replay downgrade.
_HTTP_PROBE_TIMEOUT = 7.0
_HTTP_PROBE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
# The probe must read far enough to see page BODY content, not just the <head>:
# judging a static page on its 2KB header is how books.toscrape got branded SPA.
_PROBE_BODY_BYTES = 262_144
# Reading a page (content_only): the probe's body IS the read when the page is static, so it reads further (2026-11-27:
# documentation pages of 0.3-2 MB were judged on their first 256 KB).
_PROBE_BODY_BYTES_READING = 2_097_152
# A page this short after cleaning is not a read (a title, a cookie banner); below it the browser reads the page.
_READ_MIN_CHARS = 120
_PROBE_JSON_LOOKAHEAD = 4096
_PROBE_SNIPPET_CHARS = 2048


# Older Camoufox Max workers expose Playwright navigation/evaluation over HTTP
# but do not expose a response event stream. This init script keeps the same
# JSON-first observation point as Scrapling for those workers. The current Max
# server uses native bounded response capture first.
_CAPTURE_INIT_SCRIPT = r"""
(() => {
  const state = { items: [], errors: [], startedAt: Date.now() };
  const maxItems = 80;
  const maxBodyChars = 1200000;

  const add = (entry) => {
    if (state.items.length >= maxItems || !entry || !entry.url) return;
    const body = typeof entry.body === "string" ? entry.body.slice(0, maxBodyChars) : "";
    const contentType = String(entry.contentType || "").toLowerCase();
    if (!body || (!contentType.includes("json") && !/^\s*[\[{]/.test(body))) return;
    let payload;
    try {
      payload = JSON.parse(body);
    } catch (_) {
      return;
    }
    state.items.push({
      url: String(entry.url),
      method: String(entry.method || "GET"),
      status: Number(entry.status || 0),
      contentType: entry.contentType || "application/json",
      responseBytes: body.length,
      requestBodyBytes: typeof entry.requestBody === "string" ? entry.requestBody.length : 0,
      payload,
    });
  };

  const nativeFetch = window.fetch;
  if (nativeFetch) {
    window.fetch = async function(...args) {
      const response = await nativeFetch.apply(this, args);
      try {
        const request = args[0] instanceof Request ? args[0] : null;
        const init = args[1] || {};
        const body = await response.clone().text();
        add({
          url: response.url || (typeof args[0] === "string" ? args[0] : request?.url),
          method: init.method || request?.method || "GET",
          status: response.status,
          contentType: response.headers.get("content-type") || "",
          requestBody: typeof init.body === "string" ? init.body : "",
          body,
        });
      } catch (error) {
        if (state.errors.length < 10) state.errors.push(String(error));
      }
      return response;
    };
  }

  const nativeOpen = XMLHttpRequest.prototype.open;
  const nativeSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function(method, url, ...rest) {
    this.__universalRequest = { method, url: String(url) };
    return nativeOpen.call(this, method, url, ...rest);
  };
  XMLHttpRequest.prototype.send = function(body) {
    this.addEventListener("load", () => {
      try {
        add({
          url: this.responseURL || this.__universalRequest?.url,
          method: this.__universalRequest?.method || "GET",
          status: this.status,
          contentType: this.getResponseHeader("content-type") || "",
          requestBody: typeof body === "string" ? body : "",
          body: this.responseText,
        });
      } catch (error) {
        if (state.errors.length < 10) state.errors.push(String(error));
      }
    });
    return nativeSend.call(this, body);
  };

  window.__UNIVERSAL_CAPTURE__ = state;
})();
"""

_CAPTURE_EXPRESSION = """
(() => {
  const state = window.__UNIVERSAL_CAPTURE__;
  return state ? state.items : [];
})()
"""

_PAGE_EXPRESSION = r"""
(() => {
  const contentType = document.contentType || "";
  const text = document.body?.textContent || "";
  let payload = null;
  if (contentType.toLowerCase().includes("json") || /^\s*[\[{]/.test(text)) {
    try { payload = JSON.parse(text); } catch (_) {}
  }
  return {
    url: location.href,
    contentType,
    htmlBytes: (document.documentElement?.outerHTML || "").length,
    payload,
    visibleText: (document.body?.innerText || "").slice(0, 200000),
    links: Array.from(document.querySelectorAll("a[href]")).slice(0, 600)
      .map(a => [(a.innerText || a.textContent || "").trim().slice(0, 160), a.href]),
  };
})()
"""


def _wants_content(spec: ExtractionSpec) -> bool:
    """A reading-mode contract: the spec asks for the page's free text."""
    from universal_extractor import normalize_token as _norm
    return any("content" in _norm(key) or "text" in _norm(key) for key in spec.expected_fields)


_LINK_KEYS = frozenset({"links", "link", "urls", "hrefs", "references", "sources"})
_MAX_LINKS = 200


def _wants_links(spec: ExtractionSpec) -> bool:
    """A read that also asks for the page's links (free-text request for links/references, 2026-11-27)."""
    from universal_extractor import normalize_token as _norm
    return _wants_content(spec) and any(_norm(key) in _LINK_KEYS for key in spec.expected_fields)


def _clean_links(pairs, base: str) -> list[dict[str, str]]:
    from urllib.parse import urldefrag, urljoin
    out, seen = [], set()
    for text, href in pairs:
        href = (href or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absolute = urldefrag(urljoin(base, href))[0]
        if not absolute.startswith(("http://", "https://")) or absolute in seen:
            continue
        seen.add(absolute)
        out.append({"text": re.sub(r"\s+", " ", text or "").strip()[:160], "url": absolute})
        if len(out) >= _MAX_LINKS:
            break
    return out


def _page_links(body: str, base: str, plain_text: bool = False) -> list[dict[str, str]]:
    """The links of a page: its anchors (HTML) or its Markdown links / bare URLs (text)."""
    if plain_text:
        pairs = re.findall(r"\[([^\]]{0,200})\]\((https?://[^)\s]+)\)", body)
        pairs += [("", u) for u in re.findall(r"(?<![(\[])\bhttps?://[^\s<>()\]\[\"']+", body)]
        return _clean_links(pairs, base)
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        found = re.findall(r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", body, re.S)
        return _clean_links([(re.sub(r"<[^>]+>", "", text), href) for href, text in found], base)
    soup = BeautifulSoup(body, "html.parser")
    return _clean_links(((a.get_text(" ", strip=True), a.get("href")) for a in soup.find_all("a", href=True)), base)


def _with_links(result: ExtractionResult, links: list[dict[str, str]] | None) -> ExtractionResult:
    """Attach the page's links to the read record (after the projection, which would take them for records)."""
    if links is not None and result.records:
        result.records[0]["links"] = links
    return result


class CamoufoxMaxError(RuntimeError):
    """Raised when Camoufox Max cannot complete a browser operation."""


class CamoufoxMaxClient:
    """Small async client for the active Camoufox Max HTTP contract."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_CAMOUFOX_URL,
        user_id: str = DEFAULT_USER_ID,
        capture_wait_seconds: float = _CAPTURE_WAIT_SECONDS,
        timeout_seconds: float = 45.0,
        request_fn: Callable[[str, str, Mapping[str, Any] | None], dict[str, Any]] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.user_id = user_id
        self.capture_wait_seconds = max(0.5, capture_wait_seconds)
        self.timeout_seconds = max(1.0, timeout_seconds)
        self._request_fn = request_fn or self._request_sync

    def _request_sync(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        data = None
        headers = {"Accept": "application/json"}
        if path.startswith("/session/state"):
            tok = (os.environ.get("CAMOFOX_STATE_TOKEN") or "").strip()
            if not tok:
                cands: list[str | None] = [
                    os.environ.get("CAMOFOX_STATE_TOKEN_FILE"),
                    os.path.join(os.environ.get("CAMOFOX_DATA_DIR", ""), "state-api.token") if os.environ.get("CAMOFOX_DATA_DIR") else None,
                ]
                _ir = None
                try:
                    import subprocess as _sub
                    _out = _sub.run(["walter", "instance", "path"], capture_output=True, text=True, timeout=3).stdout.strip()
                    if _out:
                        _ir = Path(_out)
                except Exception:
                    _ir = None
                if _ir is not None:
                    _srv = "cloakbrowser-max" if ":9378" in str(self.base_url) else "camoufox-max"
                    cands.append(str(_ir / "state" / "browse" / _srv / "state-api.token"))
                cands.append(str(Path.home() / ".camoufox-max-data" / "state-api.token"))
                for cand in cands:
                    if cand and Path(cand).is_file():
                        try:
                            tok = Path(cand).read_text(encoding="utf-8").strip()
                            if tok:
                                break
                        except OSError:
                            pass
            if tok:
                headers["X-Walter-Session-Token"] = tok
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read()
                status = response.status
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise CamoufoxMaxError(f"HTTP {exc.code} {path}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise CamoufoxMaxError(f"Camoufox Max unavailable at {self.base_url}: {exc.reason}") from exc
        try:
            result = json.loads(raw or b"{}")
        except json.JSONDecodeError as exc:
            raise CamoufoxMaxError(f"Camoufox Max returned non-JSON for {path} (HTTP {status})") from exc
        if not isinstance(result, dict):
            raise CamoufoxMaxError(f"Camoufox Max returned an invalid object for {path}")
        return result

    async def _request(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(self._request_fn, method, path, payload)

    async def _evaluate(self, tab_id: str, expression: str) -> Any:
        response = await self._request(
            "POST",
            "/tab/evaluate",
            {"userId": self.user_id, "tabId": tab_id, "expression": expression},
        )
        if "result" not in response:
            raise CamoufoxMaxError(f"Camoufox Max evaluation omitted result: {response}")
        return response["result"]

    @staticmethod
    def _candidate(
        item: Mapping[str, Any],
        spec: ExtractionSpec,
        started: float,
        default_url: str,
    ) -> ResponseCandidate | None:
        payload = item.get("payload")
        if payload is None:
            return None
        score, matched_fields, record_count = score_payload(payload, spec)
        try:
            response_bytes = int(item.get("responseBytes") or 0)
        except (TypeError, ValueError):
            response_bytes = 0
        if response_bytes <= 0:
            response_bytes = len(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).encode()
            )
        try:
            status = int(item.get("status") or 200)
        except (TypeError, ValueError):
            status = 200
        try:
            request_body_bytes = int(item.get("requestBodyBytes") or 0)
        except (TypeError, ValueError):
            request_body_bytes = 0
        return ResponseCandidate(
            url=str(item.get("url") or default_url),
            method=str(item.get("method") or "GET"),
            status=status,
            content_type=str(item.get("contentType") or "application/json"),
            response_bytes=response_bytes,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            payload=payload,
            matched_fields=matched_fields,
            record_count=record_count,
            score=score,
            request_body_bytes=request_body_bytes,
        )

    async def extract_one(self, url: str, spec: ExtractionSpec) -> ExtractionResult:
        started = time.perf_counter()
        candidates: list[ResponseCandidate] = []
        seen_payloads: set[str] = set()
        tab_id: str | None = None
        html_bytes = 0
        error: str | None = None
        native_capture_supported: bool | None = None
        page_links: list[dict[str, str]] | None = None

        def add_candidate(item: Mapping[str, Any]) -> None:
            candidate = self._candidate(item, spec, started, url)
            if candidate is None:
                return
            fingerprint = hashlib.sha256(
                json.dumps(candidate.payload, ensure_ascii=False, sort_keys=True, default=str).encode()
            ).hexdigest()
            dedupe_key = f"{candidate.url}|{candidate.method}|{fingerprint}"
            if dedupe_key not in seen_payloads:
                seen_payloads.add(dedupe_key)
                candidates.append(candidate)

        try:
            created = await self._request(
                "POST",
                "/tab/new",
                {"userId": self.user_id, "listItemId": "universal-extractor"},
            )
            tab_id = str(created.get("tabId") or "")
            if not tab_id:
                raise CamoufoxMaxError(f"Camoufox Max did not return a tabId: {created}")
            await self._request(
                "POST",
                "/tab/add-init-script",
                {"userId": self.user_id, "tabId": tab_id, "script": _CAPTURE_INIT_SCRIPT},
            )
            await self._request(
                "POST",
                "/tab/navigate",
                {"userId": self.user_id, "tabId": tab_id, "url": url},
            )

            deadline = time.monotonic() + self.capture_wait_seconds
            reading = _wants_content(spec)
            read_from = time.monotonic() + 1.5
            last_text_len = -1
            while True:
                if reading and time.monotonic() >= read_from:
                    # Reading a page (2026-11-27): the content is the rendered text, not a JSON response; once it is
                    # there and stopped growing, waiting the whole capture window only delays the read.
                    probe_text = await self._evaluate(tab_id, "(document.body?.innerText || '').length")
                    text_len = int(probe_text) if isinstance(probe_text, (int, float)) else 0
                    if text_len >= 500 and text_len == last_text_len:
                        break
                    last_text_len, read_from = text_len, time.monotonic() + 1.0
                if native_capture_supported is not False:
                    try:
                        capture_response = await self._request(
                            "POST",
                            "/tab/network-captures",
                            {"userId": self.user_id, "tabId": tab_id},
                        )
                        native_capture_supported = True
                        captured = capture_response.get("captures", [])
                    except CamoufoxMaxError:
                        # Older Max workers do not have the native endpoint;
                        # retain the injected collector as a compatibility path.
                        native_capture_supported = False
                        captured = await self._evaluate(tab_id, _CAPTURE_EXPRESSION)
                else:
                    captured = await self._evaluate(tab_id, _CAPTURE_EXPRESSION)
                if isinstance(captured, list):
                    for item in captured[:_MAX_CAPTURE_ITEMS]:
                        if isinstance(item, Mapping):
                            add_candidate(item)
                if any(
                    meets_spec(candidate.matched_fields, candidate.record_count, spec)
                    for candidate in candidates
                ):
                    break
                if time.monotonic() >= deadline:
                    break
                await asyncio.sleep(0.25)

            page_info = await self._evaluate(tab_id, _PAGE_EXPRESSION)
            if isinstance(page_info, Mapping):
                try:
                    html_bytes = int(page_info.get("htmlBytes") or 0)
                except (TypeError, ValueError):
                    html_bytes = 0
                direct_payload = page_info.get("payload")
                if direct_payload is not None:
                    add_candidate(
                        {
                            "url": page_info.get("url") or url,
                            "method": "GET",
                            "status": 200,
                            "contentType": page_info.get("contentType") or "application/json",
                            "payload": direct_payload,
                        }
                    )
                # Reading mode (content_only), same rule as the HTTP route's HTML_CONTENT_DIRECT: the rendered page's
                # visible text is the content (captured JSON with a "content" key is usually a consent or i18n blob).
                visible = re.sub(r"\n{2,}", "\n", str(page_info.get("visibleText") or "")).strip()
                # A JSON document read as text keeps its own projection when it already holds the fields asked.
                json_served = direct_payload is not None and meets_spec(*score_payload(direct_payload, spec)[1:], spec)
                if _wants_content(spec) and visible and not json_served and (
                        len(visible) >= 120 or direct_payload is not None):
                    candidates[:] = []   # the rendered text already holds what those responses displayed
                    if _wants_links(spec):
                        page_links = _clean_links(page_info.get("links") or [], str(page_info.get("url") or url))
                    candidates.append(
                        ResponseCandidate(
                            url=str(page_info.get("url") or url),
                            method="DOM",
                            status=200,
                            content_type="text/html",
                            response_bytes=len(visible.encode("utf-8", errors="replace")),
                            elapsed_ms=(time.perf_counter() - started) * 1000,
                            payload={"content": visible},
                            matched_fields={"content"},
                            record_count=1,
                            score=100.0,
                        )
                    )
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:500]
        finally:
            if tab_id:
                try:
                    await self._request(
                        "POST",
                        "/tab/close",
                        {"userId": self.user_id, "tabId": tab_id},
                    )
                except Exception:
                    # Closing a crashed tab must not hide the extraction result.
                    pass

        result = finalize_extraction_result(
            url,
            spec,
            started,
            candidates,
            html_bytes=html_bytes,
            error=error,
        )
        return _with_links(result, page_links)


# ---------------------------------------------------------------------------
# Lot 1 — signal-aware routing: cheap pre-flight probe, API discovery and a
# validated HTTP replay downgrade. No LLM is involved anywhere in this layer.
# ---------------------------------------------------------------------------

def _visible_text(body: str) -> str:
    """The readable text of an HTML body. A page that serves its content to clients without JavaScript inside
    <noscript> (2026-11-27: ai.google.dev puts the whole page as Markdown in <noscript><pre>, and the rest of its body
    is an empty app shell) is read from there; otherwise <noscript> is noise (« enable JavaScript »)."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(body, "lxml")
    for tag in soup(["script", "style", "svg", "nav", "footer"]):
        tag.decompose()
    hidden = [ns.get_text(separator="\n", strip=True) for ns in soup("noscript")]
    for ns in soup("noscript"):
        ns.decompose()
    squash = lambda s: re.sub(r"\n{2,}", "\n", s).strip()  # noqa: E731
    text = squash(soup.get_text(separator="\n", strip=True))
    alt = squash(max(hidden, key=len, default=""))
    return alt if len(text) < 500 and len(alt) > len(text) else text


def _is_app_shell(text: str, body: str) -> bool:
    """A short text in a heavy scripted page is the shell of a client-rendered app (menus, footer links), not the page:
    the browser renders it (2026-11-27: an RTINGS review gave 1.3 k chars of menus out of 160 KB of HTML)."""
    return len(text) < 2000 and "<script" in body.lower() and len(text) < 0.02 * len(body)


def _is_plain_text(content_type: str | None) -> bool:
    """A textual resource that is its own content (Markdown, plain text, llms.txt, CSV, XML), not an HTML page."""
    ct = (content_type or "").split(";")[0].strip().lower()
    return (ct.startswith("text/") and ct not in ("text/html", "text/javascript", "text/css")) or ct in (
        "application/markdown", "application/x-markdown", "application/xml", "application/rss+xml",
        "application/atom+xml")


def _looks_like_challenge(status: int, content_type: str, snippet: str) -> bool:
    """Recognize Cloudflare/challenge blocks from cheap signals only."""
    if status in (403, 429, 503):
        return True
    low = snippet.lower()
    markers = (
        "cf-challenge",
        "cloudflare",
        "captcha",
        "attention required",
        "just a moment",
        "enable javascript and cookies",
        "__cf_chl",
    )
    return any(marker in low for marker in markers)


def _html_utility_ratio(raw: str) -> float:
    """Rough useful-text ratio: visible text bytes / total bytes (0..1)."""
    if not raw:
        return 0.0
    text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", raw, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    visible = len(" ".join(text.split()))
    return round(visible / max(1, len(raw)), 4)


async def http_probe(
    url: str,
    *,
    timeout: float = _HTTP_PROBE_TIMEOUT,
    content_hints: Sequence[str] | None = None,
    session: Any = None,
    max_bytes: int = _PROBE_BODY_BYTES,
) -> dict[str, Any]:
    """Cheap GET probe that returns technical signals for routing.

    Reads up to _PROBE_BODY_BYTES so the heuristic judges the page body, not
    just the <head>. The body is kept in ``body`` (limited) so callers can
    score/extract directly from the probe result and avoid a second fetch
    when the contract can already be satisfied (HTTP_DIRECT_SUCCESS).

    ``content_hints`` are raw alias tokens of the requested fields (title,
    price...). When they are present in the body, ``content_present`` is True
    and a SPA label must not trigger browser escalation: the content the caller
    asked for is already in the static HTML.
    """
    started = time.perf_counter()
    result: dict[str, Any] = {
        "status": None,
        "content_type": None,
        "bytes": 0,
        "is_json": False,
        "has_scripts": False,
        "html_ratio": 0.0,
        "looks_spa": False,
        "content_present": False,
        "challenge": False,
        "redirect_target": None,
        "error": None,
        "probe_ms": 0,
        "body": None,
    }
    hints = [t for t in (content_hints or []) if t]
    if hints:
        hints = sorted({normalize_token(t) for t in hints})

    def _probe() -> None:
        request = urllib.request.Request(url, headers=_HTTP_PROBE_HEADERS, method="GET")
        try:
            if session is not None:
                from session_http import session_opener
                opener = session_opener(session, url)
                response_context = opener.open(request, timeout=timeout)
            else:
                response_context = urllib.request.urlopen(request, timeout=timeout)
            with response_context as response:
                result["status"] = response.status
                result["content_type"] = str(response.headers.get("content-type") or "").lower()
                result["redirect_target"] = response.geturl()
                raw = response.read(max_bytes)
        except urllib.error.HTTPError as exc:
            result["status"] = exc.code
            result["content_type"] = str(exc.headers.get("content-type") or "").lower()
            try:
                raw = exc.read(max_bytes)
            except Exception:
                raw = b""
        except urllib.error.URLError as exc:
            result["error"] = f"{type(exc).__name__}: {exc.reason}"
            return

        result["bytes"] = len(raw)
        result["truncated"] = len(raw) >= max_bytes
        snippet = raw.decode("utf-8", errors="replace")
        result["body"] = snippet
        result["is_json"] = "json" in (result["content_type"] or "") or snippet.lstrip().startswith(("{", "["))
        result["has_scripts"] = bool(re.search(r"<script", snippet, flags=re.I))
        result["html_ratio"] = _html_utility_ratio(snippet)
        # Content presence: are the requested field tokens actually in the
        # static body? If yes, never treat the page as an empty SPA shell.
        if hints and not result["is_json"]:
            normalized = normalize_token(snippet)
            result["content_present"] = all(hint in normalized for hint in hints)
        # JS-rendered SPA heuristic: lots of scripts, almost no visible text,
        # and no direct content in the page body.
        result["looks_spa"] = (
            result["has_scripts"]
            and result["html_ratio"] < 0.20
            and not result["is_json"]
            and not result["content_present"]
        )
        result["challenge"] = _looks_like_challenge(result["status"], result["content_type"], snippet)

    try:
        await asyncio.to_thread(_probe)
    except Exception as exc:  # pragma: no cover - defensive
        result["error"] = f"{type(exc).__name__}: {exc}"
    result["probe_ms"] = round((time.perf_counter() - started) * 1000)
    return result


def _endpoint_contract(candidate: ResponseCandidate, *, max_contract_chars: int = 400) -> dict[str, Any] | None:
    """Describe a discovered XHR/API endpoint without storing response data.

    Only structural context is kept: method, URL (sans query values for
    sensitive keys), content type, matched fields. Secrets stay out.
    """
    if candidate is None:
        return None
    try:
        parsed = urllib.parse.urlsplit(candidate.url)
    except Exception:
        return None
    contract = {
        "url": candidate.url[:max_contract_chars],
        "method": candidate.method or "GET",
        "content_type": (candidate.content_type or "")[:100],
        "status": candidate.status,
        "matched_fields": list(candidate.matched_fields or []),
        "record_count": candidate.record_count or 0,
        "score": round(float(candidate.score or 0.0), 2),
    }
    # Keep the query string only if it contains parametrized tokens that a
    # replay can re-render; never persist credential-like values.
    if "json" in (candidate.content_type or "").lower():
        contract["query"] = parsed.query[:200]
    return contract


@dataclass
class RoutedResult:
    result: ExtractionResult
    route: str
    attempts: list[dict[str, Any]]
    escalation: dict[str, Any] | None = None
    profile: dict[str, Any] | None = None
    trace: list[str] | None = None
    signals: dict[str, Any] | None = None
    probe: dict[str, Any] | None = None
    downgrade: dict[str, Any] | None = None
    total_s: float | None = None

    def summary(self) -> dict[str, Any]:
        payload = self.result.summary()
        # elapsed_s = the whole access (probe + every attempt); the route's own time stays in last_attempt_s and each
        # attempt carries its own elapsed_s (2026-11-27: a 58 s access used to show 11.9 s, its last attempt).
        last_attempt_s = payload.get("elapsed_s")
        if self.total_s is not None:
            payload["elapsed_s"] = round(self.total_s, 2)
        payload.update(
            {
                "last_attempt_s": last_attempt_s,
                "route": self.route,
                "attempts": self.attempts,
                "escalation": self.escalation,
                "profile": self.profile,
                "trace": self.trace,
                "signals": self.signals,
                # Probe stays cheap to serialize: status + content-type + flags.
                "probe": (
                    {
                        "status": self.probe.get("status"),
                        "content_type": self.probe.get("content_type"),
                        "is_json": self.probe.get("is_json"),
                        "looks_spa": self.probe.get("looks_spa"),
                        "content_present": self.probe.get("content_present"),
                        "challenge": self.probe.get("challenge"),
                        "probe_ms": self.probe.get("probe_ms"),
                        "probe_s": round((self.probe.get("probe_ms") or 0) / 1000, 2),
                        "bytes": self.probe.get("bytes"),
                        "truncated": self.probe.get("truncated"),
                    }
                    if self.probe
                    else None
                ),
                "downgrade": self.downgrade,
            }
        )
        return payload


class UniversalRouter:
    """Route structured extraction from cheap JSON-first to full stealth."""

    def __init__(
        self,
        *,
        scrapling_extractor: UniversalExtractor | None = None,
        camoufox_client: CamoufoxMaxClient | None = None,
        webtop_client: WebtopCdpClient | None = None,
        fallback_to_camoufox: bool = True,
        fallback_to_webtop: bool = True,
        profile_index: ProfileIndex | None = None,
    ) -> None:
        self.scrapling = scrapling_extractor
        self.camoufox = camoufox_client
        self.webtop = webtop_client
        self.fallback_to_camoufox = fallback_to_camoufox
        self.fallback_to_webtop = fallback_to_webtop
        self.profile_index = profile_index

    @staticmethod
    def _usable(result: ExtractionResult) -> bool:
        return bool(result.valid_candidate_count and result.records)

    @staticmethod
    def _attempt(backend: str, result: ExtractionResult) -> dict[str, Any]:
        return {
            "backend": backend,
            "usable": UniversalRouter._usable(result),
            "elapsed_s": round(result.elapsed_s, 2),
            "candidate_count": len(result.candidates),
            "record_count": len(result.records),
            "error": result.error,
        }

    @staticmethod
    def _error_result(url: str, spec: ExtractionSpec, message: str) -> ExtractionResult:
        return finalize_extraction_result(url, spec, time.perf_counter(), [], error=message)

    async def _run_backend(
        self,
        backend: str,
        url: str,
        spec: ExtractionSpec,
        profile_hit: Any = None,
    ) -> ExtractionResult:
        if backend == "replay":
            if self.scrapling is None or profile_hit is None:
                return self._error_result(url, spec, "Replay backend is unavailable")
            replay_one = getattr(self.scrapling, "replay_one", None)
            template = profile_hit.entry.get("replay_template")
            if replay_one is None or not isinstance(template, Mapping):
                return self._error_result(url, spec, "Learned replay template is unavailable")
            return await replay_one(
                url,
                spec,
                template,
                expected_shape_fingerprint=profile_hit.entry.get("shape_fingerprint"),
            )
        if backend == "api-replay":
            # Entry-point downgrade: reuse the learned JSON template that was
            # validated by the ExtractionSpec scorer on a prior visit.
            if self.scrapling is None or profile_hit is None:
                return self._error_result(url, spec, "API replay backend is unavailable")
            replay_one = getattr(self.scrapling, "replay_one", None)
            template = profile_hit.entry.get("replay_template")
            if replay_one is None or not isinstance(template, Mapping):
                return self._error_result(url, spec, "Learned API replay template is unavailable")
            return await replay_one(
                url,
                spec,
                template,
                expected_shape_fingerprint=profile_hit.entry.get("shape_fingerprint"),
            )
        if backend == "scrapling":
            if self.scrapling is None:
                return self._error_result(url, spec, "Scrapling backend is unavailable")
            return await self.scrapling.extract_one(url, spec)
        if backend == "camoufox-max":
            if self.camoufox is None:
                return self._error_result(url, spec, "Camoufox Max backend is unavailable")
            return await self.camoufox.extract_one(url, spec)
        if backend == "webtop-cdp":
            if self.webtop is None:
                return self._error_result(url, spec, "Webtop CDP backend is unavailable")
            return await self.webtop.extract_one(url, spec)
        raise ValueError(f"unknown backend: {backend}")

    def _discover_api_endpoints(
        self,
        result: ExtractionResult,
        source_url: str,
        *,
        max_endpoints: int = 3,
    ) -> list[ResponseCandidate]:
        """Extract XHR/network JSON candidates whose URL differs from the page.

        This is the API discovery signal: what the page displayed came from
        these endpoints. DOM candidates are excluded by construction.
        """
        discovered: list[ResponseCandidate] = []
        for candidate in result.candidates:
            method = (candidate.method or "GET").upper()
            if method == "DOM":
                continue
            if not candidate.payload or "json" not in (candidate.content_type or "").lower():
                continue
            try:
                candidate_host = urllib.parse.urlsplit(candidate.url).netloc
                source_host = urllib.parse.urlsplit(source_url).netloc
            except Exception:
                continue
            if not candidate_host or candidate_host != source_host:
                continue
            if candidate.url.rstrip("/") == source_url.rstrip("/"):
                continue
            discovered.append(candidate)
            if len(discovered) >= max_endpoints:
                break
        discovered.sort(key=lambda c: (c.score or 0.0), reverse=True)
        return discovered

    async def _api_replay_attempt(
        self,
        url: str,
        spec: ExtractionSpec,
        endpoint: ResponseCandidate,
        *,
        profile_hit: Any = None,
        session: Any = None,
    ) -> tuple[ExtractionResult, str]:
        """Replay a discovered API endpoint over plain HTTP, validated by the
        same ExtractionSpec scorer. No LLM. Returns (result, trace) where the
        trace is API_REPLAY_VALIDATED or API_REPLAY_FAILED.

        When a session is attached, only the cookies scoped to the endpoint's
        domain are forwarded (never the whole cookie jar).
        """
        started = time.perf_counter()
        trace = "API_REPLAY_FAILED"
        if self.scrapling is None:
            return (
                self._error_result(url, spec, "API replay unavailable (no scrapling extractor)"),
                trace,
            )
        try:
            from profile_index import build_replay_template

            template = build_replay_template(
                url,
                endpoint.url,
                method=endpoint.method or "GET",
                content_type=endpoint.content_type,
                dynamic_query_keys=spec.replay_query_keys,
            )
            if template is None:
                return (
                    self._error_result(url, spec, f"Endpoint not replay-safe: {endpoint.url[:160]}"),
                    trace,
                )
        except Exception as exc:
            return (
                self._error_result(url, spec, f"Replay template build failed: {exc}"[:300]),
                trace,
            )

        expected_shape = None
        if profile_hit is not None:
            expected_shape = profile_hit.entry.get("shape_fingerprint")
        cookies = None
        if session is not None:
            try:
                from browse_session import cookies_for_domain, SessionManager

                session_dir = SessionManager().storage_state_path(session)
                if session_dir.exists():
                    import json as _json

                    storage = _json.loads(session_dir.read_text("utf-8"))
                    jar = storage.get("cookies", []) or []
                    cookies = cookies_for_domain(jar, urllib.parse.urlsplit(endpoint.url).netloc) or None
            except Exception:
                cookies = None  # session storage unavailable: replay unauthenticated
        replay_result = await self.scrapling.replay_one(
            url,
            spec,
            template,
            expected_shape_fingerprint=expected_shape,
            cookies=cookies,
        )
        if self._usable(replay_result):
            trace = "API_REPLAY_VALIDATED"
            replay_result.elapsed_s = round(time.perf_counter() - started, 3)
            return replay_result, trace
        if replay_result.error:
            replay_result.error = f"api-replay: {replay_result.error}"[:300]
        return replay_result, trace

    async def _run_api_downgrade(
        self,
        url: str,
        spec: ExtractionSpec,
        browser_result: ExtractionResult,
        *,
        profile_hit: Any = None,
        session: Any = None,
    ) -> tuple[ExtractionResult | None, str]:
        """Try HTTP replay downgrade; keep browser result as immediate fallback.

        Returns (None, trace) when no replayable endpoint exists or the replay
        failed — the caller keeps the browser result (reversible downgrade).
        """
        endpoints = self._discover_api_endpoints(browser_result, url)
        if not endpoints:
            return None, ""
        replay_result, trace = await self._api_replay_attempt(
            url, spec, endpoints[0], profile_hit=profile_hit, session=session
        )
        if trace == "API_REPLAY_VALIDATED":
            return replay_result, trace
        return None, trace

    def _auto_order(
        self,
        preferred_route: str | None,
        *,
        replay_available: bool = False,
        signals: Mapping[str, Any] | None = None,
        reading: bool = False,
        domain_hint: Mapping[str, Any] | None = None,
    ) -> list[str]:
        """Build the normal chain, moving only a fresh validated hint to front.

        Signal-aware: after a cheap probe, a direct-JSON endpoint skips the
        browser ladder entirely and a challenge skips the plain HTTP attempt.

        Intent-aware (2026-11-27): reading a page (``reading``) does not start with Scrapling, whose strength is catching
        the site's JSON responses (it waits up to 30 s for one; a page read never gets it): the browser reads the page.
        Scrapling stays first for structured extraction, and for a read where this page's profile or the domain's
        record for reads prefers it. A 5xx other than 503 gets one browser attempt. ``domain_hint`` (ProfileIndex.
        domain_hint, per operation kind, several distinct paths required) moves the route that worked on this domain
        first and a route that only ever failed there last, never out of the chain.
        """
        order = ["scrapling"]
        signals = signals or {}
        hint = domain_hint or {}
        status = signals.get("status") or 0
        is_json = bool(signals.get("is_json"))
        challenge = bool(signals.get("challenge"))
        looks_spa = bool(signals.get("looks_spa"))

        if self.fallback_to_camoufox:
            # Keep an unavailable Camoufox attempt visible for diagnostics; the
            # existing router contract reports it before recommending Webtop.
            order.append("camoufox-max")
            if self.fallback_to_webtop and self.webtop is not None:
                order.append("webtop-cdp")

        if is_json and not (reading and self.fallback_to_camoufox):
            # Direct JSON endpoint: no browser needed at all (downgrade-first). A read the probe could not serve as
            # JSON (2026-11-27: a shop page whose body began with « [ ») goes to the browser like any page read.
            order = ["scrapling"]
        elif is_json:
            order = ["camoufox-max"]
        elif challenge:
            # Challenge/anti-bot: skip bare HTTP, jump straight to stealth.
            order = ["camoufox-max"]
            if self.fallback_to_webtop and self.webtop is not None:
                order.append("webtop-cdp")
        elif isinstance(status, int) and status >= 500 and self.fallback_to_camoufox:
            # Server error (503 is handled as a challenge): one browser attempt, not the whole ladder.
            order = ["camoufox-max"]
        elif reading and self.fallback_to_camoufox:
            if preferred_route != "scrapling" and hint.get("prefer") != "scrapling":
                order = [b for b in order if b != "scrapling"]
        elif looks_spa:
            # JS-rendered: keep HTTP first (cheap negative), then browser.
            order = ["scrapling", "camoufox-max"]
            if self.fallback_to_webtop and self.webtop is not None:
                order.append("webtop-cdp")

        for route in hint.get("skip") or ():
            if route in order and len(order) > 1 and route != preferred_route:
                order.remove(route)
                order.append(route)
        if hint.get("prefer") in order and hint.get("prefer") != preferred_route:
            order.remove(hint["prefer"])
            order.insert(0, hint["prefer"])

        if replay_available:
            order.insert(0, "replay")
        if preferred_route == "api-replay" and "api-replay" not in order:
            order.insert(0, "api-replay")
        if preferred_route in order:
            order.remove(preferred_route)
            order.insert(0, preferred_route)
        return order

    @staticmethod
    def _escalation(mode: str, last_backend: str, attempts: list[dict[str, Any]]) -> dict[str, Any] | None:
        if mode == "scrapling":
            return None
        recommended = {
            "replay": "scrapling",
            "api-replay": "scrapling",
            "scrapling": "webtop-cdp",
            "camoufox-max": "webtop-cdp",
            "webtop-cdp": "brave-mac-cdp",
        }.get(last_backend, "brave-mac-cdp")
        return {
            "recommended_backend": recommended,
            "reason": "No semantically valid candidate survived the attempted extraction routes",
        }

    async def extract_one(
        self,
        url: str,
        spec: ExtractionSpec,
        *,
        mode: str = "auto",
        session: Any = None,
    ) -> RoutedResult:
        started = time.perf_counter()
        routed = await self._route_one(url, spec, mode=mode, session=session)
        routed.total_s = time.perf_counter() - started
        return routed

    def _content_result(self, url: str, spec: ExtractionSpec, text: str, content_type: str,
                        raw_len: int, body: str | None = None) -> ExtractionResult:
        """A page read served by the probe itself: its text is the content."""
        candidate = ResponseCandidate(
            url=url,
            method="DOM" if "html" in content_type else "GET",
            status=200,
            content_type=content_type,
            response_bytes=raw_len,
            elapsed_ms=0,
            payload={"content": text[:200_000]},
            matched_fields={"content"},
            record_count=1,
            score=100.0,
        )
        links = (_page_links(body if body is not None else text, url, plain_text="html" not in content_type)
                 if _wants_links(spec) else None)
        return _with_links(finalize_extraction_result(url, spec, time.perf_counter(), [candidate]), links)

    def _observe_route(self, url: str, reading: bool, route: str, ok: bool) -> None:
        if self.profile_index is not None and hasattr(self.profile_index, "observe_route"):
            self.profile_index.observe_route(url, "read" if reading else "extract", route, ok)

    async def _route_one(
        self,
        url: str,
        spec: ExtractionSpec,
        *,
        mode: str = "auto",
        session: Any = None,
    ) -> RoutedResult:
        if mode not in {"auto", "scrapling", "camoufox", "webtop"}:
            raise ValueError("mode must be auto, scrapling, camoufox, or webtop")
        reading = _wants_content(spec)

        authenticated_session = session is not None and (session.identity != 'anonymous' or session.authenticated or session.cookie_count > 0)
        live_browser_session = bool(authenticated_session and isinstance(getattr(session, 'labels', None), dict) and session.labels.get('live_browser_session'))
        if authenticated_session and not live_browser_session and mode != 'auto':
            return RoutedResult(self._error_result(url, spec, 'authenticated browser adapter not qualified; use managed HTTP auto mode'), 'session-http', [])
        if live_browser_session:
            # World A managed browser session (created by browser_session / walter-browser):
            # route strictly through the authenticated browser engine, never anonymous HTTP/Scrapling.
            if self.camoufox is None:
                return RoutedResult(self._error_result(url, spec, 'managed browser engine unavailable; anonymous fallback refused'),
                                    'camoufox-max', [{'backend': 'camoufox-max', 'usable': False}], trace=['LIVE_BROWSER_SESSION'])
            res = await self._run_backend("camoufox-max", url, spec)
            ok = not res.error and bool(res.records or res.best_candidate)
            return RoutedResult(res, 'camoufox-max', [{'backend': 'camoufox-max', 'usable': ok}], trace=['LIVE_BROWSER_SESSION'])
        attempts: list[dict[str, Any]] = []
        last_result: ExtractionResult | None = None
        signals: dict[str, Any] | None = None
        probe: dict[str, Any] | None = None
        trace: list[str] = []
        downgrade: dict[str, Any] | None = None
        profile_hit = self.profile_index.lookup(url, spec) if self.profile_index is not None and not authenticated_session else None
        profile_summary = (
            profile_hit.summary()
            if profile_hit is not None
            else ({"hit": False, "key": profile_key(url, spec)} if self.profile_index is not None else None)
        )

        # Lot 1: cheap signal probe (auto mode only). Zero LLM.
        if mode == "auto":
            hints = sorted(
                {
                    token
                    for aliases in spec.expected_fields.values()
                    for token in (normalize_token(a) for a in aliases)
                    if token
                }
            )
            probe = await http_probe(url, content_hints=hints, **({"session": session} if authenticated_session else {}),
                                     **({"max_bytes": _PROBE_BODY_BYTES_READING} if reading else {}))
            probe_attempt = {"backend": "probe", "usable": True,
                             "elapsed_s": round((probe.get("probe_ms") or 0) / 1000, 2)}
            signals = {
                "status": probe.get("status"),
                "content_type": probe.get("content_type"),
                "is_json": probe.get("is_json"),
                "has_scripts": probe.get("has_scripts"),
                "html_ratio": probe.get("html_ratio"),
                "looks_spa": probe.get("looks_spa"),
                "content_present": probe.get("content_present"),
                "challenge": probe.get("challenge"),
            }
            if probe.get("is_json"):
                trace.append("API_JSON_DIRECT")
            elif probe.get("challenge"):
                trace.append("CHALLENGE_DETECTED")
            elif probe.get("content_present"):
                trace.append("HTML_STATIC")
            elif probe.get("looks_spa"):
                trace.append("SPA_DETECTED")
            else:
                trace.append("HTTP_ATTEMPT")

            # HTTP_DIRECT_PATH: score/extract straight from the probe body and
            # only fetch again if the body is missing or the contract fails.
            body = probe.get("body") if probe.get("status") and 200 <= probe["status"] < 300 else None
            if probe.get("is_json") and body:
                try:
                    direct_payload = json.loads(body)
                    direct_score, direct_matched, direct_count = score_payload(direct_payload, spec)
                    if _wants_content(spec) and not meets_spec(direct_matched, direct_count, spec):
                        # Reading mode on a JSON URL: the document itself is the content to read.
                        direct_payload = {"content": body[:200_000]}
                        direct_score, direct_matched, direct_count = 100.0, ("content",), 1
                    if meets_spec(direct_matched, direct_count, spec):
                        direct_started = time.perf_counter()
                        candidate = ResponseCandidate(
                            url=url,
                            method="GET",
                            status=probe.get("status") or 200,
                            content_type=probe.get("content_type") or "application/json",
                            response_bytes=len(body.encode("utf-8", errors="replace")),
                            elapsed_ms=(time.perf_counter() - direct_started) * 1000,
                            payload=direct_payload,
                            matched_fields=direct_matched,
                            record_count=direct_count,
                            score=direct_score,
                        )
                        direct_result = finalize_extraction_result(
                            url, spec, direct_started, [candidate]
                        )
                        if self._usable(direct_result):
                            if self.profile_index is not None and not authenticated_session:
                                self.profile_index.observe(
                                    url,
                                    spec,
                                    route="scrapling",
                                    result=direct_result,
                                    attempts=[probe_attempt],
                                    api_discovered=False,
                                    api_replay_validated=None,
                                )
                                # Lot 3: promote a capability after repeatable success.
                                self._learn_capability_on_success(url, spec, "probe-http", direct_result, direct_result.elapsed_s)
                                self.profile_index.observe_domain(
                                    url,
                                    route="probe-http",
                                    success=True,
                                    elapsed_s=direct_result.elapsed_s,
                                    endpoint_url=url,
                                )
                            self._observe_route(url, reading, "probe-http", True)
                            trace.append("HTTP_DIRECT_SUCCESS")
                            return RoutedResult(
                                result=direct_result,
                                route="probe-http",
                                attempts=[probe_attempt],
                                profile=dict(profile_summary) if profile_summary is not None else None,
                                trace=trace,
                                signals=signals,
                                probe=probe,
                            )
                except (ValueError, TypeError):
                    pass  # not parseable JSON: fall through to the normal ladder
            elif body and "html" in (probe.get("content_type") or ""):
                # Static HTML fast path: the contract may already be satisfied
                # in the body the probe fetched. Zero second request, zero browser.
                try:
                    # Reading mode (content_only): the spec asks for free text.
                    from universal_extractor import normalize_token as _norm

                    wants_content = reading
                    app_shell = False
                    if wants_content:
                        try:
                            visible_text = _visible_text(body)
                            app_shell = _is_app_shell(visible_text, body)
                            if len(visible_text) >= _READ_MIN_CHARS and not app_shell:
                                content_result = self._content_result(
                                    url, spec, visible_text, "text/html",
                                    len(body.encode("utf-8", errors="replace")), body=body)
                                if self._usable(content_result) and content_result.records:
                                    if self.profile_index is not None and not authenticated_session:
                                        self.profile_index.observe(
                                            url,
                                            spec,
                                            route="static-html",
                                            result=content_result,
                                            attempts=[probe_attempt],
                                        )
                                    self._observe_route(url, reading, "static-html", True)
                                    trace.append("HTML_CONTENT_DIRECT")
                                    return RoutedResult(
                                        result=content_result,
                                        route="static-html",
                                        attempts=[probe_attempt],
                                        profile=(
                                            dict(profile_summary) if profile_summary is not None else None
                                        ),
                                        trace=trace,
                                        signals=signals,
                                        probe=probe,
                                    )
                        except ImportError:
                            pass  # bs4 unavailable: normal ladder
                    from static_html import extract_static_html

                    static_result = extract_static_html(url, body, spec)
                    if self._usable(static_result) and not app_shell:
                        if self.profile_index is not None and not authenticated_session:
                            self.profile_index.observe(
                                url,
                                spec,
                                route="static-html",
                                result=static_result,
                                attempts=[probe_attempt],
                                api_discovered=False,
                                api_replay_validated=None,
                            )
                            # Lot 3: promote a capability after repeatable success.
                            self._learn_capability_on_success(url, spec, "static-html", static_result, static_result.elapsed_s)
                            self.profile_index.observe_domain(
                                url,
                                route="static-html",
                                success=True,
                                elapsed_s=static_result.elapsed_s,
                                endpoint_url=url,
                            )
                        self._observe_route(url, reading, "static-html", True)
                        trace.append("HTML_STATIC_DIRECT")
                        return RoutedResult(
                            result=static_result,
                            route="static-html",
                            attempts=[probe_attempt],
                            profile=(
                                dict(profile_summary) if profile_summary is not None else None
                            ),
                            trace=trace,
                            signals=signals,
                            probe=probe,
                        )
                except ImportError:
                    pass  # static extractor unavailable: normal ladder

        if mode == "auto" and probe is not None:
            status = probe.get("status") or 0
            ctype = probe.get("content_type") or ""
            raw_body = probe.get("body") or ""
            # A textual resource (Markdown, plain text, llms.txt, XML…) read as content: the body is the content
            # (2026-11-27: Runway's api.md took 46 s through Scrapling and Camoufox for what the probe already had).
            if (reading and 200 <= status < 300 and _is_plain_text(ctype)
                    and len(raw_body.strip()) >= _READ_MIN_CHARS):
                text_result = self._content_result(url, spec, raw_body.strip(), ctype.split(";")[0],
                                                   len(raw_body.encode("utf-8", errors="replace")))
                if self._usable(text_result):
                    if self.profile_index is not None and not authenticated_session:
                        self.profile_index.observe(url, spec, route="static-html", result=text_result,
                                                   attempts=[probe_attempt])
                    self._observe_route(url, reading, "static-html", True)
                    trace.append("TEXT_CONTENT_DIRECT")
                    return RoutedResult(
                        result=text_result, route="static-html", attempts=[probe_attempt],
                        profile=dict(profile_summary) if profile_summary is not None else None,
                        trace=trace, signals=signals, probe=probe)
            # A page that really does not exist: the server says so and it is not an anti-bot page (those come as
            # 403/429/503 or carry challenge markers). Answer at once instead of running every browser on an error page,
            # unless this very page was read before (a known address that now 404s to robots only).
            known_page = profile_hit is not None and profile_hit.preferred_route is not None
            if status in (404, 410) and not probe.get("challenge") and not known_page:
                trace.append("NOT_FOUND")
                return RoutedResult(
                    result=self._error_result(
                        url, spec,
                        f"page not found (HTTP {status}): this address does not exist on the site; search for the "
                        "right address (a guessed URL is often wrong). mode='camoufox' forces a browser read."),
                    route="probe-http",
                    attempts=[{**probe_attempt, "usable": False}],
                    profile=dict(profile_summary) if profile_summary is not None else None,
                    trace=trace, signals=signals, probe=probe)

        if authenticated_session:
            return RoutedResult(self._error_result(url, spec, 'managed authenticated HTTP did not satisfy the contract; no anonymous fallback'),
                                'session-http', [{'backend':'session-http', 'usable':False}], trace=trace, signals=signals, probe=probe)

        if mode == "auto":
            hint = None
            if self.profile_index is not None and hasattr(self.profile_index, "domain_hint"):
                try:
                    hint = self.profile_index.domain_hint(url, "read" if reading else "extract")
                except Exception:  # noqa: BLE001 — a hint is optional
                    hint = None
            if hint and (hint.get("prefer") or hint.get("skip")) and signals is not None:
                signals["domain_hint"] = {k: hint[k] for k in ("prefer", "skip")}
            order = self._auto_order(
                profile_hit.preferred_route if profile_hit is not None else None,
                replay_available=bool(profile_hit and profile_hit.replay_available),
                signals=signals,
                reading=reading,
                domain_hint=hint,
            )
            if signals and isinstance(signals.get("status"), int) and signals["status"] >= 500 and not signals.get("challenge"):
                trace.append("SERVER_ERROR_ONE_ATTEMPT")
        else:
            order = {
                "scrapling": ["scrapling"],
                "camoufox": ["camoufox-max"],
                "webtop": ["webtop-cdp"] if self.fallback_to_webtop else [],   # off: leaves from the server's IP
            }[mode]

        for backend in order:
            result = await self._run_backend(backend, url, spec, profile_hit)
            attempt = self._attempt(backend, result)
            attempts.append(attempt)
            last_result = result
            if mode == "auto":
                self._observe_route(url, reading, backend, attempt["usable"])
            if self._usable(result):
                # Lot 1: API discovery + validated HTTP replay downgrade.
                # Browser/context stays live (Camoufox Max server keeps the
                # browser warm); the browser result is the immediate fallback
                # if the replay fails (reversible downgrade).
                if backend in ("camoufox-max", "webtop-cdp"):
                    replay_result, replay_trace = await self._run_api_downgrade(
                        url,
                        spec,
                        result,
                        profile_hit=profile_hit,
                        session=session,
                    )
                    if replay_trace:
                        trace.append(replay_trace)
                    if replay_result is not None:
                        downgrade = {
                            "from": backend,
                            "to": "api-replay",
                            "validated": True,
                            "endpoint": (
                                _endpoint_contract(replay_result.best_candidate)
                                if replay_result.best_candidate is not None
                                else None
                            ),
                        }
                        trace.append("DOWNGRADE_HTTP")
                        result = replay_result
                        backend = "api-replay"
                        if self.profile_index is not None:
                            self.profile_index.observe(
                                url,
                                spec,
                                route=backend,
                                result=result,
                                attempts=attempts,
                                api_discovered=True,
                                api_replay_validated=True,
                                endpoint_contract=downgrade.get("endpoint"),
                            )
                        profile = dict(profile_summary) if profile_summary is not None else None
                        if profile is not None:
                            profile.update(
                                {
                                    "route_used": "api-replay",
                                    "route_learned": "api-replay",
                                    "downgraded_from": downgrade["from"],
                                }
                            )
                        return RoutedResult(
                            result=result,
                            route=backend,
                            attempts=attempts,
                            profile=profile,
                            trace=trace,
                            signals=signals,
                            probe=probe,
                            downgrade=downgrade,
                        )
                    trace.append("FALLBACK_BROWSER")
                if self.profile_index is not None:
                    self.profile_index.observe(
                        url,
                        spec,
                        route=backend,
                        result=result,
                        attempts=attempts,
                        api_discovered=False,
                        api_replay_validated=None,
                    )
                    # Lot 3: promote a capability once a journey is repeatable.
                    self._learn_capability_on_success(url, spec, backend, result, result.elapsed_s)
                    self.profile_index.observe_domain(
                        url,
                        route=backend,
                        success=True,
                        elapsed_s=result.elapsed_s,
                        endpoint_url=(result.best_candidate.url if result.best_candidate else None),
                    )
                profile = dict(profile_summary) if profile_summary is not None else None
                if profile is not None:
                    previous_route = profile.get("stored_route")
                    profile.update(
                        {
                            "route_used": backend,
                            "route_learned": backend,
                            "relearned": bool(
                                backend != "replay" and previous_route and previous_route != backend
                            ),
                            "replayed": backend == "replay",
                        }
                    )
                return RoutedResult(
                    result=result,
                    route=backend,
                    attempts=attempts,
                    profile=profile,
                    trace=trace,
                    signals=signals,
                    probe=probe,
                )
            if mode != "auto":
                break

        assert last_result is not None
        last_backend = attempts[-1]["backend"]
        if self.profile_index is not None:
            self.profile_index.observe(
                url,
                spec,
                route=last_backend,
                result=last_result,
                attempts=attempts,
            )
        profile = dict(profile_summary) if profile_summary is not None else None
        if profile is not None:
            profile["route_used"] = last_backend
            profile["route_learned"] = profile.get("stored_route")
        return RoutedResult(
            result=last_result,
            route=last_backend,
            attempts=attempts,
            escalation=self._escalation(mode, last_backend, attempts),
            profile=profile,
            trace=trace,
            signals=signals,
            probe=probe,
        )

    def _learn_capability_on_success(
        self,
        url: str,
        spec: ExtractionSpec,
        route: str,
        result: ExtractionResult,
        elapsed_s: float,
    ) -> None:
        """Auto-promote a capability after repeatable success (zero LLM).

        Only operations with an identifiable name (search/find/list/...)
        become capabilities; plain page fetches never do. Two consecutive
        successes on the same journey are required before promotion.
        """
        if self.profile_index is None:
            return
        try:
            from profile_index import cap_capability_name  # noqa: F401
        except ImportError:
            pass
        from profile_index import capability_name_from_spec, parameterize_url_slots, url_scope

        scope = url_scope(url)
        name = capability_name_from_spec(spec, scope)
        if not name:
            return
        hit = self.profile_index.lookup(url, spec)
        if hit is None or int(hit.entry.get("success_count") or 0) < _PROMOTE_MIN_SUCCESSES:
            return
        best = result.best_candidate
        recipe_url = parameterize_url_slots(url, dynamic_keys=spec.replay_query_keys)
        impl: dict[str, Any] = {
            "type": "api-replay" if route in ("api-replay", "replay") else ("static-html" if route == "static-html" else "browse"),
            "route": route,
            "url": recipe_url,
            "page_url": url,  # original page for rediscovery after a recipe break
            "expected_fields": {
                str(key): list(aliases) for key, aliases in spec.expected_fields.items()
            },
            "required_fields": list(spec.required_fields),
            "min_records": spec.min_records,
            "score_threshold": spec.score_threshold,
        }
        if best is not None and best.url != url:
            impl["endpoint"] = best.url
        try:
            capability = self.profile_index.register_capability(
                scope["host"],
                name,
                inputs={
                    key: "string" for key in scope["query_keys"]
                } or {"q": "string"},
                outputs={
                    str(key): "any" for key in spec.expected_fields
                },
                implementation=impl,
            )
            self.profile_index.observe_capability(
                scope["host"],
                name,
                success=True,
                latency_ms=max(0.0, float(elapsed_s) * 1000.0),
                score=result.best_candidate.score if result.best_candidate else None,
                record_count=len(result.records),
            )
        except Exception:
            pass  # learning is best-effort, never breaks extraction

    async def close(self) -> None:
        if self.scrapling is not None:
            await self.scrapling.close()
        if self.webtop is not None:
            await self.webtop.close()


def _parse_expected_fields(raw: str) -> dict[str, tuple[str, ...]]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"--expected-fields must be JSON: {exc}") from exc
    if not isinstance(value, dict) or not value:
        raise argparse.ArgumentTypeError("--expected-fields must be a non-empty JSON object")
    parsed: dict[str, tuple[str, ...]] = {}
    for canonical, aliases in value.items():
        if isinstance(aliases, str):
            aliases = [aliases]
        if not isinstance(aliases, list) or not aliases:
            raise argparse.ArgumentTypeError(f"Field {canonical!r} needs a non-empty alias list")
        parsed[str(canonical)] = tuple(str(alias) for alias in aliases)
    return parsed


def _spec_from_args(args: argparse.Namespace) -> ExtractionSpec:
    if args.profile:
        from panel_server import SCENARIOS, spec_for

        scenario = SCENARIOS.get(args.profile)
        if scenario is None:
            known = ", ".join(sorted(SCENARIOS))
            raise SystemExit(f"Unknown profile {args.profile!r}; choose one of: {known}")
        return spec_for(scenario)
    if not args.expected_fields:
        if getattr(args, "capability", None):
            # The capability implementation carries its own contract.
            return ExtractionSpec(
                name=getattr(args, "capability", "capability").split("/")[-1],
                expected_fields={"value": ("value",)},
                required_fields=("value",),
                min_records=1,
                score_threshold=1.0,
            )
        raise SystemExit("Provide --profile or --expected-fields JSON")
    return ExtractionSpec(
        name="cli",
        expected_fields=_parse_expected_fields(args.expected_fields),
        required_fields=tuple(args.required_field),
        min_records=args.min_records,
        score_threshold=args.score_threshold,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Universal JSON-first web extraction router")
    parser.add_argument("--url", required=False, help="Target URL (required unless --capability is used)")
    parser.add_argument("--profile", help="Built-in test-lab profile, e.g. flight-search")
    parser.add_argument("--expected-fields", help="JSON object mapping canonical fields to aliases")
    parser.add_argument("--required-field", action="append", default=[], help="Required canonical field (repeatable)")
    parser.add_argument("--min-records", type=int, default=1)
    parser.add_argument("--score-threshold", type=float, default=25.0)
    parser.add_argument("--mode", choices=("auto", "scrapling", "camoufox", "webtop"), default="auto")
    parser.add_argument("--camoufox-url", default=DEFAULT_CAMOUFOX_URL)
    parser.add_argument("--camoufox-user-id", default=DEFAULT_USER_ID)
    parser.add_argument("--capture-wait", type=float, default=_CAPTURE_WAIT_SECONDS)
    parser.add_argument("--webtop-cdp-url", default=DEFAULT_WEBTOP_CDP_URL)
    parser.add_argument("--webtop-wait", type=float, default=12.0)
    parser.add_argument("--webtop-navigation-timeout", type=float, default=35.0)
    parser.add_argument("--pretty", action="store_true")
    # Lot 2 — first-class sessions.
    parser.add_argument("--session-id", default=None, help="Reuse a persisted session by id")
    parser.add_argument("--identity", choices=("anonymous", "personal", "temporary"), default="anonymous")
    parser.add_argument("--persistent", action="store_true", help="Persist the session after the task")
    parser.add_argument("--network", choices=("local", "vpn", "proxy"), default="local",
                        help="Session network scope (local is ALWAYS the default)")
    parser.add_argument("--country", default=None, help="Exit country for vpn/proxy network scope")
    parser.add_argument("--session-save", action="store_true", help="Explicitly save after completion")
    # Lot 3 — capability fast path (web memory).
    parser.add_argument("--capability", default=None,
                        help="Execute a learned capability, e.g. dummyjson.com/product_search")
    parser.add_argument("--capability-inputs", default=None,
                        help='JSON object of capability inputs, e.g. {"category":"laptops"}')
    parser.add_argument("--no-cache", action="store_true", help="Force fresh execution (bypass result cache)")
    # Lot 4 correction — search-lite route (universal web entry point).
    parser.add_argument("--search", default=None,
                        help="Web search query (lite path: no browser, no LLM; results as links+snippets)")
    parser.add_argument("--search-count", type=int, default=5, help="Max search results (1-8)")
    parser.add_argument("--search-backend", choices=("auto", "parallel", "brave", "ddg"),
                        default=os.environ.get("WALTER_BROWSE_SEARCH_BACKEND", "auto"),
                        help="search-lite backend (auto = Brave then DuckDuckGo; parallel = trial)")
    return parser


LOCAL_EXIT = "http://127.0.0.1:1084"   # walter-exit-local: the owner's real IP, fail closed (2026-10-28)


def _enforce_exit(args: argparse.Namespace) -> None:
    """Page reads never leave from the server's bare IP, whatever the caller (an old facade loaded in a long-lived
    MCP server included): without an explicit WALTER_BROWSE_PROXY, the owner's local exit is imposed here, where the
    requests are made. Key-authenticated search (--search) keeps the server's own route (owner decision, 2026-10-28)."""
    if args.search:
        return
    proxy = os.environ.get("WALTER_BROWSE_PROXY") or os.environ.get("WALTER_BROWSE_EXIT_LOCAL", LOCAL_EXIT)
    os.environ.update(WALTER_BROWSE_PROXY=proxy, HTTP_PROXY=proxy, HTTPS_PROXY=proxy, http_proxy=proxy,
                      https_proxy=proxy, NO_PROXY="127.0.0.1,localhost,::1", no_proxy="127.0.0.1,localhost,::1")
    for k in ("ALL_PROXY", "all_proxy"):
        os.environ.pop(k, None)


def _session_exit(session: BrowseSession) -> str:
    """Proxy URL of the exit a managed session asked for: network=vpn = the NordVPN exit of session.country
    (`walter-wg-exit use nordvpn-<cc>`, started on demand, its IP and country checked through the tunnel).
    Anything else, or an exit that cannot be opened, refuses the request: no fallback to another route."""
    import subprocess
    if session.network != "vpn":
        raise SessionError(f"network={session.network!r} has no exit: use network=vpn with a country")
    cc = (session.country or "").strip().lower()
    if not re.fullmatch(r"[a-z]{2}", cc):
        raise SessionError("network=vpn needs a two-letter exit country (ISO code, e.g. fr, us, jp)")
    env = {k: v for k, v in os.environ.items() if k.lower() not in
           ("http_proxy", "https_proxy", "all_proxy", "no_proxy", "walter_browse_proxy")}   # exit control plane
    r = subprocess.run(["walter-wg-exit", "use", f"nordvpn-{cc}"], capture_output=True, text=True, timeout=240, env=env)
    url = (r.stdout.strip().splitlines() or [""])[-1]
    if r.returncode or not re.fullmatch(r"http://127\.0\.0\.1:\d+", url):
        raise SessionError(f"NordVPN exit {cc.upper()} unavailable, request refused (no fallback): "
                           f"{(r.stderr or r.stdout).strip()[-300:]}")
    return url


def _local_exit_state() -> dict[str, Any]:
    try:
        state = json.loads(Path(os.environ.get("WALTER_EXIT_LOCAL_STATE", "/run/walter-exit-local.json")).read_text())
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _route_page_reads(args: argparse.Namespace) -> dict[str, Any] | None:
    """Owner rule (2026-11-07): when the local exit is closed (the Mac on its France tunnel), a page read switches to
    the Chromium engine, which always leaves by the default France exit, instead of failing on every site. HTTP reads
    stay fail closed, so the read goes straight to the browser. Managed sessions and explicit engines keep their own
    route; an unknown exit state keeps the fail-closed behaviour."""
    if args.search or args.capability or not args.url or args.session_id or args.identity != "anonymous" \
            or args.network != "local" or args.persistent or args.mode not in ("auto", "camoufox") \
            or args.camoufox_url != DEFAULT_CAMOUFOX_URL:
        return None
    state = _local_exit_state()
    if state.get("route") in (None, "open"):
        return None
    args.camoufox_url = os.environ.get("WALTER_CHROMIUM_URL", DEFAULT_CHROMIUM_URL)
    args.mode = "camoufox"
    return {"local_exit": "closed", "why": state.get("why"), "engine": "chromium", "network": "default exit (France)"}


async def _run_cli(args: argparse.Namespace) -> int:
    if not args.capability and not args.url and not args.search:
        raise SystemExit("Provide --url, --search, or --capability")
    _enforce_exit(args)
    exit_route = _route_page_reads(args)
    if args.search:
        # Lot 4 correction — search-lite: the universal web entry point's
        # lightest route. No LLM, no browser, ~1s.
        from search_lite import search_lite

        payload = search_lite(args.search, count=max(1, min(args.search_count, 8)), backend=args.search_backend)
        print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None, default=str))
        return 0 if payload["success"] else 2
    spec = _spec_from_args(args)
    scrapling: UniversalExtractor | None = None
    try:
        scrapling = UniversalExtractor(
            concurrency=1,
            candidate_wait_ms=30_000,
            return_wait_ms=250,
            persistent_sessions=True,
            session_max_pages=2,
        )
    except Exception:
        # The route remains usable in explicit Camoufox mode when the optional
        # Scrapling virtualenv is not the interpreter running this command.
        scrapling = None

    # Lot 2 — Session Manager: acquire a first-class session when requested.
    from browse_session import SessionManager

    session: BrowseSession | None = None
    camoufox_user_id = args.camoufox_user_id
    session_trace: dict[str, Any] | None = None
    sctx = SessionManager()
    if args.session_id or args.identity != "anonymous" or args.network != "local" or args.persistent:
        if args.session_id:
            try:
                session = sctx.load(args.session_id)
            except SessionError:
                # Bridge World A (browser_session / walter-browser live sessions in ~/.cache/walter-browser/)
                # so `walter_browse(session_id="google-me")` works seamlessly without anonymous fallback.
                browser_cache = Path.home() / ".cache" / "walter-browser"
                tab_file = browser_cache / f"{args.session_id}.tab"
                eng_file = browser_cache / f"{args.session_id}.engine"
                if re.fullmatch(r"[A-Za-z0-9._-]{1,80}", args.session_id) and tab_file.is_file():
                    live_eng = "camoufox"
                    try:
                        if eng_file.is_file():
                            live_eng = eng_file.read_text(encoding="utf-8").strip() or "camoufox"
                    except OSError:
                        pass
                    from browse_session import BrowseSession
                    session = BrowseSession(
                        id=args.session_id,
                        identity="personal",
                        network="local",
                        persistent=True,
                        engine=live_eng,
                        authenticated=True,
                        labels={"live_browser_session": True},
                    )
                    if live_eng in ("chromium", "cloak", "cloakbrowser") and args.camoufox_url == DEFAULT_CAMOFOX_URL:
                        args.camoufox_url = "http://127.0.0.1:9378"
                else:
                    raise SessionError('requested managed session unavailable; anonymous fallback refused') from None
            if args.network != "local" and (session.network, (session.country or "").lower()) != \
                    (args.network, (args.country or "").lower()):
                raise SessionError(f"session {session.id} leaves through network={session.network} "
                                   f"country={session.country}; one session = one exit, open a new session")
        if session is None:
            session = sctx.create(
                session_id=args.session_id,
                identity=args.identity,
                persistent=args.persistent,
                network=args.network,
                country=args.country,
            )
        session_trace = session.summary()
        is_live_world_a = isinstance(getattr(session, "labels", None), dict) and session.labels.get("live_browser_session")
        camoufox_user_id = session.id if is_live_world_a else f"session-{session.id}"
        # Session-scoped network: only when explicitly requested (network=vpn + country = NordVPN exit of that
        # country). The browser AND the page reads of this session use that exit; unavailable = refused, never
        # another exit (2026-11-11).
        if session.network != "local":
            proxy_url = await asyncio.to_thread(_session_exit, session)
            os.environ.update(WALTER_BROWSE_PROXY=proxy_url, HTTP_PROXY=proxy_url, HTTPS_PROXY=proxy_url,
                              http_proxy=proxy_url, https_proxy=proxy_url)
            client = CamoufoxMaxClient(base_url=args.camoufox_url, user_id=camoufox_user_id)
            await asyncio.to_thread(
                client._request_sync, "POST", "/session/new",
                {"userId": camoufox_user_id, "proxy": {"server": proxy_url}},
            )
            sctx.log_event(session, "NETWORK_ROUTE", mode=session.network, country=session.country,
                           exit=f"nordvpn-{session.country.lower()}")

    router = UniversalRouter(
        fallback_to_webtop=os.environ.get("WALTER_BROWSE_WEBTOP", "off") == "on",   # Webtop leaves from the server's IP (2026-10-28)
        scrapling_extractor=scrapling,
        camoufox_client=CamoufoxMaxClient(
            base_url=args.camoufox_url,
            user_id=camoufox_user_id,
            capture_wait_seconds=args.capture_wait,
        ),
        webtop_client=WebtopCdpClient(
            cdp_url=args.webtop_cdp_url,
            wait_seconds=args.webtop_wait,
            navigation_timeout_seconds=args.webtop_navigation_timeout,
        ),
        profile_index=ProfileIndex(),
    )
    try:
        if args.capability:
            # Lot 3 — capability fast path (virtual API execution).
            from capability_engine import CapabilityEngine

            host, _, name = args.capability.partition("/")
            host = host or args.capability
            name = name or "default"
            inputs = None
            if args.capability_inputs:
                inputs = json.loads(args.capability_inputs)
            engine = CapabilityEngine(router, index=ProfileIndex())
            cresult = await engine.execute(
                host,
                name,
                inputs,
                spec=spec,
                url=None,
                mode=args.mode,
                session=session,
                force_fresh=args.no_cache,
            )
            print(
                json.dumps(
                    cresult.to_dict(),
                    ensure_ascii=False,
                    indent=2 if args.pretty else None,
                    default=str,
                )
            )
            return 0 if cresult.records else 2
        routed = await router.extract_one(args.url, spec, mode=args.mode, session=session)
        if session is not None and session.persistent and args.session_save:
            sctx.save(session)
    finally:
        await router.close()
        if session is not None:
            # Temporary sessions are always cleaned up (no leakage); persistent
            # sessions stay on disk (never destroyed accidentally here).
            if not session.persistent:
                sctx.destroy(session.id)
            else:
                sctx.expire_stale()
    summary = routed.summary()
    if exit_route is not None:
        summary["exit"] = exit_route
    if session_trace is not None:
        summary["session"] = session_trace
    print(json.dumps(summary, ensure_ascii=False, indent=2 if args.pretty else None, default=str))
    return 0 if routed.result.records else 2


def main() -> int:
    args = _parser().parse_args()
    try:
        return asyncio.run(_run_cli(args))
    except SessionError as exc:   # a refused route or session is an answer for the caller, not a crash (2026-11-11)
        print(json.dumps({"success": False, "refused": True, "error": f"refused: {exc}"[:600]}, ensure_ascii=False))
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
