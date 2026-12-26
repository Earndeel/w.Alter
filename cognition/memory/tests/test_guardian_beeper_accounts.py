"""Memory guardian check (17/12/2026): a Beeper network that is reconnecting by itself is not a logout.

LINE reported `disconnected` / "Disconnected from LINE, reconnecting" at 06:29 UTC and was `connected` again minutes
later; the check had opened a high owner_action incident at once. A real logout (Instagram reconnect_required,
12/12/2026) must still be reported at once."""
import importlib.machinery
import importlib.util
from pathlib import Path

_path = Path(__file__).resolve().parent.parent / "guardian/check"
_loader = importlib.machinery.SourceFileLoader("memory_guardian_check", str(_path))
_spec = importlib.util.spec_from_loader("memory_guardian_check", _loader)
check = importlib.util.module_from_spec(_spec)
_loader.exec_module(check)  # main() runs only as a script

LINE_RECONNECTING = {"network": "LINE", "status": "disconnected", "statusText": "Disconnected from LINE, reconnecting"}
INSTAGRAM_LOGGED_OUT = {"network": "Instagram", "status": "reconnect_required", "statusText": "Please log in again"}
WHATSAPP_OK = {"network": "WhatsApp", "status": "connected"}


def test_reconnecting_network_is_not_reported_within_grace():
    report, seen = check.accounts_to_report([LINE_RECONNECTING, WHATSAPP_OK], {}, 1000.0)
    assert report == []
    assert seen == {"line": 1000.0}


def test_reconnecting_network_is_reported_when_it_lasts():
    later = 1000.0 + check.TRANSIENT_GRACE_SECONDS
    report, seen = check.accounts_to_report([LINE_RECONNECTING], {"line": 1000.0}, later)
    assert [r["network"] for r in report] == ["LINE"]
    assert report[0]["status"] == "disconnected"
    assert report[0]["since"].startswith("1970-01-01T00:16")
    assert seen == {"line": 1000.0}


def test_logged_out_network_is_reported_at_once():
    report, _ = check.accounts_to_report([INSTAGRAM_LOGGED_OUT, WHATSAPP_OK], {}, 1000.0)
    assert [(r["network"], r["status"]) for r in report] == [("Instagram", "reconnect_required")]


def test_connecting_status_is_transient():
    report, seen = check.accounts_to_report([{"network": "Telegram", "status": "connecting"}], {}, 5.0)
    assert report == [] and seen == {"telegram": 5.0}


def test_network_back_to_connected_leaves_seen():
    report, seen = check.accounts_to_report([dict(LINE_RECONNECTING, status="connected")], {"line": 1.0}, 99.0)
    assert report == [] and seen == {}
