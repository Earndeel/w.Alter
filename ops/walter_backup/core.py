"""walter-backup — one façade over Walter's existing backup, restore and versioning mechanisms (P5, 2026-10-28).

Decisions (owner, 2026-10-27/28): start with a façade that reuses what exists; move implementations only after
qualification, keeping compatibility. Backup must keep working when Router, Context, Memory (partly), Hermes, DSH or
every model provider is down: this package uses the Python standard library, systemd, git, docker and files only.

Three separate questions (never merged into one "ok"):
  conformity      does the code match its contracts (`walter contracts check`)
  backup_health   did each backup kind run recently and successfully, where is its newest output
  restorability   when was a restore last proven (offsite restore test, isolated drill), can a drill run now
"""
from __future__ import annotations

import fnmatch
import json
import os
import shutil
import subprocess
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

MODULE = Path(__file__).resolve().parent.parent
INCIDENT_VERSION = 1


def sh(*cmd: str, timeout: float = 60, input: str | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 124, "", str(exc))


def instance_root() -> Path:
    root = os.environ.get("WALTER_INSTANCE")
    if not root:
        try:
            root = Path("/etc/walter/instance").read_text().strip()
        except OSError:
            root = ""
    return Path(root) if root else MODULE


def config() -> dict:
    """Module defaults, then the instance's overrides (deep merge on tables)."""
    def merge(a: dict, b: dict) -> dict:
        out = dict(a)
        for k, v in b.items():
            out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
        return out
    cfg = tomllib.loads((MODULE / "config" / "backup.toml").read_text())
    inst = instance_root() / "config" / "backup" / "backup.toml"
    if inst.exists():
        cfg = merge(cfg, tomllib.loads(inst.read_text()))
    return cfg


def state_dir() -> Path:
    d = instance_root() / "state" / "backup"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def _age_h(ts: float | None) -> float | None:
    return round((time.time() - ts) / 3600, 1) if ts else None


