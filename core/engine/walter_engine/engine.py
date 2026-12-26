"""Walter Engine — the native runtime (2026-11-17, mission « Walter Native Engine »).

Walter owns its execution: no DSH/Cordis process, package or runtime component. One asyncio process runs every
conversation of the instance (owner sessions of every door, API delegations, sub-agents) as Agents over their
journals (`journal.py`); it reaches every other responsibility through that module's declared door (`walter.py`):

  a turn    = intake (Run Plane run, Context's plan + pack, skills) → window (walter-context) → model steps through
              walter-llm (the Router chooses and executes the model) → tools under Walter's policy → end (run closed,
              bus `turn.ended`, Context's living state told) → the next queued input;
  a step    = budget verdict (the effort Context stated) → steering and notices that arrived → one model call →
              its tool calls (read-only ones together, the others one at a time) → targeted reassessment when a
              trigger asks for it (§7: a failure, a sub-agent's answer, a job's end) — never a full preflight;
  durable   = a turn interrupted by a restart is closed `interrupted`, its calls in flight get an explicit « résultat
              inconnu », and (by default) the session resumes from its journal with a notice saying so: nothing that
              had an external effect is ever re-executed by the engine itself; background jobs that were running are
              reported `lost` with their idempotency contract.

The engine's job is execution and continuity; the plan (Context), the model (Router), the memory (Memory), the
skills (Skills) and the rules (Security's policy) stay where they are decided.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import re
import time
import uuid
from pathlib import Path

from . import config, identity, journal, raise_level
from .payload import Trace

# the system text's parts, shared ones first (`[native] system_order = "socle_first"`; "legacy" = the order of 17/11)
# lot 3a (2026-11-24): layout v2 adds the engine's operating rules and the owner's conduct after the Soul; layout v1
# (one walter-soul profile in `soul`) keeps the same relative order
# owner_rules (owner 2026-11-26): the universal consignes, shared by every session, at the end of the shared socle
# (after the documentation and the skills map, still inside the cached block). Placement bench 26/11, 30 points × 3:
# here (E) vs right after the conduct (B): quality and consignes equal (10/13/7 ties, broken 35/35), 0.37 s faster in
# median (faster in 23 of 30, p 0.005); report /root/reports/2026-11-26-bloc-stable-activation.md
SOCLE_FIRST = ("soul", "engine_rules", "conduct", "walter_doc", "skills_map", "mcp_instructions", "owner_rules",
               "communication", "environment", "journal_line")
WARM_WAIT_S = 20.0     # a sub-agent waits this long at most for the sibling that writes their shared context (lot 5)
SOCLE_SHARED = frozenset(SOCLE_FIRST[:7])     # the same for every session: the cached socle (`_system_content`)
# rules sections of a pack (walter_memory.context titles): the formats that carried the universal consignes, and the
# ones a pack has once they are in the socle (owner 2026-11-26)
PACK_RULES_UNIVERSAL = ("## Règles durables de Monsieur", "## Consignes de Monsieur à Walter applicables",
                        "## Consignes de Monsieur à Walter en vigueur")
PACK_RULES_RELATED = ("## Consignes de Monsieur à Walter liées à ce message", "## Préférences et énoncés durables de Monsieur")
PAST_RULES_NOTE = ("(Consignes de ce contexte antérieur retirées : celles en vigueur sont dans les instructions et dans le "
                   "contexte du message actuel.)")


def past_pack(text: str, at_ms: int | None, epoch_ms: int | None) -> str:
    """An old turn's message as the model sees it again once the universal consignes are in the socle (owner
    2026-11-26: « les anciens paquets conservés dans l'historique ne continuent pas à présenter des consignes devenues
    obsolètes »): the sections in the former formats (they held the universal consignes, now given once by the socle)
    always go; the related consignes and preferences go when the pack is older than the last change of the owner's
    consignes (one in force ended or changed portée). Deterministic: the same history gives the same text, so the
    provider cache breaks only when the format or the consignes change, never at each turn."""
    i, j = text.find("<walter-context>"), text.find("</walter-context>")
    if i < 0 or j < i:
        return text
    stale = epoch_ms is not None and at_ms is not None and at_ms < epoch_ms
    secs = re.split(r"\n(?=## )", text[i + len("<walter-context>"):j])
    kept = [s for s in secs if not s.lstrip().startswith(PACK_RULES_UNIVERSAL)
            and not (stale and s.lstrip().startswith(PACK_RULES_RELATED))]
    if len(kept) == len(secs):
        return text
    body = "\n".join(kept).rstrip() + "\n" + PAST_RULES_NOTE
    return text[:i] + "<walter-context>" + body + "\n" + text[j:]



def pack_stub(text: str, seq: int) -> str:
    """An earlier turn's prepared context once that turn is over (observation 2026-11-27: 18 k characters of old packs
    re-sent at every call of a later turn). The answer that used it stays in the history; what it held stays
    reachable (`context_recover(ref="pack:<seq>")`, and Memory itself). Deterministic: the same history gives the same
    text, so the provider cache keeps the prefix."""
    i, j = text.find("<walter-context>"), text.find("</walter-context>")
    if i < 0 or j < i:
        return text
    titles = []
    for line in text[i:j].splitlines():
        if line.startswith("## "):
            t = re.split(r" \(| —|:", line[3:], maxsplit=1)[0].strip()
            if t and t not in titles:
                titles.append(t)
    what = f" ({'; '.join(titles[:6])})" if titles else ""
    return (text[:i] + f"<walter-context>\n[Contexte préparé pour un message précédent{what}, retiré de l'historique "
            f"une fois ce tour fini : le contexte du message actuel est celui qui vaut ; l'original reste lisible avec "
            f"context_recover(ref=\"pack:{seq}\").]\n" + text[j:])


def socle_block(answer: dict, parts: dict) -> dict | None:
    """The stable block from Memory's answer (/v1/owner-rules) and the socle parts this turn sends: a consigne is left
    out only while every quote of its covered_by marks is in the named part (owner 2026-11-26: a marking never makes a
    consigne unreachable once the instruction that covered it changes or goes)."""
    items = answer.get("items") or []
    lines = [i["line"] for i in items if not (i.get("covered_by") and all(
        m.get("quote") and m["quote"] in (parts.get(m.get("part")) or "") for m in i["covered_by"]))]
    if not lines:
        return None
    text = f"## {answer.get('title') or 'Consignes universelles de Monsieur à Walter'}\n" + "\n".join(lines)
    return {"text": text, "sha": hashlib.sha256(text.encode()).hexdigest()[:16], "epoch": answer.get("epoch"),
            "left_out": len(items) - len(lines)}

def _epoch_ms(iso: str | None) -> int | None:
    from datetime import datetime
    try:
        return int(datetime.fromisoformat(iso).timestamp() * 1000) if iso else None
    except ValueError:
        return None
# lot 3b: the recipient's communication profile, the same for every session of that recipient — its own cache block
INTERFACES = config.ENGINE_ROOT.parent / "interfaces"
DOOR_PROFILE = {"web": "web", "telegram": "telegram"}   # voice / desktop: no door renders them yet (inactive)

DOC_FORMS = ("s1", "s2")
WEB_ROUTE, WEB_SERVICE = "gpt-web", "chatgpt"   # GPT web (owner 2026-11-29): Portal turns relayed verbatim to ChatGPT
# A model the owner picks himself in the Portal's menu (2026-12-16, « Opus 5.5 en high … c'est moi qui choisis »):
# Walter answers as usual (context, memory, tools), but the turn's model and effort are his, never Decision's tier.
# `model` = exactly that one; `poste` = the Router's own choice under a constraint (2026-12-24: « le meilleur modèle
# oblitéré choisi par le routeur »), so a better one is followed without touching the engine.
OWNER_PICKS = {"opus": {"model": "claude-opus-5-6", "effort": "high", "label": "Opus 5.6"},
               "obliterated": {"poste": "general?require=obliterated", "effort": "high", "label": "Obliterated"}}


def _gpt_css_store(folder: Path, css: str) -> str:
    """ChatGPT's stylesheet for the Portal's live view (2026-11-30): one file per content, with its gzip copy."""
    import gzip
    raw = css.encode()
    sha = hashlib.sha256(raw).hexdigest()[:32]
    path = folder / f"{sha}.css"
    if not path.is_file() or not (folder / f"{sha}.css.gz").is_file():
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        for p, data in ((path, raw), (folder / f"{sha}.css.gz", gzip.compress(raw, 6))):
            tmp = p.with_suffix(p.suffix + ".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as h:
                h.write(data)
            os.replace(tmp, p)
    return f"/gpt/css/{sha}.css"


def _doc_layer(form: str) -> str:
    """W.Alter's documentation part, from walter_platform's presentation (the files `module_guide` reads)."""
    try:
        from walter_platform import presentation
        return presentation.socle(form).strip()
    except Exception as exc:  # noqa: BLE001 - no documentation part: the MCP module layer is kept
        log.warning("documentation layer %s unavailable (%s): MCP module layer kept", form, exc)
        return ""


# lot 3e (2026-11-27), exposure "python": what replaces the walter_call note, and the head of the only tool
PYTHON_ONLY = ("This is your only tool: every capability (W.Alter's modules and the engine's own read, write, edit, "
               "bash, subagent, present, ask_user_question…) is called from here as `await tools.<name>(**args)`.")
PYTHON_ONLY_NOTE = ("## Using capabilities\n"
                    "Your only tool is `python`, the persistent kernel. Every capability is a function there, `await "
                    "tools.<name>(…)`; the map below gives the everyday ones with their signature (optional arguments "
                    "marked `?`), to call without a lookup, and names every other one under its module. `await "
                    "tools.describe(name)` gives a full contract (types, effects, returns); `await tools.search(\"need\")` "
                    "finds one by need, each row with its `call`. Finding, reading a contract and calling go in one "
                    "cell when that makes sense; independent calls run together with `asyncio.gather`. Calls follow the "
                    "same permissions and logs as direct calls. A skill (`skills_search`, `skill_read`) is know-how for "
                    "a procedure the contracts do not settle, not a step before using a capability.\n"
                    "Delegation: `await delegate(prompt)` runs a sub-agent and returns its answer; `await "
                    "delegate_all([...])` runs several at once; `h = await delegate(prompt, background=True)` starts one "
                    "and `await h` waits for its answer later, without polling. Give each sub-agent a distinct part, "
                    "do only the part you kept, then check and combine their answers: do not redo a delegated part.\n"
                    "Finish within the turn: await what you start (an image through `walter_run` takes a minute or two) "
                    "and leave work running in the background only when the owner asks for it.")
CAPABILITY_MAP_HEAD = "### Capability map (generated from the live registry)\n"


def _walter_call_note(instructions: str) -> str:
    """The MCP instructions' section on tools reachable through `walter_call` (its heading may be in any language)."""
    for part in re.split(r"\n(?=## )", instructions):
        if part.startswith("## ") and "walter_call(" in part:
            return part.strip()
    return ""     # the same for every session: the cached socle (`_system_content`)
COMMENT_LINE = re.compile(r"\A\s*<!--.*?-->\s*", re.S)
import httpx

from .dot import DOT_ROUTE, DotLink
from .jobs import Job, Jobs
from .llm import Answer, Client, LLMError
from .policy import Policy
from .tools import Exec, Registry, Result, as_result, capabilities, clip, elapsed_ms, parse_args
from .tools import agents as agent_tools
from .tools import builtin
from .tools.mcp import PREFIX as MCP_PREFIX, McpClient
from .tools.python import PythonHost
from .walter import Doors

log = logging.getLogger("walter_engine")

HEADER = ("Mémoire W.Alter (injectée automatiquement pour ce message ; souvenirs datés : réponds à partir d'eux en citant "
          "la date, le plus récent l'emporte ; si l'état réel compte et que tu as les outils, vérifie-le ; approfondir "
          "avec memory_search / person_lookup) :")
DEGRADED = ("Contexte dégradé : la préparation du contexte n'a pas répondu, l'intention de ce message n'a pas pu être "
            "évaluée. Ce qui suit est une sélection mémoire par défaut : vérifie avec les outils mémoire si la demande en dépend.")
NOTICE = ("Budget de ce tour atteint (Walter) : conclus maintenant avec ce que tu as déjà, sans nouvel appel "
          "d'outil ; dis clairement ce qui reste à faire.")
UNKNOWN = "[résultat inconnu : le moteur a redémarré pendant cet appel ; vérifier l'état réel avant de le refaire]"
MACHINE_PROMPTS = ("<task-notification", "[SYSTEM NOTIFICATION", "Another Claude session sent a message",
                   "<cross-session-message", "<side-sessions-event>", "<ci-monitor-event>", "[Subagent hand-back]",
                   "<system-reminder", "[ASYNC DELEGATION", "[CONTEXT COMPACTION", "[System:", "[SYSTEM:")
REQUEST_KINDS = ("user", "mission")          # a message that is a request (intake + plan); others are notices
RANK = ["L0", "L1", "L2", "L3", "L4"]
SECRET_ENV = ("WALTER_LLM_TOKEN", "WALTER_MEMORY_GATEWAY_TOKEN", "WALTER_ENGINE_API_TOKEN")
OUTPUT_RESERVE = 32_000
NESTED_KEPT = 200_000      # characters of a tool result called from Python kept in the journal (06/12: was 20 000;
                           # it never enters the model's context, it is what context_recover gives back)
IMAGE_TURNS = 1                              # images are sent to the model for the turn that attached them


def checkpoint_text(step: int, level: str | None) -> str:
    return (f"Point d'étape (Walter) : ce tour a déjà pris {step} étapes pour une demande dont l'effort a été évalué {level}. "
            "Si le résultat demandé est atteignable avec ce que tu as, conclus maintenant. Sinon dis en une phrase ce qui manque "
            "et continue uniquement là-dessus, sans retenter à l'identique une opération qui a déjà échoué.")


UPLOADED = re.compile(
    r"^\[(?:Fichier joint par Monsieur dans le Portal|Capture annotée du navigateur du Portal[^\]]*?), enregistrée? ici : (/[^\]\s]+)\][ \t]*\n*",
    re.M,
)


def split_uploads(text: str, root: Path | tuple[Path, ...]) -> tuple[str, list[Path]]:
    """The owner's own words and the files he added to the message (2026-12-02): the composer names each one on a line
    of its own. Only files of the allowed folder(s) `root` count; any other path stays in the text, unread."""
    roots = tuple(r.resolve() for r in ((root,) if isinstance(root, Path) else root))
    files: list[Path] = []

    def take(m: re.Match) -> str:
        p = Path(m.group(1))
        with contextlib.suppress(OSError):
            rp = p.resolve(strict=True)
            if any(rp.is_relative_to(r) for r in roots):
                files.append(p)
                return ""
        return m.group(0)
    out = UPLOADED.sub(take, text)
    return (out.strip() if files else text), files


