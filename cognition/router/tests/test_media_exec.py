from __future__ import annotations

import pytest

from walter_router.store import db
from walter_router.serve import media_exec


def test_parameters_are_coerced_to_what_the_model_accepts():
    assert media_exec.coerce("minimax-h3/text-to-video", {"prompt": "x", "duration": 20, "resolution": "1080p",
                                                          "aspect_ratio": "16:9", "foo": 1}) == \
        {"prompt": "x", "duration": 15, "resolution": "768P", "aspect_ratio": "16:9"}
    assert media_exec.coerce("bytedance/seedance-2-5", {"prompt": "x", "resolution": "4K"})["resolution"] == "1080p"
    assert media_exec.coerce("google/gemini-omni-flash-1-1", {"prompt": "x", "duration": 9})["duration"] in ("8", "10")


@pytest.fixture
def conn():
    with db.connect() as c:
        yield c
        c.rollback()


def _prices(conn, offers: dict[str, list[tuple]]) -> None:
    """Fix the price catalogues inside the test's transaction (2026-12-19: Kie delisted Seedance from its live
    catalogue and this test, which read the live prices, failed): a newer snapshot per provider with these offers
    (model_id, resolution, norm_price, modes)."""
    import uuid
    for provider, rows in offers.items():
        sid = conn.execute("""insert into models.snapshots (kind, fetched_at, source_url, sha256, row_count, raw)
                              values (%s, now() + interval '1 day', 'test', %s, %s, '{}') returning snapshot_id""",
                           (provider, "test-" + uuid.uuid4().hex, len(rows))).fetchone()["snapshot_id"]
        for model_id, res, price, modes in rows:
            conn.execute("""insert into models.offers (snapshot_id, provider, offer_key, model_id, interface, access,
                            unit_price, unit, offer_kind, modes, resolution, norm_price, norm_unit)
                            values (%s, %s, %s, %s, 'video', 'paid', %s, 'per second', 'generation', %s, %s, %s,
                                    'per second')""",
                         (sid, provider, f"{model_id} {res} {'/'.join(modes)}", model_id, price, modes, res, price))


SEEDANCE_OR = [("seedance-2-5", "720p", 0.138, ["t2v", "i2v"])]
H3_OR = [("minimax-h3", None, 0.13, ["t2v", "i2v"])]
H3_KIE = [("minimax-h3", "768p", 0.04, ["t2v"]), ("minimax-h3", "768p", 0.04, ["i2v"])]


def test_kie_first_unless_clearly_dearer_and_openrouter_down_goes_last(conn):
    # This scenario assumes Kie is healthy, independently of the latest live probe.
    conn.execute("""insert into models.provider_status (provider, ok, detail) values ('kie', true, 't'), ('kie-media', true, 't')
                    on conflict (provider) do update set ok = true""")
    conn.execute("""insert into models.provider_status (provider, ok, detail) values ('openrouter', true, 't')
                    on conflict (provider) do update set ok = true""")
    # Prices of the scenario (Kie's catalogue of 2026-12-17), independent of the live catalogues
    _prices(conn, {"kie": [("seedance-2-5", "720p", 0.19, ["v2v"]), ("seedance-2-5", "720p", 0.315, ["t2v", "i2v"])]
                   + H3_KIE, "openrouter": SEEDANCE_OR + H3_OR})
    # Seedance 2.5: OpenRouter is ~30 % cheaper than Kie at 720p -> OpenRouter first
    assert media_exec.choose_provider(conn, "seedance-2-5", "video", "720p", True, "bytedance/seedance-2.5")[0] == "openrouter"
    conn.execute("update models.provider_status set ok = false where provider = 'openrouter'")
    assert media_exec.choose_provider(conn, "seedance-2-5", "video", "720p", True, "bytedance/seedance-2.5")[0] == "kie"
    # H3: Kie is cheaper -> Kie first
    assert media_exec.choose_provider(conn, "minimax-h3", "video", "768p", True, "minimax/hailuo-3")[0] == "kie"


def test_model_delisted_by_kie_goes_to_openrouter_first(conn):
    """2026-12-19: Kie's catalogue was read (701 offers) but no longer lists any Seedance: Kie does not have the model
    any more, whatever its configured path says -> OpenRouter first, Kie kept last; Kie first again only when
    OpenRouter is down."""
    conn.execute("""insert into models.provider_status (provider, ok, detail) values ('kie', true, 't'), ('kie-media', true, 't'),
                    ('openrouter', true, 't') on conflict (provider) do update set ok = true""")
    _prices(conn, {"kie": H3_KIE, "openrouter": SEEDANCE_OR + H3_OR})
    assert media_exec.choose_provider(conn, "seedance-2-5", "video", "720p", True, "bytedance/seedance-2.5") == \
        ["openrouter", "kie"]
    assert media_exec.choose_provider(conn, "minimax-h3", "video", "768p", True, "minimax/hailuo-3")[0] == "kie"
    # no OpenRouter route: Kie stays the only one
    assert media_exec.choose_provider(conn, "seedance-2-5", "video", "720p", True, None) == ["kie"]
    conn.execute("update models.provider_status set ok = false where provider = 'openrouter'")
    assert media_exec.choose_provider(conn, "seedance-2-5", "video", "720p", True, "bytedance/seedance-2.5")[0] == "kie"


