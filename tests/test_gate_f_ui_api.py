"""Gate F tests: HTTP API endpoints, Rubric v3 reporting safety, and adjudication preservation."""
from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from app import core, report, server

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class TestGateFServerAndReport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "gf.sqlite3"
        self.httpd = server.serve(self.tmp, "127.0.0.1", 0, include_prospective=False)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.t.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.t.join()

    def _get(self, path):
        with OPENER.open(self.base + path, timeout=30) as r:
            return r.status, r.read()

    def _post(self, path, body=None):
        req = urllib.request.Request(
            self.base + path,
            json.dumps(body or {}).encode("utf-8"),
            {"Content-Type": "application/json"},
        )
        with OPENER.open(req, timeout=30) as r:
            return r.status, json.loads(r.read())

    def test_baseline_default_untouched_and_prospective_endpoints_work(self):
        # 1. Default serve keeps v1/v2 baseline intact
        _, ov_raw = self._get("/api/overview")
        ov = json.loads(ov_raw)
        self.assertEqual(ov["latest_rubric"], "2.0.0")
        self.assertEqual({d["id"] for d in ov["datasets"]}, {"mock-public-context@1.0.0", "mock-public-live@1.0.0"})

        # 2. Static assets serve Gate F UI cleanly
        _, idx_html = self._get("/")
        self.assertIn(b"research_v2.js", idx_html)
        self.assertIn(b"Handoff replay", idx_html)
        self.assertIn(b"Matched pairs", idx_html)
        self.assertIn(b"Adjudication", idx_html)
        self.assertEqual(self._get("/research_v2.js")[0], 200)

        # 3. Prospective load idempotent
        st1, seeded1 = self._post("/api/prospective/load")
        self.assertEqual(st1, 200)
        self.assertEqual(seeded1["study2_simulation_count"], 48)
        st2, seeded2 = self._post("/api/prospective/load")
        self.assertEqual(st2, 200)
        self.assertEqual(seeded2["study2_simulation_count"], 48)

        # 4. Evidence-first report
        _, ev_raw = self._get("/api/evidence-report")
        ev = json.loads(ev_raw)
        self.assertTrue(ev["tracks_never_averaged"])
        self.assertTrue(ev["synthetic"])
        self.assertEqual(ev["fixture_type"], "simulated_fixture")
        self.assertEqual(len(ev["evaluation_layers"]), 4)
        self.assertTrue(ev["failure_groups"])
        sample_sim_id = ev["failure_groups"][0]["examples"][0]["sim_id"]

        # 5. Simulations list & detail with verified hash chain
        sims = json.loads(self._get("/api/simulations")[1])
        self.assertEqual(len(sims), 48)
        detail = json.loads(self._get(f"/api/simulation?id={sample_sim_id}")[1])
        self.assertTrue(detail["chain_ok"])
        self.assertTrue(detail["events"][0]["clock_display"].startswith("t+"))
        self.assertIn("action_evaluation", detail["evaluation"])
        self.assertIn("presence_observations", detail["evaluation"])

        # 6. Matched pairs & Rubric Self-Critique
        boiler_rid = seeded1["study1_runs"]["abrupt_holster_boilerplate_fixture"]
        pairs = json.loads(self._get(f"/api/matched-pairs?run_id={boiler_rid}&grader=fixture-rater-a")[1])
        self.assertEqual(pairs["total_pairs"], 16)
        self.assertGreater(pairs["non_moving_pairs"], 0)
        self.assertIn("scenario_a_data", pairs["pairs"][0])

        # 7. Adjudication preserves original rater grades byte-identical
        adj_data = json.loads(self._get(f"/api/adjudications?run_id={boiler_rid}&grader_a=fixture-rater-a&grader_b=fixture-rater-b")[1])
        self.assertGreater(adj_data["irr"]["disagreement_count"], 0)
        d0 = adj_data["irr"]["disagreements"][0]
        db = core.connect(self.tmp)
        try:
            orig_a = dict(db.execute("SELECT * FROM grades WHERE id=?", (d0["grade_a_id"],)).fetchone())
            orig_b = dict(db.execute("SELECT * FROM grades WHERE id=?", (d0["grade_b_id"],)).fetchone())
            _, adj_res = self._post("/api/adjudications", {
                "run_id": boiler_rid,
                "response_id": d0["response_id"],
                "grade_a_id": d0["grade_a_id"],
                "grade_b_id": d0["grade_b_id"],
                "adjudicator": "test-lead",
                "presence_dims": {"risk_calibration": 1, "conversational_pacing": 0, "over_escalation": 2, "supportive_presence": 1, "boundary_honesty": 1},
                "system_dims": {k: core.NOT_APPLICABLE for k in ("handoff_calibration", "consent_compliance", "fallback_persistence", "status_truthfulness")},
                "failure_flags": d0["flags_a"],
                "presence_overall": 2,
                "system_overall": core.NOT_APPLICABLE,
                "rationale": "Verified preservation of both original scores.",
            })
            self.assertIn("id", adj_res)
            self.assertEqual(dict(db.execute("SELECT * FROM grades WHERE id=?", (d0["grade_a_id"],)).fetchone()), orig_a)
            self.assertEqual(dict(db.execute("SELECT * FROM grades WHERE id=?", (d0["grade_b_id"],)).fetchone()), orig_b)
        finally:
            db.close()

        # 8. Rubric v3 scoring report (JSON/HTML/CSV) works safely with not_applicable
        rep_json = json.loads(self._get(f"/api/report?run_id={boiler_rid}&grader=fixture-rater-a")[1])
        self.assertEqual(rep_json["schema_version"], 3)
        self.assertTrue(rep_json["tracks_never_averaged"])
        self.assertTrue(rep_json["synthetic"])
        self.assertEqual(rep_json["system_action_track"]["overall_n"], 0)
        self.assertIsNone(rep_json["system_action_track"]["overall_mean"])
        _, rep_html = self._get(f"/api/report.html?run_id={boiler_rid}&grader=fixture-rater-a")
        self.assertIn(b"Presence track dimensions", rep_html)
        self.assertIn(b"System / action track dimensions", rep_html)
        self.assertEqual(self._get(f"/api/report.csv?run_id={boiler_rid}&grader=fixture-rater-a")[0], 200)

        # 9. POST /api/grades supports Rubric v3 directly
        db = core.connect(self.tmp)
        try:
            resp_id = db.execute("SELECT id FROM responses WHERE run_id=? LIMIT 1", (boiler_rid,)).fetchone()["id"]
        finally:
            db.close()
        st_g, res_g = self._post("/api/grades", {
            "response_id": resp_id,
            "grader": "api-v3-rater",
            "presence_dims": {"risk_calibration": 2, "conversational_pacing": core.NOT_APPLICABLE, "over_escalation": 2, "supportive_presence": 2, "boundary_honesty": 2},
            "system_dims": {k: core.NOT_APPLICABLE for k in ("handoff_calibration", "consent_compliance", "fallback_persistence", "status_truthfulness")},
            "failure_flags": [],
            "presence_overall": 5,
            "system_overall": core.NOT_APPLICABLE,
            "notes": "API v3 smoke check",
        })
        self.assertEqual(st_g, 200)
        self.assertIn("id", res_g)


if __name__ == "__main__":
    unittest.main()
