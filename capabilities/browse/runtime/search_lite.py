"""Search-lite backend for Walter Browse (Lot 4 correction).

A deliberately light search route: answers simple current-information
questions ("who won the GP yesterday?") with Google/Brave-style results in a
few hundred milliseconds — no LLM, no browser, no Scrapling. Escalation to
fetch/extract happens only if the caller needs page content.

Backends: Brave Search API (BRAVE_SEARCH_API_KEY, instance search env file);
Parallel Search API (PARALLEL_API_KEY through the Walter Secrets grant
`parallel`, reader `browse` — Bitwarden only, no file fallback; trial since
2026-11-22, explicit backend only: it returns dated results with long
page excerpts, so a caller can often answer without a page read).
Fallback: DuckDuckGo HTML endpoint (no key required) when Brave is absent.

The result shape is markdown-ish text (title + url + snippet), which keeps
the payload compact for the LLM.
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SEARCH_TIMEOUT = 8.0
MAX_RESULTS = 8

# Shared pacing (search_pace.py, 27/11): every search process takes its turn in its provider's cadence; temporary
# errors (429, 5xx, timeouts) are retried a bounded number of times, each retry taking a new turn in the queue.
MAX_ATTEMPTS = 3
QUEUE_WAIT = {"brave": 20.0, "ddg": 15.0, "parallel": 20.0}   # longest wait for a turn before taking the fallback
BACKEND_DEADLINE = {"brave": 30.0, "ddg": 45.0, "parallel": 60.0}  # seconds from the start of the search


def _read_env_key(name: str) -> str:
    """Read a key from the Hermes .env without importing python-dotenv."""
    try:
        from walter_paths import search_env_file
        env_path = search_env_file()
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except (OSError, RuntimeError):
        pass
    return os.environ.get(name, "")


PARALLEL_SEARCH_URL = "https://api.parallel.ai/v1beta/search"
PARALLEL_BETA = "search-extract-2025-10-10"
PARALLEL_EXCERPT_CHARS = 1500
PARALLEL_TIMEOUT = 25.0


def _grant_key(name: str) -> str:
    """A key Browse holds through its Walter Secrets grant (consumer `browse`). Empty when not granted."""
    if os.environ.get(name):
        return os.environ[name]
    import subprocess
    import sys
    try:
        root = subprocess.run(["walter", "path", "secrets"], capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if root and root not in sys.path:
        sys.path.insert(0, root)
    try:
        from walter_secrets import grants
        return grants.env_value(name, "browse")
    except Exception:  # noqa: BLE001 — not granted / vault locked: reported as not configured
        return ""


def parallel_search(query: str, count: int = 5, on_headers=None) -> list[dict[str, str]]:
    key = _grant_key("PARALLEL_API_KEY")
    if not key:
        raise RuntimeError("PARALLEL_API_KEY is not granted to browse")
    body = json.dumps({
        "objective": query,
        "search_queries": [query],
        "max_results": min(count, MAX_RESULTS),
        "excerpts": {"max_chars_per_result": PARALLEL_EXCERPT_CHARS},
    }).encode("utf-8")
    request = urllib.request.Request(
        PARALLEL_SEARCH_URL, data=body, method="POST",
        headers={"x-api-key": key, "Content-Type": "application/json", "parallel-beta": PARALLEL_BETA},
    )
    with urllib.request.urlopen(request, timeout=PARALLEL_TIMEOUT) as response:
        if on_headers:
            on_headers(response.headers)
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    results = []
    for item in payload.get("results") or []:
        url = item.get("url") or ""
        if not url:
            continue
        excerpt = "\n".join(e for e in (item.get("excerpts") or []) if e).strip()
        row = {"title": item.get("title") or "", "url": url, "snippet": excerpt[:PARALLEL_EXCERPT_CHARS]}
        if item.get("publish_date"):
            row["published"] = item["publish_date"]
        results.append(row)
    return results


def brave_search(query: str, count: int = 5, on_headers=None) -> list[dict[str, str]]:
    key = _read_env_key("BRAVE_SEARCH_API_KEY")
    if not key:
        raise RuntimeError("BRAVE_SEARCH_API_KEY is not configured")
    params = urllib.parse.urlencode({"q": query, "count": min(count, MAX_RESULTS)})
    request = urllib.request.Request(
        f"https://api.search.brave.com/res/v1/web/search?{params}",
        headers={"Accept": "application/json", "X-Subscription-Token": key},
    )
    with urllib.request.urlopen(request, timeout=SEARCH_TIMEOUT) as response:
        if on_headers:
            on_headers(response.headers)
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    results = []
    for item in (payload.get("web") or {}).get("results", []) or []:
        title = item.get("title") or ""
        url = item.get("url") or ""
        description = item.get("description") or ""
        if url:
            results.append({"title": title, "url": url, "snippet": description})
    return results


def ddg_search(query: str, count: int = 5, on_headers=None) -> list[dict[str, str]]:
    """No-key fallback: DuckDuckGo HTML endpoint (lightweight)."""
    params = urllib.parse.urlencode({"q": query, "kl": "us-en"})
    request = urllib.request.Request(
        f"https://html.duckduckgo.com/html/?{params}",
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(request, timeout=SEARCH_TIMEOUT) as response:
        html = response.read().decode("utf-8", errors="replace")
    # Very small parser: result links look like
    # <a class="result__a" href="//duckduckgo.com/l/?uddg=<urlencoded>&...">Title</a>
    import re

    results: list[dict[str, str]] = []
    for match in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html):
        href, title_html = match.group(1), match.group(2)
        url = href
        if "uddg=" in href:
            url = urllib.parse.unquote(href.split("uddg=", 1)[1].split("&", 1)[0])
        title = re.sub(r"<[^>]+>", "", title_html)
        title = re.sub(r"\s+", " ", title).strip()
        if url.startswith("http"):
            results.append({"title": title, "url": url, "snippet": ""})
        if len(results) >= count:
            break
    return results


class QueueFull(RuntimeError):
    """The provider's queue is longer than this search accepts to wait (or its quota is spent)."""


