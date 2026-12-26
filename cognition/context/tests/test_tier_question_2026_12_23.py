"""The tier question (Router docs/PLAN.md lot 4): one wording, the Router's; the preflight's fallback copy follows it."""
import json
from pathlib import Path

from walter_context import preflight
from walter_context.preflight import Request


def test_the_fallback_copy_says_what_the_router_s_manifest_says():
    root = Path(__file__).resolve().parents[2] / "router" / "manifest" / "decisions.json"
    q = json.loads(root.read_text())["signals"]["tier"]["question"]
    _, copy = preflight.questions(Request(turn_id="t", message="bonjour", previous=None))
    assert copy["model_level"]["criteria"] == q["criteria"]
    assert copy["model_level"]["instructions"].removesuffix(preflight.NOTE) in q["instructions"]
