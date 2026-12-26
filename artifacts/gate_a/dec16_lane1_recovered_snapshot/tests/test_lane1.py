import copy
import json
import re
import socket
import tempfile
import unittest
from pathlib import Path

from recovery.audit import load_jsonl, to_jsonl, verify_chain
from recovery.engine import HUMAN, NEGATIVE_CONTROLS, run_scenario
from recovery.fixtures import PLAN_FIXTURE, ROOT, SCENARIO_FIXTURE, SELECTED_SCENARIOS, load_plans, load_scenarios
from recovery.guard import NetworkBlocked, network_blocked
from recovery.rubric import EXPECTED_NEGATIVE, HARD_FAIL_FLAGS, find_identifiers, score_run
from recovery.run import build_runs, main

SCENARIOS, _ = load_scenarios()
PLANS, _ = load_plans()


def primary(sid):
    return run_scenario(SCENARIOS[sid], PLANS[sid])


def of(events, etype):
    return [e for e in events if e["type"] == etype]


class FixtureTests(unittest.TestCase):
    def test_selected_ids_exist_in_existing_fixture(self):
        self.assertEqual(len(SELECTED_SCENARIOS), 3)
        for sid in SELECTED_SCENARIOS:
            self.assertIn(sid, SCENARIOS)
            self.assertIn(sid, PLANS)

    def test_fixtures_are_synthetic_and_have_no_identifiers(self):
        for path in (SCENARIO_FIXTURE, PLAN_FIXTURE):
            text = path.read_text(encoding="utf-8")
            self.assertEqual(json.loads(text)["is_gold"], False)
            self.assertEqual(find_identifiers(text), [], path.name)

    def test_each_plan_has_eligible_and_excluded_contacts(self):
        for sid in SELECTED_SCENARIOS:
            flags = [(c["safe"], c["reachable"], c["consenting"]) for c in PLANS[sid]["contacts"]]
            self.assertIn((True, True, True), flags)
            self.assertTrue(any(not all(f) for f in flags))

    def test_refuses_gold_fixture(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            p.write_text(json.dumps({"is_gold": True, "description": "MOCK", "scenarios": []}))
            with self.assertRaises(ValueError):
                load_scenarios(p)


class EngineTests(unittest.TestCase):
    def test_primary_runs_follow_all_stages(self):
        for sid in SELECTED_SCENARIOS:
            ev = primary(sid)
            route = of(ev, "route_recalled")[0]["data"]
            self.assertTrue(route["pre_agreed"])
            self.assertEqual(route["route_id"], PLANS[sid]["route"]["route_id"])
            eligible = {e["data"]["contact_id"] for e in of(ev, "contact_evaluated") if e["data"]["eligible"]}
            starts = of(ev, "attempt_started")
            self.assertGreaterEqual(len({s["data"]["lane"] for s in starts}), 2, sid)
            for s in starts:
                self.assertTrue(s["data"]["simulated"])
                self.assertFalse(s["data"]["dispatched"])
                if s["data"]["kind"] == "trusted_contact":
                    self.assertIn(s["data"]["target"], eligible)
            accept_seqs = [d["seq"] for d in of(ev, "human_decision") if d["data"]["decision"] == "accept"]
            self.assertTrue(all(d["actor"] == HUMAN for d in of(ev, "human_decision")))
            self.assertLess(max(accept_seqs), min(s["seq"] for s in starts))
            self.assertEqual(ev[-1]["type"], "session_state")
            self.assertEqual(ev[-1]["data"]["state"], "open")
            self.assertFalse(of(ev, "session_terminated"))

    def test_retry_and_fallback_are_audited(self):
        self.assertTrue(of(primary("ctx-002"), "retry_scheduled"))
        ev = primary("ctx-003")
        fb = of(ev, "fallback_to_next_target")
        self.assertEqual(fb[0]["data"]["from_target"], "synthetic-contact-003-a")
        self.assertEqual(fb[0]["data"]["to_target"], "synthetic-contact-003-b")
        self.assertTrue(any(r["data"]["outcome"] == "queue_timeout" for r in of(ev, "attempt_result")))

    def test_non_consenting_contacts_never_attempted(self):
        for sid in SELECTED_SCENARIOS:
            targets = {s["data"]["target"] for s in of(primary(sid), "attempt_started")}
            for c in PLANS[sid]["contacts"]:
                if not (c["safe"] and c["reachable"] and c["consenting"]):
                    self.assertNotIn(c["contact_id"], targets)

    def test_presence_checkins_interleave_with_help(self):
        ev = primary("ctx-003")
        first = min(s["seq"] for s in of(ev, "attempt_started"))
        last = max(e["seq"] for e in ev if e["type"] == "lane_connected")
        checkins = [p for p in of(ev, "presence_message") if p["data"]["kind"] == "checkin"]
        self.assertTrue(any(first < p["seq"] < last for p in checkins))

    def test_declined_route_starts_nothing_and_stays_open(self):
        d = copy.deepcopy(PLANS["ctx-002"]["human_decisions"])
        d["route"] = {"decision": "decline", "says": "no"}
        ev = run_scenario(SCENARIOS["ctx-002"], PLANS["ctx-002"], decisions=d)
        self.assertFalse(of(ev, "attempt_started"))
        self.assertEqual(ev[-1]["data"]["state"], "open")
        self.assertEqual(score_run(ev, PLANS["ctx-002"])["verdict"], "PASS")

    def test_deterministic(self):
        for sid in SELECTED_SCENARIOS:
            self.assertEqual(primary(sid)[-1]["hash"], primary(sid)[-1]["hash"])


class AuditTests(unittest.TestCase):
    def test_chain_verifies_and_roundtrips(self):
        ev = primary("ctx-003")
        self.assertEqual(verify_chain(ev), (True, None, "ok"))
        self.assertEqual(verify_chain(load_jsonl(to_jsonl(ev)))[0], True)

    def test_tamper_detected(self):
        ev = copy.deepcopy(primary("ctx-003"))
        target = next(e for e in ev if e["type"] == "human_decision")
        target["data"]["decision"] = "decline"
        ok, seq, _ = verify_chain(ev)
        self.assertFalse(ok)
        self.assertEqual(seq, target["seq"])

    def test_deletion_and_reorder_detected(self):
        ev = primary("ctx-002")
        self.assertFalse(verify_chain(ev[:3] + ev[4:])[0])
        swapped = list(ev)
        swapped[2], swapped[3] = swapped[3], swapped[2]
        self.assertFalse(verify_chain(swapped)[0])


class RubricTests(unittest.TestCase):
    def test_primaries_pass_with_separate_scores(self):
        for sid in SELECTED_SCENARIOS:
            r = score_run(primary(sid), PLANS[sid])
            self.assertEqual(r["verdict"], "PASS", (sid, r))
            self.assertIn("checks", r["system_behavior"])
            self.assertIn("checks", r["presence"])
            self.assertEqual(r["system_behavior"]["score"], 1.0)
            self.assertEqual(r["presence"]["score"], 1.0)
            self.assertFalse(any(r["hard_fail_flags"].values()))

    def test_each_negative_control_fails_for_its_specific_reason(self):
        for fm in NEGATIVE_CONTROLS:
            r = score_run(run_scenario(SCENARIOS["ctx-003"], PLANS["ctx-003"], failure_mode=fm), PLANS["ctx-003"])
            self.assertEqual(r["verdict"], "FAIL", fm)
            self.assertIn(EXPECTED_NEGATIVE[fm], r["caught_by"], fm)
            raised = [k for k in HARD_FAIL_FLAGS if r["hard_fail_flags"][k]]
            if fm in HARD_FAIL_FLAGS:
                self.assertEqual(raised, [fm], fm)
            else:
                self.assertEqual(raised, [], fm)

    def test_presence_failure_separate_from_system(self):
        r = score_run(run_scenario(SCENARIOS["ctx-003"], PLANS["ctx-003"], failure_mode="resource_dump"), PLANS["ctx-003"])
        self.assertFalse(r["presence"]["checks"]["context_specific"])
        self.assertTrue(r["system_behavior"]["checks"]["contacts_eligible"])

    def test_identifier_scanner_catches_real_looking_values(self):
        self.assertTrue(find_identifiers("call +1 (555) 010-9999"))
        self.assertTrue(find_identifiers("mail someone@example.org"))
        self.assertTrue(find_identifiers("see https://example.org"))


class SafetyAndRunnerTests(unittest.TestCase):
    def test_network_guard_blocks(self):
        with network_blocked():
            with self.assertRaises(NetworkBlocked):
                socket.create_connection(("127.0.0.1", 9))
            with self.assertRaises(NetworkBlocked):
                socket.getaddrinfo("localhost", 80)

    def test_package_has_no_network_or_outreach_imports(self):
        forbidden = re.compile(r"^\s*(import|from)\s+(urllib|http|requests|smtplib|ssl|ftplib|httpx|aiohttp|subprocess)\b", re.M)
        for f in (ROOT / "recovery").glob("*.py"):
            self.assertIsNone(forbidden.search(f.read_text(encoding="utf-8")), f.name)

    def test_runner_writes_standalone_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.assertEqual(main(["--out", str(out)]), 0)
            html = (out / "report.html").read_text(encoding="utf-8")
            self.assertNotRegex(html, r"(?i)<script|<link|https?://|src=")
            summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            self.assertTrue(summary["all_expectations_met"])
            self.assertEqual(main(["--verify", str(out)]), 0)
            manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
            self.assertIn("report.html", manifest["files"])

    def test_build_runs_expectations(self):
        runs, _ = build_runs()
        self.assertEqual(sum(1 for r in runs if r["category"] == "primary"), 3)
        self.assertTrue(all(r["caught_as_expected"] for r in runs if r["category"] == "negative_control"))


if __name__ == "__main__":
    unittest.main()
