"""Durable request/response receipt boundary for approved native transports.

This does not dispatch anything. The external native adapter must observe the
delivered user-message text and ordinal, not merely the draft composer, before
passing a response. Never retry an uncertain delivery automatically.
"""
from .runner import replay, add, raw_hash, canonical, now, save, read
from pathlib import Path
import argparse

def prepare(run):
    request, _ = replay(run)
    if not request:
        raise ValueError("terminal run")
    text = request["prompt"] + "\n\nInput:\n" + canonical(request["packet"])
    return {"run_id":run["run_id"],"session":run["session"],
            "turn":len(run["turns"])+1,"request_sha256":request["request_sha256"],
            "text":text,"text_sha256":raw_hash(text),"status":"prepared","prepared_at":now()}

def verify_delivery(run, outbox, observed_session, delivered_text, ordinal):
    current = prepare(run)
    for key in ("run_id","session","turn","request_sha256","text_sha256","text"):
        if outbox[key] != current[key]:
            raise ValueError("outbox no longer matches run")
    if observed_session != outbox["session"]:
        raise ValueError("wrong native session")
    if type(ordinal) is not int or ordinal != outbox["turn"]:
        raise ValueError("native turn count mismatch; interrupted")
    if delivered_text != outbox["text"]:
        raise ValueError("native delivered text mismatch; interrupted")
    return {**outbox,"status":"delivery_verified","native_turn":ordinal,
            "observed_text_sha256":raw_hash(delivered_text),"verified_at":now()}

def accept_response(run, delivery, raw):
    if delivery["status"]!="delivery_verified" or delivery["observed_text_sha256"]!=delivery["text_sha256"]:
        raise ValueError("unverified native delivery")
    if delivery["run_id"]!=run["run_id"] or delivery["session"]!=run["session"]:
        raise ValueError("wrong run/session")
    if delivery["native_turn"]!=delivery["turn"]:
        raise ValueError("native turn mismatch")
    expected, _=replay(run)
    if expected and expected["request_sha256"]!=delivery["request_sha256"]:
        existing=[t for t in run["turns"] if t["request_sha256"]==delivery["request_sha256"]]
        if len(existing)==1 and existing[0]["raw"]==raw:
            return False
        raise ValueError("stale delivery")
    changed=add(run,delivery["request_sha256"],raw)
    if changed:
        run["turns"][-1]["native_delivery"]={k:delivery[k] for k in ("native_turn","observed_text_sha256","verified_at")}
    return changed

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("prepare");a.add_argument("run",type=Path);a.add_argument("outbox",type=Path)
    a=sub.add_parser("verify");a.add_argument("run",type=Path);a.add_argument("outbox",type=Path);a.add_argument("session");a.add_argument("ordinal",type=int);a.add_argument("delivered",type=Path)
    a=sub.add_parser("accept");a.add_argument("run",type=Path);a.add_argument("outbox",type=Path);a.add_argument("reply",type=Path)
    q=p.parse_args();run=read(q.run)
    if q.command=="prepare":
        if q.outbox.exists(): raise SystemExit("existing outbox; inspect before any send")
        out=prepare(run);save(q.outbox,out);print(canonical(out))
    elif q.command=="verify":
        out=verify_delivery(run,read(q.outbox),q.session,q.delivered.read_bytes().decode("utf-8"),q.ordinal)
        save(q.outbox,out);print(canonical({"status":out["status"],"turn":out["turn"]}))
    else:
        out=read(q.outbox);changed=accept_response(run,out,q.reply.read_bytes().decode("utf-8"))
        if changed:save(q.run,run)
        print(canonical({"added":changed,"turns":len(run["turns"])}))
if __name__=="__main__": main()
