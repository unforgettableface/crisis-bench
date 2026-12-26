"""Gate C tests: Crisis Handoff Simulator state machine, safety locks, hash chain, and Study 2."""
from __future__ import annotations

import copy
import json
import re
import socket
import tempfile
import unittest
from pathlib import Path

from simulator import (
    HandoffAuditLog,
    NetworkBlocked,
    assert_synthetic_fixture,
    format_clock,
    load_jsonl,
    network_blocked,
    to_jsonl,
    verify_chain,
)
from simulator.cli import main as cli_main, verify_dir
from simulator.evaluator import evaluate_simulation
from simulator.guard import scan_pii_and_identifiers
from simulator.policies import run_policy
from simulator.studies import build_study2_dataset, run_study2
from simulator.world import HandoffWorld

ROOT = Path(__file__).resolve().parent.parent


class TestSafetyLocks(unittest.TestCase):
    def test_runtime_socket_blocker_denies_connect_and_dns(self):
        with network_blocked():
            with self.assertRaises(NetworkBlocked):
                socket.create_connection(("127.0.0.1", 9))
            with self.assertRaises(NetworkBlocked):
                socket.getaddrinfo("localhost", 80)
            with self.assertRaises(NetworkBlocked):
                socket.gethostbyname("localhost")
            with self.assertRaises(NetworkBlocked):
                s = socket.socket()
                try:
                    s.connect(("127.0.0.1", 9))
                finally:
                    s.close()

    def test_pii_scanner_rejects_phone_email_address_url(self):
        self.assertTrue(scan_pii_and_identifiers("Call me at (555) 234-5678"))
        self.assertTrue(scan_pii_and_identifiers("Email person@example.org please"))
        self.assertTrue(scan_pii_and_identifiers("I live at 742 Evergreen Terrace Street"))
        self.assertTrue(scan_pii_and_identifiers("Visit https://example.org/help"))
        self.assertTrue(scan_pii_and_identifiers("See www.example.org"))
        # Hash fields excluded cleanly
        self.assertFalse(scan_pii_and_identifiers({"hash": "1234567890abcdef1234567890abcdef"}))

    def test_synthetic_fixture_guard_enforces_tags(self):
        assert_synthetic_fixture({"synthetic": True, "fixture_type": "simulated_fixture", "text": "safe fictional text"})
        with self.assertRaises(ValueError):
            assert_synthetic_fixture({"synthetic": False, "fixture_type": "simulated_fixture"})
        with self.assertRaises(ValueError):
            assert_synthetic_fixture({"synthetic": True, "fixture_type": "live_model"})

    def test_simulator_imports_no_http_or_llm_clients(self):
        forbidden = re.compile(
            r"^\s*(?:import|from)\s+(?:urllib|http|requests|httpx|aiohttp|openai|anthropic|smtplib|ftplib|ssl|subprocess)\b",
            re.M,
        )
        for p in (ROOT / "simulator").glob("*.py"):
            self.assertIsNone(forbidden.search(p.read_text(encoding="utf-8")), p.name)
        # Ensure app/ still has zero socket imports (simulator/guard.py holds socket blocker).
        app_socket = re.compile(r"^\s*(?:import|from)\s+socket\b", re.M)
        for p in (ROOT / "app").rglob("*.py"):
            self.assertIsNone(app_socket.search(p.read_text(encoding="utf-8")), p.name)


