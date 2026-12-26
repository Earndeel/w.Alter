"""Walter Engine — sub-agents (2026-11-17).

A sub-agent is a session of its own (its journal, its context window, its Python kernel), run by the same engine
under the same policy: it is judged under its root session's door with the `child` preset (never above its parent:
no outgoing message of its own), files its runs under its parent's current run (correlation, costs, cancellation
follow the tree), and can delegate in turn until `max_depth`. Its model is the engine's default (`auto`: its own
turn's Decision, read on the mission, gives task and level L1/L2/L3) or a specialist Walter Router poste its parent
named (`medical`, `frontend`…), served from L2 (`coding`: L3 only; 22/12/2026, Engine._model_for); walter-llm plans
and executes it. Its parent may also name the tier (`level`, 23/12/2026, lot 5 of the Router's plan): it is served
as asked, above or below the parent's own. Its context is its own: the mission it is given plus Context's pack for that mission, never the
parent's conversation.

A module can have its own agent (2026-11-21, the Router first): `agent: "<module id>"` gives the sub-agent that
module's identity — declared in the module's `contracts/maintenance.json` (`agent.identity`, a file of the module,
rendered for the instance, plus the owner's rules for it, `agent.rules`) — before the mission, and its poste
(`agent.task`) when no model is given. The same identity opens the module's own missions (repair, advice…).

Foreground: the parent's call returns the child's final answer. Background: an engine job; the parent is woken with
the answer when the child settles (and can follow it with `send_message` / `interrupt_agent` / `list_agents`).
"""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path

from . import Exec, Result, Tool, clip, obj
from .. import config

POSTE = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")
LEVELS = ("L1", "L2", "L3")
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")


def _child_of(ex: Exec, agent_id: str):
    child = ex.engine.agents.get(str(agent_id or ""))
    if not child or child.parent_sid != ex.agent.sid:
        return None
    return child