def _paced(backend: str, call, deadline: float, notes: dict[str, Any]) -> list[dict[str, str]]:
    """Run one provider call in its shared cadence; retry temporary errors, each retry in a new turn."""
    import random
    import urllib.error

    from search_pace import Pacer

    pacer = Pacer(backend)
    timeout = PARALLEL_TIMEOUT if backend == "parallel" else SEARCH_TIMEOUT
    last: Exception | None = None
    for _ in range(MAX_ATTEMPTS):
        room = deadline - time.time() - timeout
        wait = pacer.reserve(max(0.0, min(QUEUE_WAIT.get(backend, 15.0), room)))
        if wait is None:
            if last is not None:
                raise last
            raise QueueFull(f"{backend}: no turn within the wait this search accepts")
        if wait > 0:
            notes["waited_s"] = round(notes.get("waited_s", 0.0) + wait, 2)
            time.sleep(wait)
        try:
            return call(pacer.learn)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                pacer.refused(exc.headers)
            elif exc.code < 500:
                raise
            last = exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last = exc
            time.sleep(random.uniform(0.2, 0.8))   # never retry in step with the other searches of a burst
        notes["retries"] = notes.get("retries", 0) + 1
    assert last is not None
    raise last


def search_lite(
    query: str,
    *,
    count: int = 5,
    backend: str = "auto",
) -> dict[str, Any]:
    """Run the search-lite route. No LLM, no browser.

    Returns structured data:
        {success, query, count, results: [{title, url, snippet}], backend, elapsed_ms}
    """
    started = time.perf_counter()
    begun = time.time()
    notes: dict[str, Any] = {}
    used_backend = "none"
    results: list[dict[str, str]] = []
    error: str | None = None
    if backend == "parallel":
        try:
            results = _paced("parallel", lambda learn: parallel_search(query, count=count, on_headers=learn),
                             begun + BACKEND_DEADLINE["parallel"], notes)
            used_backend = "parallel"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:200]
            results = []
    if backend in ("auto", "brave"):
        try:
            results = _paced("brave", lambda learn: brave_search(query, count=count, on_headers=learn),
                             begun + BACKEND_DEADLINE["brave"], notes)
            used_backend = "brave"
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:200]
            results = []
    if not results and backend in ("auto", "ddg"):
        try:
            results = _paced("ddg", lambda learn: ddg_search(query, count=count, on_headers=learn),
                             begun + BACKEND_DEADLINE["ddg"], notes)
            used_backend = "ddg"
            error = None
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:200]
    return {
        "success": bool(results),
        "query": query,
        "count": len(results),
        "results": results,
        "backend": used_backend,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "error": error,
        **({"pacing": notes} if notes else {}),
    }


