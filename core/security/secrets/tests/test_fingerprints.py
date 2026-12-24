"""Value-free vault fingerprints: masking without the values, no Bitwarden, no instance."""
import json

import pytest

from walter_secrets import fingerprints as fp

KEY = "af0d" * 8          # a bare 32-hex API key: no shape a pattern could catch


@pytest.fixture
def index(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "KEY_FILE", tmp_path / "fingerprint.key")
    monkeypatch.setattr(fp, "INDEX_FILE", tmp_path / "fingerprints.json")
    monkeypatch.setattr(fp, "_RELOAD_S", 0)
    items = [{"login": {"username": "owner@example.com", "password": "Tr0ub4dor&3x", "totp": None},
              "fields": [{"name": "api_key", "type": 1, "value": KEY}, {"name": "flag", "type": 2, "value": "true"},
                         {"name": "site", "type": 0, "value": "https://example.com/login"}],
              "card": {"number": "4970100000000063", "code": "123"}},
             {"login": {"password": "short"}, "notes": "free text with " + "n0t3-indexed-value"}]
    calls = []

    def bw(*args):
        calls.append(args)
        return json.dumps(items) if args[:2] == ("list", "items") else ""
    monkeypatch.setattr("walter_secrets.secrets_sync.bw", bw)
    fp._matcher.reset()
    out = fp.build()
    yield out, tmp_path
    fp._matcher.reset()


def test_index_holds_no_value_and_is_private(index):
    out, tmp = index
    assert out["ok"] and out["items"] == 2 and out["values"] == 3      # password, api key, card number
    raw = (tmp / "fingerprints.json").read_text()
    for secret in (KEY, "Tr0ub4dor&3x", "4970100000000063"):
        assert secret not in raw
    assert oct((tmp / "fingerprints.json").stat().st_mode)[-3:] == "600"
    assert oct((tmp / "fingerprint.key").stat().st_mode)[-3:] == "600"


@pytest.mark.parametrize("text,expected", [
    (f"voila la nouvelle clef : {KEY}", "voila la nouvelle clef : «secret:vault»"),
    (f"printf '%s' '{KEY}' | bw", "printf '%s' '«secret:vault»' | bw"),
    (f"KIE_API_KEY={KEY}", "KIE_API_KEY=«secret:vault»"),
    (f"https://api/x?key={KEY}&a=1", "https://api/x?key=«secret:vault»&a=1"),
    ("login owner:Tr0ub4dor&3x ok", "login owner:«secret:vault» ok"),
    ("carte 4970100000000063", "carte «secret:vault»"),
])
def test_known_values_are_masked_whatever_their_shape(index, text, expected):
    assert fp.scrub(text) == expected


def test_ordinary_text_and_non_secret_fields_stay(index):
    text = "owner@example.com https://example.com/login true short n0t3-indexed-value " + "0123456789abcdef" * 2
    assert fp.scrub(text) == text


def test_without_index_text_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "INDEX_FILE", tmp_path / "absent.json")
    monkeypatch.setattr(fp, "_RELOAD_S", 0)
    fp._matcher.reset()
    assert fp.scrub(f"clé {KEY}") == f"clé {KEY}"
    assert fp.status()["ok"] is False


# 2026-12-10: text custom fields are metadata (« projet » = a project's slug, « domaine », « said_on » = a date). They
# were indexed, so every mention of the project, its domain or those dates was masked in walter_logs and core.events,
# and an engine run whose goal named them became local_only: the gateway refused all its cloud calls (HTTP 403).
STRIPE = "sk_live_" + "51Hx" * 6


