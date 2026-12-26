"""Secret gate shapes (2026-11-27): a private key block with key material refuses, the bare header does not.

The fixtures are built at runtime (concatenation) so this file itself never carries a credential shape: the gate
scans every published blob, tests included."""
import subprocess

from walter_backup import secret_gate as G

HEADER = "-----BEGIN " + "OPENSSH PRIVATE KEY" + "-----"
BODY = "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW" + "Q" * 8


def hit(text):
    return bool(G.PATTERNS.search(text))


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def _init_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo


def _commit(repo, msg):
    _git(repo, "add", ".")
    _git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", msg)
    return _git(repo, "rev-parse", "HEAD").strip()


def test_bare_header_as_in_a_detector_test_does_not_refuse():
    # the line that blocked every publication on 2026-11-27 (core/tests/test_exposure.py)
    assert not hit('self.assertEqual(E.secrets_in("' + HEADER + '"), 1)')
    assert not hit("A key file starts with " + HEADER + " then base64 lines.")


def test_key_material_refuses_with_real_or_escaped_line_breaks():
    assert hit(HEADER + "\n" + BODY + "\n")
    assert hit(HEADER + "\r\n" + BODY)
    assert hit('{"key": "' + HEADER + "\\n" + BODY + '\\n"}')        # pasted into JSON / a .env
    pem = "-----BEGIN " + "RSA PRIVATE KEY" + "-----"
    assert hit(pem + "\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,0011\n\n" + BODY)


def test_token_shapes_still_refuse():
    assert hit("x = 'ghp_" + "a" * 36 + "'")
    assert hit("AKIA" + "A" * 16)
    assert not hit("NAME=walter # just a comment")


def test_additional_token_shapes_refuse():
    assert hit("AGE-SECRET-" + "KEY-1" + "Q" * 58)
    assert hit("sk-" + "svcacct-" + "aB1_" * 6)
    for prefix in ("gho_", "ghu_", "ghs_", "ghr_"):
        assert hit(prefix + "x" * 36)
    assert hit("ASIA" + "Z" * 16)
    assert hit("postgres" + "://alice:super" + "secret@db.internal:5432/app")
    assert hit("postgresql" + "://bob:p4ss" + "word@127.0.0.1:5433/walter")
    # URLs without a password must not trigger the postgres credential shape
    assert not hit("postgresql" + "://walter@127.0.0.1:5433/walter")


def test_five_mb_blob_with_secret_is_caught(tmp_path):
    repo = _init_repo(tmp_path)
    secret = "AGE-SECRET-" + "KEY-1" + "A" * 58
    # Place secret past the old 3 MB cutoff (and also straddling a 2 MB boundary)
    payload = ("0" * 2_000_000) + ("x" * (1_500_000)) + secret + ("0" * 1_600_000)
    assert len(payload) > 5_000_000
    (repo / "big.txt").write_text(payload)
    _commit(repo, "add big blob with secret")
    hits = G.scan(str(repo), lambda s: s)
    assert {"path": "big.txt", "kind": "credential shape"} in hits


def test_five_mb_blob_secret_straddling_chunk_boundary_is_caught(tmp_path):
    repo = _init_repo(tmp_path)
    secret = "sk-" + "svcacct-" + "B" * 30
    vault_val = "VAULT-MARKER-" + "9988776655"
    # Place secret right across the 2 MB chunk boundary and vault value across the 4 MB boundary
    part1 = "a" * (G.CHUNK_SIZE - 10) + secret
    part2 = "b" * (G.CHUNK_SIZE - len(secret) + 10 - 5) + vault_val
    tail = "c" * 1_100_000
    (repo / "boundary.bin").write_text(part1 + part2 + tail)
    _commit(repo, "add boundary blob")
    hits = G.scan(str(repo), lambda s: s.replace(vault_val, "<redacted>"))
    assert {"path": "boundary.bin", "kind": "credential shape"} in hits
    assert {"path": "boundary.bin", "kind": "vault value"} in hits


def test_five_mb_clean_blob_is_allowed(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "clean.txt").write_text("clean line\n" * 500_000)
    assert (repo / "clean.txt").stat().st_size > 5_000_000
    _commit(repo, "add clean 5mb blob")
    assert G.scan(str(repo), lambda s: s) == []


def test_blob_over_max_blob_is_rejected_as_large_file(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path)
    (repo / "huge.bin").write_bytes(b"z" * 2048)
    _commit(repo, "add oversized blob")
    monkeypatch.setattr(G, "MAX_BLOB", 1024)
    hits = G.scan(str(repo), lambda s: s)
    assert hits == [{"path": "huge.bin", "kind": "large file"}]


def test_commit_message_with_pem_key_and_vault_value_is_caught(tmp_path):
    repo = _init_repo(tmp_path)
    (repo / "note.txt").write_text("nothing secret here\n")
    vault_val = "VAULT-SECRET-" + "ABC123XYZ"
    sha = _commit(repo, "leak in commit\n\n" + HEADER + "\n" + BODY + "\n" + vault_val + "\n")
    hits = G.scan(str(repo), lambda s: s.replace(vault_val, "<redacted>"))
    assert {"path": f"commit:{sha[:12]}", "kind": "credential shape"} in hits
    assert {"path": f"commit:{sha[:12]}", "kind": "vault value"} in hits
