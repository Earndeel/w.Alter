"""AA Decision Index (decision models: intelligence, time and cost per 1M tasks)."""
from __future__ import annotations

import json
from datetime import datetime

from walter_router.research.web import fetch_text, now, rsc_text

# AA Decision Index (v1.0, 2026-10-13): decision models (typed answers + probabilities) and LLM references on
# AA-Omniscience-Decision, HLE-MultiChoice, When2Call and WildGuardTest; accuracy, time and cost per 1M tasks.
AA_DECISION_URL = "https://artificialanalysis.ai/evaluations/artificial-analysis-decision-index"


def aa_decision_rows(page: str) -> list[dict]:
    text = rsc_text(page)
    i = text.find('{"contestants":')
    if i < 0:
        raise ValueError("aa_decision: no contestants in page")
    rows, _ = json.JSONDecoder().raw_decode(text[i + len('{"contestants":'):])
    return rows


def source_aa_decision() -> tuple[dict, datetime, str]:
    rows = aa_decision_rows(fetch_text(AA_DECISION_URL))
    from walter_router.analysis.parse import aa_decision_slug
    # Usable rows only (key + score): a renamed field must fail the fetch here, not leave an empty board (27/11).
    usable = [r for r in rows if r.get("kind") == "decisionModel" and aa_decision_slug(r) and r.get("indexScore") is not None]
    if len(usable) < 5:
        raise ValueError(f"aa_decision: only {len(usable)} usable decision rows of {len(rows)} (page format changed?)")
    return {"rows": rows}, now(), AA_DECISION_URL
