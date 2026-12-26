"""Fail-closed gate before a git history leaves the machine: every blob of every ref is checked against the
vault's value fingerprints (Walter Secrets, value-free index) and against common credential shapes.
Output: JSON {repo: [{path, kind}]} — paths only, never a value. Exit 1 when anything is found."""
import json, re, subprocess, sys

# Token shapes a publisher may replace by a marker; a private key block is never "cleaned": it only refuses.
TOKEN_SHAPES = (r'sk-ant-api\d\d-[A-Za-z0-9_-]{20,}|sk-proj-[A-Za-z0-9_-]{20,}|sk-svcacct-[A-Za-z0-9_-]{20,}'
                r'|sk-or-v1-[a-f0-9]{40,}|ghp_[A-Za-z0-9]{30,}|gh[ousr]_[A-Za-z0-9]{30,}'
                r'|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}'
                r'|AIza[0-9A-Za-z_-]{35}|\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b|ya29\.[A-Za-z0-9_-]{20,}'
                r'|[rs]k_live_[A-Za-z0-9]{20,}|AGE-SECRET-KEY-1[A-Z0-9]{50,}'
                r'|postgres(?:ql)?://[^:\s/@]+:(?!pass@|password@|p%40ss@|walter-test-only@|test@)[^@\s/]+@')
# A private key counts when its header is followed by key material (optional RFC 1421 header lines such as
# Proc-Type/DEK-Info, then base64), with real or escaped line breaks (a key pasted into JSON or a .env). The bare
# header alone (a detector's test fixture, a doc naming the format) holds no secret: refusing it blocked every
# publication on 2026-11-27 (core/tests/test_exposure.py), and published history is never rewritten to remove it.
_KEY_SEP = r'(?:\s|\\[rn])+'
PRIVATE_KEY_BLOCK = (r'-----BEGIN [A-Z ]*PRIVATE KEY-----' + _KEY_SEP
                     + r'(?:[A-Za-z][A-Za-z-]*: [^\n\\]*' + _KEY_SEP + r')*[A-Za-z0-9+/=]{40,}')
PATTERNS = re.compile('(' + TOKEN_SHAPES + '|' + PRIVATE_KEY_BLOCK + ')')
MAX_BLOB = 50_000_000
CHUNK_SIZE = 2_000_000
CHUNK_OVERLAP = 4_096


def scrubber():
    root = subprocess.run(['walter', 'path', 'secrets'], capture_output=True, text=True).stdout.strip()
    if not root:   # the module is found through its interface only, never a guessed path (fail closed)
        raise SystemExit('walter path secrets gave nothing: refusing to clear a history')
    sys.path.insert(0, root)
    from walter_secrets import fingerprints
    if not fingerprints.status().get('ok'):
        raise SystemExit('vault fingerprint index unavailable: refusing to clear a history')
    return fingerprints.scrub


def _read_exact(stream, n):
    buf = bytearray()
    while len(buf) < n:
        part = stream.read(n - len(buf))
        if not part:
            break
        buf.extend(part)
    return bytes(buf)


def _drain(stream, n):
    remaining = n
    while remaining > 0:
        part = stream.read(min(CHUNK_SIZE, remaining))
        if not part:
            break
        remaining -= len(part)


def _scan_stream(stream, size, path, scrub, hits):
    """Scan up to MAX_BLOB bytes in overlapping chunks against both scrub() and PATTERNS."""
    remaining = size
    overlap = b''
    found_vault = False
    found_shape = False
    while remaining > 0:
        raw = _read_exact(stream, min(CHUNK_SIZE, remaining))
        if not raw:
            break
        remaining -= len(raw)
        if found_vault and found_shape:
            continue
        buf = overlap + raw
        text = buf.decode('utf-8', 'ignore')
        if not found_vault and scrub(text) != text:
            found_vault = True
        if not found_shape and PATTERNS.search(text):
            found_shape = True
        if remaining > 0:
            overlap = buf[-CHUNK_OVERLAP:] if CHUNK_OVERLAP > 0 else b''
    if found_vault:
        hits.append({'path': path, 'kind': 'vault value'})
    if found_shape:
        hits.append({'path': path, 'kind': 'credential shape'})


def _scan_bytes(data, path, scrub, hits):
    """Scan an in-memory byte buffer (e.g. a commit message) in overlapping chunks."""
    if not data:
        return
    found_vault = False
    found_shape = False
    step = max(1, CHUNK_SIZE - CHUNK_OVERLAP)
    for start in range(0, len(data), step):
        text = data[start:start + CHUNK_SIZE].decode('utf-8', 'ignore')
        if not found_vault and scrub(text) != text:
            found_vault = True
        if not found_shape and PATTERNS.search(text):
            found_shape = True
        if found_vault and found_shape:
            break
        if start + CHUNK_SIZE >= len(data):
            break
    if found_vault:
        hits.append({'path': path, 'kind': 'vault value'})
    if found_shape:
        hits.append({'path': path, 'kind': 'credential shape'})


def scan(repo, scrub):
    lines = subprocess.run(['git', '-C', repo, 'rev-list', '--objects', '--all'], capture_output=True, text=True,
                           check=True).stdout.splitlines()
    paths = {}
    for l in lines:
        sha, _, p = l.partition(' ')
        if p:
            paths.setdefault(sha, p)
    commits = subprocess.run(['git', '-C', repo, 'rev-list', '--all'], capture_output=True, text=True,
                             check=True).stdout.splitlines()
    batch = subprocess.Popen(['git', '-C', repo, 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    hits = []
    try:
        for sha, p in paths.items():
            batch.stdin.write((sha + '\n').encode()); batch.stdin.flush()
            header = batch.stdout.readline().split()
            if len(header) < 3 or header[1] == b'missing':
                continue
            kind, size = header[1].decode(), int(header[2])
            if kind != 'blob':
                _drain(batch.stdout, size + 1)
                continue
            if size > MAX_BLOB:
                _drain(batch.stdout, size + 1)
                hits.append({'path': p, 'kind': 'large file'})
                continue
            _scan_stream(batch.stdout, size, p, scrub, hits)
            _read_exact(batch.stdout, 1)
        for sha in commits:
            if not sha:
                continue
            batch.stdin.write((sha + '\n').encode()); batch.stdin.flush()
            header = batch.stdout.readline().split()
            if len(header) < 3 or header[1] == b'missing':
                continue
            kind, size = header[1].decode(), int(header[2])
            if kind != 'commit':
                _drain(batch.stdout, size + 1)
                continue
            if size > MAX_BLOB:
                _drain(batch.stdout, size + 1)
                hits.append({'path': f'commit:{sha[:12]}', 'kind': 'large file'})
                continue
            data = _read_exact(batch.stdout, size)
            _read_exact(batch.stdout, 1)
            _, sep, msg = data.partition(b'\n\n')
            if sep:
                _scan_bytes(msg, f'commit:{sha[:12]}', scrub, hits)
    finally:
        batch.stdin.close()
        batch.wait()
    return hits


def main(argv):
    scrub = scrubber()
    out = {repo: scan(repo, scrub) for repo in argv}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 1 if any(out.values()) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
