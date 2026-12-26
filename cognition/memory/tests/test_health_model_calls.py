"""walter_memory.health — model-call error rate per processor and decisions by fallback (SOCLE A8). Pure functions:
no database needed."""
from walter_memory import health

CFG = {'window_min': 30, 'min_calls': 5, 'error_ratio': 0.5}


def test_failing_processor_is_an_error_with_masked_dominant_cause():
    rows = [{'processor': 'triage', 'calls': 166, 'failed': 162,
             'dominant': 'RuntimeError: key sk-abcdefghijklmnopqrstuvwxyz012345 rejected at https://api.x.io/v1?key=zz '
                         'reading /user/Lucas/bootstrap/secret.env token=hunter22'},
            {'processor': 'views', 'calls': 25, 'failed': 0, 'dominant': None}]
    out = health.model_call_problems(rows, CFG)
    assert len(out) == 1 and out[0].startswith('model_calls:triage:0.98 — 162/166')
    assert 'sk-abc' not in out[0] and 'https://' not in out[0] and '/user/Lucas' not in out[0]
    assert health.severity(out[0]) == 'error'


def test_thresholds_min_calls_and_ratio():
    assert health.model_call_problems([{'processor': 'p', 'calls': 4, 'failed': 4}], CFG) == []     # too few calls
    assert health.model_call_problems([{'processor': 'p', 'calls': 10, 'failed': 5}], CFG) == []    # 50 % is not above
    assert health.model_call_problems([{'processor': 'p', 'calls': 10, 'failed': 6}], CFG)
    assert health.model_call_problems([{'processor': 'p', 'calls': 0, 'failed': 0}], CFG) == []


def test_mask_error_secrets_and_length():
    t = health.mask_error('Authorization: Bearer abcdefghijklmnop1234567890 at /root/.hermes/.env ' + 'x' * 200)
    assert 'abcdefghijklmnop' not in t and '/root/.hermes' not in t and len(t) <= 80
    assert health.mask_error(None) == ''


def test_triage_fallback_decisions_are_counted():
    assert health.triage_problems(4, 100) == []
    p = health.triage_problems(145, 145)
    assert p and p[0].startswith('triage: 145/145') and health.severity(p[0]) == 'warning'


def test_settings_defaults():
    s = health.settings()
    assert s['model_calls']['min_calls'] >= 1 and 0 < s['model_calls']['error_ratio'] < 1


def test_purge_verify_reused_while_ok_and_never_when_failed(tmp_path, monkeypatch):
    """22/12/2026: purge.verify took 43 s of a 54 s health run on a loaded VM and the guardian's 120 s timeout
    reported `health:unavailable`. An ok verification is reused for `every_h`; a failure is checked every time."""
    monkeypatch.setenv(health.PURGE_CACHE_ENV, str(tmp_path / 'purge.json'))
    calls = []

    def ok():
        calls.append(1)
        return {'ok': True, 'ledger': {'event': 3}, 'present_again': {'event': 0}}

    cfg = {'every_h': 6}
    assert health.purge_verify(cfg, now=1000.0, verify=ok)['ok'] and len(calls) == 1
    again = health.purge_verify(cfg, now=1000.0 + 3600, verify=ok)
    assert len(calls) == 1 and again['ok'] and again['age_min'] == 60 and again['ledger'] == {'event': 3}
    health.purge_verify(cfg, now=1000.0 + 6 * 3600, verify=ok)          # expired: verified again
    assert len(calls) == 2

    def bad():
        calls.append(1)
        return {'ok': False, 'ledger': {'event': 3}, 'present_again': {'event': 2}}

    assert not health.purge_verify(cfg, now=1000.0 + 13 * 3600, verify=bad)['ok']     # refreshed at 6 h, expired
    n = len(calls)
    assert not health.purge_verify(cfg, now=1000.0 + 13 * 3600 + 60, verify=bad)['ok']
    assert len(calls) == n + 1                                          # a failure is never cached
    assert health.purge_verify({'every_h': 0}, now=1.0, verify=ok)['age_min'] == 0      # 0 = no reuse


def test_refusal_without_error_names_its_status():
    """22/12/2026: refused_budget rows have no error; the SQL falls back to the status, the message carries it."""
    out = health.model_call_problems([{'processor': 'memory.understanding', 'calls': 32, 'failed': 32,
                                       'dominant': 'refused_budget'}], CFG)
    assert out and out[0].endswith('32/32 model calls failed in 30 min: refused_budget')
