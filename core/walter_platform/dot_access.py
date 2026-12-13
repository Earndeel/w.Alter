"""Closed external Dot capability profile. Display choices never grant permission."""
import re
import tomllib
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "config" / "toolsets.toml"
PROOF = re.compile(r"(?:event:)?[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z", re.I)
TURN_SCOPE = re.compile(r"[A-Za-z0-9_:.@/+\-]{1,256}\Z")
COST_LOCKED = frozenset(("memory_reflect", "walter_browse"))

def profile(path=CONFIG):
    doc = tomllib.loads(Path(path).read_text())
    section = doc["clients"]["dot"]
    if section["toolset"] != "external" or section["sealed"] is not True:
        raise ValueError("unsealed Dot policy")
    tools = doc["toolsets"]["external"]
    if not isinstance(tools, list) or not all(isinstance(t,str) and re.fullmatch(r"[a-z_]+",t) for t in tools):
        raise ValueError("invalid external toolset")
    disabled = set(section.get("disabled", [])) | COST_LOCKED
    if "walter_call" in tools:
        raise ValueError("the generic call is not an external capability")
    return [n for n in tools if n not in disabled]

def rule(name, args, *, profile_path=CONFIG):
    if name not in profile(profile_path):
        return "external.capability"
    if not isinstance(args, dict):
        return "external.arguments"
    def nonempty(field, short=600):
        v=args.get(field)
        return isinstance(v,str) and 3<=len(v.strip())<=short
    def small(default, cap, field="limit"):
        v=args.get(field,default)
        return type(v) is int and 1<=v<=cap
    if name in ("memory_search","memory_context","memory_recall"):
        if not nonempty("query") or args.get("history") or args.get("include_profile"):
            return "external.memory_scope"
        if name=="memory_search" and not small(10,10):
            return "external.memory_scope"
        if name=="memory_recall" and not small(2048,2048,"max_tokens"):
            return "external.memory_scope"
    if name=="memory_events":
        eid=args.get("event_id","")
        if not (eid and isinstance(eid,str) and PROOF.fullmatch(eid)) and not (
            nonempty("text") or nonempty("thread_id") or (nonempty("source") and nonempty("since") and nonempty("until"))
        ):
            return "external.memory_scope"
        if not small(20,20):
            return "external.memory_scope"
    if name=="person_lookup" and not nonempty("name",100):
        return "external.memory_scope"
    if name=="memory_view" and (
        not re.fullmatch(r"derived:[0-9a-f-]{36}",str(args.get("key","")),re.I)
        or args.get("query") or args.get("dimension") or not small(1500,1500,"max_tokens")
    ):
        return "external.memory_scope"
    if name=="memory_learn":
        proof=args.get("proof")
        if (not nonempty("statement",500) or not isinstance(proof,list) or not 1<=len(proof)<=5
            or not all(isinstance(x,str) and PROOF.fullmatch(x) for x in proof)):
            return "external.proof_required"
    if name=="logs_search" and (args.get("runtime")!="dot" or not small(20,20)):
        return "external.log_scope"
    if name=="finance_totals" and not (nonempty("since") and nonempty("until")):
        return "external.finance_scope"
    if name=="tasks_list" and (not nonempty("thread_id") or not small(10,10)):
        return "external.task_scope"
    if name=="vault_search" and (not (nonempty("text") or nonempty("thread") or nonempty("event_id"))
        or not small(20,20)):
        return "external.vault_scope"
    if name=="module_guide" and str(args.get("path","")).split("/",1)[0] in ("secrets","soul"):
        return "external.module_scope"
    return None