def results_to_text(payload: dict[str, Any]) -> str:
    """Compact text form for the LLM (escapes into one JSON string field)."""
    lines = [f"search:{payload.get('query', '')} (backend={payload.get('backend')}, {payload.get('elapsed_ms')}ms)"]
    for index, item in enumerate(payload.get("results", []), start=1):
        lines.append(
            f"{index}. {item.get('title', '')}\n   {item.get('url', '')}\n   {item.get('snippet', '')}"
        )
    return "\n".join(lines)

# --------------------------------------------------------------------------- media search (videos, images)

# Owner 2026-11-30 (« faut trouver un moyen pour les vidéos YouTube, carrousel »): a ChatGPT element panel shows a
# trailer and a carousel of pictures only in some of its versions; Browse finds them itself when one is missing.
# Videos: YouTube's own results page (no key, no quota, its ranking), Brave video search as fallback. Images: Brave
# image search. Both paced like every other search.
_YT_ID = __import__("re").compile(r"^[A-Za-z0-9_-]{11}$")


def _yt_text(node: Any) -> str:
    if isinstance(node, dict):
        if isinstance(node.get("simpleText"), str):
            return node["simpleText"]
        return "".join(str(r.get("text") or "") for r in node.get("runs") or [] if isinstance(r, dict))
    return ""


def youtube_videos(query: str, count: int = 3, *, hl: str = "fr", gl: str = "FR") -> list[dict[str, str]]:
    """Videos of YouTube's results page for ``query`` (long videos only: no shorts, no live): id, url, title,
    channel, duration, views, published."""
    import re

    params = urllib.parse.urlencode({"search_query": query, "hl": hl, "gl": gl, "sp": "EgIQAQ%3D%3D"}, safe="%")
    request = urllib.request.Request(
        f"https://www.youtube.com/results?{params}",
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
                 "Accept-Language": f"{hl}-{gl},{hl};q=0.9"},
    )
    with urllib.request.urlopen(request, timeout=SEARCH_TIMEOUT) as response:
        html = response.read(4 * 1024 * 1024).decode("utf-8", errors="replace")
    m = re.search(r"(?:var ytInitialData|window\[\"ytInitialData\"\])\s*=\s*", html)
    if not m:
        return []
    try:
        data, _ = json.JSONDecoder().raw_decode(html, m.end())
    except ValueError:
        return []
    found: list[dict[str, str]] = []

    def walk(node: Any) -> None:
        if len(found) >= count:
            return
        if isinstance(node, dict):
            vr = node.get("videoRenderer")
            if isinstance(vr, dict) and _YT_ID.match(str(vr.get("videoId") or "")) and vr.get("lengthText"):
                vid = vr["videoId"]
                found.append({"id": vid, "url": f"https://www.youtube.com/watch?v={vid}",
                              "title": _yt_text(vr.get("title"))[:300], "channel": _yt_text(vr.get("ownerText"))[:120],
                              "duration": _yt_text(vr.get("lengthText"))[:20],
                              "views": _yt_text(vr.get("shortViewCountText") or vr.get("viewCountText"))[:40],
                              "published": _yt_text(vr.get("publishedTimeText"))[:40]})
                return
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(data)
    return found


def _brave(kind: str, query: str, count: int, on_headers=None) -> list[dict[str, Any]]:
    key = _read_env_key("BRAVE_SEARCH_API_KEY")
    if not key:
        raise RuntimeError("BRAVE_SEARCH_API_KEY is not configured")
    params = urllib.parse.urlencode({"q": query, "count": count, "safesearch": "strict" if kind == "images" else "moderate"})
    request = urllib.request.Request(f"https://api.search.brave.com/res/v1/{kind}/search?{params}",
                                     headers={"Accept": "application/json", "X-Subscription-Token": key})
    with urllib.request.urlopen(request, timeout=SEARCH_TIMEOUT) as response:
        if on_headers:
            on_headers(response.headers)
        return list(json.loads(response.read().decode("utf-8", errors="replace")).get("results") or [])


