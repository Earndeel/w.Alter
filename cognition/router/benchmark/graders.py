"""Deterministic judges: one function per question type, (question, answer text) -> (passed, detail). No model call."""
from __future__ import annotations

import json
import re
import secrets
import subprocess
import unicodedata


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", text).strip(" .*`\"'")


def final_answer(text: str) -> str | None:
    """What follows the last « RÉPONSE : » of the reply."""
    found = re.findall(r"R[ÉE]PONSE\s*\**\s*:\s*\**\s*(.+)", text, re.I)
    return found[-1] if found else None


def exact(q: dict, text: str) -> tuple[bool, str]:
    got = final_answer(text)
    if got is None:
        return False, "no final answer line"
    return _plain(got) in {_plain(a) for a in q["answers"]}, "" if _plain(got) in {_plain(a) for a in q["answers"]} \
        else "wrong answer"


def _json(text: str):
    fenced = re.findall(r"```(?:json)?\s*(.*?)```", text, re.S)
    return json.loads(fenced[-1] if fenced else text[text.index("{"):text.rindex("}") + 1])


def fields(q: dict, text: str) -> tuple[bool, str]:
    """Every expected key has its expected value (list = same members, any order; a value may list accepted forms
    under {"any": [...]}) and no unexpected key appears."""
    try:
        got = _json(text)
    except (ValueError, IndexError):
        return False, "no valid JSON"

    def same(want, have) -> bool:
        if isinstance(want, dict) and "any" in want:
            return any(same(w, have) for w in want["any"])
        if isinstance(want, list):
            return isinstance(have, list) and sorted(map(_plain, want)) == sorted(map(_plain, have))
        if want is None or isinstance(want, bool):
            return have is want
        if isinstance(want, (int, float)):
            return not isinstance(have, bool) and isinstance(have, (int, float)) and float(have) == float(want)
        return _plain(have) == _plain(want)

    wrong = [k for k, v in q["expected"].items() if k not in got or not same(v, got[k])]
    extra = [k for k in got if k not in q["expected"]]
    return not wrong and not extra, ("wrong: " + ", ".join(wrong + [f"+{k}" for k in extra])) if wrong or extra else ""


def rules(q: dict, text: str) -> tuple[bool, str]:
    """Format constraints on a written reply: q["rules"] = {name: parameter}."""
    lines = [x.strip() for x in text.strip().splitlines() if x.strip()]
    words = lambda s: re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", s)  # noqa: E731
    checks = {
        "lines": lambda n: len(lines) == n,
        "words_per_line": lambda n: all(len(words(x)) == n for x in lines),
        "chars_per_line": lambda n: all(len(x) == n for x in lines),
        "forbidden_letters": lambda s: not set(_plain(text)) & set(s),
        "forbidden_words": lambda ws: not {_plain(w) for w in words(text)} & {_plain(w) for w in ws},
        "must_contain": lambda ws: all(_plain(w) in _plain(text) for w in ws),
        "initials": lambda s: [_plain(x)[0] for x in lines] == list(s),
        "line_ends": lambda c: all(x.endswith(c) for x in lines),
        "no_digits": lambda on: not re.search(r"\d", text),
        "words_increase": lambda on: all(len(words(b)) == len(words(a)) + 1 for a, b in zip(lines, lines[1:])),
        "words_first_line": lambda n: bool(lines) and len(words(lines[0])) == n,
    }
    broken = [k for k, v in q["rules"].items() if not checks[k](v)]
    return not broken, "broken: " + ", ".join(broken) if broken else ""


SANDBOX = ["systemd-run", "--quiet", "--wait", "--pipe", "--collect", "-p", "DynamicUser=yes", "-p", "PrivateNetwork=yes",
           "-p", "ProtectHome=yes", "-p", "ProtectSystem=strict", "-p", "PrivateTmp=yes", "-p", "PrivateDevices=yes",
           "-p", "NoNewPrivileges=yes", "-p", "InaccessiblePaths=-/user -/walter -/services -/projects -/apps -/opt -/etc/walter",
           "-p", "MemoryMax=256M", "-p", "TasksMax=32", "-p", "RuntimeMaxSec=20", "/usr/bin/python3", "-I", "-"]


def run_python(source: str) -> tuple[int, str]:
    """Model-written code never runs outside this sandbox: throwaway user, no network, no home, no Walter files."""
    p = subprocess.run(SANDBOX, input=source, capture_output=True, text=True, timeout=60)
    return p.returncode, (p.stdout + p.stderr)[-2000:]


def code(q: dict, text: str) -> tuple[bool, str]:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    if not blocks:
        return False, "no code block"
    token = secrets.token_hex(8)
    rc, out = run_python(blocks[-1] + "\n\n" + q["tests"] + f"\nprint('{token}')\n")
    if rc == 0 and out.strip().endswith(token):
        return True, ""
    last = [x for x in out.strip().splitlines() if x.strip()]
    return False, "tests failed: " + (last[-1][:80] if last else f"exit {rc}")


JUDGES = {"exact": exact, "fields": fields, "rules": rules, "code": code}


def judge(q: dict, text: str) -> tuple[bool, str]:
    return JUDGES[q["judge"]](q, text or "")