def unit_last(unit: str) -> dict:
    """Last run of a systemd unit: result, end time, and the last time it succeeded (journal)."""
    r = sh("systemctl", "show", f"{unit}.service", "-p", "Result", "-p", "ExecMainExitTimestamp",
           "-p", "ExecMainStatus", "-p", "ActiveState")
    props = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
    end = props.get("ExecMainExitTimestamp") or ""
    ts = None
    if end and end != "n/a":
        p = sh("date", "-d", end, "+%s")
        ts = float(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None
    ok_line = sh("journalctl", "-u", f"{unit}.service", "--since", "-62 days", "--no-pager", "-o", "short-unix",
                 "--grep", "Deactivated successfully|Finished", "-n", "1", timeout=30).stdout.strip().splitlines()
    last_ok = float(ok_line[-1].split()[0]) if ok_line and ok_line[-1].split()[0].replace(".", "").isdigit() else None
    if last_ok is None and props.get("Result") == "success" and ts:      # journal rotated: the last run did succeed
        last_ok = ts
    return {"unit": unit, "result": props.get("Result"), "state": props.get("ActiveState"),
            "exit_status": props.get("ExecMainStatus"), "ended_age_h": _age_h(ts), "last_success_age_h": _age_h(last_ok)}


def newest(directory: str, pattern: str) -> dict | None:
    d = Path(directory)
    files = [p for p in d.iterdir() if fnmatch.fnmatch(p.name, pattern)] if d.is_dir() else []
    if not files:
        return None
    p = max(files, key=lambda x: x.stat().st_mtime)
    return {"file": p.name, "bytes": p.stat().st_size, "age_h": _age_h(p.stat().st_mtime), "count": len(files)}


def conformity() -> dict:
    r = sh("walter", "contracts", "check", timeout=120)
    try:
        d = json.loads(r.stdout)
        return {"ok": bool(d.get("ok")), "registry_matches_contracts": d.get("registry_matches_contracts")}
    except ValueError:
        return {"ok": None, "error": "walter contracts check unavailable"}


def backup_health(cfg: dict) -> dict:
    out = {}
    for kind, k in (cfg.get("kinds") or {}).items():
        if kind.startswith("restore") or k.get("retired"):     # a retired kind keeps its archive, expects no new one
            continue
        item = {"unit": unit_last(k["unit"])} if k.get("unit") else {}
        if k.get("dir"):
            item["newest"] = newest(k["dir"], k.get("pattern", "*"))
        age = (item.get("newest") or {}).get("age_h") if k.get("dir") else item.get("unit", {}).get("last_success_age_h")
        item["age_h"], item["max_age_hours"] = age, k.get("max_age_hours")
        item["ok"] = age is not None and age <= float(k.get("max_age_hours", 26)) and \
            item.get("unit", {}).get("result") in (None, "success")
        out[kind] = item
    return out


RESTORE_REPORT = "restic-restore-test.json"     # written by backup/scripts/walter-restic-restore-test at each run


def _restore_report() -> dict | None:
    try:
        d = json.loads((state_dir() / RESTORE_REPORT).read_text())
        at = float(d["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {"ok": d.get("ok") is True if "ok" in d else None, "age_h": _age_h(at), "failed": d.get("failed") or []}


def restorability(cfg: dict) -> dict:
    out = {}
    kinds = cfg.get("kinds") or {}
    if "restore_test" in kinds:
        u = unit_last(kinds["restore_test"]["unit"])
        result, age = u["result"], u["last_success_age_h"]  # 0.0 = just proven, not "unknown"
        # the test's own report (2026-12-10): systemd forgets the run at reboot and the journal keeps ~5 days, so the
        # monthly proof was lost for most of the month; the report outlives both, and its last run decides
        report = _restore_report()
        if report is not None:
            u["report"] = report
            if report.get("ok") is False:
                result = "failed"
            elif report.get("ok") is True and report.get("age_h") is not None:
                result, age = "success", report["age_h"] if age is None else min(age, report["age_h"])
        u["last_success_age_h"] = age
        out["offsite_restore_test"] = {**u, "ok": result == "success" and age is not None
                                       and age <= kinds["restore_test"].get("max_age_hours", 840)}
    if "restore_drill" in kinds:
        k = kinds["restore_drill"]
        rep = Path(k.get("report", ""))
        try:
            d = json.loads(rep.read_text())
            age = _age_h(rep.stat().st_mtime)
            out["isolated_drill"] = {"ok": bool(d.get("ok")) and age <= k.get("max_age_hours", 1440), "report_ok": d.get("ok"),
                                     "age_h": age}
        except (OSError, ValueError):
            out["isolated_drill"] = {"ok": False, "error": "no drill report"}
    free = shutil.disk_usage("/").free / 2**30
    need = float((cfg.get("restore") or {}).get("min_free_gib_drill", 16))
    out["disk"] = {"free_gib": round(free, 1), "needed_for_drill_gib": need, "drill_possible_now": free >= need}
    return out


def offsite(cfg: dict) -> dict:
    """What is really off the VM: the newest file of each kind on the remote, and a copy of the private recovery key
    outside the VM (looked up by name in the owner's vault, metadata only). Needs rclone and walter-secret only."""
    o = cfg.get("offsite") or {}
    if not o.get("remote"):
        return {"configured": False}
    out = {"remote": o["remote"], "kinds": {}}
    max_age = float(o.get("max_age_hours", 26))
    off_state = o.get("state_dir")
    off_unit_name = o.get("unit") or (cfg.get("kinds") or {}).get("offsite", {}).get("unit") or "walter-offsite-backup"
    off_unit: dict | None = None
    for kind in o.get("kinds") or []:
        r = sh("rclone", "lsjson", f"{o['remote']}/{kind}/", timeout=120)
        try:
            files = sorted(json.loads(r.stdout), key=lambda f: f["ModTime"])
        except ValueError:
            out["kinds"][kind] = {"ok": False, "error": "remote unreadable"}
            continue
        if not files:
            out["kinds"][kind] = {"ok": False, "files": 0}
            continue
        last = files[-1]
        ts = datetime.fromisoformat(last["ModTime"].replace("Z", "+00:00")).timestamp()
        age = _age_h(ts)
        ok = age is not None and age <= max_age
        entry = {"ok": ok, "files": len(files), "newest": last["Name"],
                 "age_h": age, "gib": round(sum(f["Size"] for f in files) / 2**30, 2)}
        if not ok and off_state and (Path(off_state) / f"offsite-{kind}.sha256").is_file():
            if off_unit is None:
                off_unit = unit_last(off_unit_name)
            u_age = off_unit.get("last_success_age_h")
            if off_unit.get("result") == "success" and u_age is not None and u_age <= max_age:
                entry["ok"] = True
                entry["unchanged"] = True
                entry["unit_last_success_age_h"] = u_age
        out["kinds"][kind] = entry
    item = o.get("recovery_key_item")
    if item:
        r = sh("walter-secret", "search", item, timeout=120)
        try:
            d = json.loads(r.stdout)
            items = d if isinstance(d, list) else d.get("items") or d.get("results") or []
            out["recovery_key_off_vm"] = any((i.get("name") or "").strip() == item for i in items)
        except ValueError:
            out["recovery_key_off_vm"] = None
    return out


def restic(cfg: dict) -> dict:
    """The deduplicated offsite backup: what the last run sent (state file written by walter-restic-backup) and a
    copy of the repository password outside the VM (owner's vault, looked up by name, metadata only)."""
    r = cfg.get("restic") or {}
    if not r.get("repository"):
        return {"configured": False}
    out = {"repository": r["repository"]}
    max_age = float(r.get("max_age_hours") or (cfg.get("kinds") or {}).get("restic", {}).get("max_age_hours") or 26)
    try:
        last = json.loads((Path(r.get("state_dir", "")) / "restic-last.json").read_text())
        at = last.get("at")
        age = None
        if isinstance(at, str):
            try:
                ts = datetime.strptime(at, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
                age = _age_h(ts)
            except ValueError:
                pass
        stale = age is not None and age > max_age
        out["last"] = {"at": at, "ok": last.get("ok"), "age_h": age, "max_age_hours": max_age, "stale": stale,
                       "snapshots": last.get("snapshots"),
                       "repository_gib": round((last.get("repository_bytes") or 0) / 2**30, 2)}
    except (OSError, ValueError):
        out["last"] = {"ok": False, "error": "no run recorded"}
    item = r.get("password_item")
    if item:
        res = sh("walter-secret", "search", item, timeout=120)
        try:
            d = json.loads(res.stdout)
            items = d if isinstance(d, list) else d.get("items") or d.get("results") or []
            out["password_off_vm"] = any((i.get("name") or "").strip() == item for i in items)
        except ValueError:
            out["password_off_vm"] = None
    return out


def status() -> dict:
    cfg = config()
    return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "conformity": conformity(),
            "backup_health": backup_health(cfg), "offsite": offsite(cfg), "restic": restic(cfg),
            "restorability": restorability(cfg)}


# ---- versioning (Git Manager) ----------------------------------------------------------------------------------

def repos(cfg: dict | None = None) -> list[Path]:
    cfg = cfg or config()
    roots = []
    r = sh("walter", "modules", timeout=60)
    try:
        roots = [m["root"] for m in json.loads(r.stdout).get("modules", [])]
    except ValueError:
        pass
    roots += [str(MODULE)] + list((cfg.get("git") or {}).get("extra_repos") or [])
    tops = []
    for root in roots:
        top = sh("git", "-C", root, "rev-parse", "--show-toplevel").stdout.strip()
        if top and Path(top) not in tops:
            tops.append(Path(top))
    return tops


def repo_state(repo: Path, cfg: dict | None = None) -> dict:
    """Read names/status/mtimes only. NUL records preserve spaces, newlines and rename destinations.

    mtime estimates age of visible working files; Git does not record when an uncommitted change began.
    Preserved evidence is counted separately, never removed or automatically ignored.
    """
    git_cfg = ((cfg if cfg is not None else config()).get("git") or {})
    preserved = git_cfg.get("preserved_paths", ["archive/**", "archives/**", "reports/**", "outputs/**", "docs/reports/**"])
    generated = git_cfg.get("generated_patterns", ["*.pyc", "*.pyo", "__pycache__/*", "*/__pycache__/*"])
    errors = []

    def g(*args):
        result = sh("git", "-C", str(repo), *args, timeout=60)
        if result.returncode and args[0] in {"status", "ls-files"}:
            errors.append(args[0])
        return result.stdout if result.returncode == 0 else ""

    def matches(name, patterns):
        return any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns)

    porcelain = []
    records = iter(g("status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0"))
    for line in records:
        if not line:
            continue
        if len(line) < 4 or line[2] != " ":
            errors.append("status-record")
            continue
        code, name = line[:2], line[3:]
        porcelain.append((code, name))
        if "R" in code or "C" in code:
            next(records, None)  # -z writes destination first, original name in the next NUL record

    tracked = [name for code, name in porcelain if code != "??"]
    untracked = [name for code, name in porcelain if code == "??"]
    untracked_work = [name for name in untracked if not matches(name, preserved)]
    tracked_generated = [name for name in g("ls-files", "-z").split("\0")
                         if name and matches(name, generated) and not matches(name, preserved)]

    def oldest_age(names):
        oldest = None
        for name in names:
            try:
                modified = (repo / name).lstat().st_mtime  # do not follow an untracked symlink
                oldest = modified if oldest is None else min(oldest, modified)
            except OSError:
                pass
        return _age_h(oldest)

    head = g("log", "-1", "--format=%H %ct").split()
    return {"repo": str(repo), "branch": g("rev-parse", "--abbrev-ref", "HEAD").strip(),
            "head": head[0][:12] if head else None, "head_age_h": _age_h(float(head[1])) if len(head) > 1 else None,
            "dirty": len(tracked), "untracked": len(untracked),
            "oldest_change_age_h": oldest_age(tracked + untracked),
            "oldest_tracked_change_age_h": oldest_age(tracked),
            "untracked_work": len(untracked_work), "untracked_preserved": len(untracked) - len(untracked_work),
            "oldest_untracked_work_age_h": oldest_age(untracked_work),
            "untracked_work_files": untracked_work[:50],
            "tracked_generated": len(tracked_generated), "tracked_generated_files": tracked_generated[:50],
            "inspection_errors": sorted(set(errors)), "remotes": [r for r in g("remote").split() if r],
            "checkpoints": len([l for l in g("for-each-ref", "refs/walter-backup/").splitlines() if l])}


def git_inventory() -> list[dict]:
    cfg = config()
    return [repo_state(r, cfg) for r in repos(cfg)]


# ---- checkpoints (adapted to the risk) --------------------------------------------------------------------------

def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def checkpoint(level: str, scope: str, *, schemas: list[str] | None = None, note: str = "") -> dict:
    """git: a ref on the repository's exact working state (tracked files, uncommitted included; HEAD and index
    untouched) — cheap, for a recipe or code change. files: an archive of the module's directory. db: a pg_dump of
    the named schemas — for a migration. Each records a line in state/backup/checkpoints.jsonl."""
    cfg, stamp = config(), _stamp()
    rec = {"at": stamp, "level": level, "scope": scope, "note": note}
    if level == "git":
        top = sh("git", "-C", scope, "rev-parse", "--show-toplevel").stdout.strip()
        if not top:
            raise ValueError(f"not a git repository: {scope}")
        commit = sh("git", "-C", top, "stash", "create", f"walter-backup checkpoint {stamp}").stdout.strip() or \
            sh("git", "-C", top, "rev-parse", "HEAD").stdout.strip()
        ref = f"refs/walter-backup/checkpoints/{stamp}"
        if sh("git", "-C", top, "update-ref", ref, commit).returncode:
            raise RuntimeError("git update-ref failed")
        untracked = [l[3:] for l in sh("git", "-C", top, "status", "--porcelain").stdout.splitlines() if l.startswith("??")]
        rec.update(repo=top, ref=ref, commit=commit, untracked_not_included=untracked[:50],
                   restore=f"git -C {top} stash apply {commit}   # or: git -C {top} checkout {commit} -- <path>")
    elif level == "files":
        dest = Path(cfg.get("checkpoints", {}).get("dir") or state_dir() / "checkpoints")
        dest.mkdir(parents=True, exist_ok=True, mode=0o700)
        out = dest / f"{Path(scope).name}-{stamp}.tar.zst"
        r = sh("tar", "--zstd", "-cf", str(out), "--exclude=venv", "--exclude=.venv", "--exclude=node_modules",
               "--exclude=__pycache__", "-C", str(Path(scope).parent), Path(scope).name, timeout=1800)
        if r.returncode:
            raise RuntimeError("tar failed: " + r.stderr[-200:])
        os.chmod(out, 0o600)
        rec.update(file=str(out), bytes=out.stat().st_size,
                   restore=f"tar --zstd -xf {out} -C <empty dir>   # compare, then copy back what is needed")
    elif level == "db":
        if not schemas:
            raise ValueError("db checkpoint needs --schema (one or more)")
        pg = cfg.get("pg") or {}
        dest = Path(cfg.get("checkpoints", {}).get("dir") or state_dir() / "checkpoints")
        dest.mkdir(parents=True, exist_ok=True, mode=0o700)
        out = dest / f"pg-{'+'.join(schemas)}-{stamp}.dump"
        user = _pg_user()
        args = ["docker", "exec", pg.get("container", "walter-pg"), "pg_dump", "-U", user, "-d",
                pg.get("database", "walter"), "-Fc"] + [x for s in schemas for x in ("-n", s)]
        with open(out, "wb") as f:
            p = subprocess.run(args, stdout=f, stderr=subprocess.PIPE, timeout=3600)
        if p.returncode:
            out.unlink(missing_ok=True)
            raise RuntimeError("pg_dump failed: " + p.stderr.decode()[-200:])
        os.chmod(out, 0o600)
        rec.update(file=str(out), bytes=out.stat().st_size, schemas=schemas,
                   restore=f"pg_restore --clean --if-exists -n <schema> {out}   # only with the owner's go-ahead")
    else:
        raise ValueError("level must be git, files or db")
    if rec.get("file"):
        rec["offsite"] = push_offsite(Path(rec["file"]), cfg)
    with open(state_dir() / "checkpoints.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def push_offsite(path: Path, cfg: dict | None = None) -> dict:
    """age-encrypt a checkpoint with the recovery PUBLIC key and copy it to the remote (as walter-offsite-backup does).
    The plain local copy stays; the remote copy is what survives the loss of the VM."""
    o = (cfg or config()).get("offsite") or {}
    if not o.get("remote") or not o.get("recipient"):
        return {"ok": False, "error": "offsite not configured"}
    enc = path.with_name(path.name + ".age")
    r = sh("age", "-R", o["recipient"], "-o", str(enc), str(path), timeout=1800)
    if r.returncode:
        return {"ok": False, "error": "age failed"}
    dest = f"{o['remote']}/{o.get('checkpoints_dir', 'checkpoints')}/{enc.name}"
    c = sh("rclone", "copyto", str(enc), dest, timeout=3600)
    enc.unlink(missing_ok=True)
    return {"ok": c.returncode == 0, "remote": dest} if c.returncode == 0 else {"ok": False, "error": "rclone failed"}


def _pg_user() -> str:
    try:
        return Path(os.environ.get("PGPASSFILE") or Path.home() / ".pgpass").read_text().splitlines()[0].split(":")[3]
    except (OSError, IndexError):
        return "walter"


def checkpoints(limit: int = 20) -> list[dict]:
    p = state_dir() / "checkpoints.jsonl"
    lines = p.read_text().splitlines() if p.exists() else []
    return [json.loads(l) for l in lines[-limit:]]


# ---- verification -------------------------------------------------------------------------------------------------

def verify(sample: int | None = None) -> dict:
    """Cheap proofs on the newest local copies; the full offsite restore stays the monthly unit."""
    cfg = config()
    out = {}
    k = (cfg.get("kinds") or {})
    if "pg" in k and (n := newest(k["pg"]["dir"], k["pg"].get("pattern", "*"))):
        path = Path(k["pg"]["dir"]) / n["file"]
        with open(path, "rb") as f:
            p = subprocess.run(["docker", "exec", "-i", (cfg.get("pg") or {}).get("container", "walter-pg"),
                                "pg_restore", "--list"], stdin=f, capture_output=True, timeout=600)
        out["pg_dump_readable"] = {"file": n["file"], "ok": p.returncode == 0,
                                   "entries": len([l for l in p.stdout.decode(errors="replace").splitlines()
                                                   if l and not l.startswith(";")])}
    if "statedb" in k and (n := newest(k["statedb"]["dir"], k["statedb"].get("pattern", "*"))):
        r = sh("zstd", "-t", "-q", str(Path(k["statedb"]["dir"]) / n["file"]), timeout=600)
        out["statedb_archive_intact"] = {"file": n["file"], "ok": r.returncode == 0}
    n_obj = int(sample if sample is not None else (cfg.get("raw_vault") or {}).get("sample", 3))
    if n_obj:
        out["raw_vault_sample"] = _raw_vault_sample(n_obj)
    out["ok"] = all(v.get("ok") is not False for v in out.values() if isinstance(v, dict))
    return out


def _raw_vault_sample(n: int) -> dict:
    """A few clear-zone objects re-downloaded through Walter Memory's objects interface, which checks the sha256;
    optional: when Memory is down this proof is `unknown`, not a failure of the backups."""
    r = sh("walter-memory", "objects", "search", "", "--limit", "200", "--cloud-safe", timeout=120)
    try:
        rows = json.loads(r.stdout)
        rows = rows if isinstance(rows, list) else rows.get("results") or rows.get("objects") or []
    except ValueError:
        return {"ok": None, "error": "walter-memory objects unavailable"}
    import random
    rows = [x for x in rows if (x.get("size_bytes") or 0) < 20_000_000]
    picked = random.sample(rows, min(n, len(rows)))
    results = []
    tmp = Path(f"/var/tmp/walter-backup-verify-{os.getpid()}")
    tmp.mkdir(mode=0o700, exist_ok=True)
    try:
        for o in picked:
            ref = str(o.get("id") or o.get("sha256"))
            g = sh("walter-memory", "objects", "get", ref, "--cloud-safe", "--dest-dir", str(tmp), timeout=300)
            results.append({"object": ref[:12], "ok": g.returncode == 0})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"ok": all(x["ok"] for x in results) if results else None, "checked": results}


# ---- parameters of the backup jobs (scripts under backup/scripts read them; 2026-10-29) ------------------------

JOB_KEYS = {
    "pg": {"WALTER_BACKUP_DIR": ("kinds", "pg", "dir"), "WALTER_BACKUP_PATTERN": ("kinds", "pg", "pattern"),
           "WALTER_BACKUP_KEEP_DAILY": ("kinds", "pg", "keep_daily"), "WALTER_BACKUP_KEEP_WEEKLY": ("kinds", "pg", "keep_weekly"),
           "WALTER_PG_CONTAINER": ("pg", "container"), "WALTER_PG_DATABASE": ("pg", "database"), "WALTER_PG_USER": ("pg", "user")},
    "statedb": {"WALTER_BACKUP_DIR": ("kinds", "statedb", "dir"), "WALTER_BACKUP_PATTERN": ("kinds", "statedb", "pattern"),
                "WALTER_BACKUP_KEEP": ("kinds", "statedb", "keep"), "WALTER_STATEDB_SOURCE": ("kinds", "statedb", "source"),
                "WALTER_BACKUP_STAGING": ("kinds", "statedb", "staging")},
    "offsite": {"WALTER_OFFSITE_REMOTE": ("offsite", "remote"), "WALTER_OFFSITE_RECIPIENT": ("offsite", "recipient"),
                "WALTER_OFFSITE_KINDS": ("offsite", "kinds"), "WALTER_OFFSITE_WORKDIR": ("offsite", "workdir"),
                "WALTER_OFFSITE_KEEP_DAILY": ("offsite", "keep_daily"), "WALTER_OFFSITE_KEEP_WEEKLY": ("offsite", "keep_weekly"),
                "WALTER_OFFSITE_KEEP_MONTHLY": ("offsite", "keep_monthly"),
                "WALTER_OFFSITE_VAULT_DIR": ("offsite", "vault_export_dir"),
                "WALTER_PG_DIR": ("kinds", "pg", "dir"), "WALTER_PG_PATTERN": ("kinds", "pg", "pattern"),
                "WALTER_STATEDB_DIR": ("kinds", "statedb", "dir"), "WALTER_STATEDB_PATTERN": ("kinds", "statedb", "pattern")},
    "git_publish": {"WALTER_GIT_PUBLISH_REMOTE": ("git_publish", "remote"), "WALTER_GIT_PUBLISH_WORKDIR": ("offsite", "workdir")},
    "restic": {"WALTER_RESTIC_REPOSITORY": ("restic", "repository"), "WALTER_RESTIC_PASSWORD_FILE": ("restic", "password_file"),
               "WALTER_RESTIC_FOLDERS": ("restic", "folders"), "WALTER_RESTIC_STATE": ("restic", "state_dir"),
               "WALTER_PG_CONTAINER": ("pg", "container"), "WALTER_PG_DATABASE": ("pg", "database"), "WALTER_PG_USER": ("pg", "user"),
               "WALTER_STATEDB_DIR": ("kinds", "statedb", "dir"), "WALTER_STATEDB_PATTERN": ("kinds", "statedb", "pattern"),
               "WALTER_OFFSITE_WORKDIR": ("offsite", "workdir"), "WALTER_OFFSITE_KEEP_DAILY": ("offsite", "keep_daily"),
               "WALTER_OFFSITE_KEEP_WEEKLY": ("offsite", "keep_weekly"), "WALTER_OFFSITE_KEEP_MONTHLY": ("offsite", "keep_monthly")},
    "restore_test": {"WALTER_OFFSITE_REMOTE": ("offsite", "remote"), "WALTER_OFFSITE_IDENTITY": ("offsite", "identity"),
                     "WALTER_OFFSITE_WORKDIR": ("offsite", "workdir"),
                     "WALTER_PG_CONTAINER": ("pg", "container"), "WALTER_PG_DATABASE": ("pg", "database"),
                     "WALTER_PG_USER": ("pg", "user"), "WALTER_RESTORE_SCRATCH_DB": ("restore_test", "scratch_database"),
                     "WALTER_RESTORE_COMPARE": ("restore_test", "compare_tables"),
                     "WALTER_RESTORE_MIN_VAULT_ITEMS": ("restore_test", "min_vault_items")},
}
# Optional parameters: exported only when the instance sets them (no default location, no error when absent).
JOB_OPTIONAL_KEYS = {
    "offsite": {"WALTER_OFFSITE_PROJECTS": ("offsite", "projects"),     # folders archived by the `projects` kind
                "WALTER_OFFSITE_USER": ("offsite", "user"),             # the owner's folder (`user` kind)
                "WALTER_OFFSITE_APPS": ("offsite", "apps"),             # installed apps and their data (`apps` kind)
                "WALTER_OFFSITE_FOLDER_EXCLUDE": ("offsite", "folder_exclude"),  # paths left out of those archives
                "WALTER_BUNDLE_EXCLUDE": ("offsite", "config_exclude"),          # rebuildable parts of the config bundle
                "WALTER_OFFSITE_STATE": ("offsite", "state_dir")},               # last pushed fingerprints (skip if same)
    "restic": {"WALTER_RESTIC_EXCLUDE": ("restic", "exclude"), "WALTER_RESTIC_CACHE": ("restic", "cache"),
               "WALTER_BUNDLE_EXCLUDE": ("offsite", "config_exclude")},
    # a retired runtime database (Hermes' state.db, 5.6 GB) is not restored by the monthly test: its last snapshot is
    # kept (restic `keep`), and dumping it to the slow volume took hours and most of the free disk (2026-12-04)
    "restore_test": {"WALTER_STATEDB_RETIRED": ("kinds", "statedb", "retired")},
    "git_publish": {"WALTER_GIT_PUBLISH_EXCLUDE": ("git_publish", "exclude"),     # module repositories never published
                    "WALTER_GIT_PUBLISH_DENY": ("git_publish", "deny_paths")},    # JSON {module: [path globs]}
}


def job_env(kind: str) -> dict[str, str]:
    """The parameters of a backup job, from the module defaults and the instance's configuration. A job never
    carries a path of its own: a missing value is an error, not a guess."""
    if kind not in JOB_KEYS:
        raise ValueError(f"no job parameters for {kind!r}; known: {sorted(JOB_KEYS)}")
    cfg, out, missing = config(), {}, []
    for var, path in JOB_KEYS[kind].items():
        node = cfg
        for part in path:
            node = node.get(part) if isinstance(node, dict) else None
        if node is None or node == "" or node == []:
            missing.append(".".join(path))
        else:
            out[var] = " ".join(map(str, node)) if isinstance(node, list) else str(node)
    if missing:
        raise ValueError("backup configuration incomplete: " + ", ".join(missing))
    for var, path in JOB_OPTIONAL_KEYS.get(kind, {}).items():
        node = cfg
        for part in path:
            node = node.get(part) if isinstance(node, dict) else None
        if node not in (None, "", [], {}):
            out[var] = (json.dumps(node, sort_keys=True) if isinstance(node, dict)
                        else " ".join(map(str, node)) if isinstance(node, list) else str(node))
    for var in [v for v in out if v.endswith("_PATTERN")]:
        if "*" not in out[var]:
            raise ValueError(f"{var}: a file pattern must contain '*'")
    if "WALTER_BACKUP_PATTERN" in out:
        out["WALTER_BACKUP_PREFIX"], out["WALTER_BACKUP_SUFFIX"] = out["WALTER_BACKUP_PATTERN"].split("*", 1)
    return out


# ---- the module's own watchdog (G0): Incident v1 ---------------------------------------------------------------

def incident(key: str, kind: str, severity: str, summary: str, evidence: dict, level: str = "G0") -> dict:
    return {"version": INCIDENT_VERSION, "module": "ops", "key": key, "kind": kind, "severity": severity,
            "summary": summary, "evidence": evidence, "suggested_level": level}


def engine_kernel() -> dict | None:
    """Fingerprints of the frozen engine kernel (lot E1), through core's public command `walter engine kernel`.
    None when the command is absent (installation without the engine); a failed run is reported as a drift."""
    exe = shutil.which("walter")
    if not exe:
        return None
    try:
        run = subprocess.run([exe, "engine", "kernel"], capture_output=True, text=True, timeout=180)
        data = json.loads(run.stdout or "{}")
    except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
        return {"ok": False, "error": type(exc).__name__}
    keys = ("ok", "installed", "version", "integrity", "missing", "extra", "changed", "compositions_changed",
            "composed_changed")
    return {k: data[k] for k in keys if k in data} or {"ok": False, "error": (run.stderr or "")[-300:]}


def check() -> list[dict]:
    st, cfg = status(), config()
    out = []
    c = st["conformity"]
    if c.get("ok") is False:
        out.append(incident("conformity", "registry_drift", "warning",
                            "Le registre des modules diffère des contrats : la sauvegarde passe en mode dégradé.", c, "G1"))
    for kind, item in st["backup_health"].items():
        if not item["ok"]:
            sev = "critical" if kind == "offsite" else "high"
            ev = ({**item, "unit_name": item["unit"]["unit"]}
                  if isinstance(item.get("unit"), dict) and item["unit"].get("unit") else item)
            out.append(incident(f"backup:{kind}", "backup_stale", sev,
                                f"Sauvegarde {kind} absente ou trop ancienne ({item.get('age_h')} h, limite "
                                f"{item.get('max_age_hours')} h).", ev, "G1"))
    off = st.get("offsite") or {}
    off_unit_name = ((cfg.get("offsite") or {}).get("unit")
                     or (cfg.get("kinds") or {}).get("offsite", {}).get("unit")
                     or "walter-offsite-backup")
    for kind, item in (off.get("kinds") or {}).items():
        if not item.get("ok"):
            out.append(incident(f"offsite:{kind}", "offsite_stale", "critical",
                                f"Sauvegarde {kind} absente ou trop ancienne sur le Drive ({item.get('age_h')} h) : "
                                "une perte de la VM la perdrait.", {**item, "unit": off_unit_name}, "G1"))
    if off.get("recovery_key_off_vm") is False:
        out.append(incident("offsite:recovery-key", "recovery_key_on_vm_only", "critical",
                            "La clé privée de récupération n'existe que sur la VM : si la VM meurt, toutes les "
                            "sauvegardes du Drive sont illisibles. Une copie doit être rangée dans le coffre du propriétaire.",
                            {"expected_item": (cfg.get("offsite") or {}).get("recovery_key_item")}, "G3"))
    rs = st.get("restic") or {}
    restic_unit = (cfg.get("kinds") or {}).get("restic", {}).get("unit") or "walter-restic-backup"
    if rs.get("configured", True):
        last = rs.get("last") or {}
        if last.get("ok") is False:
            out.append(incident("restic:last", "restic_failed", "critical",
                                "La dernière sauvegarde dédupliquée (restic) a échoué ou n'a jamais tourné.",
                                {**last, "unit": restic_unit}, "G1"))
        elif last.get("stale") or (last.get("age_h") is not None and last["age_h"] > float(last.get("max_age_hours") or 26)):
            out.append(incident("restic:stale", "restic_stale", "critical",
                                f"La dernière sauvegarde dédupliquée (restic) est trop ancienne ({last.get('age_h')} h, "
                                f"limite {last.get('max_age_hours')} h).",
                                {**last, "unit": restic_unit}, "G1"))
    if rs.get("password_off_vm") is False:
        out.append(incident("restic:password", "restic_password_on_vm_only", "critical",
                            "Le mot de passe du dépôt restic n'existe que sur la VM : si la VM meurt, la sauvegarde "
                            "dédupliquée est illisible. Une copie doit être rangée dans le coffre du propriétaire.",
                            {"expected_item": (cfg.get("restic") or {}).get("password_item")}, "G3"))
    r = st["restorability"]
    for name in ("offsite_restore_test", "isolated_drill"):
        if name in r and not r[name].get("ok"):
            out.append(incident(f"restore:{name}", "restore_unproven", "warning",
                                f"Restauration non prouvée récemment ({name}).", r[name], "G0"))
    if not r["disk"]["drill_possible_now"]:
        out.append(incident("restore:disk", "restore_blocked", "warning",
                            f"Pas assez de disque pour l'exercice de restauration ({r['disk']['free_gib']} Gio libres, "
                            f"{r['disk']['needed_for_drill_gib']} nécessaires).", r["disk"], "G3"))
    kernel = engine_kernel()
    if kernel is not None and not kernel.get("ok"):
        out.append(incident("engine:kernel", "engine_kernel_drift", "high",
                            "Le noyau du moteur installé n'est plus celui qui a été figé (paquets, compositions ou "
                            "configuration composée différents) : une mise à jour du noyau passe seulement par Lab.",
                            kernel, "G3"))
    warn = float((cfg.get("git") or {}).get("dirty_warn_hours", 48))
    untracked_warn = float((cfg.get("git") or {}).get("untracked_warn_hours", warn))
    for repo in git_inventory():
        age = repo.get("oldest_tracked_change_age_h", repo.get("oldest_change_age_h"))
        if repo["dirty"] and (age or 0) > warn:
            out.append(incident(f"git:{repo['repo']}", "uncommitted_work", "info",
                                f"Travail non commité, ancienneté estimée {age} h dans {repo['repo']} "
                                f"({repo['dirty']} fichiers) : il n'est dans aucune référence git.", repo, "G0"))
        if repo.get("tracked_generated"):
            out.append(incident(f"git-generated:{repo['repo']}", "tracked_generated_files", "warning",
                                f"{repo['tracked_generated']} fichiers de cache générés sont suivis par Git dans "
                                f"{repo['repo']} ; les retirer du suivi après vérification, pas les archives conservées.", repo))
        if repo.get("untracked_work") and (repo.get("oldest_untracked_work_age_h") or 0) > untracked_warn:
            out.append(incident(f"git-untracked:{repo['repo']}", "untracked_work", "warning",
                                f"Travail non suivi dans {repo['repo']} ({repo['untracked_work']} fichiers, ancienneté "
                                f"estimée {repo['oldest_untracked_work_age_h']} h) : absent des checkpoints Git.", repo))
        if repo.get("inspection_errors"):
            out.append(incident(f"git-inspection:{repo['repo']}", "git_inspection_failed", "warning",
                                f"Inspection Git incomplète dans {repo['repo']} : la propreté n'est pas établie.",
                                {"repo": repo["repo"], "operations": repo["inspection_errors"]}))
    return out
