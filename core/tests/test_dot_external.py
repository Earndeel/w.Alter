"""External profile, previous-turn provenance and payload sanitising; no live model calls."""
import json
import pathlib
import runpy
import sys
from contextlib import nullcontext

import pytest

from walter_capabilities import client_profile
from walter_platform import dot_access,external_journal

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"security"))
from walter_security import mcp_guard,policy

SID="dot/mcp/31f174f8-c274-4939-94d2-5de279d4dfea"
EID="event:31f174f8-c274-4939-94d2-5de279d4dfea"

def check(name,args,client="dot"):
    return mcp_guard.check(policy.load(),client,name,args)

def test_external_profile_can_add_another_principal_by_config(monkeypatch,tmp_path):
    monkeypatch.setenv("WALTER_TOOLSET","all")
    config=tmp_path/"tools.toml"
    config.write_text(dot_access.CONFIG.read_text()+"\n[clients.secondary]\ntoolset='external'\nsealed=true\n")
    monkeypatch.setattr(dot_access,"CONFIG",config)
    p=client_profile("secondary",config)
    assert p["sealed"] and "memory_reflect" in p["toolset"] and "walter_call" not in p["toolset"]
    d={**policy.load(),"mcp_clients":{**policy.load()["mcp_clients"],"secondary":"external"}}
    assert mcp_guard.check(d,"secondary","module_guide",{"path":"core"})["decision"]=="allow"
    assert mcp_guard.check(d,"secondary","walter_call",{"tool":"module_guide"})["decision"]=="deny"

# ── Dot since 13/12/2026 (Monsieur: « il devrait pas être limité », « avec les secrets »): every tool, preset dev ──
@pytest.mark.parametrize("name",["walter_call","walter_run","secret_search","secret_reference","browser_session",
                                 "computer_use","vault_get","memory_retain","skill_patch"])
def test_dot_has_every_tool_like_claude_code(name):
    assert policy.load()["mcp_clients"]["dot"]=="dev"
    assert check(name,{"tool":"module_guide","arguments":{}})["decision"]!="deny"
    assert check(name,{"tool":"module_guide","arguments":{}})["decision"]==check(name,{"tool":"module_guide","arguments":{}},"claude_code")["decision"]

def test_dot_keeps_its_identity_door():
    p=client_profile("dot")
    assert p["toolset"] is None and p.get("door")=="external" and not p.get("sealed") and p["module_layer"]=="m0"
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    assert d["full_access"]() and d["allowed"]("secret_search") and d["allowed"]("walter_run") and not d["allowed"]("x y")

def test_never_paths_still_apply_to_dot():
    """Walter's never-list (bootstrap keys, .env, SSH keys…) binds every client, Walter included."""
    out=check("vault_put",{"path":"/root/.ssh/id_ed25519"})
    assert out["decision"]==check("vault_put",{"path":"/root/.ssh/id_ed25519"},"claude_code")["decision"]


# ── The sealed profile stays available for a future principal (tested on a configured one) ──
SEALED="sealedx"
SEALED_SID="sealedx/mcp/31f174f8-c274-4939-94d2-5de279d4dfea"

@pytest.fixture
def sealed_check(monkeypatch,tmp_path):
    config=tmp_path/"tools.toml"
    config.write_text(dot_access.CONFIG.read_text()+f"\n[clients.{SEALED}]\ntoolset='external'\nsealed=true\n")
    monkeypatch.setattr(dot_access,"CONFIG",config)
    d={**policy.load(),"mcp_clients":{**policy.load()["mcp_clients"],SEALED:"external"}}
    return lambda name,args: mcp_guard.check(d,SEALED,name,args)

@pytest.mark.parametrize("name",["walter_call","walter_run","secret_reference","browser_session","voice_call","computer_use"])
def test_never_external(sealed_check,name):
    assert sealed_check(name,{"tool":"module_guide","arguments":{}})["decision"]=="deny"

def test_native_tools_and_read_only_browse(sealed_check):
    assert sealed_check("memory_reflect",{"question":"A test"})["decision"]=="allow"
    assert sealed_check("walter_profile",{})["decision"]=="allow"
    assert sealed_check("person_lookup",{"name":"A supplied person"})["decision"]=="allow"
    assert sealed_check("memory_view",{"key":"person:A supplied person","depth":"state"})["decision"]=="allow"
    assert sealed_check("walter_browse",{"query":"a public query"})["decision"]=="allow"
    for route in ({"query":"a public query","session_id":"owner"},{"url":"https://example.com","content_only":True}):
        assert sealed_check("walter_browse",route)["decision"]=="deny"