def test_ui_only_role_is_not_paid_silently(conn):
    out = media_exec.generate(conn, "témoignage face caméra TikTok", task="text_to_video", role="ugc", craft=False)
    assert out["mode"] == "manual_ui" and out["model_id"] == "gemini-omni-flash-1-1"


def test_fallback_and_kie_health():
    """2026-10-22: the fallback is the same model on its next provider; another model only when the owner declared
    one (the computed list stays available for the dossier). A provider seen down by the probe goes last."""
    from walter_router.store import db
    with db.connect() as conn:
        if not conn.execute("select 1 from models.preferences where task = 'text_to_video' limit 1").fetchone():
            return
        assert media_exec.fallback_models(conn, "text_to_video", "action", "minimax-h3", "t2v") == []   # none declared
        fb = media_exec.fallback_models(conn, "text_to_video", "action", "minimax-h3", "t2v", declared_only=False)
        assert fb and "minimax-h3" not in fb and all(m in media_exec._models(conn) for m in fb)
        or_id = media_exec.openrouter_id(conn, "minimax-h3")
        conn.execute("""insert into models.provider_status (provider, ok, detail) values ('kie-media', true, 't')
                        on conflict (provider) do update set ok = true""")
        conn.execute("update models.provider_status set ok = false where provider = 'kie'")   # Claude API only
        assert media_exec.choose_provider(conn, "minimax-h3", "video", None, True, or_id)[0] == "kie"
        conn.execute("update models.provider_status set ok = false where provider = 'kie-media'")
        assert media_exec.choose_provider(conn, "minimax-h3", "video", None, True, or_id)[0] == "openrouter"
        conn.rollback()


def test_a_test_run_never_pays_for_media(conn, monkeypatch):
    """2026-11-24: in a test run (WALTER_RUN_CHANNEL=test) images go through the Codex subscription's image tool and
    nothing else is generated; Kie and OpenRouter are never called."""
    monkeypatch.setenv("WALTER_RUN_CHANNEL", "test")
    paid = lambda *a, **k: (_ for _ in ()).throw(AssertionError("paid provider called in a test run"))
    monkeypatch.setattr(media_exec, "run_kie", paid)
    monkeypatch.setattr(media_exec, "run_openrouter", paid)
    seen = {}

    def fake_codex(c, prompt, image_urls=None):
        seen["prompt"] = prompt
        return {"b64": ["iVBORw0KGgo="], "cost_usd": 0.0, "quality": "low", "size": "1024x1024"}
    monkeypatch.setattr(media_exec, "run_codex_image", fake_codex)
    monkeypatch.setattr(media_exec, "_download", lambda urls, b64, folder, stem, auth: [f"/tmp/{stem}-1.png"])
    monkeypatch.setattr(media_exec.execution, "log", lambda c, e: 0)
    out = media_exec.generate(conn, "a red apple on a table", task="text_to_image", role="default", craft=False)
    assert out["provider"] == "codex" and out["model_id"] == media_exec.CODEX_IMAGE_MODEL and out["cost_usd"] == 0.0
    assert out["planned_model"] != media_exec.CODEX_IMAGE_MODEL and "not disclosed" in out["note"]
    assert seen["prompt"] == "a red apple on a table"
    video = media_exec.generate(conn, "a short clip of waves", task="text_to_video", role="action", craft=False)
    assert video["mode"] in ("test_no_spend", "manual_ui") and not video.get("files")
    if video["mode"] == "test_no_spend":
        assert video["prompt"] == "a short clip of waves"


def test_codex_is_never_the_route_outside_a_test_unless_named(conn, monkeypatch):
    monkeypatch.delenv("WALTER_RUN_CHANNEL", raising=False)
    assert not media_exec.test_run()
    called = {}
    monkeypatch.setattr(media_exec, "run_codex_image", lambda *a, **k: called.setdefault("codex", True) or {})
    monkeypatch.setattr(media_exec, "run_kie", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kie stub")))
    monkeypatch.setattr(media_exec, "run_openrouter", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("or stub")))
    monkeypatch.setattr(media_exec.execution, "log", lambda c, e: 0)
    out = media_exec.generate(conn, "a red apple", task="text_to_image", role="default", craft=False, _fallback=False)
    assert "codex" not in called and out.get("error") == "every provider failed"
    assert all(not e.startswith("codex") for e in out["errors"])


def test_image_inputs_become_data_urls(tmp_path):
    f = tmp_path / "in.png"
    f.write_bytes(b"\x89PNG\r\n")
    assert media_exec._image_ref(str(f)).startswith("data:image/png;base64,")
    assert media_exec._image_ref("https://x.test/a.png") == "https://x.test/a.png"