def machine_prompt(text: str) -> bool:
    head = (text or "").lstrip()[:400]
    return any(m in head for m in MACHINE_PROMPTS)


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def at_least(effort: str | None, pinned: str | None) -> str | None:
    if not pinned or (effort in RANK and RANK.index(effort) >= RANK.index(pinned)):
        return effort
    return pinned


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(f".{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default



def _no_credentials(text):
    """API keys, private keys and the owner's vault values never reach a model through a tool result — a raw database
    read in Python included (owner, 05/12/2026: « le masquage doit intervenir avant la transmission au modèle »). Memory's
    own readers already mask the wider set (codes, passwords in a sentence); this is the precise net under every tool."""
    if not isinstance(text, str) or not text:
        return text
    try:
        from walter_memory.privacy import scrub_credentials
        return scrub_credentials(text)
    except Exception:  # noqa: BLE001 — Memory's library unreachable: keys by pattern only
        import re as _re
        return _re.sub(r"\b(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16})\b", "«secret:api_key»", text)

class Agent:
    """One conversation the engine runs (an owner session of any door, an API delegation, a sub-agent)."""

    def __init__(self, engine: "Engine", session: journal.Session):
        h = session.header
        self.engine = engine
        self.session = session
        self.sid = session.id
        self.key = h.get("walter_key") or config.KEY_PREFIX + self.sid
        self.cwd = h.get("cwd") or str(engine.s.workspace)
        self.depth = int(h.get("depth") or 0)
        self.parent_sid = h.get("parent")
        self.root_sid = h.get("root") or (self.sid if not self.parent_sid else self.parent_sid)
        self.description = h.get("description")
        self.model = h.get("model")
        self.effort = h.get("effort")
        self.asked_level = h.get("asked_level")  # sub-agent: the tier its parent asked for (lot 5, 23/12/2026)
        self.pick: dict | None = None             # OWNER_PICKS entry of the running turn (Portal menu, 2026-12-16)
        # what the door that opened it says (Engine API binding; set again at every load by the API)
        self.meta: dict = {"door": h.get("door") or "web", "principal": h.get("principal") or {"kind": "owner", "id": "owner"},
                           "unattended": bool(h.get("unattended")), "parent_run_id": None, "model": None, "level": None,
                           "interface": None, "engine_session": None}
        # runtime
        self.task: asyncio.Task | None = None
        self.inbox: list[dict] = []
        self.steers: list[dict] = []
        self.cancel = asyncio.Event()
        self.run_id: str | None = None
        self.run_key: str | None = None
        # the work the run belongs to (22/12/2026, Router lot 1): the owner's turn, for itself, its wake turns and its
        # sub-agents; `amends` = the earlier work this turn redoes or corrects; `spawned` = sub-agents of the turn
        self.work: str | None = None
        self.amends: dict = {}
        self.spawned = 0
        self.plan: dict | None = None
        self.last: dict | None = None            # {run_id, channel, plan} of the last request turn (wake turns inherit)
        self.conclude_ms: float | None = None    # a delegation's own budget: told to conclude before the API cancels it
        self.images: list[dict] = []
        self.live: set = set()                   # callables(event) for events that are not journaled (deltas, notices)
        self._sys: tuple[tuple, str] | None = None  # ((day, sources signature), system prompt)
        self._sys_sig: tuple | None = None        # signature of the instruction files, taken at each turn start
        self._sys_parts: list[tuple[str, str]] = []   # the same, part by part (payload trace)
        self._skills0: str | None = None
        self._doc: str = ""                       # lot 3c: W.Alter's documentation part (D1), read at each turn start
        self._rules: dict | None = None            # owner 2026-11-26: this turn's stable block {text, sha, epoch}, memory only
        self.turn_no: int | None = None
        self.step_no: int | None = None
        self.title_asked = bool(session.title())
        self.seen_requests: set | None = None
        self.pending_trigger: dict | None = None   # §7: what changed during execution, for a targeted reassessment
        self.fails: dict[str, int] = {}            # failures per tool in the running turn
        self.rise: dict = raise_level.fresh()      # the running turn's tier: where it started, how often it rose (lot 4)
        self.joined: list[asyncio.Future] = []     # waits of inputs that joined the running turn (steers)
        self.records: list[dict] = []              # spoken exchanges of a call waiting for the running turn's end
        self.origin_request: str | None = None      # 2026-12-01: the owner request the running turn serves (wake turns
                                                   # inherit their job's), so a late result answers it natively

    # ── who ──
    @property
    def busy(self) -> bool:
        return self.task is not None and not self.task.done()

    @property
    def door(self) -> str:
        return self.root().meta.get("door") or "web"

    @property
    def principal(self) -> dict:
        return self.root().meta.get("principal") or {"kind": "owner", "id": "owner"}

    @property
    def policy_door(self) -> str:
        """The door the policy judges under: a test account's conversation is judged under the `test` interface
        whatever door it came through (17/11: `e2e` on Telegram had the owner's preset, act_as_owner included)."""
        return "test" if (self.principal or {}).get("kind") == "test" else self.door

    @property
    def unattended(self) -> bool:
        return bool(self.meta.get("unattended") or self.root().meta.get("unattended"))

    def root(self) -> "Agent":
        a, n = self, 0
        while a.parent_sid and n < 16:
            p = self.engine.agents.get(a.parent_sid) or self.engine.load(a.parent_sid)
            if p is None:
                break
            a, n = p, n + 1
        return a

    def parent(self) -> "Agent | None":
        return self.engine.agents.get(self.parent_sid) if self.parent_sid else None

    def channel(self) -> str:
        if os.environ.get("WALTER_RUN_CHANNEL"):
            return os.environ["WALTER_RUN_CHANNEL"]
        if self.parent_sid:
            return "machine"
        ch = identity.channel_of(self.meta.get("principal"))
        return ch

    def attach_image(self, path: str, mime: str) -> None:
        self.images.append({"path": path, "mime": mime})

    def notify(self, event: dict) -> None:
        for fn in list(self.live):
            try:
                fn(event)
            except Exception:  # noqa: BLE001
                pass

    def requested(self) -> dict | None:
        if self.pick:                          # the model the owner picked for this turn: exactly that one (gateway)
            return {"model": self.pick["model"]} if self.pick.get("model") else None
        m, lv = self.meta.get("model"), self.meta.get("level")
        req = {}
        if isinstance(m, dict) and m.get("id"):
            req["model"] = m["id"]
            if m.get("provider"):
                req["provider"] = m["provider"]
        if isinstance(lv, str) and re.fullmatch(r"L[1-3]", lv):
            req["pinned_level"] = lv
        return req or None


class Engine:
    def __init__(self, settings: config.Settings):
        self.s = settings
        self.s.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.store = journal.Store(settings.sessions_dir)
        self.registry = Registry()
        self.jobs = Jobs(settings.state / "jobs", on_settled=self._job_settled)
        self.jobs.origin_of = self._origin_request
        self.doors = Doors(settings)
        self.llm = Client(settings)
        self.policy = Policy(settings, self.doors)
        self.mcp = McpClient(settings, self.registry)
        self.python = PythonHost(self, settings)
        self.agents: dict[str, Agent] = {}
        self._machine_intake = asyncio.Lock()
        self._warming: dict[tuple[str, str], asyncio.Event] = {}   # sub-agents writing their shared context (_sibling_cache)
        self.approvals: dict[str, dict] = {}
        self.approval_listeners: set = set()     # callables(sid, event): API SSE for approval notices
        self.ratio = 1 / 3.5                      # tokens per character, calibrated by the provider's usage
        self.deliverables = _read_json(settings.state / "deliverables.json", {})
        self.active_file = settings.state / "active.json"
        self.runs_file = settings.state / "open-runs.json"
        self.obs_dir = settings.state / "intake"
        self.trace = Trace(settings.state / "payload")   # lot 0 (2026-11-23): what each model call sent, part by part
        self.started_at = time.time()
        self._mcp_task: asyncio.Task | None = None
        self.stopping = False
        self.dot = DotLink(self)                  # Dot in the Portal (2026-12-14): one conversation mirrors his Dot room
        self.binder = None                        # callable(agent): the doors' word on a session (Engine API bindings)
        self.level_pinner = None                  # callable(agent, level|None): keeps a tier the owner asked for (12/10)

    # ── lifecycle ──
    async def start(self) -> None:
        builtin.register(self.registry)
        agent_tools.register(self.registry)
        self.registry.add(self.python.tool())
        self._mcp_task = asyncio.get_running_loop().create_task(self._mcp_up())
        await self._recover()
        asyncio.get_running_loop().create_task(self._entity_prune())
        self.dot.start()                          # Dot's room read once a minute (Dot tab, 2026-12-16)

    async def _mcp_up(self) -> None:
        delay = 2.0
        while not self.stopping:
            try:
                await self.mcp.start()
                return
            except Exception as e:  # noqa: BLE001 — Walter tools come back when the server does
                log.warning("walter MCP unavailable (%s); retrying in %.0f s", e, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)

    async def stop(self) -> None:
        self.stopping = True
        for a in list(self.agents.values()):
            if a.busy:
                a.cancel.set()
        await self.jobs.shutdown()
        busy = [a.task for a in self.agents.values() if a.busy]
        if busy:
            await asyncio.wait(busy, timeout=10)
        for t in busy:
            if not t.done():
                t.cancel()
        await self.python.stop_all("engine stopping")
        await self.mcp.close()
        for p in self.approvals.values():
            if not p["future"].done():
                p["future"].set_result("cancelled")
        for a in self.agents.values():
            a.session.close()
        await self.doors.close()
        await self.llm.close()

    # ── sessions ──
    def load(self, sid: str) -> Agent | None:
        a = self.agents.get(sid)
        if a is not None:
            return a
        try:
            session = self.store.get(sid)
        except (KeyError, ValueError):
            return None
        a = Agent(self, session)
        for e in session.events:
            if e["type"] == "session/model":
                a.model = e["data"].get("model") or None
        self.agents[sid] = a
        if self.binder is not None:
            self.binder(a)
        return a

    def _served(self, a: Agent, turn: int) -> dict:
        """What served the turn (2026-12-10, shown under the reply on hover): its tier and how it was set, the model
        of its last call and that call's effort."""
        out, plan = {}, a.plan or {}
        if a.pick:                             # his own pick: its name in the tier's place (« Opus 5.6 », effort high)
            out.update(level=a.pick["label"], tier_by="chosen")
        elif plan.get("model_level"):
            out["level"] = plan["model_level"]
        if plan.get("tier_by") and not a.pick:
            out["tier_by"] = "raised" if plan.get("raised") else plan["tier_by"]
        for e in reversed(a.session.events):
            d = e["data"]
            if e["type"] == "turn/start" and d.get("turn") == turn:
                break
            if e["type"] == "assistant/message" and d.get("turn") == turn and (d.get("route") or d.get("model")):
                out["model"] = d.get("route") or d.get("model")
                if d.get("reasoning_effort"):
                    out["effort"] = d["reasoning_effort"]
                if not out.get("level") and "/" in str(d.get("poste") or ""):
                    out["level"] = d["poste"].rsplit("/", 1)[1]
                break
        return out

    def pin_level(self, a: Agent, level: str | None, by: str = "owner") -> None:
        """The tier the owner asked for this conversation (None = back to the decision's): kept by the Engine API's
        binding (it survives restarts), else on the agent alone."""
        if level not in (None, "L1", "L2", "L3") or a.meta.get("level") == level:
            return
        if self.level_pinner is not None:
            self.level_pinner(a, level)
        else:
            a.meta["level"] = level
        self._observe({"kind": "level_pin", "session": a.key, "level": level, "by": by})

    def set_model(self, a: Agent, model: str | None) -> None:
        a.model = model or None
        a.session.append("session/model", {"model": a.model})

    def create(self, *, cwd: str | None = None, door: str = "web", principal: dict | None = None, depth: int = 0,
               parent: str | None = None, root: str | None = None, extra: dict | None = None) -> Agent:
        sid = journal.new_id()
        extra = {"walter_key": config.KEY_PREFIX + sid, "principal": principal, **({"root": root} if root else {}),
                 **(extra or {})}
        session = self.store.create(cwd=cwd or str(self.s.workspace), depth=depth, parent=parent, door=door,
                                    origin=(principal or {}).get("kind", "owner"), sid=sid, extra=extra)
        a = Agent(self, session)
        a.meta["door"], a.meta["principal"] = door, principal or a.meta["principal"]
        self.agents[sid] = a
        if self.binder is not None:
            self.binder(a)
        return a

    def spawn_child(self, parent: Agent, *, description: str, model: str | None, effort: str | None,
                    level: str | None = None) -> Agent:
        """`level` = the tier its parent asked for (lot 5); kept apart from `level`, a tier pinned by Monsieur."""
        parent.spawned += 1
        return self.create(cwd=parent.cwd, door=parent.door, principal=parent.principal, depth=parent.depth + 1,
                           parent=parent.sid, root=parent.root().sid,
                           extra={"description": description, "model": model, "effort": effort,
                                  "unattended": parent.unattended, "parent_key": parent.key,
                                  **({"asked_level": level} if level else {})})

    # ── inputs ──
    def _requests_seen(self, a: Agent) -> set:
        if a.seen_requests is None:
            a.seen_requests = {e["data"].get("source", {}).get("rpcId") for e in a.session.events
                               if e["type"] == "user/message" and (e["data"].get("source") or {}).get("rpcId")}
            a.seen_requests |= {e["data"].get("request_id") for e in a.session.events
                                if e["type"] == "turn/start" and e["data"].get("trigger") == "record"}
        return a.seen_requests

    def submit(self, a: Agent, text: str, *, request_id: str | None = None, mode: str = "queue",
               source: dict | None = None, future: asyncio.Future | None = None) -> dict:
        """An input for the session: a new turn (idle), the next turn (queue), or the running turn's next step (steer).
        One request id is one input, always (a door redelivering it gets `replayed`)."""
        if request_id:
            seen = self._requests_seen(a)
            if request_id in seen or any(i.get("request_id") == request_id for i in a.inbox + a.steers):
                return {"replayed": True}
            seen.add(request_id)
        item = {"text": text, "request_id": request_id, "source": source or {"kind": "user"}, "future": future,
                "at": journal.now_ms()}
        if mode == "steer" and a.busy:
            a.steers.append(item)
        else:
            a.inbox.append(item)
            self._ensure(a)
        return {"replayed": False, "queued": a.busy and mode != "steer"}

    def record(self, a: Agent, lines: list[dict], *, key: str, via: str, model: str | None = None) -> dict:
        """Exchanges already spoken through a door (a call, 2026-11-29): journaled as a recorded turn — the owner's
        words as user messages, Walter's as assistant messages, both marked `via` — so the conversation, Memory and the
        next turns see what was said by voice. No model is called. While a turn runs they wait for its end (a turn's
        window never changes under it); one key is one record, a door redelivering it gets `replayed`."""
        seen = self._requests_seen(a)
        if key in seen or any(r["key"] == key for r in a.records):
            return {"replayed": True}
        seen.add(key)
        item = {"key": key, "lines": lines, "via": via, "model": model}
        if a.busy:
            a.records.append(item)
            return {"replayed": False, "deferred": True}
        self._write_record(a, item)
        return {"replayed": False, "deferred": False}

    def _write_record(self, a: Agent, item: dict) -> None:
        s, via = a.session, item["via"]
        turn = s.turns() + 1
        s.append("turn/start", {"turn": turn, "request_id": item["key"], "trigger": "record", "via": via})
        for ln in item["lines"]:
            if ln["role"] == "user":
                s.append("user/message", {"text": ln["text"], "turn": turn,
                                          "source": {"kind": "user", "via": via, **({"at": ln["at"]} if ln.get("at") else {})}})
            else:
                s.append("assistant/message", {"text": ln["text"], "turn": turn, "step": 0, "via": via,
                                               **({"model": item["model"]} if item.get("model") else {})})
        s.append("turn/end", {"turn": turn, "status": "ok", "reason": {"kind": "completed"}, "ms": 0, "recorded": True},
                 sync=True)

    def steer(self, a: Agent, text: str, *, source: dict | None = None) -> None:
        self.submit(a, text, mode="steer", source=source or {"kind": "user"})

    def _origin_request(self, sid: str) -> str | None:
        a = self.agents.get(sid)
        while a is not None and not a.origin_request and a.parent_sid:   # a sub-agent's job serves its root's request
            a = self.agents.get(a.parent_sid)
        return a.origin_request if a is not None else None

    def notice(self, a: Agent, text: str, kind: str, origin: str | None = None) -> None:
        """A runtime notice (a job or a sub-agent settled, the engine restarted): read at the running turn's next step,
        or a wake-up turn of its own when the session is idle. `origin`: the owner request the notice's work served."""
        item = {"text": text, "request_id": None, "source": {"kind": kind, **({"origin": origin} if origin else {})},
                "future": None, "at": journal.now_ms()}
        if a.busy:
            a.steers.append(item)
        else:
            a.inbox.append(item)
            self._ensure(a)

    def consume_notice(self, a: Agent, job_id: str) -> None:
        """A settled job's answer was just read (job_output, `await h` in Python): its wake-up notice, still queued, is
        dropped so the result does not enter the context a second time."""
        tag = f"({job_id})"
        for q in (a.steers, a.inbox):
            for it in [x for x in q if (x.get("source") or {}).get("kind") in ("subagent-settled", "tool-jobs")
                       and tag in (x.get("text") or "")]:
                q.remove(it)

    def interrupt(self, a: Agent, reason: str = "") -> bool:
        if not a.busy:
            return False
        a.cancel.set()
        for c in [x for x in self.agents.values() if x.parent_sid == a.sid and x.busy]:
            for j in self.jobs.jobs.values():     # stopped with it: its end must not wake the turn just stopped
                if j.owner == a.sid and j.status == "running" and (j.meta or {}).get("agent_id") == c.sid:
                    j.wake = False
            self.interrupt(c, "parent interrupted")
        return True

    async def run_child(self, child: Agent, prompt: str, cancel: asyncio.Event | None = None) -> dict:
        boss = child.parent()
        if boss is not None:
            child.work = boss.work or boss.run_id
        fut = asyncio.get_running_loop().create_future()
        self.submit(child, prompt, request_id=f"mission-{uuid.uuid4().hex[:12]}", source={"kind": "mission"}, future=fut)
        await self.state_event(child.parent() or child, "subagent.started",
                               {"subagent_id": child.sid, "goal": (child.description or prompt)[:300]})
        if cancel is None:
            res = await fut
        else:
            stop = asyncio.ensure_future(cancel.wait())
            try:
                done, _ = await asyncio.wait({fut, stop}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                stop.cancel()
            if fut not in done:
                self.interrupt(child, "parent interrupted")
                res = await fut
            else:
                res = fut.result()
        parent = child.parent()
        if parent is not None:
            await self.state_event(parent, "subagent.reply", {"subagent_id": child.sid, "ok": res["status"] == "ok",
                                                              "text": (res["text"] or "")[:1500]})
            if res["status"] != "ok" and not parent.pending_trigger:
                parent.pending_trigger = {"kind": "failure", "where": f"sous-agent {child.description or child.sid}",
                                          "error": str(res.get("reason") or res["status"])}
        return res

    def _ensure(self, a: Agent) -> None:
        if self.stopping or a.busy:
            return
        a.task = asyncio.get_running_loop().create_task(self._drive(a), name=f"agent:{a.sid}")

    async def _drive(self, a: Agent) -> None:
        while (a.inbox or a.records) and not self.stopping:
            while a.records:                  # spoken while the last turn ran: journaled before the next one starts
                self._write_record(a, a.records.pop(0))
            if not a.inbox:
                continue
            items, a.inbox = a.inbox, []
            try:
                await self._turn(a, items)
            except Exception as e:  # noqa: BLE001 — a defect of one turn never stops the session
                log.exception("turn of %s failed: %s", a.sid, e)
                for it in items:
                    if it.get("future") and not it["future"].done():
                        it["future"].set_result({"status": "error", "reason": "engine_error", "text": "", "tools": []})
            if a.steers:                      # arrived after the last step: they start the next turn
                a.inbox.extend(a.steers)
                a.steers = []
        self._evict_idle_sessions(keep_sid=a.sid)

    def _evict_idle_sessions(self, *, keep_sid: str | None = None, max_loaded: int = 64) -> int:
        """Keep active/subscribed sessions warm and evict oldest idle journals + agents to bound RAM/FDs."""
        if len(self.store.sessions) <= max_loaded and len(self.agents) <= max_loaded:
            return 0
        keep: set[str] = set()
        if keep_sid:
            keep.add(keep_sid)
        for p in self.approvals.values():
            if p.get("sid"):
                keep.add(p["sid"])
        for j in getattr(self.jobs, "_jobs", {}).values():
            if getattr(j, "sid", None) and not getattr(j, "settled", True):
                keep.add(j.sid)
        for sid, ag in list(self.agents.items()):
            if ag.busy or ag.inbox or ag.steers or ag.records or ag.live or ag.joined or sid in keep:
                keep.add(sid)
                if ag.parent_sid:
                    keep.add(ag.parent_sid)
                if ag.root_sid:
                    keep.add(ag.root_sid)
        dropped = self.store.evict_idle(keep=keep, max_loaded=max_loaded)
        if dropped:
            for sid in list(self.agents):
                if sid not in self.store.sessions and sid not in keep:
                    self.agents.pop(sid, None)
        return dropped

    # ── a turn ──
    async def _turn(self, a: Agent, items: list[dict], *, trigger: str | None = None) -> None:
        s = a.session
        turn = s.turns() + 1
        requests = [i for i in items if (i["source"] or {}).get("kind") in REQUEST_KINDS]
        trigger = trigger or ("request" if requests else "wake:" + ",".join(sorted({i["source"]["kind"] for i in items})))
        a.cancel = asyncio.Event()
        a.turn_no, a.step_no = turn, 0
        a.fails, a.joined, a.rise = {}, [], raise_level.fresh()
        # lot 3a: an edited Soul, conduct or operating rule reaches an open session at its next turn (one cache write),
        # never in the middle of a turn — and so does a changed universal consigne (owner 2026-11-26)
        await self._owner_rules(a)
        a._sys_sig = self._sys_sources_sig(a)
        kinds = sorted({(i["source"] or {}).get("kind") for i in items})
        a.pending_trigger = None if requests else (
            {"kind": "interrupted", "reason": "engine_restart"} if "engine-restart" in kinds else
            {"kind": "info.arrived", "text": "\n".join(i["text"] for i in items)[:600]} if "subagent-settled" in kinds else None)
        tier0 = asyncio.ensure_future(self._skills_tier0(a)) if a._skills0 is None else None
        self._active(a.sid, True)
        t0 = time.monotonic()
        first = next((i["request_id"] for i in requests if i["request_id"]), None)
        origin = None if requests else next(((i["source"] or {}).get("origin") for i in items
                                             if (i["source"] or {}).get("origin")), None)
        a.origin_request = first or origin
        s.append("turn/start", {"turn": turn, "request_id": first, "trigger": trigger,
                                **({"origin": origin} if origin else {})}, sync=True)
        for it in items:
            src = {k: v for k, v in (it["source"] or {}).items() if v is not None}
            if it.get("request_id"):
                src["rpcId"] = it["request_id"]
            s.append("user/message", {"text": it["text"], "turn": turn, "source": src})
        stats = {"steps": 0, "tool_calls": 0, "tool_errors": 0}
        a.amends, a.spawned = {}, 0
        status, reason, error = "ok", {"kind": "completed"}, None
        text = "\n\n".join(i["text"] for i in requests) if requests else ""
        web = bool(requests) and not a.parent_sid and all((i["source"] or {}).get("route") == WEB_ROUTE for i in requests)
        dot = bool(requests) and not a.parent_sid and all((i["source"] or {}).get("route") == DOT_ROUTE for i in requests)
        picked = {(i["source"] or {}).get("route") for i in requests}
        a.pick = OWNER_PICKS.get(next(iter(picked))) if requests and not a.parent_sid and len(picked) == 1 else None
        try:
            if dot:                            # Dot (owner 2026-12-14): his words to his Dot room, nothing else (dot.py)
                if a.channel() == "owner":
                    asyncio.get_running_loop().create_task(self.state_event(a, "message.owner", {"text": text[:4000]}))
                if not a.title_asked and a.depth == 0:
                    a.title_asked = True
                    a.session.append("session/title", {"title": "Dot"})
                words, files = split_uploads(text, (self.s.state / "web" / "uploads", self.s.state / "web" / "annotations"))
                status, reason, error = await self.dot.turn(a, turn, words, files)
            elif web:                          # GPT web (owner 2026-11-29): his words to ChatGPT, nothing else
                if a.channel() == "owner":
                    asyncio.get_running_loop().create_task(self.state_event(a, "message.owner", {"text": text[:4000]}))
                if not a.title_asked and a.depth == 0:
                    a.title_asked = True       # no model call for the title: the message goes to ChatGPT only
                    words = " ".join(split_uploads(text, (self.s.state / "web" / "uploads", self.s.state / "web" / "annotations"))[0].split()[:7])
                    a.session.append("session/title", {"title": words[:60] + ("…" if len(words) > 60 else "")})
                status, reason, error = await self._web_turn(a, turn, text, requests)
            else:
                if requests:
                    reference = next(((i["source"] or {}).get("reply_to") for i in requests
                                      if (i["source"] or {}).get("reply_to")), None)
                    before = a.work
                    run_id, plan, pack = await self._intake(a, turn, text, requests[0].get("request_id"), reference)
                    if not a.parent_sid:
                        a.work = run_id
                        again = any((i["source"] or {}).get("regenerated") for i in requests)
                        if before and before != run_id and (again or (plan or {}).get("act") == "correct"):
                            a.amends = {"redoes" if again else "corrects": before}
                else:
                    notice = "\n".join(i["text"] for i in items)
                    run_id, plan = await self._wake(a, turn, notice, sorted({i["source"]["kind"] for i in items}))
                    a.work = a.work or run_id
                    pack = ""
                a.run_id, a.plan = run_id, plan
                if tier0 is not None:
                    await tier0
                if requests:
                    await self._window(a, plan)
                if pack:
                    src = {"kind": "walter-intake", **{k: plan[k] for k in ("thread", "act", "level") if plan and plan.get(k)},
                           **({"degraded": True} if plan and plan.get("degraded") else {}),
                           # 2026-12-10: the turn's decisions, kept with it (Portal « Décisions », next short reply's tier)
                           **{k: plan[k] for k in ("model_level", "effort", "tier_by", "tier_judged", "tier_asked", "pinned",
                                                   "fast_path", "decision_model", "decision_ms") if plan and plan.get(k)}}
                    s.append("user/message", {"text": pack, "turn": turn, "source": src})
                if requests and not a.parent_sid and a.channel() == "owner":
                    asyncio.get_running_loop().create_task(self.state_event(a, "message.owner", {"text": text[:4000]}))
                if not a.title_asked and requests and a.depth == 0:
                    a.title_asked = True
                    asyncio.get_running_loop().create_task(self._title(a, text))
                status, reason = await self._steps(a, turn, plan, stats, t0)
        except asyncio.CancelledError:
            status, reason = "cancelled", {"kind": "aborted"}
            if self.stopping:
                raise
        except Exception as e:  # noqa: BLE001
            log.exception("turn %s/%s: %s", a.sid, turn, e)
            status, reason = "error", {"kind": "error", "error": {"code": type(e).__name__}}
            error = {"kind": type(e).__name__, "message": str(e)[:500]}
        finally:
            if not (self.stopping and status == "cancelled"):
                s.append("turn/end", {"turn": turn, "status": status, "reason": reason, "ms": int((time.monotonic() - t0) * 1000),
                                      **self._served(a, turn)}, sync=True)
                self._active(a.sid, False)
            a.pick = None
        final = self._turn_text(a, turn)
        tools = [e["data"].get("name") for e in s.events if e["type"] == "tool/call" and e["data"].get("turn") == turn
                 and not e["data"].get("nested")]
        res = {"status": status, "reason": reason.get("kind") if status != "ok" else None, "text": final, "tools": tools,
               **({"error": (reason.get("error") or {}).get("code")} if reason.get("error") else {})}
        for fut in [it.get("future") for it in items] + a.joined:
            if fut is not None and not fut.done():
                fut.set_result(res)
        a.joined = []
        if reason.get("why") == "budget" and not error:
            error = {"kind": "budget", "message": "the turn reached its ceiling and was stopped"}
        if status == "error" and reason.get("error") and not error:
            error = {"kind": str(reason["error"].get("code") or "error"), "message": str(reason["error"].get("status") or "")}
        if self.stopping and status == "cancelled":
            # cut by the engine stopping, not by the owner: the run stays open in the runs file with what its
            # continuation needs; the next process closes it `interrupted` (engine_restart: its objective is
            # suspended, never left « open » nor closed « cancelled ») and resumes the turn as its child (_recover)
            self._track_run(a, a.run_id, turn, carry=a.last)
            a.run_id = None
        else:
            await self._end_run(a, turn, status, stats, error)
        if status == "cancelled":
            await self.state_event(a, "interrupted", {"reason": "owner" if not self.stopping else "engine_stop"})

    async def _web_turn(self, a: Agent, turn: int, text: str, requests: list[dict]) -> tuple[str, dict, dict | None]:
        """GPT web (owner 2026-11-29): the owner's words go to ChatGPT exactly as written, through walter-llm's web
        door (Browse drives chatgpt.com in the pre-loaded tab; the model is the rule's, « GPT-6.2 high »). No intake,
        no memory context, no tools, no run. One Portal conversation = one ChatGPT conversation. The reply comes back as
        Markdown; its images become files of the turn, shown in place."""
        rid = next((i["request_id"] for i in requests if i.get("request_id")), None) or uuid.uuid4().hex
        conv = "walter-" + str(a.root().meta.get("engine_session") or a.sid)
        words, files = split_uploads(text, (self.s.state / "web" / "uploads", self.s.state / "web" / "annotations"))     # his files travel as files, never as paths
        body = {"service": WEB_SERVICE, "message": words, "conversation": conv[:200], "request_id": f"walter-{rid}"[:200]}
        if files:
            body["files"] = await asyncio.to_thread(
                lambda: [{"name": p.name, "data": base64.b64encode(p.read_bytes()).decode()} for p in files])
        past = self._web_unseen(a)
        if past:                  # a fork (owner 2026-12-10): ChatGPT receives the whole conversation with this message
            body["message"] = ("Je reprends ici une conversation commencée ailleurs : elle est entière dans le fichier "
                               "joint « conversation.md ». Lis-la et continue à partir de là.\n\n" + words)
            body["files"] = [{"name": "conversation.md", "data": base64.b64encode(past.encode()).decode()},
                             *(body.get("files") or [])]

        view: dict = {"urls": {}, "css": None}

        async def converse() -> tuple[int, dict]:
            # streamed (owner 2026-11-29, « l'expérience de réponse continue »): the reply shows while ChatGPT writes
            # it (live event, never journaled); the final message replaces it. A gateway without stream answers JSON.
            async with self.llm.http.stream(
                    "POST", f"{config.LLM_URL}/v1/web/converse", json={**body, "stream": True},
                    headers={"Authorization": f"Bearer {self.llm.token()}"},
                    timeout=httpx.Timeout(660.0, connect=5.0)) as r:
                kind = r.headers.get("content-type", "")
                if not kind.startswith("application/x-ndjson"):
                    raw = await r.aread()
                    return r.status_code, (json.loads(raw) if kind.startswith("application/json") else {})
                async for line in r.aiter_lines():
                    try:
                        m = json.loads(line) if line.strip() else None
                    except ValueError:
                        m = None
                    if not isinstance(m, dict):
                        continue
                    if isinstance(m.get("live"), dict):
                        lv = m["live"]
                        ev = {"type": "message.live", "text": str(lv.get("md") or ""),
                              "progress": lv.get("progress"), "via": WEB_ROUTE}
                        if isinstance(lv.get("html"), str) and lv["html"]:
                            with contextlib.suppress(Exception):    # the Markdown stays when the view fails
                                ev.update(await self._web_live(a, rid, lv, view))
                        a.notify(ev)
                    elif "done" in m:
                        return int(m["done"]), (m.get("result") if isinstance(m.get("result"), dict) else {})
                return r.status_code, {"error": "stream_cut"}

        call = asyncio.ensure_future(converse())
        stop = asyncio.ensure_future(a.cancel.wait())
        try:
            done, _ = await asyncio.wait({call, stop}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop.cancel()
        if call not in done:               # stopped by the owner: ChatGPT may still finish in its own conversation
            call.cancel()
            return "cancelled", {"kind": "aborted"}, None
        try:
            status_code, out = call.result()
        except Exception as e:  # noqa: BLE001
            status_code, out = None, {"error": type(e).__name__}
        if status_code != 200 or not out.get("ok"):
            code = str(out.get("error") or (f"http {status_code}" if status_code is not None else "unreachable"))[:200]
            a.session.append("user/message", {"text": f"ChatGPT web n'a pas répondu : {code}", "turn": turn,
                                              "source": {"kind": "gpt-web-error"}})
            return "error", {"kind": "error", "error": {"code": "gpt_web"}}, {"kind": "gpt_web", "message": code}
        md = (out.get("reply_markdown") or out.get("reply") or "").strip()
        folder = self.s.state / "gpt-web" / a.sid / re.sub(r"[^A-Za-z0-9._-]+", "_", rid)[:80]
        extra, refs, page = [], {}, None
        for f in out.get("files") or []:
            if not f.get("data"):
                continue
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            name = re.sub(r"[^\w.-]+", "_", Path(str(f.get("name") or "fichier")).name).strip("_") or "fichier"
            path = folder / name
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as h:
                h.write(base64.b64decode(f["data"]))
            if f.get("kind") == "html" and f.get("src") == "wc-snapshot":   # the reply as ChatGPT shows it
                page = path
                continue
            image = f.get("kind") == "image" or str(f.get("mime") or "").startswith("image/")
            url = self.deliverable(a, str(path), name, announce=not image)
            src = f.get("src")
            for ref in (f.get("ref"), src if str(src or "").startswith("wc-shot:") else None):
                if ref:
                    refs[ref] = url
            if image and src and f"]({src})" in md:
                md = md.replace(f"]({src})", f"]({url})")
            elif image and not f.get("ref"):
                extra.append(f"![]({url})")
        rich = None
        if page is not None:      # its images point at the turn's files; one never read is left blank, never hot-linked
            doc = page.read_text(encoding="utf-8", errors="replace")
            doc = re.sub(r'"(wc-(?:img|shot):\d+)"', lambda m: '"' + refs.get(m.group(1), "data:,") + '"', doc)
            page.write_text(doc, encoding="utf-8")
            rich = self.deliverable(a, str(page), "reply.html", announce=False)
        # images of the page not read as files (icons, avatars, citation favicons) are dropped, never hot-linked
        md = re.sub(r"!\[[^\]]*\]\((?!/files/)[^)]*\)", "", md)
        md = "\n\n".join(x for x in [md.strip(), *extra] if x)
        m = out.get("model") or {}
        label = " ".join(str(x) for x in (m.get("model"), m.get("effort_value") or m.get("effort")) if x) or WEB_SERVICE
        if not md:
            md = "*(réponse vide)*"
        a.session.append("assistant/message", {"text": md, "turn": turn, "step": 0, "via": WEB_ROUTE,
                                               "model": f"{WEB_ROUTE}/{label}", **({"rich": rich} if rich else {})})
        return "ok", {"kind": "completed"}, None

    def _web_unseen(self, a: Agent) -> str:
        """The conversation ChatGPT has not seen, as a Markdown transcript (owner 2026-12-10, « forker de Walter vers
        GPT web en important toute la session »): a fork's copied turns (seq ≤ seq_base: Walter's or GPT web's), until
        this conversation's own first GPT web reply. Each exchange keeps the owner's words and the turn's final reply;
        Walter's tool steps and packs stay out. Empty when nothing was copied or ChatGPT already answered here."""
        s = a.session
        base = int(s.header.get("seq_base") or 0)
        if not base or a.parent_sid:
            return ""
        if any(e["type"] == "assistant/message" and e["seq"] > base and e["data"].get("via") == WEB_ROUTE for e in s.events):
            return ""
        gone = journal.superseded(s.events)
        turns: dict[int, dict] = {}
        for e in s.events:
            if e["seq"] > base:
                break
            if gone and any(lo <= e["seq"] <= hi for lo, hi in gone):
                continue
            d = e["data"]
            t = d.get("turn")
            if t is None:
                continue
            if e["type"] == "user/message" and (d.get("source") or {}).get("kind") == "user" and (d.get("text") or "").strip():
                turns.setdefault(t, {"q": [], "r": "", "at": e.get("time")})["q"].append(d["text"].strip())
            elif e["type"] == "assistant/message" and (d.get("text") or "").strip() and not d.get("nested"):
                turns.setdefault(t, {"q": [], "r": "", "at": e.get("time")})["r"] = d["text"].strip()
        title = s.title() or "Conversation"
        out = [f"# {title}", "",
               "Conversation entre Monsieur et son assistant (W.Alter ou ChatGPT), dans l'ordre. Les images et fichiers "
               "échangés n'y sont pas, seulement le texte.", ""]
        for t in sorted(turns):
            x = turns[t]
            if not x["q"] and not x["r"]:
                continue
            when = time.strftime("%d/%m/%Y %H:%M", time.localtime((x["at"] or 0) / 1000)) if x.get("at") else ""
            if x["q"]:
                out += [f"## Monsieur{(' — ' + when) if when else ''}", "", "\n\n".join(x["q"]), ""]
            if x["r"]:
                out += ["## Réponse", "", x["r"], ""]
        return "\n".join(out).strip() + "\n" if len(out) > 4 else ""

    async def web_entity(self, a: Agent, name: str, category: str | None = None, message_id: str | None = None,
                         extra: dict | None = None) -> dict:
        """GPT web entity panel (owner 2026-11-30, « quand on clique sur un élément souligné un onglet apparaît à
        droite avec des détails, images, vidéo… »): ChatGPT's own side panel for an underlined element of this
        conversation's replies, read by Browse through walter-llm (one request in the owner's session, no UI). Its
        images become files of the conversation (never hot-linked); the panel is kept per element, so reopening it is
        instant and costs nothing."""
        name = " ".join(str(name or "").split())[:300]
        if not name:
            return {"ok": False, "error": "name_required"}
        if time.time() - self.__dict__.get("_entity_pruned", 0) > 3600:
            self._entity_pruned = time.time()
            asyncio.get_running_loop().create_task(self._entity_prune())
        # v2 (2026-11-30): panels carry their opening carousel and a trailer found by Browse; v1 entries are read again
        k = hashlib.sha256(f"v2|{name.casefold()}|{category or ''}|{message_id or ''}".encode()).hexdigest()[:24]
        folder = self.s.state / "gpt-web" / a.sid / "entities"
        cache = folder / f"{k}.json"
        with contextlib.suppress(OSError, ValueError):
            if time.time() - cache.stat().st_mtime < 7 * 86400:
                return json.loads(cache.read_text(encoding="utf-8"))
        inflight = self.__dict__.setdefault("_entity_inflight", {})
        key = (a.sid, k)
        if key in inflight:                       # the same element asked twice at once: one request
            return await asyncio.shield(inflight[key])
        fut = asyncio.get_running_loop().create_future()
        inflight[key] = fut
        try:
            res = await self._web_entity_fetch(a, name, category, message_id, extra, folder, k)
            if res.get("ok") and (str(res["panel"].get("md") or "").strip() or res["panel"].get("galleries")):
                folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                tmp = cache.with_suffix(".tmp")
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as h:
                    h.write(json.dumps(res, ensure_ascii=False))
                os.replace(tmp, cache)
            fut.set_result(res)
            return res
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": type(e).__name__}
            fut.set_result(res)
            return res
        finally:
            inflight.pop(key, None)

    ENTITY_KEEP_S = 7 * 86400

    async def _entity_prune(self) -> None:
        """GPT web panels are working copies, not memory (owner 2026-12-01, « pas besoin de conserver ça plus de
        7 jours »): a panel and its images older than 7 days are deleted (reopening it asks ChatGPT again), and their
        file links leave deliverables.json. Runs at start and at most once an hour when a panel is asked."""
        try:
            gone = await asyncio.to_thread(self._entity_prune_files, time.time() - self.ENTITY_KEEP_S)
        except Exception as e:  # noqa: BLE001 — a failed sweep is retried at the next one
            log.warning("gpt-web panel sweep failed: %s", e)
            return
        # the link registry is changed here, in the loop, never from the sweeping thread
        dead = [t for t, row in self.deliverables.items()
                if "/gpt-web/" in str(row.get("path")) and "/entities/" in str(row.get("path"))
                and not os.path.exists(str(row.get("path")))]
        for t in dead:
            self.deliverables.pop(t, None)
        if dead:
            _write_json(self.s.state / "deliverables.json", self.deliverables)
        if gone or dead:
            log.info("gpt-web panels: %d files older than 7 days deleted, %d file links dropped", gone, len(dead))

    def _entity_prune_files(self, cut: float) -> int:
        gone = 0
        for ents in (self.s.state / "gpt-web").glob("*/entities"):
            for f in sorted(ents.rglob("*"), key=lambda x: len(x.parts), reverse=True):
                with contextlib.suppress(OSError):
                    if f.is_dir():
                        if not any(f.iterdir()):
                            f.rmdir()
                    elif f.stat().st_mtime < cut:
                        f.unlink()
                        gone += 1
            with contextlib.suppress(OSError):
                if not any(ents.iterdir()):
                    ents.rmdir()
        return gone

    async def _web_entity_fetch(self, a: Agent, name: str, category: str | None, message_id: str | None,
                                extra: dict | None, folder: Path, k: str) -> dict:
        conv = "walter-" + str(a.root().meta.get("engine_session") or a.sid)
        body = {"service": WEB_SERVICE, "conversation": conv[:200], "name": name, "category": category,
                "message_id": message_id, "extra": extra}
        r = await self.llm.http.post(f"{config.LLM_URL}/v1/web/entity", json=body,
                                     headers={"Authorization": f"Bearer {self.llm.token()}"},
                                     timeout=httpx.Timeout(90.0, connect=5.0))
        try:
            out = r.json()
        except ValueError:
            out = {}
        if r.status_code != 200 or not out.get("ok") or not isinstance(out.get("panel"), dict):
            return {"ok": False, "error": str(out.get("error") or f"http {r.status_code}")[:200]}
        refs: dict[str, str] = {}
        files = folder / k
        for f in out.get("files") or []:
            if not f.get("data") or not f.get("ref"):
                continue
            nm = re.sub(r"[^\w.-]+", "_", Path(str(f.get("name") or "image")).name).strip("_") or "image"
            files.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = files / nm
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as h:
                h.write(base64.b64decode(f["data"]))
            refs[str(f["ref"])] = self.deliverable(a, str(path), nm, announce=False)
        panel = out["panel"]
        hero = panel.get("hero") if isinstance(panel.get("hero"), dict) else None
        for g in ([hero] if hero else []) + list(panel.get("galleries") or []):
            for it in g.get("items") or []:
                for key in ("thumb", "img"):
                    it[key] = refs.get(str(it.get(key) or ""))
        for v in panel.get("videos") or []:
            v["thumb"] = refs.get(str(v.get("thumb") or ""))
        if hero:
            hero["items"] = [it for it in hero.get("items") or [] if it.get("thumb")]
            panel["hero"] = hero if hero["items"] else None
        return {"ok": True, "name": out.get("name") or name, "category": out.get("category"),
                "message_id": out.get("message_id"), "panel": panel}

    async def _web_live(self, a: Agent, rid: str, lv: dict, view: dict) -> dict:
        """GPT web live view (owner 2026-11-30, « améliorer le rendu du streaming … avec les icônes, les effets »):
        the turn as ChatGPT draws it, for the Portal's inert live frame. Its images (wc-live:k, handed over once)
        become files of the turn; one not read yet is a blank pixel, never a hot-link. The page's stylesheet is kept
        once per content (gpt-web/css/<sha>.css, served gzip by /gpt/css/) and named by its URL."""
        folder = self.s.state / "gpt-web" / a.sid / re.sub(r"[^A-Za-z0-9._-]+", "_", rid)[:80]
        for asset in lv.get("assets") or []:
            try:
                k = int(asset.get("k"))
                data = base64.b64decode(asset["data"], validate=True)
            except (KeyError, TypeError, ValueError):
                continue
            if k in view["urls"] or not data:
                continue
            ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
                   "image/svg+xml": ".svg", "image/x-icon": ".ico", "image/vnd.microsoft.icon": ".ico",
                   "image/avif": ".avif"}.get(str(asset.get("mime") or "").lower())
            if not ext:
                continue
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = folder / f"live-{k}{ext}"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as h:
                h.write(data)
            view["urls"][k] = self.deliverable(a, str(path), path.name, announce=False)
        if isinstance(lv.get("css"), str) and lv["css"]:
            view["css"] = await asyncio.to_thread(_gpt_css_store, self.s.state / "gpt-web" / "css", lv["css"])
        blank = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
        html = re.sub(r'"wc-live:(\d+)"', lambda mm: '"' + view["urls"].get(int(mm.group(1)), blank) + '"', lv["html"])
        out = {"html": html, "status": str(lv.get("status") or "")[:200],
               "html_attrs": {k: str(v)[:2000] for k, v in (lv.get("html_attrs") or {}).items() if k in ("class", "lang", "dir", "data-appearance-preset")},
               "body_attrs": {k: str(v)[:2000] for k, v in (lv.get("body_attrs") or {}).items() if k in ("class", "dir")}}
        if view["css"]:
            out["css"] = view["css"]
        return out

    def _turn_text(self, a: Agent, turn: int) -> str:
        for e in reversed(a.session.events):
            if e["type"] == "assistant/message" and e["data"].get("turn") == turn and (e["data"].get("text") or "").strip():
                return e["data"]["text"]
            if e["type"] == "turn/start" and e["data"].get("turn") == turn:
                break
        return ""

    def _ceilings(self, plan: dict | None, conclude_ms: float | None = None) -> dict:
        b = self.s.budget or {}
        gen = {"level": None, "checkpoint": 0, "max_steps": int(b.get("max_steps", 80)),
               "max_ms": float(b.get("max_turn_min", 45)) * 60_000}
        name = (plan.get("effort") or plan.get("level")) if plan and not plan.get("degraded") and plan.get("channel") != "machine" \
            and plan.get("tier_by") != "chosen" else None     # his own model pick (2026-12-16): the general ceilings
        lv = (b.get("levels") or {}).get(name) if name else None
        c = gen if not lv else {
            "level": name, "checkpoint": min(int(lv.get("checkpoint", 0)), gen["max_steps"]),
            "max_steps": min(int(lv.get("max_steps", gen["max_steps"])), gen["max_steps"]),
            "max_ms": min(float(lv.get("max_turn_min", gen["max_ms"] / 60_000)) * 60_000, gen["max_ms"])}
        if conclude_ms:   # 2026-11-20: a delegation cut at budget_seconds never got the conclude notice (45 min ceiling)
            c = {**c, "max_ms": min(c["max_ms"], conclude_ms), "grace_ms": 0}
        return c

    def _verdict(self, c: dict, step: int, ms: float) -> str:
        b = self.s.budget or {}
        over_steps, over_time = step >= c["max_steps"], ms >= c["max_ms"]
        if not over_steps and not over_time:
            return "checkpoint" if c["checkpoint"] and step >= c["checkpoint"] else "go"
        grace_ms = c["grace_ms"] if "grace_ms" in c else float(b.get("grace_min", 5)) * 60_000
        grace = step >= c["max_steps"] + int(b.get("grace_steps", 3)) or (ms >= c["max_ms"] + grace_ms and grace_ms > 0)
        return "stop" if grace else "conclude"

    def _budget_record(self, row: dict) -> None:
        try:
            d = config.instance_root() / "state" / "core" / "engine" / "budget"
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(d / f"budget-{_today()}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a") as fh:
                fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runtime": config.RUNTIME,
                                     **row}) + "\n")
        except OSError:
            pass

    async def _steps(self, a: Agent, turn: int, plan: dict | None, stats: dict, t0: float) -> tuple[str, dict]:
        s = a.session
        c = self._ceilings(plan, a.conclude_ms)
        checked = told = False
        overflow_retry = False
        while True:
            if a.cancel.is_set():
                return "cancelled", {"kind": "aborted"}
            step = (a.step_no or 0) + 1
            a.step_no = step
            ms = (time.monotonic() - t0) * 1000
            if not told and await self._raise(a, turn, step, c):
                risen = self._ceilings(a.plan, a.conclude_ms)
                c = c if c["level"] is None else {**risen, **{k: max(c[k], risen[k]) for k in ("max_steps", "max_ms")}}
            v = self._verdict(c, step, ms)
            no_tools = False
            row = {"session": a.sid, "turn": turn, "step": step, "ms": int(ms), "level": c["level"]}
            if v == "stop":
                self._budget_record({"action": "stop", **row})
                return "budget_exhausted", {"kind": "blocked", "why": "budget"}
            if v == "checkpoint" and not checked:
                checked = True
                self._budget_record({"action": "checkpoint", **row})
                s.append("user/message", {"text": checkpoint_text(step, c["level"]), "turn": turn, "source": {"kind": "walter-budget"}})
            if v == "conclude":
                no_tools = True
                if not told:
                    told = True
                    self._budget_record({"action": "conclude", **row})
                    s.append("user/message", {"text": NOTICE, "turn": turn, "source": {"kind": "walter-budget"}})
            self._drain_steers(a, turn)
            await self._reassess(a, turn)
            messages = await self._pressure(a)
            if step > 1:   # in-turn compression, OBSERVATION ONLY (06/12/2026): the payload above is sent unchanged
                idle = time.monotonic() - a.call_end if getattr(a, "call_end", None) else None
                asyncio.get_running_loop().create_task(self._live_observe(a, turn, step, messages, c, idle))
            tools = None if no_tools else self._tool_schemas(a)
            stats["steps"] += 1
            try:
                ans = await self._call_model(a, messages, tools)
            except asyncio.CancelledError:
                if self.stopping:
                    raise
                return "cancelled", {"kind": "aborted"}
            except LLMError as e:
                if e.status == 400 and not overflow_retry and re.search(r"context|too long|token", e.detail or "", re.I):
                    overflow_retry = True
                    await self._window(a, a.plan, force=True)
                    a.step_no = step - 1
                    continue
                return "error", {"kind": "error", "error": {"code": e.code, "status": e.status}}
            a.call_end = time.monotonic()
            if a.cancel.is_set() and not ans.text and not ans.tool_calls:
                return "cancelled", {"kind": "aborted"}
            s.append("assistant/message", {"turn": turn, "step": step, "text": ans.text, "reasoning": ans.reasoning[:20000] or None,
                                           "tool_calls": ans.tool_calls, "model": ans.model, "route": ans.route,
                                           **({"poste": ans.poste} if ans.poste else {}),
                                           **({"reasoning_effort": ans.effort} if ans.effort else {}),
                                           "usage": ans.usage, "finish": ans.finish, "ms": ans.total_ms,
                                           "first_token_ms": ans.first_token_ms})
            try:
                self.trace.record({"session": a.key, "run_id": a.run_id or a.root().run_id, "turn": turn, "step": step,
                                   "depth": a.depth, "door": a.door, "channel": a.channel(), "model": ans.model,
                                   "route": ans.route, "ms": ans.total_ms, "first_token_ms": ans.first_token_ms,
                                   "tools_offered": tools is not None},
                                  sys_parts=a._sys_parts, messages=messages, tools=tools, usage=ans.usage)
            except Exception as e:  # noqa: BLE001 — observability never touches the turn
                log.debug("payload trace: %s", e)
            if ans.usage.get("prompt_tokens") and messages:
                chars = sum(len(json.dumps(m, ensure_ascii=False)) for m in messages)
                if chars:
                    self.ratio = 0.8 * self.ratio + 0.2 * (ans.usage["prompt_tokens"] / chars)
            if not ans.tool_calls:
                if a.steers and not a.cancel.is_set():
                    continue                       # a message arrived during the answer: the turn goes on
                return "ok", {"kind": "completed"}
            if no_tools:                           # the model called tools after being told to conclude: refused
                for call in ans.tool_calls:
                    s.append("tool/call", {"turn": turn, "step": step, "callId": call["id"], "name": call["name"],
                                           "arguments": call["arguments"]})
                    s.append("tool/result", {"turn": turn, "step": step, "callId": call["id"], "name": call["name"],
                                             "content": "refusé : budget du tour atteint, conclus sans nouvel appel d'outil",
                                             "isError": True})
                continue
            await self._run_tools(a, turn, step, ans.tool_calls, stats)
            if a.cancel.is_set():
                return "cancelled", {"kind": "aborted"}

    @staticmethod
    def _tier(a: Agent) -> str | None:
        """The tier really serving this turn: its last call's poste, else the plan's. They differ for a sub-agent, whose
        mission Context asks one tier below what it judged (SUBTASK_TIER): it rises from the one it runs on."""
        plan = a.plan or {}
        if not plan.get("raised"):
            for e in reversed(a.session.events):
                if e["type"] == "turn/start":
                    break
                if e["type"] == "assistant/message":
                    m = re.search(r"/(L[1-3])\b", str(e["data"].get("poste") or ""))
                    if m:
                        return m.group(1)
                    break
        return plan.get("model_level")

    def _may_raise(self, a: Agent) -> str | None:
        """None when this turn's tier may rise, else why not: Monsieur's own choice (a model, a tier) is never changed,
        a poste named by a parent or a module stays its own, and only his work and its sub-agents rise."""
        plan = a.plan or {}
        chosen = plan.get("tier_by") in raise_level.OWNER_SET and plan.get("tier_asked") != "auto"   # « repasse en auto »
        if a.pick or a.meta.get("level") or a.meta.get("model") or chosen:
            return "owner"
        if plan.get("model_level") not in ("L1", "L2", "L3") or a.root().channel() not in ("owner", "test") \
                or (not plan.get("raised") and self._model_for(a) not in ("auto", "walter", f"general/{a.asked_level}")):
            return "fixed"
        return "top" if self._tier(a) == "L3" else None

    async def _raise(self, a: Agent, turn: int, step: int, c: dict) -> bool:
        """Between two steps (lot 4): one notch up when the work shows it needs it. The plan carries the new tier, so
        the model asked, the ceilings, Context's card, a wake-up turn and a restart all follow it."""
        conf, r = (self.s.budget or {}).get("raise"), a.rise
        asked, r["asked"] = r["asked"], None
        if self._may_raise(a):
            return False
        level, done = self._tier(a), step - 1
        to = raise_level.UP[level]
        # at a ceiling, only when the next tier allows more steps: else the turn concludes on the tier it is on
        more = self._ceilings({**a.plan, "effort": at_least(a.plan.get("effort") or a.plan.get("level"), to)})["max_steps"]
        over = step >= c["max_steps"]
        if over and more <= step and not asked:
            return False
        stats = {"errors": r["errors"], "steps": done - r["since"], "ceiling": over}
        cause = raise_level.why(level, stats, asked, conf)
        if not cause:
            return False
        last = next((e["data"] for e in reversed(a.session.events) if e["type"] == "assistant/message"), {})
        tokens = int((last.get("usage") or {}).get("prompt_tokens") or 0)
        if to not in r["weight"]:
            r["weight"][to] = await raise_level.write_factor(f"general/{to}")
        cost = round(tokens * (r["weight"][to] or 1.0))
        stats["heavy"] = cost > int(raise_level.limits(conf)["heavy_tokens"])
        if not raise_level.next_level(level, stats, asked, conf):
            if not r["hinted"]:
                r["hinted"] = True
                a.session.append("user/message", {"text": raise_level.hint(to), "turn": turn, "source": {"kind": "walter-raise"}})
            return False
        change = {"model_level": to, "effort": at_least(a.plan.get("effort") or a.plan.get("level"), to), "raised": True}
        a.plan.update(change)
        if a.last and a.last.get("plan"):      # what a wake-up turn or a restart of this same work takes over
            a.last["plan"].update(change)
        r.update(first=r["first"] or level, count=r["count"] + 1, since=done, errors=0)
        a.session.append("model/raised", {"turn": turn, "step": step, "from": level, "to": to, "why": cause,
                                          **({"reason": asked[:500]} if asked else {}),
                                          "reread_tokens": tokens, "reread_cost": cost})
        a.session.append("user/message", {"text": raise_level.note(to, cause), "turn": turn, "source": {"kind": "walter-raise"}})
        self._observe({"kind": "raise", "session": a.key, "turn": turn, "step": step, "from": level, "to": to, "why": cause,
                       "reread_tokens": tokens, "reread_cost": cost})
        return True

    def _drain_steers(self, a: Agent, turn: int) -> None:
        while a.steers:
            it = a.steers.pop(0)
            src = {k: v for k, v in (it["source"] or {}).items() if v is not None}
            if it.get("request_id"):
                src["rpcId"] = it["request_id"]
            if src.get("kind") == "user":
                src["steer"] = True
            a.session.append("user/message", {"text": it["text"], "turn": turn, "source": src})
            if it.get("future") is not None:
                a.joined.append(it["future"])       # resolved with the turn it joined
            if src.get("kind") == "subagent-settled" and not a.pending_trigger:
                a.pending_trigger = {"kind": "info.arrived", "text": it["text"][:600]}

    @staticmethod
    def _delegated(a: Agent, plan: dict | None) -> dict | None:
        """The plan of a sub-agent whose parent named its tier: that tier, at least its effort, and who set it."""
        level = a.asked_level
        if not level:
            return plan
        plan = plan if plan is not None else {"channel": a.channel()}
        plan.update(model_level=level, effort=at_least(plan.get("effort") or plan.get("level"), level), tier_by="delegated")
        return plan

    def _model_for(self, a: Agent) -> str:
        """The poste a call asks walter-llm for. A sub-agent follows the same L1/L2/L3 as the main engine (Monsieur,
        06/12/2026: « Une délégation ne doit pas automatiquement mobiliser Opus. Decision évalue la complexité de la
        sous-tâche et Router sélectionne la ressource adaptée. »): its own turn's Decision, read on the mission, gives
        the level; an L1 mission takes the general tier whatever its parent named (`auto` = the plan's task and level).
        From L2, a speciality its parent named (medical, legal, frontend…) serves it: since 22/12/2026 (Monsieur) they
        run on his subscriptions. `coding`, by far the most used, still waits for a mission judged L3.
        A tier its parent asked for (lot 5, 23/12/2026) replaces the judged one and is served as it is, under the same
        rules for the specialities."""
        if a.pick and a.pick.get("poste"):
            return a.pick["poste"]
        model = a.model or self.s.model
        plan = (a.last or {}).get("plan") or {}
        if plan.get("raised"):                 # risen while working (lot 4): that tier, whatever the run asked first
            return f"general/{plan['model_level']}"
        asked = a.asked_level if a.parent_sid else None
        level = asked or plan.get("model_level")
        if a.parent_sid and a.model and "/" not in a.model and a.model not in ("auto", "walter", "general"):
            if not (level == "L1" or level == "L2" and a.model == "coding"):
                return f"{model}/{asked}" if asked else model
            return f"general/{asked}" if asked else "auto"
        if asked:
            return f"general/{asked}"
        return model

    def _serving(self, a: Agent, plan: dict | None) -> dict:
        """The tier about to serve, and the route and tier of the last answer: Context reads the Router's card of the
        model from them (its cache rules, 22/12/2026). What is not known is left out."""
        last = next((e["data"] for e in reversed(a.session.events) if e["type"] == "assistant/message"), {})
        model, level = self._model_for(a), (plan or {}).get("model_level")
        if a.pick and a.pick.get("model"):
            poste = f"exact:{a.pick['model']}"
        elif model in ("auto", "walter"):
            poste = f"{(plan or {}).get('task') or 'general'}/{level}" if level else None
        else:
            poste = model
        out = {"poste": poste, "route": last.get("route"), "route_poste": last.get("poste")}
        return {k: v for k, v in out.items() if v}

    async def _sibling_cache(self, a: Agent, model: str) -> asyncio.Event | None:
        """Sub-agents started together on the same model share the start of their context (~21k tokens), but a cache is
        readable only once the answer that writes it has begun: three at once each paid for it (23/12/2026). The first
        one goes; its siblings wait for it (WARM_WAIT_S at most) when the model's card says such a start is shared.
        Returns the event the first one sets, None for the others and for any later call."""
        if not a.parent_sid or any(e["type"] == "assistant/message" for e in a.session.events):
            return None
        key = (a.parent_sid, model)
        first = self._warming.get(key)
        if first is None:
            ev = self._warming[key] = asyncio.Event()
            return ev
        shared = ((await raise_level.card(model) or {}).get("cache") or {}).get("shared_prefix")
        if shared in ("marker", "automatic"):
            waits = [asyncio.ensure_future(first.wait()), asyncio.ensure_future(a.cancel.wait())]
            try:
                await asyncio.wait(waits, timeout=WARM_WAIT_S, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for w in waits:
                    w.cancel()
        return None

    async def _call_model(self, a: Agent, messages: list[dict], tools: list[dict] | None) -> Answer:
        model = self._model_for(a)
        warm = await self._sibling_cache(a, model)
        if warm is None:
            return await self._ask_model(a, model, messages, tools)
        try:
            return await self._ask_model(a, model, messages, tools, began=warm.set)
        finally:
            warm.set()
            self._warming.pop((a.parent_sid, model), None)

    async def _ask_model(self, a: Agent, model: str, messages: list[dict], tools: list[dict] | None,
                         began=None) -> Answer:
        effort = a.pick["effort"] if a.pick else a.effort
        extra = {"reasoning_effort": effort} if effort else None

        def ev(event: dict) -> None:
            if began is not None:
                began()
            a.notify(event)
        call = asyncio.ensure_future(self.llm.chat(messages=messages, tools=tools, model=model, run_id=a.run_id,
                                                   root_run_id=a.work, on_delta=lambda t: ev({"type": "message.delta", "text": t}),
                                                   on_reasoning=lambda t: ev({"type": "reasoning.delta", "text": t}),
                                                   cancel=a.cancel, extra=extra))
        stop = asyncio.ensure_future(a.cancel.wait())
        try:
            done, _ = await asyncio.wait({call, stop}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop.cancel()
        if call not in done:
            call.cancel()
            raise asyncio.CancelledError()
        ans = call.result()
        if a.pick and not ans.effort:          # a named model's route carries no effort of its own: the one sent
            ans.effort = a.pick["effort"]
        return ans

    # ── tools ──
    async def _run_tools(self, a: Agent, turn: int, step: int, calls: list[dict], stats: dict) -> None:
        s = a.session
        for call in calls:
            s.append("tool/call", {"turn": turn, "step": step, "callId": call["id"], "name": call["name"],
                                   "arguments": call["arguments"]})
        batch: list[dict] = []

        async def flush():
            if not batch:
                return
            await asyncio.gather(*(self._model_call(a, turn, step, c, stats) for c in batch))
            batch.clear()

        for call in calls:
            t = self.registry.tools.get(call["name"])
            if t is not None and t.parallel:
                batch.append(call)
                continue
            await flush()
            if a.cancel.is_set():
                self._result(a, turn, step, call, Result("[interrupted before it started]", True))
                continue
            await self._model_call(a, turn, step, call, stats)
        await flush()
        if a.images:
            imgs, a.images = a.images[:4], []
            s.append("user/message", {"text": "Image(s) jointe(s) : " + ", ".join(i["path"] for i in imgs), "turn": turn,
                                      "source": {"kind": "tool-image"}, "images": imgs})

    async def _model_call(self, a: Agent, turn: int, step: int, call: dict, stats: dict) -> None:
        args, err = parse_args(call["arguments"])
        stats["tool_calls"] += 1
        if err:
            res = Result(err, True)
        else:
            res = await self.execute_tool(a, call["name"], args, via="model", cancel=a.cancel, turn=turn, step=step,
                                          call_id=call["id"], journal_call=False)
        if res.is_error:
            stats["tool_errors"] += 1
            if raise_level.counts(res.content, res.meta):
                a.rise["errors"] += 1
        else:
            a.rise["errors"] = 0
        self._result(a, turn, step, call, res)

    def _result(self, a: Agent, turn, step, call: dict, res: Result) -> None:
        a.session.append("tool/result", {"turn": turn, "step": step, "callId": call["id"], "name": call["name"],
                                         "content": res.content, "isError": bool(res.is_error),
                                         **({"meta": res.meta} if res.meta else {})})

    async def execute_tool(self, a: Agent, name: str, args: dict, *, via: str = "model", cancel: asyncio.Event | None = None,
                           parent_call: str | None = None, turn: int | None = None, step: int | None = None,
                           call_id: str | None = None, journal_call: bool = True) -> Result:
        """The one path of every call (the model's, Python's `await tools.x()`, the API's): the generic door resolved
        to the tool it opens, arguments checked against the tool's schema, policy, approval, the resource lock, the
        journal; an effectful call whose answer is lost says so (lot 3e: one executor, whatever the door)."""
        cancel = cancel or a.cancel
        caps = capabilities()
        door = None
        if name == MCP_PREFIX + caps.WALTER_CALL:   # the generic door is an alias, never a second pipeline
            asked = caps.resolve_call(args)
            if asked["mode"] == "run":
                inner = MCP_PREFIX + asked["tool"]
                if inner in self.registry.tools and self.registry.tools[inner].source == "mcp:walter":
                    door, name, args = caps.WALTER_CALL, inner, asked["arguments"]
                else:
                    return Result(json.dumps(caps.unknown_tool(asked["tool"], self.mcp.similar(asked["tool"])),
                                             ensure_ascii=False), True, meta={"door": caps.WALTER_CALL})
            elif asked["mode"] == "error":
                return Result(json.dumps(asked["error"], ensure_ascii=False), True, meta={"door": caps.WALTER_CALL})
        tool = self.registry.tools.get(name)
        spec = self.registry.spec(name)
        call_id = call_id or f"{via}-{uuid.uuid4().hex[:12]}"
        nested = journal_call
        if nested:
            a.session.append("tool/call", {"turn": turn, "step": step, "callId": call_id, "name": name, "nested": True,
                                           "via": via, "parentCall": parent_call, **({"door": door} if door else {}),
                                           "arguments": json.dumps(args, ensure_ascii=False, default=str)[:20000]})
        t0 = time.monotonic()
        problems = caps.check_arguments(tool.parameters, args) if tool else {}
        if tool is None:
            res = Result(self.registry.unknown(name) + ("" if self.mcp.tools else " (Walter tools are starting; try again)"), True)
        elif problems.get("missing") or problems.get("unknown"):
            # never run a tool on a guessed default (`read` without file_path = the cwd), never drop an argument
            # silently (logs_get(ref=…) against an older schema): the error carries the tool's own schema
            err = caps.argument_error(name.removeprefix(MCP_PREFIX), tool.parameters, problems)
            res = Result(json.dumps(err, ensure_ascii=False), True,
                         meta={"invalid_arguments": problems.get("missing") or problems.get("unknown"),
                               "error": "invalid_request"})
        else:
            decision = await self.policy.judge(tool=name, args=args, door=a.policy_door, depth=a.depth,
                                                principal=a.principal)
            if decision["decision"] == "deny":
                res = Result(decision.get("reason") or "refusé par la politique Walter", True,
                             meta={"policy": decision.get("rule")})
            elif decision["decision"] == "ask" and (await self.approve(a, name, decision.get("reason") or "", cancel)) != "allowed-once":
                res = Result(f"refusé : {decision.get('reason') or 'accord de Monsieur requis'} — pas d'accord donné", True,
                             meta={"policy": decision.get("rule"), "approval": "rejected"})
            else:
                if name.startswith(MCP_PREFIX):
                    self._record_run(a)
                ex = Exec(engine=self, agent=a, call_id=call_id, name=name, cancel=cancel, turn=turn, step=step,
                          parent_call=parent_call, via=via)
                # Walter tools are locked by the MCP server (across every client process); the engine's own here
                key = None if tool.source == "mcp:walter" else caps.lock_key(spec, args, session=a.key)
                started = False
                try:
                    async with self.registry.locks.hold(key, holder=f"{a.key}:{call_id}"):
                        if cancel.is_set():
                            raise asyncio.CancelledError()
                        started = True
                        res = as_result(await tool.run(args, ex))
                except asyncio.CancelledError:
                    if self.stopping:
                        raise
                    res = Result("[interrupted]" if started else "[interrupted before it started]", True,
                                 meta={"interrupted": True, "started": started})
                except Exception as e:  # noqa: BLE001 — a tool's defect is the model's information, never the turn's end
                    log.warning("tool %s failed: %s", name, e)
                    res = Result(f"{type(e).__name__}: {str(e)[:2000]}", True)
                lost = (res.meta or {}).get("interrupted") and (res.meta or {}).get("started", True) \
                    or (res.meta or {}).get("timeout")
                if lost and caps.effectful(spec):
                    # it may have taken effect: never retried here; the caller learns how to check and if a retry is safe
                    why = "no answer within its time limit" if (res.meta or {}).get("timeout") else "interrupted while running"
                    res = Result(json.dumps(caps.outcome_unknown(name.removeprefix(MCP_PREFIX), spec, why),
                                            ensure_ascii=False), True, meta={**(res.meta or {}), "outcome": "unknown"})
        res.meta = {**(res.meta or {}), "ms": elapsed_ms(t0), **({"door": door, "resolved": name} if door else {})}
        res.content = _no_credentials(res.content)    # before any model sees it, whatever the tool (05/12/2026)
        if isinstance((res.meta or {}).get("full"), str):   # a reduced output's whole: the same net (06/12/2026)
            res.meta["full"] = _no_credentials(res.meta["full"])
        if nested:
            a.session.append("tool/result", {"turn": turn, "step": step, "callId": call_id, "name": name, "nested": True,
                                             "via": via, "content": clip(res.content, NESTED_KEPT), "isError": bool(res.is_error)})
        short = name.removeprefix(MCP_PREFIX)
        if name != "python":
            asyncio.get_running_loop().create_task(self.state_event(
                a, "tool.result", {"tool": short, "ok": not res.is_error, "summary": res.content[:240] if res.is_error else "",
                                   "call_id": call_id}))
        if res.is_error and tool is not None and not (res.meta or {}).get("policy") and not (res.meta or {}).get("interrupted"):
            # §7: a tool that fails a second time in the same turn is a change worth a decision (one failure is
            # ordinary trial and error, and Context's gate never asks twice for the same failure in a session)
            a.fails[short] = a.fails.get(short, 0) + 1
            if a.fails[short] == 2 and not a.pending_trigger:
                a.pending_trigger = {"kind": "failure", "tool": short, "where": short, "error": res.content[:300]}
        return res

    def shell_env(self, a: Agent) -> dict:
        """The environment of a command the agent runs: the engine's, without the engine's own credentials, plus
        the run of the turn (Walter's CLIs file their work under it: walter_run, walter-telegram…)."""
        env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV}
        if not env.get("HOME") or env["HOME"] == "/":   # a unit without User= has no login environment: the
            import pwd                                  # shell's rc files (~/.local/bin/env…) would fail
            pw = pwd.getpwuid(os.getuid())
            env.update(HOME=pw.pw_dir, USER=env.get("USER") or pw.pw_name, LOGNAME=env.get("LOGNAME") or pw.pw_name)
        rid = a.run_id or a.root().run_id
        if rid:
            env["WALTER_RUN_ID"] = rid
        env["WALTER_SESSION_ID"] = a.key
        env["WALTER_DELEGATION_DEPTH"] = str(int(a.root().meta.get("delegation_depth") or 0) + a.depth)
        ch = a.channel()
        if ch in ("test", "machine"):
            env["WALTER_RUN_CHANNEL"] = ch
        return env

    async def error_skills(self, a: Agent, output: str, command: str) -> str:
        try:
            r = await self.doors.http.post(f"{config.SKILLS_URL}/v1/expose", timeout=4.0, json={
                "kind": "error", "message": output[-1500:], "context": command[:300], "session_id": a.key,
                "runtime": config.RUNTIME, "first_turn": False})
            return (r.json() or {}).get("text") or "" if r.status_code == 200 else ""
        except Exception:  # noqa: BLE001
            return ""

    def deliverable(self, a: Agent, path: str, title: str | None, announce: bool = True) -> str:
        token = hashlib.sha256(f"{a.sid}:{path}:{time.time()}:{os.urandom(8).hex()}".encode()).hexdigest()[:32]
        self.deliverables[token] = {"path": path, "session": a.sid, "at": time.time(), "title": title}
        _write_json(self.s.state / "deliverables.json", self.deliverables)
        url = f"/files/{token}/{Path(path).name}"
        if announce:                  # an image shown inside an answer needs no card of its own
            a.session.append("deliverable", {"url": url, "title": title or Path(path).name, "path": path, "turn": a.turn_no})
        return url

    # ── approvals ──
    async def approve(self, a: Agent, tool: str, reason: str, cancel: asyncio.Event) -> str:
        root = a.root()
        if root.door == "command" or a.unattended:
            a.session.append("approval/decided", {"tool": tool, "outcome": "rejected", "why": "nobody to ask"})
            return "rejected"
        rid = str(uuid.uuid4())
        view = {"request_id": rid, "session_id": root.meta.get("engine_session") or root.sid, "tool": tool,
                "reason": reason or None, "child": a is not root, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        fut = asyncio.get_running_loop().create_future()
        self.approvals[rid] = {"view": view, "future": fut, "principal": root.principal, "sid": root.sid}
        a.session.append("approval/asked", {"request_id": rid, "tool": tool, "reason": reason})
        self._approval_event(root, {"type": "approval.requested", **view})
        stop = asyncio.ensure_future(cancel.wait())
        try:
            done, _ = await asyncio.wait({fut, stop}, timeout=self.s.approval_timeout_s, return_when=asyncio.FIRST_COMPLETED)
            outcome = fut.result() if fut in done else ("cancelled" if stop in done else "rejected")
        finally:
            stop.cancel()
            self.approvals.pop(rid, None)
        a.session.append("approval/decided", {"request_id": rid, "tool": tool, "outcome": outcome})
        self._approval_event(root, {"type": "approval.answered", "request_id": rid, "outcome": outcome,
                                    "decision": "allow_once" if outcome == "allowed-once" else "deny"})
        return outcome

    def answer(self, rid: str, decision: str) -> str:
        p = self.approvals.get(rid)
        if not p:
            raise KeyError(rid)
        outcome = "allowed-once" if decision == "allow_once" else "rejected"
        if not p["future"].done():
            p["future"].set_result(outcome)
        return outcome

    def _approval_event(self, root: Agent, ev: dict) -> None:
        sid = root.meta.get("engine_session") or root.sid
        for fn in list(self.approval_listeners):
            try:
                fn(sid, ev)
            except Exception:  # noqa: BLE001
                pass

    # ── Run Plane, Context, Skills ──
    def _observe(self, row: dict) -> None:
        try:
            self.obs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(self.obs_dir / f"observations-{_today()}.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a") as fh:
                fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runtime": config.RUNTIME,
                                     **row}) + "\n")
        except OSError:
            pass

    def _origin(self, a: Agent, request_id: str | None = None, trigger: str | None = None) -> dict:
        return {"channel": a.channel(), "runtime": config.RUNTIME, "session_id": a.key,
                **({"interface": a.root().meta["interface"]} if a.root().meta.get("interface") else {}),
                **({"engine_session": a.root().meta["engine_session"]} if a.root().meta.get("engine_session") else {}),
                **({"request_id": str(request_id)[:200]} if request_id else {}),
                **({"trigger": trigger[:200]} if trigger else {})}

    def _parent_run(self, a: Agent) -> str | None:
        if a.meta.get("parent_run_id"):
            return a.meta["parent_run_id"]
        p = a.parent()
        return p.run_id if p else None

    async def _open_run(self, a: Agent, body: dict, turn: int) -> dict | None:
        try:
            run = await self.doors.run_start(body)
            a.run_key = body.get("dedupe_key")
            self._track_run(a, run.get("run_id"), turn)
            self._record_run(a, run.get("run_id"))
            return run
        except Exception as e:  # noqa: BLE001
            log.warning("runs/start for %s failed: %s", a.sid, type(e).__name__)
            return None

    async def _intake(self, a: Agent, turn: int, message: str, request_id: str | None,
                      reference: dict | None = None) -> tuple[str | None, dict | None, str]:
        t0 = time.monotonic()
        channel = a.channel()
        if channel == "owner" and machine_prompt(message):
            channel = "machine"
        skills = asyncio.ensure_future(self.doors.skills(message, a.key))
        key = f"{a.key}:{turn}:1:{sha16(message)}"
        prev = a.last
        req = a.requested()
        body = {"origin": {**self._origin(a, request_id), "channel": channel}, "goal": message, "dedupe_key": key,
                **({"parent_run_id": self._parent_run(a)} if self._parent_run(a) else {}),
                "cancel_run_id": prev["run_id"] if prev and prev.get("run_id") and prev.get("key") != key and prev.get("open") else None,
                "routing": {"applied": False, "configured": True, "via": "walter-llm poste (Walter Engine)",
                            **({"requested": req} if req else {})}}
        run = await self._open_run(a, body, turn)
        run_ms = int((time.monotonic() - t0) * 1000)
        local = (run or {}).get("privacy_class") == "local_only"
        plan, source, mem = None, "none", ""
        # a native reply (2026-12-01): the exchange the owner points at is the one Context weighs, said explicit
        previous = None if local else ((self._exchange_of(a, reference) if reference else None) or self._last_exchange(a))
        t1 = time.monotonic()
        if not local:
            # background work prepares its context one at a time (23/12/2026: three preflights in the same second starve
            # each other and are all degraded); the owner's own message never queues
            gate = self._machine_intake if channel == "machine" else contextlib.nullcontext()
            try:
                async with gate:
                    out = await self.doors.preflight({
                        "turn_id": f"{a.key}:{journal.now_ms()}", "message": message[:6000], "previous": previous,
                        "runtime": config.RUNTIME, "session_id": a.key, "privacy_class": "cloud_allowed",
                        "run_id": (run or {}).get("run_id"), "exclude_blocks": ["capabilities"], "answer_within_ms": 7000,
                        **({"socle_rules": a._rules["sha"]} if a._rules else {}),   # its pack leaves them out (26/11)
                        **({"channel": "machine"} if channel == "machine" else {})}, timeout_s=8.0)
                if out.get("error") or not out.get("plan"):
                    raise RuntimeError(out.get("error") or "no plan")
                p = out["plan"]
                degraded = bool(out.get("degraded") or (p.get("decision") or {}).get("degraded"))
                dec = p.get("decision") or {}
                asked = dec.get("tier_asked")
                if asked in ("L1", "L2", "L3", "auto") and channel in ("owner", "test") and a.depth == 0:
                    # 2026-12-10 (« passe en L3 » ran at L1): a tier the owner asks for holds for the conversation
                    self.pin_level(a, None if asked == "auto" else asked, by=dec.get("tier_by") or "asked")
                plan = {"thread": (p.get("thread") or {}).get("id"), "act": p.get("act"), "level": p.get("level"),
                        "task": (p.get("model_profile") or {}).get("task"), "model_level": (p.get("model_profile") or {}).get("level"),
                        "effort": at_least(dec.get("effort") or p.get("level"), a.meta.get("level")) if a.meta.get("level")
                        else dec.get("effort"), "degraded": degraded, "channel": channel,
                        # what the Portal's « Décisions » shows (2026-12-10): how this turn's tier was set
                        "tier_by": "pinned" if a.meta.get("level") and dec.get("tier_by") in (None, "decision", "rule", "inherited")
                        else dec.get("tier_by"), "tier_judged": dec.get("tier_judged"), "tier_asked": asked,
                        "pinned": a.meta.get("level"), "fast_path": p.get("fast_path"),
                        "decision_model": dec.get("model"), "decision_ms": dec.get("ms")}
                if plan["tier_by"] == "pinned" and a.meta.get("level") in ("L1", "L2", "L3"):
                    plan["model_level"] = a.meta["level"]           # the gateway serves the pinned tier (run's pinned_level)
                source = "pack_degraded" if degraded else "pack"
                mem = out.get("text") or ""
            except Exception as e:  # noqa: BLE001
                source = "legacy_degraded"
                plan = {"thread": None, "act": None, "level": None, "degraded": True, "channel": channel}
                rid = (run or {}).get("run_id")
                asyncio.get_running_loop().create_task(self.doors.emit(
                    "context.degraded", a.key, {"run_id": rid, "stage": "preflight_unreachable", "reason": type(e).__name__},
                    dedupe_key=f"context.degraded/{rid}" if rid else None))
                legacy = await self._legacy(a, message, channel)
                mem = f"{DEGRADED}\n\n{legacy}" if legacy else ("" if channel == "machine" else DEGRADED)
        else:
            source = "legacy"
            mem = await self._legacy(a, message, channel)
        memory_ms = int((time.monotonic() - t1) * 1000)
        try:
            sk = await asyncio.wait_for(skills, 5)
        except Exception:  # noqa: BLE001
            sk = ""
        plan = self._delegated(a, plan)
        a.last = {"run_id": (run or {}).get("run_id"), "key": key, "channel": channel, "plan": plan, "open": True}
        self._observe({"kind": "intake", "session": a.key, "turn": turn, "message_sha": sha16(message[:6000]),
                       "run_id": (run or {}).get("run_id"), "privacy_class": (run or {}).get("privacy_class"),
                       "run_outcome": "delivered" if run else "failed", "context_source": source,
                       "previous_sent": previous is not None,
                       "level": (plan or {}).get("level"), "effort": (plan or {}).get("effort"),
                       "memory_chars": len(mem), "skills_chars": len(sk), "run_ms": run_ms, "memory_ms": memory_ms,
                       "native_ms": int((time.monotonic() - t0) * 1000)})
        # 2026-12-10: the model knows the tier it runs at when the owner chose it (else it denies the switch)
        tier_line = ""
        if a.pick and plan is not None:        # his pick replaces Decision's tier and effort (the plan's context stays)
            # effort here = Decision's L0–L4 step budget: none, the turn gets the general ceilings
            plan.update(model_level=None, effort=None, tier_by="chosen", pinned=None)
            tier_line = (f"Modèle : {a.pick['label']}, effort {a.pick['effort']}, choisi par Monsieur dans le menu du Portal "
                         "pour ce message ; ni Decision ni le Router ne le changent.")
        elif plan and plan.get("tier_by") in ("named", "asked", "pinned") and plan.get("model_level"):
            how = "épinglé sur cette conversation" if plan["tier_by"] == "pinned" else "demandé par Monsieur dans ce message"
            tier_line = (f"Palier du modèle : {plan['model_level']} ({how}) ; tu tournes déjà sur ce palier, le Router l'applique "
                         "à chaque appel de cette conversation jusqu'à ce que Monsieur repasse en automatique.")
        parts = [x for x in (mem, tier_line, sk) if x]
        return (run or {}).get("run_id"), plan, ("<walter-context>\n" + "\n\n".join(parts) + "\n</walter-context>") if parts else ""

    async def _legacy(self, a: Agent, message: str, channel: str) -> str:
        if channel == "machine" or len(message.split()) < 4 or message.startswith("/"):
            return ""
        text = (await self.doors.context_legacy({
            "query": message[:4000], "budget": {"profile": 0, "people": 300, "knowledge": 600, "evidence": 300},
            "include_profile": False, "caller": f"{config.RUNTIME}-hook", "mode": "on", "session_id": a.key,
            "cloud_safe": True})).strip()
        return f"{HEADER}\n{text}" if text else ""

    async def _wake(self, a: Agent, turn: int, notice: str, kinds: list[str]) -> tuple[str | None, dict | None]:
        last = a.last or {}
        inherited = last.get("plan")
        channel = os.environ.get("WALTER_RUN_CHANNEL") or last.get("channel") or a.channel()
        req = {**({"task": inherited["task"]} if inherited and inherited.get("task") else {}),
               **({"level": inherited["model_level"]} if inherited and inherited.get("model_level") else {}),
               **(a.requested() or {})}
        key = f"{a.key}:{turn}:1:{sha16(notice)}"
        parent_run = last.get("run_id") or self._parent_run(a)
        body = {"origin": {**self._origin(a, trigger=f"wake:{','.join(kinds)}"), "channel": channel},
                "goal": notice[:2000], "dedupe_key": key, **({"parent_run_id": parent_run} if parent_run else {}),
                "routing": {"applied": False, "configured": True, "via": "walter-llm poste (Walter Engine)", "trigger": "wake",
                            **({"requested": req} if req else {})}}
        run = await self._open_run(a, body, turn)
        self._observe({"kind": "wake", "session": a.key, "turn": turn, "notice": kinds, "notice_sha": sha16(notice),
                       "run_id": (run or {}).get("run_id"), "parent_run_id": parent_run, "inherited": bool(inherited)})
        if run:
            a.last = {**last, "run_id": run.get("run_id"), "key": key, "channel": channel, "open": True}
        return (run or {}).get("run_id"), ({**inherited, "wake": True, "channel": channel} if inherited else None)

    async def _end_run(self, a: Agent, turn: int, status: str, stats: dict, error: dict | None) -> None:
        run_id = a.run_id
        a.run_id = None
        if a.last:
            a.last["open"] = False
        self._track_run(a, None, turn)
        if not run_id:
            return
        st = {"ok": "ended", "cancelled": "cancelled"}.get(status, "failed")      # a budget stop is a failed run
        outcome = {"status": {"ended": "ok", "cancelled": "cancelled", "failed": "failed"}[st], **stats}
        if error:
            outcome["error"] = {"kind": str(error.get("kind") or "error")[:80], "message": str(error.get("message") or "")[:500]}
        await self.doors.run_end(run_id, a.key, st, outcome)
        level = (a.plan or {}).get("model_level")
        await self.doors.emit("turn.ended", a.key, {
            "run_id": run_id, "turn": turn, "status": st, "outcome": outcome["status"],
            # what the Router's usage table reads (22/12/2026, router/plan/work.py): counts only, never a text
            "root_run_id": a.work or run_id, "depth": a.depth, "channel": (a.plan or {}).get("channel") or a.channel(),
            "level_first": a.rise["first"] or level, "level_last": level, "raises": a.rise["count"], "tier_by": (a.plan or {}).get("tier_by"),
            "subagents": a.spawned, **{k: stats.get(k, 0) for k in ("steps", "tool_calls", "tool_errors")},
            **({"why": outcome["error"]["kind"]} if error else {}), **a.amends},
                              dedupe_key=f"turn.ended/{run_id}")

    def _track_run(self, a: Agent, run_id: str | None, turn: int | None, carry: dict | None = None) -> None:
        rows = _read_json(self.runs_file, {})
        if run_id:
            rows[a.key] = {"run_id": run_id, "turn": turn, "pid": os.getpid(), "at": journal.now_ms(),
                           **({"last": {k: carry.get(k) for k in ("channel", "plan")}} if carry else {})}
        else:
            rows.pop(a.key, None)
        try:
            _write_json(self.runs_file, rows)
        except OSError:
            pass

    def _record_run(self, a: Agent, run_id: str | None = None) -> None:
        """The run record the walter MCP server (a child of this process) reads back (hooks/runctx.py).
        Writes both a per-session record (safe under concurrent engine turns) and the process record."""
        rid = run_id or a.run_id or (a.root().run_id)
        if not rid:
            return
        d = config.instance_root() / "state" / "runs" / "current"
        rec = {"run_id": rid, "session_id": a.key, "runtime": config.RUNTIME, "at": time.time()}
        try:
            safe_sid = re.sub(r"[^A-Za-z0-9._-]", "_", a.sid)[:64]
            _write_json(d / f"{os.getpid()}-{safe_sid}.json", rec)
            _write_json(d / f"{os.getpid()}.json", rec)
        except OSError:
            pass

    async def state_event(self, a: Agent, kind: str, payload: dict) -> None:
        thread = (a.plan or {}).get("thread") or ((a.last or {}).get("plan") or {}).get("thread")
        await self.doors.state_event(a.key, kind, payload, thread_id=thread, run_id=a.run_id)

    async def _reassess(self, a: Agent, turn: int) -> None:
        """§7: a targeted reassessment when something changed during execution (never a full preflight). Context's
        gate answers `asked: false` at once when nothing relevant changed; a decision that changes the plan is said
        to the agent before its next step."""
        trig = getattr(a, "pending_trigger", None)
        a.pending_trigger = None
        if not trig or not a.run_id:
            return
        thread = (a.plan or {}).get("thread")
        res = await self.doors.reassess({"session_id": a.key, "run_id": a.run_id, "trigger": trig,
                                         **({"thread_id": thread} if thread else {})})
        self._observe({"kind": "reassess", "session": a.key, "turn": turn, "trigger": trig.get("kind"),
                       "asked": bool(res.get("asked")), "reason": str(res.get("reason") or "")[:120],
                       "memoized": res.get("memoized"), "ms": res.get("ms")})
        if res.get("asked") and (res.get("text") or "").strip():
            a.session.append("user/message", {"text": res["text"].strip(), "turn": turn, "source": {"kind": "walter-state"}})

    async def _title(self, a: Agent, text: str) -> None:
        if not a.run_id:
            return
        try:
            ans = await asyncio.wait_for(self.llm.chat(messages=[
                {"role": "system", "content": "Tu donnes un titre court (5 mots au plus, sans ponctuation finale, dans la langue "
                                              "du message) à une conversation. Réponds par le titre seul."},
                {"role": "user", "content": text[:2000]}], tools=None, model="summarization", run_id=a.run_id,
                max_tokens=40), 30)
            title = " ".join(ans.text.strip().strip('"«»').split())[:80]
            if title:
                a.session.append("session/title", {"title": title})
        except Exception as e:  # noqa: BLE001
            log.info("title for %s: %s", a.sid, type(e).__name__)

    def _exchange_of(self, a: Agent, ref: dict, limit: int = 1200) -> dict | None:
        """The exchange a native reply points at (`reply_to`: request id or turn, quote, excerpt), as Context reads it:
        that turn's owner message, its last answer, its thread, its age, marked `explicit`. A reference the session no
        longer holds (another conversation, compacted away) keeps the text the door showed, with no thread."""
        turn = ref.get("turn")
        rid = ref.get("request_id")
        if rid and not turn:
            turn = next((e["data"].get("turn") for e in a.session.events if e["type"] == "user/message"
                         and (e["data"].get("source") or {}).get("rpcId") == rid), None)
        message, answer, thread, ended = "", "", None, None
        if turn:
            for e in a.session.events:
                d = e["data"]
                if d.get("turn") != turn:
                    continue
                t = e["type"]
                if t == "user/message":
                    src = d.get("source") or {}
                    if src.get("kind") == "walter-intake" and src.get("thread"):
                        thread = str(src["thread"])
                    elif src.get("kind") == "user":
                        message = (message + "\n" if message else "") + (d.get("text") or "").strip()
                elif t == "assistant/message" and (d.get("text") or "").strip():
                    answer = d["text"].strip()
                elif t == "turn/end":
                    ended = e["time"]
        if not message and not answer:
            excerpt = ref.get("excerpt") or ""
            if not excerpt:
                return None
            message, answer = (excerpt, "") if ref.get("role") == "owner" else ("", excerpt)
        out = {"message": message[:limit], "answer": answer[:limit], "thread_id": thread, "explicit": True,
               "age_s": max(0, round((journal.now_ms() - ended) / 1000)) if ended else None}
        if ref.get("quote"):
            out["quote"] = ref["quote"][:600]
        return out

    def _last_exchange(self, a: Agent, limit: int = 1200) -> dict | None:
        ended, answer, message, thread, tier = None, "", "", None, None
        gone = journal.superseded(a.session.events)
        for e in reversed(a.session.events):
            if gone and any(lo <= e["seq"] <= hi for lo, hi in gone):
                continue                          # a regenerated turn is not the previous exchange
            t = e["type"]
            if ended is None:
                if t == "turn/end":
                    ended = e["time"]
                continue
            if t == "turn/start":
                break
            d = e["data"]
            if t == "assistant/message" and not answer and (d.get("text") or "").strip():
                answer = d["text"].strip()
            elif t == "user/message":
                kind = (d.get("source") or {}).get("kind")
                if kind == "walter-intake" and d["source"].get("thread"):
                    thread = str(d["source"]["thread"])
                if kind == "walter-intake" and d["source"].get("model_level"):
                    tier = d["source"]["model_level"]
                if kind == "user":
                    message = (d.get("text") or "").strip() + (f"\n{message}" if message else "")
        if ended is None or (not message and not answer):
            return None
        return {"message": message[:limit], "answer": answer[:limit], "age_s": max(0, round((journal.now_ms() - ended) / 1000)),
                "thread_id": thread, **({"model_level": tier} if tier else {})}

    # ── what the model sees ──
    def _exposure(self, a: Agent) -> str:
        """lot 3e: "python" (the kernel is the only tool) or "hybrid". A test account may carry its own (bench arms);
        a sub-agent follows its root's; `exposure_kinds` sets it per principal kind (the owner's doors first)."""
        p = (a.root().principal if a.parent_sid else a.principal) or {}
        if p.get("kind") == "test" and str(p.get("id")) in self.s.exposure_accounts:
            return self.s.exposure_accounts[str(p.get("id"))]
        return self.s.exposure_kinds.get(str(p.get("kind")), self.s.exposure)

    def _tool_schemas(self, a: Agent) -> list[dict]:
        """What the model is offered: every listed tool (hybrid) or the kernel alone (python); the kernel's text
        says the rights its mode really gives (S1: a bubbled kernel reaches Walter through tools)."""
        from .tools.python import description_for
        mode = self.python.mode_for(a) if getattr(self, "python", None) else "full"
        only = self._exposure(a) == "python" and "python" in self.registry.tools
        out = [self.registry.tools["python"].schema()] if only else self.registry.schemas()
        for sch in out:
            fn = sch.get("function", sch)
            if fn.get("name") == "python":
                fn["description"] = (PYTHON_ONLY + " " if only else "") + description_for(mode, fn.get("description") or "")
        return out

    def _layout(self, a: Agent) -> str:
        p = a.principal or {}
        if p.get("kind") == "test":   # a test account may carry its own layout (bench arms), then the test layout
            lay = self.s.prompt_layout_accounts.get(str(p.get("id"))) or self.s.prompt_layout_test
            if lay:
                return lay
        return self.s.prompt_layout

    def _layout_spec(self, a: Agent) -> tuple[str, str, bool, bool]:
        """(base layout, documentation layer, skills map, communication profile) from a layout such as "v2",
        "v2+s2", "v2+s2-skills" or "v2+s2+comm" (the bench's arms; the settings give the defaults).
        Documentation layer (lot 3c): "mcp" = the MCP server's module layer (until 3c), "s1" = W.Alter's D1 and how
        to read any depth, "s2" = the same plus every module at its D1. Communication (lot 3b): the recipient's
        profile. Both are v2 features only."""
        base, *tokens = self._layout(a).split("+")
        doc, skills, comm = self.s.doc_layer, self.s.skills_map, self.s.communication
        for t in tokens:
            if t.endswith("-skills"):
                t, skills = t[:-len("-skills")], False
            if t in DOC_FORMS or t == "mcp":
                doc = t
            elif t == "comm":
                comm = True
        v2 = base == "v2"
        return base, (doc if v2 and doc in DOC_FORMS else "mcp"), skills, comm and v2

    def recipient(self, a: Agent) -> str:
        """Who reads the answer, decided from the session alone (lot 3b, no model call): an agent for a sub-agent or a
        machine caller (inter-agent exchanges, whatever the door), else the person's interface — Portal, Telegram, or
        `default` when the client is not known (API, MCP, command used by a person)."""
        if a.depth:
            return "agent"
        root = a.root()
        if (root.principal or {}).get("kind") == "machine":
            return "agent"
        return DOOR_PROFILE.get(root.door, "default")

    def _communication_files(self, a: Agent) -> list[str]:
        name = self.recipient(a)
        return [str(INTERFACES / name / "COMMUNICATION.md"),
                str(config.instance_root() / "config" / "interfaces" / f"{name}.md")]   # the instance's additions

    def _sys_sources(self, a: Agent) -> list[str]:
        base, _, _, comm = self._layout_spec(a)
        if base == "v2":
            return [p for p in (self.s.soul, self.s.operating, self.s.conduct) if p] + (
                self._communication_files(a) if comm else [])
        return [self.s.instructions] if self.s.instructions else []

    def _sys_sources_sig(self, a: Agent) -> tuple:
        out = []
        for p in self._sys_sources(a):
            try:
                st = os.stat(p)
                out.append((p, st.st_mtime_ns, st.st_size))
            except OSError:
                out.append((p, None, None))
        doc = self._layout_spec(a)[1]
        # the documentation part is rebuilt at each turn start (a few small files) and enters the signature by its
        # content: an edited manifest reaches an open session at its next turn, an unchanged one keeps the cache
        a._doc = _doc_layer(doc) if doc in DOC_FORMS else ""
        if a._doc:
            out.append(("walter_doc", hashlib.sha256(a._doc.encode()).hexdigest()[:16], doc))
        if a._rules:
            out.append(("owner_rules", a._rules["sha"]))
        if self._exposure(a) == "python":      # the capability map follows the registry (a tool added, a description)
            out.append(("capability_map", hashlib.sha256(self._python_note().encode()).hexdigest()[:16]))
        mcp_ins = getattr(self.mcp, "instructions", "") or ""
        if mcp_ins:
            out.append(("mcp_instructions", hashlib.sha256(mcp_ins.encode()).hexdigest()[:16]))
        return tuple(out)

    async def _owner_rules(self, a: Agent) -> None:
        """[native] owner_rules = "socle" (owner 2026-11-26): the owner's universal consignes in force, read from Memory
        (their only source) at each turn start and kept in memory only — never written to a file. A consigne the socle
        already says is left out while every quote of its `covered_by` marks is still in that instruction: when the
        instruction changes, the consigne comes back by itself. Memory unreachable: this engine's last good answer;
        none: no block this turn, and the preflight is not told, so its pack carries them as before."""
        a._rules = None
        if self.s.owner_rules != "socle" or self._layout_spec(a)[0] != "v2":
            return
        last = getattr(self, "_rules_last", None)
        try:
            out = await asyncio.wait_for(self.doors.owner_rules(), 3.0)
            if isinstance(out, dict) and isinstance(out.get("items"), list):
                last = self._rules_last = out
        except Exception as e:  # noqa: BLE001
            log.warning("owner rules: Memory unreachable (%s): %s", type(e).__name__,
                        "this engine's last block" if last else "no block this turn")
        if not last or not last.get("items"):
            return
        parts = {k: self._read_part(p) for k, p in (("soul", self.s.soul), ("engine_rules", self.s.operating),
                                                    ("conduct", self.s.conduct)) if p}
        a._rules = socle_block(last, parts)

    def _python_note(self) -> str:
        """The Python door's note and the capability map generated from the registry (observation 2026-11-27: with
        only `search`/`describe` named, every web turn began with a discovery ritual of 3–5 cells)."""
        try:
            mode = self.s.capability_map
            cmap = "" if mode == "off" else self.registry.capability_map(None if mode == "full" else self.s.map_common)
        except Exception as e:  # noqa: BLE001 — never a turn without its note
            log.warning("capability map unavailable: %s", e)
            cmap = ""
        return PYTHON_ONLY_NOTE + ("\n\n" + CAPABILITY_MAP_HEAD + cmap if cmap else "")

    @staticmethod
    def _read_part(path: str) -> str:
        """An instruction file, without walter-soul's leading « generated » comment (a note for humans)."""
        try:
            return COMMENT_LINE.sub("", Path(path).read_text(), count=1).strip()
        except OSError:
            return ""

    def _system(self, a: Agent) -> str:
        day = _today()
        key = (day, a._sys_sig)
        if a._sys and a._sys[0] == key:
            return a._sys[1]
        named: list[tuple[str, str]] = []
        base, doc, skills, comm = self._layout_spec(a)
        v2 = base == "v2"
        if v2:
            named = [(k, t) for k, t in (("soul", self._read_part(self.s.soul)),
                                         ("engine_rules", self._read_part(self.s.operating)),
                                         ("conduct", self._read_part(self.s.conduct))) if t]
            if a._rules and any(k == "soul" for k, _ in named):
                named.append(("owner_rules", a._rules["text"]))      # owner 2026-11-26: the stable block
            if not any(k == "soul" for k, _ in named):   # no Soul file: the v1 profile rather than no identity
                log.warning("prompt layout v2: Soul unreadable (%s), v1 profile used", self.s.soul)
                named, v2 = [], False
        if not v2 and self.s.instructions:
            try:
                named.append(("soul", Path(self.s.instructions).read_text().strip()))
            except OSError:
                pass
        if v2:
            env = [f"- Date: {day} (UTC)", f"- Working directory: {a.cwd}", f"- Walter session: {a.key}",
                   f"- Door: {a.door}"]
            if a.depth:
                env.append(f"- You are a sub-agent (depth {a.depth}): your final answer goes back to the agent that "
                           "delegated the task, not to the owner.")
            named.append(("environment", "## Environment\n" + "\n".join(env)))
            named.append(("journal_line", f"This session is logged in W.Alter memory (core.events, source "
                                          f"{config.RUNTIME}, thread_id={a.sid})."))
        else:
            env = [f"- Date : {day} (UTC)", f"- Dossier de travail : {a.cwd}", f"- Session Walter : {a.key}",
                   f"- Porte : {a.door}"]
            if a.depth:
                env.append(f"- Tu es un sous-agent (profondeur {a.depth}) : ta réponse finale est rendue à l'agent qui t'a "
                           "délégué la tâche, pas à Monsieur.")
            named.append(("environment", "## Environnement\n" + "\n".join(env)))
            named.append(("journal_line", f"Cette session est journalisée dans la mémoire W.Alter (core.events, source "
                                          f"{config.RUNTIME}, thread_id={a.sid})."))
        if a._skills0 and skills:
            named.append(("skills_map", a._skills0))
        if v2 and a._doc:
            # lot 3c: W.Alter's own documentation replaces the MCP server's module layer; only the server's note on
            # tools reachable through walter_call is kept (it depends on this client's toolset)
            named.append(("walter_doc", a._doc))
            note = self._python_note() if self._exposure(a) == "python" else _walter_call_note(self.mcp.instructions or "")
            if note:
                named.append(("mcp_instructions", note))
        elif self.mcp.instructions:
            named.append(("mcp_instructions", self.mcp.instructions.strip()
                          + ("\n\n" + self._python_note() if self._exposure(a) == "python" else "")))
        if v2 and comm:
            profile = "\n\n".join(t for t in (self._read_part(p) for p in self._communication_files(a)) if t)
            if profile:
                named.append(("communication", profile))
        if self.s.system_order == "socle_first":
            # payload lot 2 (2026-11-23): the parts every session shares first, then this session's own lines, so a
            # new conversation's first call reuses the cached socle (measured: 0 → 84 % of a 9.4k-token prompt)
            rank = {k: i for i, k in enumerate(SOCLE_FIRST)}
            named.sort(key=lambda kt: rank.get(kt[0], len(rank)))
        a._sys_parts = [(k, t) for k, t in named if t]
        text = "\n\n".join(t for _, t in a._sys_parts)
        a._sys = (key, text)
        return text

    def _system_content(self, a: Agent) -> str | list[dict]:
        """The system message's content. Payload cache layout (2026-11-24, `[native] system_blocks`): two text blocks,
        the socle every session shares (Soul, skills map, MCP modules) marked as a cache point, then this session's own
        lines. Anthropic caches only up to a marker: the first call of a new conversation reads the socle another one
        wrote. walter-llm keeps the marker for Claude routes and joins the blocks back into this very text for the
        OpenAI protocols, which cache any repeated prefix by themselves."""
        text = self._system(a)
        if not (self.s.system_blocks and self.s.system_order == "socle_first"):
            return text
        socle = [t for k, t in a._sys_parts if k in SOCLE_SHARED]
        profile = [t for k, t in a._sys_parts if k == "communication"]
        rest = [t for k, t in a._sys_parts if k not in SOCLE_SHARED and k != "communication"]
        if not socle or not rest:
            return text
        mark = {"cache_control": {"type": "ephemeral"}}
        return ([{"type": "text", "text": "\n\n".join(socle), **mark}]
                + ([{"type": "text", "text": "\n\n".join(profile), **mark}] if profile else [])   # lot 3b: per recipient
                + [{"type": "text", "text": "\n\n".join(rest)}])

    async def _skills_tier0(self, a: Agent) -> None:
        if a._skills0 is not None:
            return
        try:
            r = await self.doors.http.post(f"{config.SKILLS_URL}/v1/expose", timeout=4.0, json={
                "kind": "session_start", "message": "", "context": "", "session_id": a.key, "runtime": config.RUNTIME,
                "first_turn": True})
            a._skills0 = ((r.json() or {}).get("text") or "") if r.status_code == 200 else ""
        except Exception:  # noqa: BLE001
            a._skills0 = ""
        a._sys = None

    def _turn_start_seq(self, a: Agent) -> int:
        for e in reversed(a.session.events):
            if e["type"] == "turn/start":
                return e["seq"]
        return 0

    def _messages(self, a: Agent) -> list[dict]:
        live_from = self._turn_start_seq(a)
        limit, head, tail = self.s.tool_result_chars, self.s.tool_result_head, self.s.tool_result_tail

        def prune(ev: dict) -> str:
            c = ev["data"].get("content") or ""
            if ev["seq"] >= live_from:
                return clip(c, 60_000)
            if len(c) <= limit:
                return c
            return (f"{c[:head]}\n… [résultat réduit : {len(c)} caractères ; context_recover(ref=\"{ev['data'].get('callId')}\") "
                    f"rend l'original] …\n{c[-tail:]}")

        out = [{"role": "system", "content": self._system_content(a)}]
        epoch = _epoch_ms((a._rules or {}).get("epoch"))
        times = {e["seq"]: e.get("time") for e in a.session.events} if a._rules else {}
        stub = self.s.past_packs == "stub"
        for seq, m in journal.surface(a.session, prune=prune):
            if seq < live_from and m.get("role") == "user" and isinstance(m.get("content"), str):
                if stub and m["content"].lstrip().startswith("<walter-context>"):
                    m["content"] = pack_stub(m["content"], seq)
                elif a._rules:
                    m["content"] = past_pack(m["content"], times.get(seq), epoch)
            imgs = m.pop("_images", None)
            if imgs and seq >= live_from:
                parts = [{"type": "text", "text": m.get("content") or ""}]
                for im in imgs:
                    try:
                        data = base64.b64encode(Path(im["path"]).read_bytes()).decode()
                        parts.append({"type": "image_url", "image_url": {"url": f"data:{im['mime']};base64,{data}"}})
                    except OSError:
                        parts.append({"type": "text", "text": f"[image illisible : {im['path']}]"})
                m["content"] = parts
            out.append(m)
        return out

    def _tokens(self, text: str) -> int:
        return int(len(text) * self.ratio) + 1

    async def _pressure(self, a: Agent) -> list[dict]:
        """The messages of the next model call; past 85 % of the window, Context is asked for a window first."""
        budget = max(0, self.s.context_window - OUTPUT_RESERVE)
        msgs = self._messages(a)
        est = int(sum(len(json.dumps(m, ensure_ascii=False)) for m in msgs) * self.ratio)
        if est > 0.85 * budget:
            rep = await self._window(a, a.plan, force=True)
            if rep.get("applied"):
                msgs = self._messages(a)
        return msgs

    def _kernel_names(self, a: Agent) -> list[dict]:
        """The names this session's Python kernel still holds (its state outlives compactions; 28/11 the record
        never said so and a turn re-browsed what a variable already had)."""
        try:
            k = self.python.kernels.get(a.sid)
            return [n for n in (k.names if k else []) if isinstance(n, dict)][:60]
        except Exception:  # noqa: BLE001
            return []

    async def _live_observe(self, a: Agent, turn: int, step: int, messages: list[dict], c: dict,
                            idle_s: float | None = None) -> None:
        """walter-context weighs, inside the live turn, which results already worked on could be reduced and whether
        it would pay against the provider cache (Monsieur 06/12/2026: « A en observation »). Logged, never applied."""
        try:
            t0 = time.monotonic()
            seen, start = 0, len(messages)
            for i in range(len(messages) - 1, -1, -1):          # back to the request that opened this turn
                if messages[i].get("role") == "assistant":
                    seen += 1
                elif messages[i].get("role") == "user" and seen >= step - 1:
                    start = i
                    break
                start = i
            res = await self.doors.bridge({"op": "live_observe", "messages": messages[start:], "step": step,
                                           "model": f"walter/{a.model or self.s.model}", "max_steps": c.get("max_steps") or 0,
                                           "prefix_tokens": int(sum(len(json.dumps(m, ensure_ascii=False))
                                                                    for m in messages[:start]) * self.ratio),
                                           "ratio": self.ratio, "idle_s": idle_s,
                                           **{k: v for k, v in self._serving(a, a.plan).items() if k == "route"}},
                                          timeout_s=20.0)
            if res.get("skipped"):
                return
            self._observe({"kind": "live_window", "session": a.key, "depth": a.depth, "turn": turn, "level": c.get("level"),
                           **{k: v for k, v in res.items() if k not in ("version", "engine", "mode")},
                           "observe_ms": elapsed_ms(t0)})
        except Exception as e:  # noqa: BLE001 — an observation never touches the turn
            log.debug("live observation: %s", e)

    async def _window(self, a: Agent, plan: dict | None, force: bool = False) -> dict:
        """walter-context decides the window of the session from its ORIGINAL turns (its bridge, op `window`); the
        engine applies it as a `compaction/window` event (the journal keeps every original)."""
        t0 = time.monotonic()
        s = a.session
        win = s.last_window()
        cut = int(win["data"].get("cut_seq", -1)) if win else -1
        originals, turn, live = [], 0, None
        for e in s.events:
            t = e["type"]
            if t == "turn/start":
                turn += 1
                live = turn
                continue
            if t == "turn/end":
                live = None
                continue
            if t not in journal.MESSAGE_TYPES or e["data"].get("nested"):
                continue
            m = journal.message_of(e)
            if m is None:
                continue
            m.pop("_images", None)
            content = m.get("content") or ""
            if isinstance(content, list):
                content = " ".join(p.get("text", "") for p in content if isinstance(p, dict))
            if m["role"] == "tool" and len(content) > 800:
                content = f"{content[:400]}\n{content[-400:]}"
            src = (e["data"].get("source") or {}) if t == "user/message" else {}
            visible = e["seq"] >= cut
            row = {"role": m["role"], "content": content, "turn": turn, "at": e["time"], "visible": visible,
                   "tok": self._tokens(json.dumps(m, ensure_ascii=False)) if visible else 0,
                   **({"tool_calls": m["tool_calls"]} if m.get("tool_calls") else {}),
                   **({"tool_call_id": m["tool_call_id"]} if m.get("tool_call_id") else {}),
                   **({"src": src["kind"]} if src.get("kind") else {}),
                   **({"thread": str(src["thread"])} if src.get("kind") == "walter-intake" and src.get("thread") else {})}
            originals.append((e["seq"], row))
        ck = self._tokens(win["data"].get("content") or "") if win else 0
        if not any(r["visible"] and r["turn"] != live for _, r in originals) and not ck:
            return {"applied": False, "reason": "no_completed_turn"}
        measured = sum(r["tok"] for _, r in originals) + ck + self._tokens(self._system(a))
        try:
            res = await self.doors.bridge({"op": "window", "messages": [r for _, r in originals], "model": f"walter/{a.model or self.s.model}",
                                           "budget_tokens": max(0, self.s.context_window - OUTPUT_RESERVE),
                                           "measured_tokens": measured, "now_ms": journal.now_ms(),
                                           "plan": {"thread": plan.get("thread")} if plan and plan.get("thread") else None,
                                           "live_turn": live, "checkpoint_tokens": ck, "force": force,
                                           **self._serving(a, plan),
                                           "kernel": self._kernel_names(a)})
        except Exception as e:  # noqa: BLE001 — the window is not managed this turn: said in the measurements
            self._observe({"kind": "window", "session": a.key, "turn": live or turn, "applied": False, "reason": "error",
                           "error": f"{type(e).__name__}: {str(e)[:120]}", "window_ms": elapsed_ms(t0)})
            return {"applied": False, "reason": "error"}
        report = {"applied": False, "reason": res.get("reason"), "warm": res.get("warm"), "turns": res.get("turns"),
                  "card": res.get("card"),
                  "tokens": res.get("tokens"), "measured_tokens": measured}
        if res.get("needed"):
            idx = int(res.get("cut", len(originals)))
            cut_seq = originals[idx][0] if 0 <= idx < len(originals) else s.seq + 1
            s.append("compaction/window", {"cut_seq": cut_seq, "content": res.get("content") or "", "reason": res.get("reason"),
                                           "tokens": res.get("tokens"), "turns": res.get("turns"), "force": force}, sync=True)
            report["applied"] = True
            asyncio.get_running_loop().create_task(self.state_event(a, "context.changed", {"reason": f"window:{res.get('reason')}"}))
        self._observe({"kind": "window", "session": a.key, "turn": live or turn, **report, "window_ms": elapsed_ms(t0)})
        return report

    # ── jobs, wake-ups, restarts ──
    def _job_settled(self, job: Job) -> None:
        if self.stopping or not job.wake:
            return
        a = self.load(job.owner)
        if a is None:
            return
        view = job.view()
        if job.kind == "subagent":
            text = (f"[Sous-agent terminé] {job.label} ({job.id}) : {job.status}, {view['runtime_s']} s.\n"
                    f"{job.result or ''}")
            kind = "subagent-settled"
        else:
            tail = ""
            try:
                tail = self.jobs.output(job.id, limit=1500)["output"]
            except KeyError:
                pass
            code = "" if job.code is None else f", code {job.code}"
            text = f"[Travail de fond terminé] {job.label} ({job.id}) : {job.status}{code}, {view['runtime_s']} s."
            if job.result and job.kind != "bash":
                text += " " + job.result
            if tail:
                text += f"\nFin de la sortie (job_output(job_id=\"{job.id}\") pour tout lire) :\n{tail}"
            kind = "tool-jobs"
        loop = asyncio.get_running_loop()
        loop.create_task(self.state_event(a, "task.ended", {"task_id": job.id, "goal": job.label,
                                                            "status": {"completed": "done", "killed": "cancelled"}.get(job.status, "failed"),
                                                            "result": (job.result or "")[:300]}))
        self.notice(a, text, kind, origin=(job.meta or {}).get("origin"))

    def _active(self, sid: str, on: bool) -> None:
        rows = set(_read_json(self.active_file, []))
        (rows.add if on else rows.discard)(sid)
        try:
            _write_json(self.active_file, sorted(rows))
        except OSError:
            pass

    async def _recover(self) -> None:
        """After a restart: close what the previous process left open, say it, resume where the journal says."""
        # 1. runs left open by a dead engine process (its own file only: DSH's run file was empty at the switch and
        #    is no longer read, 2026-11-18; a run nobody closes is ended by Memory's sweep, `runs.sweep`)
        carry: dict[str, dict] = {}      # session key → the cut run (and its plan): the resumed turn is its continuation
        rows = _read_json(self.runs_file, {})
        gone = {k: r for k, r in rows.items() if isinstance(r, dict) and r.get("pid") != os.getpid() and not _alive(r.get("pid"))}
        for key, r in gone.items():
            await self.doors.run_end(r["run_id"], key, "cancelled", {"status": "interrupted",
                                                                      "error": {"kind": "engine_restart", "message": "the engine restarted during this turn"}})
            carry[key] = {"run_id": r["run_id"], **(r.get("last") or {}), "open": False}
            rows.pop(key, None)
        if gone:
            try:
                _write_json(self.runs_file, rows)
            except OSError:
                pass
        # 2. turns cut by the restart
        resumed = []
        for sid in _read_json(self.active_file, []):
            a = self.load(sid)
            if a is None:
                continue
            s = a.session
            open_ = s.open_turn()
            if open_ is None:
                continue
            turn = open_["data"].get("turn")
            for call in s.pending_calls():
                d = call["data"]
                s.append("tool/result", {"turn": d.get("turn"), "step": d.get("step"), "callId": d.get("callId"),
                                         "name": d.get("name"), "content": UNKNOWN, "isError": True, "recovered": True,
                                         **({"nested": True} if d.get("nested") else {})})
            s.append("turn/end", {"turn": turn, "status": "interrupted", "reason": {"kind": "interrupted",
                                                                                  "error": {"code": "engine_restart"}}}, sync=True)
            if self.s.resume_interrupted and not a.parent_sid and not a.unattended:
                if not a.last and a.key in carry:     # the wake run is a child of the cut run: same objective, same plan
                    a.last = carry[a.key]
                resumed.append(a)
        _write_json(self.active_file, [])
        # 3. background jobs a dead process was running
        lost = self.jobs.recover()
        notes: dict[str, list[str]] = {}
        for j in lost:
            notes.setdefault(j.owner, []).append(
                f"- {j.id} ({j.label}) : perdu au redémarrage — "
                + ("idempotent, peut être relancé tel quel" if j.idempotent else "effet réel inconnu, vérifier avant de relancer"))
        for a in resumed:
            text = ("[Walter] Le moteur a redémarré pendant le tour précédent ; il a été clos « interrompu ». Les appels "
                    "qui étaient en cours portent « résultat inconnu ». Reprends la demande là où elle en était à partir "
                    "de ce qui précède : vérifie l'état réel de ce qui était en cours avant de refaire une action qui a un "
                    "effet externe, ne refais pas ce qui est déjà fait, et dis à Monsieur où tu en es.")
            extra = notes.pop(a.sid, None)
            if extra:
                text += "\nTravaux de fond concernés :\n" + "\n".join(extra)
            self.notice(a, text, "engine-restart")
        for sid, rows in notes.items():
            a = self.load(sid)
            if a is not None and not a.unattended:
                self.notice(a, "[Walter] Le moteur a redémarré pendant des travaux de fond de cette conversation :\n"
                            + "\n".join(rows), "tool-jobs")


def _alive(pid) -> bool:
    try:
        if not pid:
            return False
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False
