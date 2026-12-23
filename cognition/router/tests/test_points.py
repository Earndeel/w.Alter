"""Weekly points of a batch of calls, asked by another module (Memory's share, 23/12/2026). Pure: no database."""
import pytest

from walter_router.analysis import points

MEASURED = {"openai-plus": {"provider": "codex", "plan": {"usd_per_point": 0.5}, "models": {"gpt-6-2-sol": {"usd_per_point": 0.4}}}}
PRICES = {"gpt-6-2-sol": {"input": 1.0, "output": 8.0, "cache_write": 1.0}}


def test_points_of_a_call_leave_cached_tokens_out():
    out = points.of([{"provider": "codex", "model_id": "gpt-6.2-sol", "in": 1_000_000, "cached": 200_000, "out": 100_000}],
                    MEASURED, PRICES)
    assert out[0]["points"] == pytest.approx((0.8 * 1.0 + 0.1 * 8.0) / 0.4)


def test_the_account_named_after_the_provider_is_ignored():
    out = points.of([{"provider": "codex:openai-plus", "model_id": "gpt-6-2-sol", "in": 400_000, "out": 0}], MEASURED, PRICES)
    assert out[0]["points"] == pytest.approx(1.0)


def test_an_unmeasured_model_says_none():
    out = points.of([{"provider": "codex", "model_id": "unknown-model", "in": 10, "out": 10},
                     {"provider": "openrouter", "model_id": "gpt-6-2-sol", "in": 10, "out": 10}], MEASURED, PRICES)
    assert [r["points"] for r in out] == [None, None]
