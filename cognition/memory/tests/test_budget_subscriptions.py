"""A subscription route's estimated API value is not spend (22/12/2026: 26.08 $ of Claude-subscription estimates hit
the recurring hard stop, 30.02/30, and every Memory model call was refused while 3.94 $ had really been paid)."""
from walter_memory import llm


class _Conn:
    def __init__(self, rows, budgets):
        self.rows, self.budgets = rows, budgets

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        subs, budget = params
        assert "<> all(" in sql   # the exclusion is done by the database query itself
        spent = sum(c for p, b, c in self.rows if b == budget and p.split(":", 1)[0] not in subs)
        lim, hard = self.budgets[budget]
        return type("R", (), {"fetchone": lambda s: {"budget": budget, "limit_usd": lim, "hard_stop": hard,
                                                    "spent_usd": spent}})()


def test_subscription_estimates_do_not_count_against_the_budget(monkeypatch):
    rows = [("claude-pro", "recurring", 26.08), ("claude-pro:anthropic-pro-2", "recurring", 0.0),
            ("codex", "recurring", 0.0), ("antigravity", "recurring", 0.0),
            ("openrouter", "recurring", 2.36), ("liquid", "recurring", 1.28), ("kie", "recurring", 0.28)]
    monkeypatch.setattr(llm, "connection", lambda: _Conn(rows, {"recurring": (30, True)}))
    s = llm.budget_status("recurring")
    assert round(s["spent_usd"], 2) == 3.92 and s["spent_usd"] < s["limit_usd"]


def test_the_sql_excludes_subscription_providers_on_the_real_database():
    try:
        with llm.connection() as conn:
            conn.execute("select 1")
    except Exception:   # noqa: BLE001 — no database here
        import pytest
        pytest.skip("walter-pg unreachable")
    s = llm.budget_status("recurring")
    with llm.connection() as conn:
        all_rows = conn.execute("""select coalesce(sum(cost_usd), 0) t,
                                          coalesce(sum(cost_usd) filter (where split_part(provider, ':', 1)
                                                   in ('claude-pro', 'codex', 'antigravity')), 0) sub
                                   from system.model_calls where budget = 'recurring'
                                     and at >= date_trunc('month', now())""").fetchone()
    assert abs(float(s["spent_usd"]) - float(all_rows["t"] - all_rows["sub"])) < 1e-6
