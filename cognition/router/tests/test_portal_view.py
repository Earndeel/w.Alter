"""The library drawn for the Portal (portal_view.py, portal_art.py): data readable on the card, nothing lost behind it."""
import re
import xml.dom.minidom

from walter_router.interface import page, portal_art, portal_view

NAMES = {"gpt-9": "OpenAI GPT <9>", "gpt-8": "GPT 8", "gemini-9": "Gemini 9", "ohio": "ohio_2", "kimi-9": "Kimi 9"}


def _task(task, label, **kw):
    return {"type": "chat", "task": task, "label": label, "category": "", "role": "default", "locked": True, "model": "Claude Opus 5.6 (high)",
            "model_id": "claude-opus-5-6", "chosen_by": "toi", "score": 78, "boards": "Arena code 60 % · AA 40 %", "fallback": "—", "warning": None,
            "ranking": [("gpt-9", 100), ("gpt-8", 95), ("gemini-9", 80), ("claude-opus-5-6", 78), ("ohio", 70), ("kimi-9", 60)],
            "providers": "Claude Pro ≈ 0,045/0,23 $/M (prix de revient, quota 35 %) → Kie 1,6/8 $/M", **kw}


def _html(*rows, key="chat"):
    return portal_view.tasks(key, "Texte", list(rows), page, NAMES.get)


def test_every_task_is_shown_even_outside_the_known_families():
    html = _html(_task("coding", "Code"), _task("brand_new", "Tâche inédite"))
    assert html.count('class="p-task"') == 2 and html.count('class="lock"') == 2
    assert "Tâche inédite" in html and "Autres" in html and "Code et interfaces" in html


def test_the_card_shows_the_model_two_rivals_provider_and_price():
    summary, more = _html(_task("coding", "Code")).split("</summary>", 1)
    closed = re.findall(r'<span class="p-m( me)?">.*?<b title="[^"]*">(.*?)</b>.*?<em>(.*?)</em>', summary)
    # n°1, then the best of another maker (never a second GPT), the model in use at its true place
    assert closed == [("", "GPT &lt;9&gt;", "100"), ("", "Gemini 9", "80"), (" me", "Claude Opus 5.6", "78")]
    assert summary.count('class="p-m x"') == 2 and "Ohio 2" in summary and "GPT 8" not in summary
    assert "0,045 / 0,23 $" in summary and "Claude Pro" in summary
    for needed in ("Arena code 60 %", "Kie", "1,6 / 8 $", "quota 35 %", "Ton choix", "réflexion élevée"):
        assert needed in more
    assert "<9>" not in summary + more


def test_search_and_filter_hooks_of_the_portal():
    html = _html(_task("coding", "Code", differs="n°1 mesuré : GPT 9 (100)"))
    assert 'data-differs="1"' in html                        # « Mes choix ≠ n°1 »
    search = re.search(r'data-own data-search="([^"]*)"', html).group(1)
    assert "claude opus" in search and "gpt" not in search   # a rival is not a use of the model


def test_a_pin_written_with_a_dot_finds_its_own_score():
    html = _html(_task("decision", "Choix", model="D1.2 Ultra", model_id="d1.2-ultra", score=None, ranking=[("gpt-9", 90), ("d1-2-ultra", 47)]))
    assert "<em>47</em>" in html and len(re.findall('class="p-m[ "]', html)) == 2


def test_video_uses_have_their_own_name_and_drawing():
    rows = [_task("image_to_video", "Animer une image", category=c, role=c) for c in portal_view.USES]
    html = _html(*rows, key="video")
    assert all(f'<span class="p-title">{name}</span>' in html for name, _ in portal_view.USES.values())
    assert len(set(re.findall(r'<svg class="p-art".*?</svg>', html))) == len(rows)


def test_unmeasured_family_is_small_and_missing_model_does_not_break():
    assert 'class="p-grid small"' in _html(_task("summarization", "Résumé", score=None, ranking=[]))
    html = _html(_task("tts", "Voix", model=None, model_id=None, providers=None, score=None, ranking=[], warning="aucun modèle"), key="audio")
    assert "aucun modèle" in html and 'class="lock"' not in html


def test_drawings_and_logos_are_complete():
    for key, drawing in portal_art.ART.items():
        xml.dom.minidom.parseString(f"<svg>{drawing}</svg>")
        assert "None" not in drawing, key
    drawn = [t for t in portal_view.SHORT if t not in portal_art.ART]
    assert not drawn, drawn
    css = portal_art.css()
    for logo in {m[1] for m in portal_art.MAKERS if m[1]} | set(portal_art.PROVIDER_LOGOS.values()):
        assert f".lg-{logo}{{" in css, logo
    assert portal_art.maker("d1.2-ultra")[1] == "liquid" and portal_art.maker("ohio") == ("ohio", None, "#8a8a8a")


def test_resets_are_said_in_full():
    assert portal_view._spare(None).endswith("aucun connu</b>") and ">aucun</b>" in portal_view._spare({"count": 0, "until": None})
    html = portal_view._spare({"count": 1, "until": "2026-12-25T07:59:00+00:00"})
    assert "1 disponible<" in html and "avant ven. 25/12, " in html
    assert "2 disponibles<" in portal_view._spare({"count": 2, "until": None})


def test_the_overview_shows_the_main_prepaid_providers():
    from walter_router.interface import providers
    assert 'id="pv-home"' in portal_view.PREPAID and "show('providers')" in portal_view.PREPAID
    assert "slice(0,3)" in portal_view.CARD_JS
    assert [p["id"] for p in providers.items(live=False)["providers"]][:3] == ["openrouter", "kie", "nanogpt"]
