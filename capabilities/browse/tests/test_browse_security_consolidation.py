"""Regression tests for Browse security, egress proxy, country list, and World A/B session interop."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest


def test_server_max_defaults_loopback_and_guards_session_state():
    script = r"""
const mod = require('/walter/capabilities/browse/engine/server-max.js');
if (mod.HOST !== '127.0.0.1') {
  console.error('Expected HOST 127.0.0.1, got', mod.HOST);
  process.exit(1);
}
if (!mod.STATE_API_TOKEN || mod.STATE_API_TOKEN.length < 32) {
  console.error('Missing STATE_API_TOKEN');
  process.exit(2);
}
if (mod.isValidStateToken('wrong-token')) {
  console.error('Accepted invalid token');
  process.exit(3);
}
if (!mod.isValidStateToken(mod.STATE_API_TOKEN)) {
  console.error('Rejected valid token');
  process.exit(4);
}
const srv = mod.app.listen(0, '127.0.0.1', async () => {
  try {
    const port = srv.address().port;
    const r1 = await fetch(`http://127.0.0.1:${port}/session/state?userId=test`);
    if (r1.status !== 403) {
      console.error('Expected 403 without token, got', r1.status);
      process.exit(5);
    }
    const body = await r1.json();
    if (body.ok !== false) process.exit(6);
    srv.close(() => process.exit(0));
  } catch (e) {
    console.error(e);
    srv.close(() => process.exit(7));
  }
});
"""
    env = {**os.environ}
    env.pop("CAMOFOX_MAX_HOST", None)
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=15, env=env)
    assert r.returncode == 0, f"node check failed rc={r.returncode}: stdout={r.stdout} stderr={r.stderr}"


def test_browse_session_accepts_extended_iso_countries_and_rejects_garbage(tmp_path, monkeypatch):
    from browse_session import SessionError, SessionManager
    mgr = SessionManager(root=tmp_path)
    for cc in ("gb", "de", "ca", "es", "fr", "us", "jp"):
        s = mgr.create(network="vpn", country=cc)
        assert s.country == cc.upper()
    with pytest.raises(SessionError):
        mgr.create(network="vpn", country="ZZ")
    with pytest.raises(SessionError):
        mgr.create(network="vpn", country="france")


def test_session_http_respects_proxy_for_external_and_bypasses_loopback(tmp_path, monkeypatch):
    import session_http
    from browse_session import SessionManager

    mgr = SessionManager(root=tmp_path)
    sess = mgr.create(session_id="sess1", identity="personal", persistent=True)
    mgr.save(sess, storage_state={
        "cookies": [
            {"name": "sid", "value": "abc", "domain": "example.com", "path": "/", "secure": True},
            {"name": "sid", "value": "abc", "domain": "127.0.0.1", "path": "/", "secure": False},
        ]
    })
    monkeypatch.setattr(session_http, "SessionManager", lambda: mgr)

    monkeypatch.setenv("WALTER_BROWSE_PROXY", "http://127.0.0.1:1084")
    ext_opener = session_http.session_opener(sess, "https://example.com/private")
    ext_proxies = [h.proxies for h in ext_opener.handlers if hasattr(h, "proxies")]
    assert ext_proxies and ext_proxies[0].get("https") == "http://127.0.0.1:1084"

    loc_opener = session_http.session_opener(sess, "http://127.0.0.1:18080/private")
    loc_proxies = [h.proxies for h in loc_opener.handlers if hasattr(h, "proxies")]
    assert not loc_proxies or loc_proxies[0] == {}


def test_world_a_live_browser_session_routes_to_camoufox_without_anonymous_fallback():
    from browse_session import BrowseSession
    from universal_router import ExtractionResult, ExtractionSpec, UniversalRouter

    class FakeCamoufox:
        def __init__(self):
            self.calls = []
        async def extract_one(self, url, spec):
            self.calls.append(url)
            return ExtractionResult(url=url, elapsed_s=0.01, records=[{"title": "Dashboard"}])

    fake = FakeCamoufox()
    router = UniversalRouter(camoufox_client=fake)
    sess = BrowseSession(
        id="google-me", identity="personal", authenticated=True, persistent=True,
        labels={"live_browser_session": True},
    )
    res = asyncio.run(router.extract_one("https://example.com/account", ExtractionSpec(expected_fields={"title": ["title"]}), session=sess))
    assert res.route == "camoufox-max"
    assert "LIVE_BROWSER_SESSION" in res.trace
    assert fake.calls == ["https://example.com/account"]
