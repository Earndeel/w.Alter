"""Dot profile: no model calls, fixture imports only, never the production database."""
import importlib
import json
import pathlib
import runpy
import sys
from contextlib import nullcontext

import pytest

from walter_capabilities import client_profile
from walter_platform import dot_access

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"security"))
from walter_security import mcp_guard,policy


def check(name,args,client="dot"):
    return mcp_guard.check(policy.load(),client,name,args)


def test_dot_profile_closed_even_with_environment_override(monkeypatch):
    monkeypatch.setenv("WALTER_TOOLSET","all")
    d=client_profile("dot")
    assert d["name"]=="external" and d["sealed"]
    assert "module_guide" in d["toolset"]
    assert "walter_call" not in d["toolset"] and "memory_reflect" not in d["toolset"]
    assert not client_profile("claude").get("sealed",False)


@pytest.mark.parametrize("name",["walter_call","walter_run","browser_session","computer_use","secret_search",
                                  "voice_call","beeper_send_message","memory_retain","walter_browse","memory_reflect"])
def test_sensitive_tools_denied_even_if_argument_indicates_read(name):
    assert check(name,{"tool":"module_guide","arguments":{"path":"core"}})["decision"]=="deny"


def test_read_checks_scope_not_caller_claim():
    assert check("module_guide",{"path":"memory"})["decision"]=="allow"
    assert check("memory_events",{})["decision"]=="deny"
    assert check("memory_events",{"text":"version"})["decision"]=="allow"
    assert check("logs_search",{"runtime":"codex"})["decision"]=="deny"
    assert check("memory_learn",{"statement":"A durable fact without proof."})["decision"]=="deny"
    assert check("memory_view",{"key":"person:Test","depth":"state"})["decision"]=="deny"
    assert check("memory_view",{"key":"derived:31f174f8-c274-4939-94d2-5de279d4dfea"})["decision"]=="allow"


def test_native_context_classifies_before_any_planner(monkeypatch):
    with monkeypatch.context() as mp:
        mp.setenv("WALTER_CLOUD_CEILING","cloud_allowed")
        d=importlib.import_module("walter_platform.dot_context")
        from walter_memory import db,privacy
        from walter_context.preflight import __main__ as real
        mp.setattr(db,"connection",lambda: nullcontext(object()))
        mp.setattr(privacy,"detect",lambda _q:[])
        mp.setattr(privacy,"mask_secrets",lambda q:q)
        invoked=[]
        def mock(*args,**kw):
            invoked.append((args,kw))
            return {"level":"L2","decision":{"model":"decision-test"}},{"pack_text":"a"*12001}
        mp.setattr(real,"handle",mock)
        mp.setattr(privacy,"classify",lambda *_:("redacted_cloud",[]))
        assert d.run("Quel est le rôle de walter-dot ?","test")["status"]=="refused_privacy" and not invoked
        mp.setattr(privacy,"classify",lambda *_:("cloud_allowed",[]))
        assert d.run("Quel est le rôle de mon interlocuteur ?","test")["status"]=="refused_privacy" and not invoked
        from walter_memory import relation,context
        mp.setattr(relation,"CLOUD",relation.CLOUD)
        mp.setattr(relation,"LOCAL",relation.LOCAL)
        mp.setattr(context,"_card_lines",context._card_lines)
        out=d.run("Quel est le rôle de walter-dot ?","test")
        assert out["mode"]=="native_dot" and out["truncated"] is True and len(out["text"])==12000
        assert invoked[0][1]=={"want_pack":True,"warm":True}
        assert "run_id" not in invoked[0][0][0]


def test_proof_must_be_read_and_audit_failure_is_closed(monkeypatch):
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    writer=d["Backend"]()
    op=d["Failure"]
    with pytest.raises(op) as exc:
        d["dispatch"]({"op":"call","name":"memory_learn","arguments":{"statement":"A fact with no approved evidence.",
                      "proof":["event:31f174f8-c274-4939-94d2-5de279d4dfea"]}},writer,lambda *_:None)
    assert exc.value.code=="proof_not_read_in_mission" and writer.p is None
    class Down:
        mission="m";session="s";transport="local-stdio"
        def write(self,*args,**kwargs):raise OSError("no audit")
    result=d["operation"]({"op":"list"},Down(),writer)
    assert result["error"]=="audit_unavailable" and writer.p is None
    assert "raw" not in json.dumps(result)


def test_control_log_never_accepts_free_text_fields():
    d=runpy.run_path(str(ROOT/"bin"/"walter-dot"))
    assert d["recorded_args"]({"name":"module_guide","arguments":{"path":"core"}})=='{"path":"core"}'
    assert d["recorded_args"]({"name":"module_guide","arguments":{"path":"core","payload":"private"}}) is None
    assert d["recorded_args"]({"name":"memory_search","arguments":{"query":"private"}}) is None
    assert d["recorded_args"]({"name":"module_guide","arguments":{"path":"opaqueSecretLookingToken"}}) is None
    assert d["recorded_args"]({"name":"module_guide","arguments":{"path":{"secret":"private"}}}) is None
    assert set(d["SUMMARY_CODES"])=={"catalogue","local_memory","refused","privacy","none"}