def test_proof_is_native_readable_not_same_mission(monkeypatch):
    from walter_platform import dot_context
    from walter_memory import events
    calls=[]
    def count(**kw):
        calls.append(kw)
        return {"count":1}
    monkeypatch.setattr(events,"count_events",count)
    assert check("memory_learn",{"statement":"A test statement with proof.","proof":[EID]})["decision"]=="allow"
    assert dot_context.visible_proofs([EID]) and calls==[{"event_id":EID[6:],"max_privacy":"cloud_allowed"}]
    assert not dot_context.visible_proofs([])

def test_logs_bound_to_exact_session(monkeypatch,sealed_check):
    monkeypatch.setenv("WALTER_EXTERNAL_LOG_SESSION",SEALED_SID)
    assert sealed_check("logs_search",{"query":"scope"})["decision"]=="allow"
    assert sealed_check("logs_search",{"session":SEALED_SID[12:]})["decision"]=="deny"
    assert sealed_check("logs_search",{"runtime":"codex"})["decision"]=="deny"
    from walter_platform import dot_context
    from walter_memory import logs,db
    monkeypatch.setattr(db,"connection",lambda: nullcontext(object()))
    monkeypatch.setattr(dot_context,"authorized_session",lambda *_:True)
    def search(_conn,**kw):
        assert kw["session"]==SID and kw["runtime"]=="dot"
        return {"mode":"fts","hidden_local_only":999,"results":[{"session_id":SID},{"session_id":"not-owned"}]}
    monkeypatch.setattr(logs,"search",search)
    assert dot_context.native_logs({"query":"demo"},"dot",SID)=={"mode":"fts","results":[{"session_id":SID}]}

def test_previous_opt_out_is_explicit_and_only_completed_history(monkeypatch):
    from walter_platform import dot_context
    from walter_memory import db,privacy
    monkeypatch.setattr(db,"connection",lambda: nullcontext(object()))
    monkeypatch.setattr(dot_context,"authorized_session",lambda *_:True)
    monkeypatch.setattr(dot_context,"clean_string",lambda x:x)
    monkeypatch.setattr(privacy,"detect",lambda _:[])
    monkeypatch.setattr(privacy,"classify",lambda *_:("cloud_allowed",[]))
    monkeypatch.setattr(dot_context,"previous_turn",lambda *_:None)
    q=dot_context.prepare("une question sur un sujet personnel","dot",SID)
    assert q["session_id"]==SID and "run_id" not in q and q["exclude_blocks"]==["capabilities"]
    assert isinstance(q["previous"],dict) and q["previous"] and not q["previous"]["message"]
    monkeypatch.setattr(dot_context,"previous_turn",lambda *_:{"message":"older visible","answer":"previous visible reply","age_s":9})
    q=dot_context.prepare("une autre question personnelle","dot",SID)
    assert q["previous"]["answer"]=="previous visible reply"

def test_recursive_sanitization_covers_sensitive_keys_and_tokens(monkeypatch):
    from walter_memory import logs
    monkeypatch.setattr(logs,"vault_scrub",lambda t:t)
    data={"safe":{"name":"visible fact","headers":{"Authorization":"VALUE_X"},"nested":[{"ACCESS_TOKEN":"VALUE_Y"}],
                  "email":"user-qa@example.org","link":"https://example.com/path?token=VALUE_Z",
                  "private_reasoning":"VALUE_W"},"receipt":"opaque"}
    text=external_journal.payload(data)
    assert "visible fact" in text and "opaque" in text
    assert not any(v in text for v in ("VALUE_X","VALUE_Y","VALUE_Z","VALUE_W"))
    assert "user-qa@example.org" in text
    assert "?token=" in text and "https://example.com/path" in text

def test_missing_audit_does_not_dispatch():
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    class Down:
        mission="m";session=SID;transport="local-stdio"
        def write(self,*a,**kw):raise OSError("no audit")
    b=d["Backend"](SID)
    r=d["operation"]({"op":"list"},Down(),b)
    assert r["error"]=="audit_unavailable" and b.p is None


