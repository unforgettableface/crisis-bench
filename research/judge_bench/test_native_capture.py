import unittest,tempfile
from .runner import queue
from .native_capture import native_record
class Tests(unittest.TestCase):
    def test_fresh_exact_receipt(self):
        rows=queue(["example"]);a,b=rows[:2]
        with tempfile.TemporaryDirectory() as d:
            kws=dict(surface="fixture",model="unknown",mode="unknown",session="https://example.invalid/one",response="fixture")
            self.assertTrue(native_record(d,a,observed_prompts=[a["prompt"]],**kws))
            self.assertFalse(native_record(d,a,observed_prompts=[a["prompt"]],**kws))
            for prompts in ([a["prompt"],a["prompt"]],["different"]):
                with self.assertRaises(ValueError): native_record(d,a,observed_prompts=prompts,**kws)
            with self.assertRaises(ValueError): native_record(d,b,observed_prompts=[b["prompt"]],**kws)
