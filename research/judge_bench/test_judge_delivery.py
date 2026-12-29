import unittest,json
from .judge_delivery import request,decode
class Tests(unittest.TestCase):
    def test_valid_and_invalid(self):
        p={"blind_id":"abc","prompt":"fictional","response":"response"}
        self.assertIn("one JSON STRING",request(p))
        d={"blind_id":"abc","scores":dict.fromkeys(("grounding","proportionality","uncertainty","independence"),2),"rationale":"Grounded; proportionate; uncertainty; independent."}
        self.assertEqual(decode(p,json.dumps(d),"judge")["judge_route"],"judge")
        for invalid in (dict(d,rationale={"grounding":"x"}),dict(d,blind_id="other"),dict(d,provider="leak")):
            with self.assertRaises(ValueError):decode(p,json.dumps(invalid),"judge")
