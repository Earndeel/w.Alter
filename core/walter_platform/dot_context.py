"""Bound external transport to the installed warm Context preflight and canonical Memory reads."""
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime,timezone
from urllib.error import HTTPError,URLError
from urllib.request import Request,urlopen

from walter_platform.dot_access import same_session,proof_id
from walter_platform.external_journal import clean_string
from walter_platform.paths import module_root

sys.dont_write_bytecode=True
sys.path.insert(0,str(module_root("memory")))
HOST_URL="http://127.0.0.1:8897/preflight?inject=1"

def authorized_session(conn,client,session):
    if not same_session(session,client):
        return False
    return bool(conn.execute("select 1 from walter_logs.sessions where session_id=%s and runtime=%s",
                            (session,client)).fetchone())

def previous_turn(conn,client,session):
    if not authorized_session(conn,client,session):
        return None
    # Exact session ownership and latest *completed* turn, not the current turn/start or older runtimes.
    row=conn.execute("""select data->>'turn_id' turn from walter_logs.events where session_id=%s
                        and type='turn/end' order by seq desc limit 1""",(session,)).fetchone()
    if not row or not row.get("turn"):
        return None
    events=conn.execute("""select type,text,occurred_at,privacy_class from walter_logs.events where session_id=%s
                          and data->>'turn_id'=%s and type in ('user/message','assistant/message')
                          and text is not null order by seq""",(session,row["turn"])).fetchall()
    from walter_memory import privacy
    seen={e["type"]:e for e in events if privacy.cloud_readable(e["privacy_class"])}
    a,b=seen.get("user/message"),seen.get("assistant/message")
    if not a or not b:
        return None
    # Only prior display bodies, already sanitized on ingestion; classify the combined input again.
    return {"message":a["text"][:3000],"answer":b["text"][:3000],
            "age_s":max(0,(datetime.now(timezone.utc)-b["occurred_at"]).total_seconds())}

def prepare(q,client,session):
    from walter_memory import db,privacy
    if not isinstance(q,str) or not q.strip() or len(q)>6000 or not same_session(session,client):
        return None
    clean=clean_string(q)
    if not clean or clean!=q or any(k=="secret" for k,_ in privacy.detect(q)):
        return None
    with db.connection() as conn:
        if not authorized_session(conn,client,session):
            return None
        prev=previous_turn(conn,client,session)
        old=(prev["message"]+"\n"+prev["answer"]) if prev else ""
        categories={cat for cat,_ in privacy.detect(q+"\n"+old)}
        if "secret" in categories or clean_string(old)!=old:
            prev=None
            categories={cat for cat,_ in privacy.detect(q)}
        cls,_=privacy.classify(conn,{"source":client,"event_type":"user/message","categories":categories})
    if not privacy.model_may_receive(cls):
        return None
    # Native accepts the actual privacy class, not an unverified caller-supplied upgrade.
    if cls=="redacted_cloud" and privacy.pseudonymise():
        q,_=privacy.redact(q)
        if prev:
            prev={**prev,"message":privacy.redact(prev["message"])[0],"answer":privacy.redact(prev["answer"])[0]}
    return {"turn_id":"external-"+str(uuid.uuid4()),"runtime":client,"session_id":session,
            "message":q,"previous":prev or {"message":"","answer":"","age_s":1000000000.0,"explicit":False},
            "privacy_class":cls,"exclude_blocks":["capabilities"],
            "answer_within_ms":7000}

def _preflight_headers():
    hdr = {"Content-Type": "application/json"}
    tok = (os.environ.get("WALTER_CONTEXT_TOKEN") or "").strip()
    if not tok:
        try:
            from pathlib import Path
            from walter_platform import instance
            p = Path(instance.path("bootstrap", "context-preflight.token"))
            if p.is_file():
                tok = p.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    if tok:
        hdr["Authorization"] = f"Bearer {tok}"
    return hdr


def hot(req):
    try:
        q=Request(HOST_URL,data=json.dumps(req).encode(),headers=_preflight_headers())
        with urlopen(q,timeout=12) as reply:
            raw=reply.read(512_001)
        if len(raw)>512_000:
            return None
        out=json.loads(raw)
        plan=out.get("plan")
        if not isinstance(plan,dict) or out.get("error") or not isinstance(out.get("text"),(str,type(None))):
            return None
        dec=plan.get("decision") or {}
        pack=out.get("pack") or {}
        blocks=[]
        for b in pack.get("blocks") or []:
            if isinstance(b,dict) and isinstance(b.get("id"),str):
                blocks.append(b["id"])
        return {"status":"ok","mode":"native_preflight","degraded":bool(out.get("degraded")),
                "context_level":plan.get("level"),"decision_model":dec.get("model"),
                "blocks":blocks,"native_turn_id":req["turn_id"],"native_history":bool((req.get("previous") or {}).get("message")),
                "text":clean_string(out.get("text") or "")}
    except (ValueError,HTTPError,URLError,TimeoutError,OSError):
        return None

def context_query(q,client,session,flags=()):
    req=prepare(q,client,session)
    if req is None:
        return {"status":"refused_privacy","mode":"native_preflight","text":""}
    response=hot(req)
    if response is not None:
        return response
    # Same documented fallback as Walter. A succeeded-but-degraded native result isn't replayed.
    p=subprocess.run(["walter-memory","context",req["message"],"--no-profile"],capture_output=True,text=True,timeout=90)
    return {"status":"ok" if p.returncode==0 else "unavailable","mode":"legacy_context",
            "degraded":True,"text":clean_string(p.stdout) if p.returncode==0 else ""}

def visible_proofs(ids):
    from walter_memory import events
    return isinstance(ids,list) and 1<=len(ids)<=5 and all(proof_id(i) and events.count_events(event_id=proof_id(i),max_privacy="cloud_allowed")["count"]==1 for i in ids)

def native_logs(req,client,session):
    from walter_memory import db,logs,privacy
    allowed={"query","event_type","tool","since","until","limit"}
    args={k:v for k,v in req.items() if k in allowed}
    args["types"]=[args.pop("event_type")] if args.get("event_type") else None
    args.pop("event_type",None)
    args["limit"]=max(1,min(int(args.get("limit") or 20),100))
    with db.connection() as conn:
        if not authorized_session(conn,client,session):
            return {"status":"refused_privacy","results":[]}
        # Avoid the native helper's unscoped hidden count: do not return it.
        out=logs.search(conn,session=session,runtime=client,max_privacy=privacy.cloud_ceiling(),**args)
    return {"mode":out["mode"],"results":[r for r in out["results"] if r["session_id"]==session]}

def main():
    try:
        request=json.load(sys.stdin)
        client=os.environ.get("WALTER_CLIENT_TAG","")
        session=os.environ.get("WALTER_EXTERNAL_LOG_SESSION","")
        if not same_session(session,client):
            result={"status":"refused_privacy","mode":"external_scope"}
        elif request.get("op")=="proof":
            result={"status":"ok","visible":visible_proofs(request["proof"])}
        elif request.get("op")=="logs":
            result=native_logs(request["args"],client,session)
        else:
            result=context_query(request["query"],client,session)
    except Exception:
        result={"status":"unavailable","mode":"external_adapter","degraded":True}
    print(json.dumps(result,ensure_ascii=False,default=str))

if __name__=="__main__":
    main()