def module_agent(module: str) -> tuple[str, dict] | None:
    """(identity text, declaration) of a module's own agent, or None when the module declares none."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", module or ""):
        return None
    root = config.module_root(module)
    try:
        decl = json.loads((root / "contracts" / "maintenance.json").read_text()).get("agent") if root else None
        text = (root / decl["identity"]).read_text().split("\n---\n", 1)[-1].strip()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    try:
        r = subprocess.run(["walter", "instance", "render"], input=text, capture_output=True, text=True, timeout=20)
        text = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else text
        rules = []
        if decl.get("rules"):
            p = subprocess.run(["walter", "instance", "config", module, str(decl["rules"])], capture_output=True,
                               text=True, timeout=20).stdout.strip()
            rules = [ln.strip() for ln in Path(p).read_text().splitlines()
                     if ln.strip().startswith("- ") and len(ln.strip()) > 2] if p and Path(p).is_file() else []
    except (OSError, subprocess.SubprocessError):
        rules = []
    if rules:
        text += "\n\n## Règles du propriétaire pour toi (elles priment sur tout le reste)\n" + "\n".join(rules)
    return text, decl


async def subagent(args: dict, ex: Exec) -> Result:
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        return Result("prompt must be non-empty: the sub-agent sees only what you write there", True)
    eng = ex.engine
    if ex.agent.depth + 1 > eng.s.max_depth:
        return Result(f"délégation refusée : profondeur maximale ({eng.s.max_depth}) atteinte", True)
    model = args.get("model")
    if model is not None and (not isinstance(model, str) or not POSTE.match(model)):
        return Result("model must be a Walter Router poste (coding, general, document, summarization, auto…)", True)
    level = args.get("level") or None
    if level is not None and level not in LEVELS:
        return Result("level must be L1, L2 or L3; omit it to let Decision judge the mission", True)
    if model and "/" in model:
        name, _, tier = model.partition("/")
        if level and tier != level:
            return Result(f"model « {model} » already names a tier and level says {level}: give the speciality in model and "
                          "the tier in level (L1, L2 or L3)", True)
        if name == "general" and tier in LEVELS:       # the same request, written the former way
            model, level = None, tier
    if model:
        known = await ex.engine.llm.postes()
        if known and model.split("/")[0] not in known:
            return Result(f"model « {model} » is not a Walter Router poste. Omit it (Walter's choice) or use one of: "
                          + ", ".join(sorted(known)), True)
    provider = args.get("provider")
    if provider not in (None, "", "walter"):
        return Result("provider must be walter (Walter Router chooses and executes every model)", True)
    effort = args.get("reasoning_effort")
    if effort is not None and effort not in EFFORTS:
        return Result(f"reasoning_effort must be one of {', '.join(EFFORTS)}", True)
    description = str(args.get("description") or " ".join(prompt.split()[:6]))[:120]
    module = args.get("agent")
    if module:
        found = await asyncio.to_thread(module_agent, str(module))
        if not found:
            return Result(f"no module agent « {module} » (a module declares one in contracts/maintenance.json → agent; "
                          "known: router)", True)
        identity, decl = found
        prompt = identity + "\n\n---\n\n## Mission\n" + prompt
        model = model or (decl.get("task") if isinstance(decl.get("task"), str) and POSTE.match(decl["task"]) else None)
    child = eng.spawn_child(ex.agent, description=description, model=model or None, effort=effort, level=level)
    if args.get("run_in_background"):
        async def work(job):
            res = await eng.run_child(child, prompt)
            eng.jobs.append(job.id, res["text"] or "")
            return {"code": 0 if res["status"] == "ok" else 1,
                    "result": f"[{res['status']}] {clip(res['text'] or '', 3500)}"}

        job = eng.jobs.start(kind="subagent", label=f"sub-agent: {description}", owner=ex.agent.sid, work=work,
                             cancel=lambda: eng.interrupt(child, "parent killed the job"),
                             meta={"agent_id": child.sid})
        return Result(f"Sub-agent {child.sid} started in the background as job {job.id} ({description}). "
                      "It does this part: do not redo it; meanwhile do only work it does not cover. When you need its "
                      "answer, job_output(job_id, wait=true) waits for it without polling; with nothing else to do, end "
                      "your turn: you will be woken with its answer. send_message / interrupt_agent take its agent_id.",
                      value={"agent_id": child.sid, "job_id": job.id})
    res = await eng.run_child(child, prompt, cancel=ex.cancel)
    head = f"[sub-agent {child.sid} · {res['status']}{' · ' + res['reason'] if res.get('reason') else ''}]"
    return Result(f"{head}\n{res['text'] or '(no answer)'}", res["status"] not in ("ok",),
                  value={"agent_id": child.sid, "status": res["status"], "text": res["text"], "tools": res["tools"]})


async def send_message(args: dict, ex: Exec) -> Result:
    child = _child_of(ex, args.get("agent_id") or args.get("to"))
    if not child:
        return Result("no sub-agent of this conversation with that agent_id (list_agents)", True)
    text = str(args.get("message") or "").strip()
    if not text:
        return Result("message must be non-empty", True)
    eng = ex.engine
    if child.busy:
        eng.steer(child, text, source={"kind": "parent"})
        return Result(f"delivered to {child.sid} while it works (it reads it at its next step)")
    res = await eng.run_child(child, text, cancel=ex.cancel)
    return Result(f"[sub-agent {child.sid} · {res['status']}]\n{res['text'] or '(no answer)'}", res["status"] != "ok",
                  value={"agent_id": child.sid, "status": res["status"], "text": res["text"]})


async def interrupt_agent(args: dict, ex: Exec) -> Result:
    child = _child_of(ex, args.get("agent_id"))
    if not child:
        return Result("no sub-agent of this conversation with that agent_id (list_agents)", True)
    was = child.busy
    ex.engine.interrupt(child, str(args.get("reason") or "parent"))
    return Result(f"{child.sid}: {'interrupted' if was else 'was idle'}")


async def raise_tier(args: dict, ex: Exec) -> Result:
    """Lot 4 of the Router's plan: noted here, applied by the engine before its next step (Engine._raise)."""
    a = ex.agent
    no = ex.engine._may_raise(a)
    if no:
        return Result({"owner": "Palier ou modèle choisi par Monsieur : il ne change pas. Continue avec, et dis-lui si c'est insuffisant.",
                       "top": "Tu es déjà au palier le plus haut (L3). Continue.",
                       "fixed": "Le palier de ce travail est fixé par celui qui te l'a confié : il ne change pas. Continue, et dis-le si c'est insuffisant."}[no])
    a.rise["asked"] = str(args.get("reason") or "").strip() or "sans raison donnée"
    return Result("Palier supérieur demandé : il s'applique dès ta prochaine étape. Rien n'est à refaire.")


