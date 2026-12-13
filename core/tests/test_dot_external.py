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

@pytest.mark.parametrize("name",["walter_call","walter_run","secret_reference","browser_session","voice_call","computer_use"])
def test_never_external(name):
    assert check(name,{"tool":"module_guide","arguments":{}})["decision"]=="deny"

def test_native_tools_and_read_only_browse():
    assert check("memory_reflect",{"question":"A test"})["decision"]=="allow"
    assert check("walter_profile",{})["decision"]=="allow"
    assert check("person_lookup",{"name":"A supplied person"})["decision"]=="allow"
    assert check("memory_view",{"key":"person:A supplied person","depth":"state"})["decision"]=="allow"
    assert check("walter_browse",{"query":"a public query"})["decision"]=="allow"
    for route in ({"query":"a public query","session_id":"owner"},{"url":"https://example.com","content_only":True}):
        assert check("walter_browse",route)["decision"]=="deny"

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

def test_logs_bound_to_exact_session(monkeypatch):
    monkeypatch.setenv("WALTER_EXTERNAL_LOG_SESSION",SID)
    assert check("logs_search",{"query":"scope"})["decision"]=="allow"
    assert check("logs_search",{"session":SID[8:]})["decision"]=="deny"
    assert check("logs_search",{"runtime":"codex"})["decision"]=="deny"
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
    assert not any(v in text for v in ("VALUE_X","VALUE_Y","VALUE_Z","VALUE_W","user-qa@example.org"))
    assert "user-qa@example.org" in external_journal.clean(data)["safe"]["email"]

def test_missing_audit_does_not_dispatch():
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    class Down:
        mission="m";session=SID;transport="local-stdio"
        def write(self,*a,**kw):raise OSError("no audit")
    b=d["Backend"](SID)
    r=d["operation"]({"op":"list"},Down(),b)
    assert r["error"]=="audit_unavailable" and b.p is None
