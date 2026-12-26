"""Memory's level-1 card (manifest/MANIFEST.md) is injected in the engine's context only while it fits the presentation
limit. 2026-12-05 → 12-10: one added tool line took it to 3 199 characters; `walter present` then refused it and every
turn that needed Memory got no Memory card, with nothing but `walter check` saying so."""
from pathlib import Path

import pytest

MANIFEST = Path(__file__).resolve().parents[1] / "manifest" / "MANIFEST.md"


def test_memory_manifest_fits_the_injected_level():
    presentation = pytest.importorskip("walter_platform.presentation")
    assert len(MANIFEST.read_text().strip()) <= presentation.MANIFEST_MAX
