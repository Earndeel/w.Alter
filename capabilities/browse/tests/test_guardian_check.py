"""guardian/check: a failed engine probe while the host is starved is not an engine fault (23/12/2026)."""
import importlib.machinery
import importlib.util
from pathlib import Path

CHECK = Path(__file__).resolve().parents[1] / "guardian" / "check"


def load():
    loader = importlib.machinery.SourceFileLoader("browse_guardian_check", str(CHECK))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


MEM_LOW = ["MemoryCurrent=602263552", "MemorySwapCurrent=3354624", "MemoryHigh=2684354560"]
MEM_AT_HIGH = ["MemoryCurrent=2680000000", "MemorySwapCurrent=300000000", "MemoryHigh=2684354560"]
BAD = {"error": "TimeoutError: timed out", "seconds": 30.1}


def test_import_runs_no_probe():
    mod = load()   # importing must not probe engines nor print incidents
    assert callable(mod.main)


def test_host_pressure_reads_swap_and_io_psi(tmp_path):
    mod = load()
    (tmp_path / "meminfo").write_text("MemTotal: 24000000 kB\nSwapTotal:       8388604 kB\nSwapFree:            376 kB\n")
    (tmp_path / "io").write_text("some avg10=98.29 avg60=97.17 avg300=92.35 total=1\n"
                                 "full avg10=53.92 avg60=54.07 avg300=54.07 total=1\n")
    host = mod.host_pressure(str(tmp_path / "meminfo"), str(tmp_path / "io"))
    assert host["swap_used"] >= 0.99 and host["io_full_avg60"] == 54.07


def test_starved_host_gives_warning_without_restart():
    # The 23/12 case: engine at 0.6 of 2.5 GB, VM swap full, I/O stalled: restarting camoufox did not help.
    mod = load()
    i = mod.engine_incident("camoufox-max", BAD, MEM_LOW, {"swap_used": 1.0, "io_full_avg60": 54.0})
    assert i["kind"] == "engine_starved" and i["severity"] == "warning" and i["suggested_level"] == "G0"
    assert i["key"] != "engine:camoufox-max"


def test_engine_at_memory_high_is_still_unresponsive_g1():
    mod = load()
    i = mod.engine_incident("camoufox-max", BAD, MEM_AT_HIGH, {"swap_used": 1.0, "io_full_avg60": 54.0})
    assert i["kind"] == "engine_unresponsive" and i["severity"] == "high" and i["suggested_level"] == "G1"


def test_healthy_host_keeps_unresponsive_g1():
    mod = load()
    i = mod.engine_incident("camoufox-max", BAD, MEM_LOW, {"swap_used": 0.2, "io_full_avg60": 1.0})
    assert i["kind"] == "engine_unresponsive" and i["key"] == "engine:camoufox-max"


def test_cloakbrowser_incident_of_23_12_is_host_pressure():
    # Incident engine:cloakbrowser-max (23/12/2026 12:24 UTC): 1.37 of 2.5 GB, 65 MB swap of its own, probe timed out
    # in 35 s while the VM had 0 of 8 GB swap left and I/O stalled (PSI io full avg60 ~ 37-51 %). A restart only buys
    # time; the fault is the host's, not Chromium's.
    mod = load()
    mem = ["MemoryCurrent=1370546176", "MemorySwapCurrent=67813376", "MemoryHigh=2684354560"]
    i = mod.engine_incident("cloakbrowser-max", {"error": "TimeoutError: timed out", "seconds": 35.0}, mem,
                            {"swap_used": 1.0, "io_full_avg60": 36.7})
    assert i["kind"] == "engine_starved" and i["suggested_level"] == "G0"
    assert i["key"] == "engine:cloakbrowser-max:host-pressure"