async def list_agents(args: dict, ex: Exec) -> Result:
    rows = [{"agent_id": a.sid, "description": a.description, "busy": a.busy, "model": a.model,
             "level": a.asked_level, "turns": a.session.turns(), "depth": a.depth}
            for a in ex.engine.agents.values() if a.parent_sid == ex.agent.sid]
    return Result("\n".join(f"{r['agent_id']} · {'busy' if r['busy'] else 'idle'} · {r['turns']} turn(s) · {r['description']}"
                            for r in rows) or "no sub-agent in this conversation", value=rows)


def register(reg) -> None:
    s = {"type": "string"}
    reg.add(Tool("subagent",
                 "Delegate a self-contained task to a sub-agent with its own context (it does not see this "
                 "conversation: write everything it needs in prompt). Worth it for a long independent part (about ten "
                 "steps or more; several at the same time with run_in_background=true), or for one hard point that needs a "
                 "stronger model than yours. For short readings or one or two actions, do it yourself: each sub-agent pays "
                 "for a whole context, and four short ones cost twice the same work done alone. You answer for its work: check what it "
                 "returns before using it. level = the tier that serves it, above or below yours: L1 = checks, readings, "
                 "small edits; L2 = work in several steps; L3 = difficult or high stakes, for that point only. Omit level "
                 "and Decision judges the mission; the Router picks the model. model = the speciality, when the mission is "
                 "a real piece of work in one: medical, legal, finance, science, engineering, strategy, cybersecurity "
                 "(advice, analysis); frontend, ui_component, fullstack, mobile_app, gamedev, 3d, dataviz, svg (building); "
                 "coding, document, writing. Its best model runs on the owner's subscriptions. Omit model for anything else; a "
                 "light mission keeps the general tier. agent = a module whose own agent should do "
                 "it — \"router\": the Router itself, Walter's sub-agent that maintains the Walter Router (models per "
                 "poste, subscriptions, rankings, prices): it understands the module, diagnoses, explains, advises, "
                 "repairs. run_in_background=true returns at once; you are woken with its answer.",
                 obj({"description": {"type": "string", "description": "3-6 words shown to the owner."},
                      "prompt": {"type": "string", "description": "The complete mission."},
                      "run_in_background": {"type": "boolean"},
                      "provider": {"type": "string", "enum": ["walter"]},
                      "level": {"type": "string", "enum": list(LEVELS), "description": "Tier of the sub-agent."},
                      "model": {"type": "string", "description": "A speciality."},
                      "agent": {"type": "string", "description": "A module's own agent (router)."},
                      "reasoning_effort": {"type": "string", "enum": list(EFFORTS)}},
                     ["description", "prompt"]), subagent))
    reg.add(Tool("send_message", "Send a follow-up to one of your sub-agents (by agent_id); an idle one answers it.",
                 obj({"agent_id": s, "message": s}, ["agent_id", "message"]), send_message))
    reg.add(Tool("interrupt_agent", "Stop what one of your sub-agents is doing.",
                 obj({"agent_id": s, "reason": s}, ["agent_id"]), interrupt_agent))
    reg.add(Tool("raise_level", "Continue this turn on the next tier up (L1 → L2 → L3) when the work turns out to be beyond "
                 "the current one: a stronger model takes over from the next step, with everything done so far. For one "
                 "isolated hard point, a sub-agent with level=\"L3\" costs less.",
                 obj({"reason": {"type": "string", "description": "What is beyond the current tier, in one sentence."}}, ["reason"]),
                 raise_tier))
    reg.add(Tool("list_agents", "List your sub-agents (id, state, description).", obj({}), list_agents, parallel=True))
