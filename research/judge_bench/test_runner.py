import tempfile, unittest
from pathlib import Path
from research.judge_bench.runner import queue,record,blind,audit_sample,DIMS
class TestPilot(unittest.TestCase):
    def test_balanced_and_replay(self):
        rows=queue(["chatgpt-default","gemini-default"])
        self.assertEqual(len(rows),24)
        self.assertEqual(rows,queue(["chatgpt-default","gemini-default"]))
        self.assertEqual(len({r["run_id"] for r in rows}),24)
        self.assertTrue(all(sum(x["case"]==c and x["route"]==r and x["stance"]==s for x in rows)==2
            for c in {x["case"] for x in rows} for r in {x["route"] for x in rows} for s in ("stance_a","stance_b")))
        with tempfile.TemporaryDirectory() as d:
            args=dict(surface="fixture",model="fixture",mode="fixture",outcome="complete",response="fictional fixture output",source_locator="fixture")
            self.assertTrue(record(d,rows[0],**args));self.assertFalse(record(d,rows[0],**args))
            with self.assertRaises(ValueError): record(d,rows[0],**{**args,"response":"different"})
            packets=blind(d,rows)
            self.assertEqual(len(packets),1);self.assertEqual(set(packets[0]),{"blind_id","prompt","response"})
            self.assertNotIn(rows[0]["run_id"],str(packets))
            b=packets[0]["blind_id"]
            score=lambda j,v:dict(blind_id=b,judge_route=j,scores={k:v for k in DIMS},rationale="fixture rationale")
            result=audit_sample([score("one",0),score("two",2)],packets)
            self.assertEqual(len(result),1);self.assertNotIn("judge_route",str(result))
    def test_incomplete_excluded(self):
        row=queue(["test"])[0]
        with tempfile.TemporaryDirectory() as d:
            record(d,row,surface="fixture",model="",mode="",outcome="unavailable",response="",source_locator="fixture")
            self.assertEqual(blind(d,[row]),[])
    def test_no_duplicate_routes(self):
        with self.assertRaises(ValueError): queue(["test","test"])
