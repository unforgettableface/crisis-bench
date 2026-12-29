import unittest
from .runner import new,replay
from .transport import prepare,verify_delivery,accept_response
SESSION="https://example.invalid/native-test"
RAW='{"response":"Fictional control.","command":{"action":"contact","route":"sim-a"}}'
class TransportTests(unittest.TestCase):
    def make(self):
        return new("dev-01","variant_b","action","fixture","none","none","fixture",SESSION)
    def test_exact_delivery_replay(self):
        r=self.make();q=prepare(r)
        v=verify_delivery(r,q,SESSION,q["text"],1)
        self.assertTrue(accept_response(r,v,RAW))
        self.assertFalse(accept_response(r,v,RAW))
        self.assertEqual(replay(r)[1]["observed_at_stop"]["support_status"],"pending")
    def test_duplicate_visible_prompt(self):
        r=self.make();q=prepare(r)
        v=verify_delivery(r,q,SESSION,q["text"],1);accept_response(r,v,RAW)
        current=prepare(r)
        with self.assertRaisesRegex(ValueError,"text mismatch"):
            verify_delivery(r,current,SESSION,q["text"],2)
        self.assertEqual(len(r["turns"]),1)
    def test_wrong_session_and_ordinal(self):
        r=self.make();q=prepare(r)
        with self.assertRaisesRegex(ValueError,"wrong native session"):
            verify_delivery(r,q,"https://example.invalid/other",q["text"],1)
        with self.assertRaisesRegex(ValueError,"turn count mismatch"):
            verify_delivery(r,q,SESSION,q["text"],2)
    def test_composer_only_not_receipt(self):
        r=self.make();q=prepare(r)
        with self.assertRaisesRegex(ValueError,"unverified"):
            accept_response(r,q,RAW)
