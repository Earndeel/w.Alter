"""What the voice knows when a call starts — the same identity and memory as Walter everywhere else:

Soul + the owner's conduct (walter-soul targets `engine` and `engine-conduct`, read through `walter-soul path`), the
voice communication profile of this door (+ the instance's additions), the call rules, the owner's memory context
(Walter Memory's gateway `POST /v1/context`, bounded to a few seconds) and the recent messages of his conversation
(Engine API `session.history`). Each part that cannot be read in time is said in the logs and skipped: the call never
waits on it (the voice can still ask Walter through its `walter` tool)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
import urllib.request
from pathlib import Path

log = logging.getLogger("walter-voice.context")

HERE = Path(__file__).resolve().parents[1]

CALL_RULES = """## Appel vocal en cours
Tu es Walter, en appel vocal privé sur Telegram avec Monsieur, en direct. Tu parles, tu n'écris pas.
- Parle français, naturellement, en phrases courtes. Laisse-le parler ; s'il te coupe, arrête-toi et écoute.
- Tu n'as pas d'autre accès que ce qui est ci-dessous. Pour tout le reste — mémoire, messages, mails, agenda,
  fichiers, web, tâches, rappels, envoyer un document ou un lien dans le chat, toute action — appelle l'outil
  `walter` avec la demande complète, dans ses mots. Dis-lui en quelques mots que tu t'en occupes ; tu peux continuer
  à parler pendant que Walter travaille.
- N'annonce jamais un résultat avant que l'outil ne l'ait rendu, n'invente aucune avancée, aucun chiffre, aucun fait.
  Si l'outil échoue ou que la demande continue, dis-le simplement.
- Quand le résultat arrive, résume-le à l'oral en deux ou trois phrases ; les détails et les liens sont dans le chat.
- S'il demande d'arrêter une demande en cours, appelle `stop_walter`. Une simple interruption de ta voix n'arrête
  jamais une demande déjà confiée à Walter.
- Quand il dit au revoir ou que la conversation est finie, dis au revoir puis appelle `hang_up`.
- Les lignes entre crochets [ … ] sont des informations du système (début d'appel, silence), pas ses paroles."""


def _read(path: str | Path) -> str:
    try:
        text = Path(path).read_text()
    except OSError as e:
        log.warning("context part unreadable: %s (%s)", path, type(e).__name__)
        return ""
    return re.sub(r"\A\s*<!--.*?-->\s*", "", text, flags=re.S).strip()


def _cmd(args: list[str], timeout: float) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("context: %s failed (%s)", args[0], type(e).__name__)
        return ""
    if r.returncode != 0:
        log.warning("context: %s exit %d", args[0], r.returncode)
        return ""
    return r.stdout.strip()


def soul_parts() -> list[tuple[str, str]]:
    parts = []
    for target in ("engine", "engine-conduct"):
        p = _cmd(["walter-soul", "path", target], 10)
        if p:
            t = _read(p)
            if t:
                parts.append((target, t))
    return parts


def communication(instance_root: str | None) -> str:
    text = _read(HERE / "COMMUNICATION.md")
    if instance_root:
        extra = Path(instance_root) / "config" / "interfaces" / "voice.md"
        if extra.is_file():
            text += "\n\n" + _read(extra)
    return text


MEMORY_URL = "http://127.0.0.1:8890"
MEMORY_TIMEOUT_S = 4.0
_memory_token: list[str] = []


def memory_token() -> str:
    """The gateway credential, located by Walter Memory's own public client (never its folder by path); read once."""
    if not _memory_token:
        tok = ""
        path = _cmd(["walter-python", "-c", "from walter_memory import client; print(client.ENV_FILE)"], 10)
        try:
            for line in Path(path).read_text().splitlines() if path else []:
                if line.startswith("WALTER_MEMORY_GATEWAY_TOKEN="):
                    tok = line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
        _memory_token.append(tok)
    return _memory_token[0]


def memory(query: str, *, url: str = MEMORY_URL, timeout: float = MEMORY_TIMEOUT_S, token=memory_token) -> str:
    q = " ".join(query.split())[:400]
    tok = token() if q else ""
    if not tok:
        if q:
            log.warning("context: memory gateway credential not found")
        return ""
    req = urllib.request.Request(url + "/v1/context", method="POST",
                                 data=json.dumps({"query": q, "caller": "voice", "cloud_safe": True}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read() or b"{}")
    except Exception as e:  # noqa: BLE001 — memory is optional for the call, never blocking
        log.warning("context: memory gateway failed (%s)", type(e).__name__)
        return ""
    return str(out.get("text") or out.get("context") or "")[:12000]


QUESTIONS_MAX = 8
QUESTIONS_RULES = """## Ce que Walter cherche encore à comprendre de Monsieur
Questions nées de ses données, les plus importantes d'abord, recalculées à chaque appel (ce qu'il a déjà dit n'y est
plus). Ce n'est pas un questionnaire : seulement quand l'échange s'y prête — il a du temps, il parle de lui, ou il
propose de discuter — une seule à la fois, dans le fil de ce qu'il raconte, avec ses mots, et jamais pendant une
demande précise. S'il n'a pas envie, n'insiste pas. Ce qu'il répond est gardé avec l'appel et révise sa compréhension."""


def questions(*, url: str = MEMORY_URL, timeout: float = MEMORY_TIMEOUT_S, token=memory_token, n: int = QUESTIONS_MAX) -> list[str]:
    """08/12/2026 (Monsieur: « Utilise les questions … dans des conversations vocales naturelles », adaptive, no static
    questionnaire): the open questions about his life, read from Walter Memory's questions view (computed on read from
    what is understood now), the first few. Optional: the call never waits on it."""
    tok = token()
    if not tok:
        return []
    req = urllib.request.Request(url + "/v1/views/read", method="POST",
                                 data=json.dumps({"key": "questions", "depth": "state"}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read() or b"{}")
    except Exception as e:  # noqa: BLE001
        log.warning("context: questions unavailable (%s)", type(e).__name__)
        return []
    text = str(out.get("content") or out.get("text") or "")
    lines, inside = [], False
    for ln in text.splitlines():
        if ln.startswith("## "):
            inside = ln.startswith("## Questions ouvertes")
        elif inside and ln.startswith("- [") :
            lines.append(ln)
    return lines[:n]


async def build(engine, session_id: str, *, direction: str, reason: str, history_n: int, instance_root: str | None):
    history = []
    try:
        history = await engine.history(session_id, history_n)
    except Exception as e:  # noqa: BLE001
        log.warning("context: history unavailable (%s)", getattr(e, "code", type(e).__name__))
    recent = " ".join(h["text"] for h in history[-4:] if h["role"] == "user")
    query = reason or recent or "Monsieur m'appelle au téléphone"
    souls, comm, mem, qs = await asyncio.gather(asyncio.to_thread(soul_parts), asyncio.to_thread(communication, instance_root),
                                                asyncio.to_thread(memory, query), asyncio.to_thread(questions))
    blocks = [t for _, t in souls] + [comm, CALL_RULES]
    blocks.append("## Cet appel\n" + ("Monsieur t'appelle." if direction == "in" else
                                      f"C'est toi qui appelles Monsieur. Raison : {reason or 'non précisée'}."))
    if mem:
        blocks.append("## Mémoire (contexte préparé pour cet appel)\n" + mem)
    if qs and direction == "in":         # his call, his time: an outgoing call has its own reason
        blocks.append(QUESTIONS_RULES + "\n" + "\n".join(qs))
    return "\n\n".join(b for b in blocks if b), [{"role": h["role"], "text": h["text"][:2000]} for h in history]