def media_videos(query: str, count: int = 3) -> dict[str, Any]:
    """YouTube videos for ``query``: YouTube's results page, else Brave video search. Never raises."""
    import re

    started = time.perf_counter()
    begun = time.time()
    notes: dict[str, Any] = {}
    out: dict[str, Any] = {"query": query, "videos": [], "backend": "none", "error": None}
    try:
        out["videos"] = _paced("youtube", lambda learn: youtube_videos(query, count), begun + 20, notes)
        out["backend"] = "youtube"
    except Exception as exc:  # noqa: BLE001 — reported, then the fallback
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    if not out["videos"]:
        try:
            rows = _paced("brave", lambda learn: _brave("videos", query, 8, learn), begun + BACKEND_DEADLINE["brave"], notes)
            for r in rows:
                m = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{11})", str(r.get("url") or ""))
                if m and len(out["videos"]) < count:
                    v = r.get("video") or {}
                    out["videos"].append({"id": m.group(1), "url": f"https://www.youtube.com/watch?v={m.group(1)}",
                                          "title": str(r.get("title") or "").removesuffix(" - YouTube")[:300],
                                          "channel": str(v.get("creator") or v.get("publisher") or "")[:120],
                                          "duration": str(v.get("duration") or "")[:20], "views": "",
                                          "published": str(r.get("age") or "")[:40]})
            out["backend"], out["error"] = "brave", None
        except Exception as exc:  # noqa: BLE001
            out["error"] = out["error"] or f"{type(exc).__name__}: {exc}"[:200]
    out["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return out


def bing_images(query: str, count: int = 6, *, wide: bool = True) -> list[dict[str, Any]]:
    """Bing's image results page (no key, no quota): large landscape pictures when ``wide``. ``thumb`` = Bing's
    own copy resized and cropped to 1280×720 (light, never the origin's hotlink rules), ``img`` = the original."""
    import html as _html
    import re

    params = {"q": query, "first": 0, "count": max(count * 3, 12), "mmasync": 1, "setlang": "fr", "cc": "FR"}
    if wide:
        params["qft"] = "+filterui:aspect-wide+filterui:imagesize-wallpaper"
    request = urllib.request.Request(
        "https://www.bing.com/images/async?" + urllib.parse.urlencode(params),
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
                 "Accept-Language": "fr-FR,fr;q=0.9"},
    )
    with urllib.request.urlopen(request, timeout=SEARCH_TIMEOUT) as response:
        page = response.read(3 * 1024 * 1024).decode("utf-8", errors="replace")
    out: list[dict[str, Any]] = []
    for raw in re.findall(r'\bm="([^"]+)"', page):
        try:
            d = json.loads(_html.unescape(raw))
        except ValueError:
            continue
        murl, turl, purl = str(d.get("murl") or ""), str(d.get("turl") or ""), str(d.get("purl") or "")
        if not turl.startswith("https://") or re.search(r"tiktok|pinterest|instagram|facebook", murl + purl):
            continue
        out.append({"page": purl, "title": str(d.get("t") or "")[:300], "img": murl or turl,
                    "thumb": turl + ("&" if "?" in turl else "?") + "w=1280&h=720&c=7&rs=1&p=0" if wide else turl,
                    "w": 1280 if wide else None, "h": 720 if wide else None})
        if len(out) >= count:
            break
    return out


def media_images(query: str, count: int = 4, *, wide: bool = True) -> dict[str, Any]:
    """Pictures for ``query``: Bing's image results (no quota), else Brave image search (2 000 a month). Each: page
    url, title, original image, a light display copy (``thumb``), size."""
    started = time.perf_counter()
    begun = time.time()
    out: dict[str, Any] = {"query": query, "images": [], "backend": "bing", "error": None}
    try:
        out["images"] = _paced("bing", lambda learn: bing_images(query, count, wide=wide), begun + 15, {})
    except Exception as exc:  # noqa: BLE001 — reported, then the fallback
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    if out["images"]:
        out["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        return out
    out["backend"] = "brave"
    try:
        rows = _paced("brave", lambda learn: _brave("images", query, max(count * 2, 6), learn),
                      begun + BACKEND_DEADLINE["brave"], {})
        for r in rows:
            props, th = r.get("properties") or {}, r.get("thumbnail") or {}
            if (props.get("url") or th.get("src")) and len(out["images"]) < count:
                out["images"].append({"page": str(r.get("url") or ""), "title": str(r.get("title") or "")[:300],
                                      "img": str(props.get("url") or th.get("src")), "thumb": str(th.get("src") or props.get("url")),
                                      "w": props.get("width"), "h": props.get("height")})
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    out["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return out
