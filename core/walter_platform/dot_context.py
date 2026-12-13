"""Native Context pack in an isolated caller process (no retained pack or shared-service change)."""
import json
import os
import re
import sys
import uuid

from walter_platform.paths import module_root

sys.dont_write_bytecode=True
os.environ["WALTER_CLOUD_CEILING"]="cloud_allowed"
sys.path[:0]=[str(module_root("context")),str(module_root("memory"))]

def run(q, turn):
    from walter_memory import privacy,relation,context as memory_context
    from walter_memory.db import connection
    from walter_context.preflight.__main__ import handle

    if not isinstance(q,str) or not 3<=len(q.strip())<=600:
        return {"status":"refused_privacy","mode":"native_dot","text":""}
    categories={cat for cat,_ in privacy.detect(q)}
    with connection() as conn:
        cls,_=privacy.classify(conn,{"source":"dot","event_type":"user/message",
                                     "categories":categories})
    # Stage the provider-backed parity path on a recognised technical scope. Neither request args
    # nor an absent detection are authority to transmit private material.
    if (cls!="cloud_allowed" or categories or privacy.mask_secrets(q)!=q or
        not re.search(r"\bwalter(?:-dot)?\b",q,re.I)):
        return {"status":"refused_privacy","mode":"native_dot","text":""}
    # Native relation's legacy CLOUD constant also includes redacted_cloud. Tighten the
    # source query in this isolated process only, and omit the legacy Kardex account card.
    relation.CLOUD=["cloud_allowed"]
    relation.LOCAL=["cloud_allowed"]
    memory_context._card_lines=lambda _eid: []
    # This is the same native assembler as the warm service. The local warm bit skips the persisted
    # preflight row (which would otherwise contain message_head and pack_text) and any degraded bus signal.
    plan,row=handle({"turn_id":turn,"message":q,"runtime":"dot","privacy_class":"cloud_allowed",
                     "exclude_blocks":["capabilities"]},False,want_pack=True,warm=True)
    if row.get("error") or plan is None:
        return {"status":"unavailable","mode":"native_dot"}
    decision=plan.get("decision") or {}
    body=privacy.mask_secrets(str(row.get("pack_text") or ""))
    return {"status":"ok","mode":"native_dot","degraded": bool(row.get("degraded")),
            "context_level":plan.get("level"),
            "decision_model":decision.get("model") if isinstance(decision.get("model"),str) else None,
            "decision_skipped":bool(decision.get("skipped") or plan.get("fast_path")),
            "truncated":len(body)>12000,"text":body[:12000]}

def main():
    try:
        req=json.load(sys.stdin)
        if req.get("op")=="recall":
            from walter_memory import agent_memory
            agent_memory._kardex=lambda _q: []
            out=agent_memory.dispatch({"version":1,"method":"recall","caller":"dot","args":{
                "query":req["query"],"budget":req.get("budget","low"),
                "max_tokens":req.get("max_tokens",900),"rerank":False}})
        else:
            out=run(req["query"],"dot-context-"+str(uuid.uuid4()))
    except Exception:
        out={"status":"unavailable","mode":"native_dot"}
    print(json.dumps(out,ensure_ascii=False))

if __name__=="__main__":
    main()
