"""Non-secret deployment settings. Paths are explicit dependencies, not host imports."""
from __future__ import annotations
import functools
import os
from pathlib import Path
import tomllib

ROOT = Path(__file__).resolve().parent.parent
SHIPPED = ROOT / 'config/walter-secrets.toml'
INSTANCE = '@instance'
BW_REFUSED = ('locked', 'not logged in', 'unauthenticated')


def bw_refused(text: str) -> bool:
    low = text.lower()
    return any(w in low for w in BW_REFUSED)


def write_private(path: Path, data: str | bytes, *, mode: int = 0o600, preserve_mode: bool = False) -> None:
    """Write `data` to `path` atomically with 0600 permissions from creation (no thread-unsafe umask)."""
    import shutil
    import tempfile
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = data.encode('utf-8') if isinstance(data, str) else data
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        os.fchmod(fd, mode)
        try:
            out = os.fdopen(fd, 'wb')
        except BaseException:
            os.close(fd)
            raise
        with out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        if preserve_mode and path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.unlink(temporary)
            except OSError:
                pass


def append_private(path: Path, line: str, *, mode: int = 0o600) -> None:
    """Append `line` to `path`, creating it with 0600 permissions without mutating process umask."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, mode)
    try:
        out = os.fdopen(fd, 'a', encoding='utf-8')
    except BaseException:
        os.close(fd)
        raise
    with out:
        out.write(line)


def _safe_abs(value: str) -> Path | None:
    if not value:
        return None
    p = Path(value)
    if not p.is_absolute() or '..' in p.parts or str(p) == '/':
        return None
    return p


@functools.lru_cache(maxsize=32)
def _walter_instance_cached(env_instance: str, args: tuple[str, ...]) -> Path | None:
    root = _safe_abs(env_instance)
    if root is None and not env_instance:
        try:
            root = _safe_abs(Path('/etc/walter/instance').read_text().strip())
        except OSError:
            root = None
    if root is not None:
        if args and args[0] == 'path':
            parts = args[1:]
            if all(isinstance(part, str) and part and not part.startswith('/') and '..' not in Path(part).parts
                   for part in parts):
                return root.joinpath(*parts)
        elif len(args) == 3 and args[0] == 'config':
            mod, name = args[1], args[2]
            if (not mod.startswith('/') and '..' not in Path(mod).parts
                    and not name.startswith('/') and '..' not in Path(name).parts):
                override = root / 'config' / mod / name
                if override.is_file():
                    return override
                if mod == 'secrets':
                    return ROOT / 'config' / name
    import subprocess
    try:
        out = subprocess.run(['walter', 'instance', *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None


def _walter_instance(*args):
    """The active Walter instance, read from WALTER_INSTANCE or /etc/walter/instance (cached) with CLI fallback."""
    return _walter_instance_cached(os.environ.get('WALTER_INSTANCE', ''), args)


def _config_path():
    if os.environ.get('WALTER_SECRETS_CONFIG'):
        return Path(os.environ['WALTER_SECRETS_CONFIG'])
    return _walter_instance('config', 'secrets', 'walter-secrets.toml') or SHIPPED


CONFIG_PATH = _config_path()
try:
    with CONFIG_PATH.open('rb') as stream:
        CONFIG = tomllib.load(stream)
except FileNotFoundError:
    CONFIG = {}


def setting(section: str, key: str, default=None):
    return CONFIG.get(section, {}).get(key, default)


def expand(value: str | Path) -> Path:
    """Absolute, ~/... or @instance/... (the active instance)."""
    value = str(value)
    if value == INSTANCE or value.startswith(INSTANCE + '/'):
        root = _walter_instance('path')
        if root is None:
            raise RuntimeError('no active Walter instance for ' + value)
        return root / value[len(INSTANCE):].lstrip('/')
    return Path(value).expanduser()


def path(key: str, default: str | Path) -> Path:
    return expand(setting('paths', key, str(default)))


DATA_ROOT = path('legacy_data_root', INSTANCE + '/state/secrets')
UNLOCK = path('unlock', ROOT / 'bin/bw-unlock')
SESSION = path('session', DATA_ROOT / 'vault/.bw_session_key')
VAULT_ENC = path('bootstrap_vault', DATA_ROOT / 'vault/vault.json.age')
VAULT_KEY = path('bootstrap_key', DATA_ROOT / 'vault/age-key.txt')
AUDIT = path('audit', DATA_ROOT / 'logs/walter-secrets.jsonl')
# secrets-sync's own files, each explicit (2026-11-11: no location under ~/.hermes is assumed any more)
MAP = path('map', DATA_ROOT / 'vault/secrets-map.json')
SYNC_STATUS = path('sync_status', DATA_ROOT / 'logs/walter-secrets-sync.status.json')
SYNC_LOG = path('sync_log', DATA_ROOT / 'logs/walter-secrets-sync.log')
SYNC_BACKUPS = path('sync_backups', DATA_ROOT / 'backups/secrets-sync')
FILES = path('attachments', '/dev/shm/walter-secrets')
ENV_CONSUMERS = CONFIG.get('env_consumers', [])
# The bw CLI keeps its account database (the whole encrypted vault) under $HOME/.config, or under the *working
# directory* when HOME is unset (systemd units without HOME): a service started in another module's folder re-logged in and
# synced a full copy there (2026-11-07). Every bw call gets this one pinned location.
BW_APPDATA = path('bw_appdata', Path(os.path.expanduser('~')) / '.config/Bitwarden CLI')


def bw_env(**extra: str) -> dict:
    """Environment for a bw subprocess: the caller's, with HOME and the bw data directory pinned."""
    return {**os.environ, **extra, 'HOME': os.path.expanduser('~'), 'BITWARDENCLI_APPDATA_DIR': str(BW_APPDATA)}