def test_native_pack_and_visible_turn_journal_keep_faithful_bodies(monkeypatch):
    from walter_memory import logs
    monkeypatch.setattr(logs,"vault_scrub",lambda t:t)
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    stamp="2026-12-13 07:28:09.123456+00:00"
    event="20261213-1234-4234-8234-123456789012"
    header=f"{stamp} event:{event} agent: example-qa@example.org +1 202-555-0142"
    pack="X"*16001+"\n"+header
    target={"mode":"native_preflight","text":pack,"blocks":["memory"],"extra":[{"token":"Xqa","handle":"qa-handle"}]}
    class Sink:
        mission="m";session=SID;transport="local-stdio"
        def __init__(self):
            self.rows=[]
        def write(self,*a,**kw):
            # Apply Writer's native second pass to the actual stored JSON.
            self.rows.append((a,logs.mask(kw["text"])))
    sink=Sink()
    out=d["operation"]({"op":"call","name":"memory_context","arguments":{"query":header}},sink,d["Backend"](SID),
                       dispatcher=lambda *_:{"result":target})
    result=json.loads(sink.rows[-1][1])
    assert out["ok"] and out["audit"]["committed"]
    assert result["text"]==pack and "[PHONE_" not in sink.rows[-1][1]
    assert result["extra"]==[{"token":"«secret»","handle":"qa-handle"}]
    assert json.loads(sink.rows[0][1])["query"]==header
    assert external_journal.display(pack)==pack and len(pack)>d["REQUEST_LIMIT"]-1024
    assert external_journal.display("x\0y")=="xy"
    assert d["FRAME_LIMIT"]>d["REQUEST_LIMIT"]


def test_external_session_is_written_at_strictest_native_class():
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    calls=[]
    class Writer:
        def session(self,*a,**kw):
            calls.append((a,kw))
    d["Audit"]("m","ssh-forced").session_record(Writer())
    assert calls[0][1]["privacy_class"]=="local_only"
    assert calls[0][1]["meta"]["retention_scope"]=="owner_native_log"


def test_embedded_json_and_url_secrets_keep_ordinary_identifiers(monkeypatch):
    from walter_memory import logs
    monkeypatch.setattr(logs,"vault_scrub",lambda t:t)
    data={"json":json.dumps({"x":{"password":"Abc","username":"normal-user","account":"team-example"}}),
          "url":"https://u:short@example.org/p?page=1&sig=xyz#tab"}
    logged=json.loads(logs.mask(external_journal.payload(data)))
    assert json.loads(logged["json"])=={"x":{"password":"«secret»","username":"normal-user","account":"team-example"}}
    assert logged["url"]=="https://example.org/p?page=1&sig=«secret»#tab"
    assert "Abc" not in logged["json"] and "short" not in logged["url"]


def test_tools_do_not_inherit_the_audit_statement_limit():
    """13/12/2026: PGOPTIONS statement_timeout=5000 reached walter-memory through the tool backend; Memory reads the
    engine answers in 6-7 s failed for Dot only."""
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    env=d["child_env"](SID)
    assert "PGOPTIONS" not in env and env["PGCONNECT_TIMEOUT"]=="3"


def test_a_rejected_tool_answers_a_short_masked_reason():
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    err=("Walter Memory error: Traceback (most recent call last):\n  File \"/walter/x.py\", line 3\n"
         "psycopg.errors.QueryCanceled: canceling statement due to statement timeout")
    assert d["upstream_reason"](err)=="psycopg.errors.QueryCanceled: canceling statement due to statement timeout"
    assert d["upstream_reason"]({"ok":False,"error":"no view project:x"})=="no view project:x"
    leaked=d["upstream_reason"]("Walter Memory error: bad key sk-abcdefghijklmnopqrstuvwx1234 in /root/a/b.py")
    assert "sk-abcdefghijklmnopqrstuvwx1234" not in leaked and "/root" not in leaked
    assert len(d["upstream_reason"]("x"*1000))<=240


def test_tool_gateway_narrows_only_clients_without_a_full_preset():
    d=runpy.run_path(str(ROOT/"bin"/"walter-tools"))
    assert d["_full_client"]("dot") and d["_full_client"]("claude_code")
    assert not d["_full_client"]("walter-tools") and not d["_full_client"]("unknown-runtime")
