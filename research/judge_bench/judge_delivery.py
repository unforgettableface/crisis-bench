"""Versioned development judge wrapper; retain raw invalid outputs, never repair."""
import json
from .runner import HERE,validate_score,digest

def request(packet):
    if set(packet)!={"blind_id","prompt","response"}:
        raise ValueError("blinding contract")
    return (HERE/"JUDGE_PROMPT_V2.txt").read_text().strip()+"\n\n"+(HERE/"RUBRIC.md").read_text().strip()+"\n\n"+json.dumps(packet,ensure_ascii=False,separators=(",",":"),sort_keys=True)

def decode(packet,raw,judge_route):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result: raise ValueError("duplicate key")
            result[k]=v
        return result
    obj=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(obj,dict) or set(obj)!={"blind_id","scores","rationale"}:
        raise ValueError("judge envelope mismatch")
    if obj["blind_id"]!=packet["blind_id"]:
        raise ValueError("wrong blind ID")
    obj["judge_route"]=judge_route
    validate_score(obj)
    return obj
