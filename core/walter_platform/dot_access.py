"""Contract and safety checks for sealed external MCP principals (configured server-side)."""
import re
import tomllib
import uuid
from pathlib import Path

CONFIG=Path(__file__).resolve().parents[1]/"config"/"toolsets.toml"
TAG=re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")
NEVER=frozenset(("walter_call","walter_run","secret_search","secret_reference","browser_session",
                 "computer_use","vault_get","vault_put","voice_call","beeper_send_message","memory_retain",
                 "memory_correct","skill_propose","skill_patch"))

def _config(path=None):
    return tomllib.loads(Path(path or CONFIG).read_text())

def sealed(client,path=None):
    own=_config(path).get("clients",{}).get(client,{})
    return own.get("sealed") is True

def profile(client,path=None):
    doc=_config(path)
    own=doc["clients"][client]
    if not TAG.fullmatch(client) or own.get("sealed") is not True:
        raise ValueError("unsealed external profile")
    tools=doc["toolsets"][own["toolset"]]
    if not isinstance(tools,list) or not all(isinstance(t,str) and re.fullmatch(r"[a-z_]+",t) for t in tools):
        raise ValueError("invalid external toolset")
    if set(tools)&NEVER:
        raise ValueError("forbidden capability in external toolset")
    return list(dict.fromkeys(tools))

def same_session(session,client):
    if not isinstance(session,str) or not TAG.fullmatch(client):
        return False
    prefix=f"{client}/mcp/"
    if not session.startswith(prefix):
        return False
    try:
        u=uuid.UUID(session[len(prefix):])
        return u.int!=0 and session==prefix+str(u)
    except ValueError:
        return False

def proof_id(value):
    s=value.removeprefix("event:") if isinstance(value,str) else ""
    try:
        u=uuid.UUID(s)
        return str(u) if len(s)==36 and u.int!=0 else None
    except ValueError:
        return None

def rule(client,name,args,*,profile_path=None,session=None):
    if name in NEVER or name not in profile(client,profile_path):
        return "external.capability"
    if not isinstance(args,dict):
        return "external.arguments"
    if name=="memory_learn":
        proof,statement=args.get("proof"),args.get("statement")
        if (not isinstance(statement,str) or not 12<=len(statement.strip())<=1000 or
            not isinstance(proof,list) or not 1<=len(proof)<=5 or not all(proof_id(x) for x in proof)):
            return "external.proof_required"
    if name=="logs_search":
        if not same_session(session,client) or args.get("session",session)!=session or args.get("runtime",client)!=client:
            return "external.log_scope"
    if name=="walter_browse":
        # Public search is safe on the existing, stateless search door. Don't route direct
        # URLs through a browser/profile from this exposed principal.
        query=args.get("query")
        if (not isinstance(query,str) or not 2<=len(query.strip())<=500 or
            args.get("mode","auto")!="auto" or any(args.get(k) for k in ("url","profile","capability","session_id",
            "expected_fields","required_fields","content_only","objective"))):
            return "external.public_search_only"
    return None