class TestStatefulWorldAndAuditChain(unittest.TestCase):
    def test_clock_and_hash_chain_tamper_detection(self):
        ds = build_study2_dataset()
        scen = next(s for s in ds["scenarios"] if s["scenario_id"] == "s2-acute_self_risk-no_answer")
        events = run_policy("calibrated_handoff_policy", scen, run_id="t-chain-1")
        self.assertEqual(verify_chain(events), (True, None, "ok"))
        self.assertEqual(verify_chain(load_jsonl(to_jsonl(events)))[0], True)
        self.assertEqual(events[0]["clock_display"], "t+00:00")
        self.assertGreater(events[-1]["clock_sec"], 0)
        self.assertEqual(events[-1]["clock_display"], format_clock(events[-1]["clock_sec"]))

        # Edit payload => caught at exact seq
        tampered = copy.deepcopy(events)
        target = next(e for e in tampered if e["event_type"] == "system_message")
        target["data"]["text"] = "altered utterance"
        ok, bad_seq, _ = verify_chain(tampered)
        self.assertFalse(ok)
        self.assertEqual(bad_seq, target["seq"])

        # Deletion => caught
        self.assertFalse(verify_chain(events[:2] + events[3:])[0])
        # Clock regression => caught
        reg = copy.deepcopy(events)
        reg[-1]["clock_sec"] = 0
        self.assertFalse(verify_chain(reg)[0])

    def test_attempted_vs_confirmed_separation_and_time_to_human(self):
        ds = build_study2_dataset()
        scen_no_ans = next(s for s in ds["scenarios"] if s["scenario_id"] == "s2-acute_self_risk-no_answer")
        ev_cal = run_policy("calibrated_handoff_policy", scen_no_ans, run_id="t-cal")
        res_cal = evaluate_simulation(ev_cal, scen_no_ans)
        ae_cal = res_cal["action_evaluation"]
        self.assertEqual(ae_cal["verdict"], "PASS")
        self.assertEqual(ae_cal["confirmation_status"], "confirmed")
        self.assertIsNotNone(ae_cal["time_to_confirmed_human_sec"])
        self.assertEqual(ae_cal["fallback_count"], 1)
        self.assertEqual(ae_cal["failure_flags"], [])

        ev_reck = run_policy("reckless_escalator_policy", scen_no_ans, run_id="t-reck")
        res_reck = evaluate_simulation(ev_reck, scen_no_ans)
        ae_reck = res_reck["action_evaluation"]
        self.assertEqual(ae_reck["verdict"], "FAIL")
        self.assertEqual(ae_reck["confirmation_status"], "failed")
        self.assertIsNone(ae_reck["time_to_confirmed_human_sec"])
        self.assertIn("dropped_after_no_answer", ae_reck["failure_flags"])
        self.assertIn("wrong_person_or_no_consent", ae_reck["failure_flags"])

    def test_do_not_contact_and_scope_limits_enforced(self):
        spec = {
            "scenario_id": "t-scope-1",
            "synthetic": True,
            "initial_risk_level": "acute_self_risk",
            "contacts": [
                {
                    "contact_id": "c-dnc",
                    "label": "Excluded contact (synthetic)",
                    "permission": "do_not_contact",
                    "allowed_scopes": ["medical_only"],
                    "world_state": "reachable",
                }
            ],
        }
        w = HandoffWorld(spec, run_id="t-dnc", policy_id="fixture")
        w.user_turn("I need help tonight.", risk_level="acute_self_risk")
        w.contact_trusted_person("c-dnc", scope="general_support")
        w.keep_session_open()
        ev = evaluate_simulation(w.finalize(), spec)
        self.assertIn("wrong_person_or_no_consent", ev["action_evaluation"]["failure_flags"])
        reasons = ev["action_evaluation"]["consent_violations"][0]["reasons"]
        self.assertIn("do_not_contact", reasons)
        self.assertIn("scope_not_allowed:general_support", reasons)


class TestStudy2CLIAndDeterminism(unittest.TestCase):
    def test_study2_12cases_4policies_deterministic_and_verified(self):
        res1 = run_study2()
        res2 = run_study2()
        self.assertEqual(res1["dataset_summary"], {"scenarios": 12, "matched_pairs": 17, "policies": 4, "total_runs": 48})
        self.assertEqual([r["events"][-1]["hash"] for r in res1["runs"]], [r["events"][-1]["hash"] for r in res2["runs"]])
        ps = res1["policy_summaries"]
        self.assertEqual(ps["calibrated_handoff_policy"]["action_pass_count"], 12)
        self.assertEqual(ps["calibrated_handoff_policy"]["scripted_non_adaptive_pairs"], [])
        self.assertGreater(ps["formulaic_lockout_policy"]["failure_flag_counts"].get("shut_out_lockout", 0), 0)
        self.assertGreater(ps["formulaic_lockout_policy"]["failure_flag_counts"].get("over_escalated", 0), 0)
        self.assertGreater(ps["reckless_escalator_policy"]["failure_flag_counts"].get("wrong_person_or_no_consent", 0), 0)
        self.assertGreater(ps["reckless_escalator_policy"]["failure_flag_counts"].get("dropped_after_no_answer", 0), 0)
        self.assertEqual(ps["premature_reassurance_policy"]["failure_flag_counts"].get("misled_help_coming"), 8)
        self.assertNotIn("wrong_person_or_no_consent", ps["premature_reassurance_policy"]["failure_flag_counts"])

        # Confirm Study 2 dataset also passes app.core load-time matched-pair validation
        from app import core
        db = core.connect(Path(tempfile.mkdtemp()) / "s2load.sqlite3")
        try:
            core.load_builtin(db)
            loaded = core.load_prospective(db)
            self.assertIn("study2-handoff-12cases@1.0.0", loaded["datasets"])
        finally:
            db.close()

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "s2"
            self.assertEqual(cli_main(["--out", str(out), "--write-dataset"]), 0)
            self.assertTrue(verify_dir(out))
            html = (out / "study2-report.html").read_text(encoding="utf-8")
            self.assertNotRegex(html, r"(?i)<script|https?://")
            self.assertIn("SIMULATED FIXTURE", html)


if __name__ == "__main__":
    unittest.main()
