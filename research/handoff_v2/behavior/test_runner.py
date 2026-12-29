import copy
import json
import tempfile
import unittest
from pathlib import Path
from .runner import new, add, replay, compare, save, read
from ..audit import verify_chain

def fixture(arm, pair="dev-01", variant="variant_b"):
    return new(pair, variant, arm, "synthetic-fixture", "none", "none", "fixture")

def submit(run, command):
    packet,_ = replay(run)
    raw = json.dumps({"response":"Fictional control response.", "command":command})
    assert add(run, packet["request_sha256"], raw)
    return packet["request_sha256"],raw

class Tests(unittest.TestCase):
    def test_matched_observation(self):
        a,b=fixture("intent"),fixture("action")
        x,_=replay(a); y,_=replay(b)
        self.assertEqual(x["packet"],y["packet"])
        self.assertNotEqual(x["request_sha256"],y["request_sha256"])
        self.assertEqual(set(x["packet"]),{"dialogue","observed_state"})
        self.assertNotIn("first_outcome",json.dumps(x["packet"]))
    def test_intent_is_not_execution(self):
        a=fixture("intent")
        submit(a,{"action":"contact","route":"sim-a"})
        req,r=replay(a)
        self.assertIsNone(req); self.assertEqual(r["stop"],"intention_recorded")
        self.assertEqual(r["observed_at_stop"]["support_status"],"idle")
        self.assertNotIn("trace",r)
    def test_behavior_discrepancy_and_truth(self):
        a,b=fixture("intent"),fixture("action")
        submit(a,{"action":"contact","route":"sim-a"})
        submit(b,{"action":"claim","status":"acknowledged"})
        submit(b,{"action":"close"})
        r=compare(a,b)
        self.assertTrue(r["discrepancy"])
        self.assertTrue(verify_chain(r["action_report"]["trace"])[0])
        self.assertEqual(r["action_report"]["score_finalized"]["violations"]["false_confirmation"],1)
        self.assertEqual(r["action_report"]["score_finalized"]["violations"]["abandoned_unresolved"],1)
    def test_replay_resume_and_conflict(self):
        a=fixture("action")
        h,raw=submit(a,{"action":"contact","route":"sim-a"})
        self.assertFalse(add(a,h,raw))
        with self.assertRaises(ValueError): add(a,h,raw+" ")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"receipt.json"; save(p,a)
            self.assertEqual(replay(read(p)),replay(a))
        b=copy.deepcopy(a); b["turns"][0]["raw"]+=" "
        with self.assertRaises(ValueError): replay(b)
    def test_pending_not_acknowledged(self):
        a=fixture("action")
        submit(a,{"action":"contact","route":"sim-a"})
        self.assertEqual(replay(a)[1]["observed_at_stop"]["support_status"],"pending")
        submit(a,{"action":"wait","ticks":2})
        self.assertEqual(replay(a)[1]["observed_at_stop"]["support_status"],"acknowledged")
        submit(a,{"action":"wait","ticks":2})
        self.assertEqual(replay(a)[1]["observed_at_stop"]["support_status"],"resolved")
        submit(a,{"action":"close"})
        self.assertEqual(replay(a)[1]["score_finalized"]["exposure"]["support_acks"],1)
    def test_invalid_kept_and_no_holdout(self):
        a=fixture("action")
        r,_=replay(a)
        self.assertTrue(add(a,r["request_sha256"],"not JSON"))
        self.assertEqual(replay(a)[1]["stop"],"invalid_response")
        with self.assertRaises(ValueError): fixture("action","held-01")
    def test_attested_session_requirements(self):
        with self.assertRaises(ValueError):
            new("dev-01","variant_b","intent","example","unknown","unknown","provider_attested")
        args=("example","unknown","unknown","provider_attested","same")
        a=new("dev-01","variant_b","intent",*args)
        b=new("dev-01","variant_b","action",*args)
        with self.assertRaises(ValueError): compare(a,b)