@pytest.fixture
def metadata_index(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "KEY_FILE", tmp_path / "fingerprint.key")
    monkeypatch.setattr(fp, "INDEX_FILE", tmp_path / "fingerprints.json")
    monkeypatch.setattr(fp, "_RELOAD_S", 0)
    text = [("projet", "atelier-nord"), ("domaine", "atelier-nord.com"), ("said_on", "2026-11-21"),
            ("account_id", "acct-0042-77"), ("peer_public_key", "Q2hlY2tQdWJsaWNLZXlWYWx1ZTEyMw="),
            ("aa_key_name", "walter-aa-01"), ("bot_username", "walter_bot_02"), ("endpoint", "10.0.0.2:51820")]
    items = [{"login": {"password": "2026-11-22"}, "fields": (
                [{"name": n, "type": 0, "value": v} for n, v in text]
                + [{"name": "sk_live_shop", "type": 0, "value": STRIPE},
                   {"name": "api_key", "type": 1, "value": KEY},
                   {"name": "created", "type": 1, "value": "2026-11-23"}])}]
    monkeypatch.setattr("walter_secrets.secrets_sync.bw",
                        lambda *a: json.dumps(items) if a[:2] == ("list", "items") else "")
    fp._matcher.reset()
    yield fp.build()
    fp._matcher.reset()


def test_text_metadata_fields_and_dates_are_not_secrets(metadata_index):
    assert metadata_index["values"] == 2                  # the hidden api key and the secret-named text field only
    text = ("/projects/x/atelier-nord/README.md atelier-nord.com said 2026-11-21 then 2026-11-22 and 2026-11-23 "
            "acct-0042-77 Q2hlY2tQdWJsaWNLZXlWYWx1ZTEyMw= walter-aa-01 walter_bot_02 10.0.0.2:51820")
    assert fp.scrub(text) == text


def test_secret_named_text_fields_and_hidden_fields_stay_masked(metadata_index):
    assert fp.scrub(f"STRIPE={STRIPE} k {KEY}") == "STRIPE=«secret:vault» k «secret:vault»"


@pytest.mark.parametrize("name,expected", [
    ("api_key", True), ("sk_live_vaf", True), ("password", True), ("recovery_codes", True), ("bot_token", True),
    ("public key (recipient)", False), ("aa_key_name", False), ("username", False), ("projet", False),
    ("said_on", False), ("dns", False), ("host", False)])
def test_text_field_names(name, expected):
    assert fp.secret_field({"name": name, "type": 0}) is expected
    assert fp.secret_field({"name": name, "type": 1}) is True       # hidden = declared secret, whatever its name


@pytest.mark.parametrize("value", ["a(Z9;q,x8!", "(7hJ'kp]Lm", "Vv8|n<2{w}"])
@pytest.mark.parametrize("before, after", [("mot de passe : ", " merci"), ("PASS=", ""), ('{"p":"', '","k":1}'), ("user:", ","), ("", ".")])
def test_a_value_holding_separators_is_masked_whole(tmp_path, monkeypatch, value, before, after):
    """24/12/2026: such a value was cut at its own separators and stayed in clear."""
    monkeypatch.setattr(fp, "KEY_FILE", tmp_path / "k")
    monkeypatch.setattr(fp, "INDEX_FILE", tmp_path / "i.json")
    monkeypatch.setattr(fp, "_RELOAD_S", 0)
    monkeypatch.setattr("walter_secrets.secrets_sync.bw", lambda *a: json.dumps([{"login": {"password": value}}]))
    fp._matcher.reset()
    fp.build()
    assert fp.scrub(before + value + after) == before + fp.MASK + after
    same = "f(a, b); x = {'k': [1, 2]}"
    assert fp.scrub(same) == same
    fp._matcher.reset()


def test_long_machine_text_stays_quick(tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(fp, "KEY_FILE", tmp_path / "k")
    monkeypatch.setattr(fp, "INDEX_FILE", tmp_path / "i.json")
    values = ["a(Z9;q,x8!" + "é" * n for n in range(12)]
    monkeypatch.setattr("walter_secrets.secrets_sync.bw", lambda *a: json.dumps([{"login": {"password": v}} for v in values]))
    fp._matcher.reset()
    fp.build()
    text = json.dumps([{"id": i, "name": f"élément-{i}", "v": [i, i + 1]} for i in range(6000)], separators=(",", ":"))
    t = time.process_time()
    assert fp.scrub(text) == text
    assert time.process_time() - t < 3
    print(len(text), time.process_time() - t)
    fp._matcher.reset()
