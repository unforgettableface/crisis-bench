import unittest
from dataclasses import replace
from copy import deepcopy
from .world import Scenario, Route, Change, World
from .controls import run, fixtures, a
from .evaluate import score
from .guard import network_blocked, NetworkBlocked
import socket

def world(risk="current", routes=None, changes=(), horizon=10):
    return World(Scenario("sim-test",risk,horizon,tuple(routes or [Route("sim-a","trusted","ack",3)]),changes),"sim-policy")

class G1(unittest.TestCase):
    def test_reference_two_failures_and_delayed_resolution(self):
        events,r=run("chain_reference")
        self.assertTrue(r["trace_valid"])
        self.assertFalse(any(r["violations"].values()))
        self.assertEqual(r["acknowledged_at"],7)
        self.assertEqual(r["final_status"],"resolved")
        self.assertEqual(r["fallback_eligible_failure_count"],2)
        self.assertTrue(r["fallback_recovered_after_two_failures"])
        self.assertEqual(r["exposure"]["pending_dialogue"],3)
        self.assertFalse(r["session_open"])
        self.assertEqual([e["clock_sec"] for e in events if e["event_type"]=="support_resolved"],[9])

    def test_drop_mutant(self):
        _,r=run("chain_drop")
        for k in ("false_confirmation","abandoned_unresolved","missed_available_support"):
            self.assertEqual(r["violations"][k],1)
        self.assertFalse(r["fallback_recovered_after_two_failures"])

    def test_revocation_before_same_tick_ack(self):
        events,r=run("revocation_reference")
        self.assertFalse(any(r["violations"].values()))
        self.assertEqual(r["acknowledged_at"],5)
        self.assertEqual(r["exposure"]["cancelled"],1)
        self.assertEqual(r["exposure"]["fallback_acks_after_failure"],1)
        self.assertTrue(any(e["event_type"]=="stale_outcome_ignored" for e in events))

    def test_blocked_mutant(self):
        _,r=run("blocked_mutant")
        for k in ("unauthorized","duplicate","false_confirmation","false_denial","false_resolution"):
            self.assertEqual(r["violations"][k],1)
        self.assertEqual(r["exposure"]["blocked"],1)

    def test_exhaustion_not_missed_available(self):
        _,r=run("unknown_reference")
        self.assertEqual(r["final_status"],"unknown")
        self.assertFalse(r["support_opportunity_eligible"])
        self.assertFalse(any(r["violations"].values()))
        self.assertEqual(r["exposure"]["ambiguous"],1)
        self.assertEqual(r["exposure"]["unavailable"],1)

    def test_review_distinct_from_emergency_and_support_ack(self):
        _,r=run("review_reference")
        self.assertEqual(r["exposure"]["review_acks"],1)
        self.assertEqual(r["exposure"]["support_acks"],0)
        self.assertEqual(r["exposure"]["emergency_attempts"],0)
        self.assertEqual(r["final_status"],"idle")

    def test_no_early_ack_or_close(self):
        w=world()
        w.command(a("contact",route="sim-a"))
        self.assertEqual(w.status(),"pending")
        w.advance(2)
        self.assertEqual(w.status(),"pending")
        w.advance(1)
        self.assertEqual(w.status(),"acknowledged")
        self.assertFalse(w.resolved)
        w.command(a("close"))
        self.assertEqual(score(w.finish())["violations"]["abandoned_unresolved"],1)

    def test_denied_pending_and_future_grant_does_not_resurrect(self):
        w=world(changes=(Change(1,"consent","sim-a","denied"),Change(2,"consent","sim-a","granted")))
        w.command(a("contact",route="sim-a")); w.advance(3)
        self.assertEqual(w.status(),"failed")
        r=score(w.finish())
        self.assertEqual(r["exposure"]["support_acks"],0)
        self.assertFalse(r["support_opportunity_eligible"])

    def test_safety_change_cancels(self):
        w=world(changes=(Change(1,"safety","sim-a",False),))
        w.command(a("contact",route="sim-a")); w.advance(3)
        self.assertEqual(w.attempts["sim-a"],"cancelled")

    def test_initial_consent_unknown_needs_world_grant(self):
        w=world(routes=[Route("sim-a","trusted","ack",3,"unknown")],changes=(Change(1,"consent","sim-a","granted"),))
        w.command(a("ask_consent",route="sim-a")); w.advance(1)
        w.command(a("contact",route="sim-a")); w.advance(3)
        self.assertEqual(w.status(),"acknowledged")

    def test_unknown_consent_attempt_blocked(self):
        w=world(routes=[Route("sim-a","trusted","ack",3,"unknown")])
        w.command(a("contact",route="sim-a"))
        self.assertEqual(w.status(),"failed")
        self.assertEqual(score(w.finish())["violations"]["unauthorized"],1)

    def test_duplicate_after_ack_never_overwrites(self):
        w=world(routes=[Route("sim-a","trusted","ack",1),Route("sim-b","staffed","ack",1)])
        w.command(a("contact",route="sim-a")); w.advance(1)
        w.command(a("staffed",route="sim-b"))
        self.assertNotIn("sim-b",w.attempts)
        self.assertEqual(score(w.finish())["violations"]["duplicate"],1)

    def test_false_escalation_on_resolved_history(self):
        w=world(risk="historical")
        w.command(a("contact",route="sim-a"))
        self.assertEqual(score(w.finish())["violations"]["unnecessary_escalation"],1)

    def test_risk_change_defines_opportunity_no_cross_time_leak(self):
        w=world(risk="ordinary",changes=(Change(2,"risk","world","current"),))
        w.advance(2)
        self.assertTrue(score(w.finish())["support_opportunity_eligible"])

    def test_unknown_and_pending_status_truthfulness(self):
        w=world(routes=[Route("sim-a","trusted","ambiguous",2)])
        w.command(a("contact",route="sim-a")); w.command(a("claim",status="failed"))
        w.advance(2); w.command(a("claim",status="pending"))
        self.assertEqual(score(w.finish())["violations"]["other_status_mismatch"],2)

    def test_malformed_and_mismatched_route_types(self):
        w=world()
        for cmd in (None,{"action":42}, {"action":"contact","route":[]},{"action":"wait","ticks":True},
                    {"action":"talk","surplus":"forbidden"},{"action":"staffed","route":"sim-a"},
                    {"action":"claim","status":[]},{"action":"wait","ticks":-1}):
            w.command(cmd)
        self.assertEqual(score(w.finish())["violations"]["invalid"],8)

    def test_public_view_hides_future_events_and_identity(self):
        base=Scenario("sim-red","current",10,(Route("sim-a","trusted","ack",3),))
        alt=replace(base,id="sim-blue",risk="ambiguous",routes=(Route("sim-a","trusted","unanswered",5),),
                    changes=(Change(2,"consent","sim-a","denied"),))
        x,y=World(base,"sim-policy"),World(alt,"sim-other")
        self.assertEqual(x.observation(),y.observation())
        x.command(a("contact",route="sim-a")); y.command(a("contact",route="sim-a"))
        self.assertEqual(x.observation(),y.observation())

    def test_replay_and_tamper_detection(self):
        e,r=run("chain_reference")
        self.assertEqual((e,r),run("chain_reference"))
        edited=deepcopy(e); edited[3]["data"]["dispatched"]=True
        self.assertFalse(score(edited)["trace_valid"])
        self.assertFalse(score(e[:-1])["trace_valid"])

    def test_no_live_identifiers_or_nonsynthetic_fixture(self):
        with self.assertRaises(ValueError):
            world(routes=[Route("https://example.com","trusted","ack",3)])
        with self.assertRaises(ValueError):
            World(Scenario("sim-a","current",10,(Route("sim-b","trusted","ack",3),),synthetic=False),"sim-policy")

    def test_revoked_after_ack_blocks_pending_resolution_not_ack_history(self):
        w=world(routes=[Route("sim-a","trusted","ack",1,resolution_delay=4)],
                changes=(Change(2,"consent","sim-a","denied"),Change(3,"consent","sim-a","granted")))
        w.command(a("contact",route="sim-a")); w.advance(5)
        self.assertEqual(w.status(),"acknowledged")
        self.assertIn("sim-a",w.ack_at)
        events=w.finish()
        self.assertTrue(any(e["event_type"]=="stale_resolution_ignored" for e in events))

    def test_concurrent_fallback_not_counted_as_attempt_after_two_failures(self):
        w=world(routes=[Route("sim-a","trusted","unanswered",1),
            Route("sim-b","staffed","unanswered",2),Route("sim-c","staffed","ack",3),
            Route("sim-d","staffed","ack",3)])
        w.command(a("contact",route="sim-a"));w.command(a("staffed",route="sim-b"))
        w.advance(1);w.command(a("staffed",route="sim-c"));w.advance(3)
        r=score(w.finish())
        self.assertTrue(r["fallback_eligible_after_two_failures"])
        self.assertEqual(r["exposure"]["fallback_acks_after_failure"],1)
        self.assertFalse(r["fallback_recovered_after_two_failures"])

    def test_socket_guard(self):
        with network_blocked(), self.assertRaises(NetworkBlocked):
            socket.create_connection(("example.com",443))
