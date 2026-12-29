"""Exact delivered-message receipt for one-turn, fresh native judge-bench trials.

A native UI adapter supplies the observed message and final rendered answer;
this module neither logs in nor dispatches. Do not repeat uncertain sends.
"""
from pathlib import Path
from urllib.parse import urlsplit
from .runner import atom,digest,load,record

def native_record(root,row,*,surface,model,mode,session,observed_prompts,response,outcome="complete"):
    root=Path(root)
    if observed_prompts != [row["prompt"]]:
        raise ValueError("native session must contain exactly the expected single user prompt")
    if digest(observed_prompts[0])!=row["prompt_sha256"]:
        raise ValueError("delivered prompt hash mismatch")
    if not session or not urlsplit(session).scheme:
        raise ValueError("native session locator required")
    for p in (root/"receipts").glob("*.json"):
        x=load(p)
        if x["run_id"]!=row["run_id"] and x["source_locator"]==session:
            raise ValueError("native session already used for another experimental row")
    changed=record(root,row,surface=surface,model=model,mode=mode,outcome=outcome,response=response,source_locator=session)
    proof={"run_id":row["run_id"],"source_locator":session,"delivered_prompt_sha256":row["prompt_sha256"],
           "native_user_ordinal":1,"rendered_exact_prompt_match":True,"response_capture":"visible assistant final content; no hidden reasoning","response_sha256":digest(response)}
    path=root/"native_delivery"/(row["run_id"]+".json")
    if path.exists():
        old=load(path)
        for k in ("run_id","source_locator","delivered_prompt_sha256","native_user_ordinal","response_sha256"):
            if old[k]!=proof[k]: raise ValueError("existing native evidence differs")
    else: atom(path,proof)
    return changed
