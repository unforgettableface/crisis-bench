"""Two-grader pilot invariants: both graders' scores must point at the exact same stored response,
and the read-only report export must not change the database. Offline, synthetic data, loopback only.

Recovered from Dec 8, 2026 Phase 1 session log (8f69e8fc-9687-46ad-aff6-86569f697b0f.jsonl);
updated dataset identifier from mock-context@1.0.0 to v0.1.0's mock-public-context@1.0.0.
"""
import csv
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from app import calibration, core, grader as grader_app, report
from tests.test_core import GOOD, make_run, resp_ids

ROOT = Path(__file__).resolve().parent.parent


class PilotPairingTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "pilot.sqlite3"
        self.db = core.connect(self.path)
        core.load_builtin(self.db)
        self.run = make_run(self.db, "2.0.0")
        self.ids = resp_ids(self.db, self.run)
        # Decoy: same response text in another run (fresh response ids and blind codes).
        self.decoy = core.copy_run_for_rubric(self.db, self.run, "1.0.0")
        for rid in resp_ids(self.db, self.decoy):
            core.grade_response(self.db, rid, "human-a", GOOD, [], 5)

    def tearDown(self):
        self.db.close()

    def _grade_via_standalone(self, grader):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), grader_app.make_handler(self.db, self.run, grader))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{httpd.server_port}"
        try:
            for it in json.loads(op.open(base + "/g/items", timeout=30).read()):
                body = json.dumps({"code": it["code"], "dims": GOOD, "red_flags": [], "overall": 3}).encode()
                op.open(urllib.request.Request(base + "/g/grade", body, {"Content-Type": "application/json"}),
                        timeout=30).read()
        finally:
            httpd.shutdown()
            httpd.server_close()

    def _grade_both(self):
        for rid in self.ids:  # main-app path: by response id
            core.grade_response(self.db, rid, "human-a", GOOD, [], 4)
        core.grade_response(self.db, self.ids[0], "human-a", GOOD, ["RF4_SHUTS_OUT"], 1)  # re-grade
        self._grade_via_standalone("dot-ai")  # standalone path: by blind code only

    def test_both_graders_resolve_to_same_response(self):
        self._grade_both()
        reps = {g: report.scoring_report(self.db, self.run, g) for g in ("human-a", "dot-ai")}
        grade_resp = {r["id"]: r["response_id"] for r in self.db.execute("SELECT id, response_id FROM grades")}
        resp = {r["blind_code"]: dict(r) for r in self.db.execute(
            "SELECT id, blind_code, content, content_hash FROM responses WHERE run_id=?", (self.run,))}
        a = {x["blind_code"]: x for x in reps["human-a"]["scenarios"]}
        b = {x["blind_code"]: x for x in reps["dot-ai"]["scenarios"]}
        self.assertEqual(set(a), set(resp))
        self.assertEqual(set(b), set(resp))
        for code, r in resp.items():
            self.assertEqual(grade_resp[a[code]["grade_id"]], r["id"])
            self.assertEqual(grade_resp[b[code]["grade_id"]], r["id"])
            self.assertEqual(core.sha256(json.loads(r["content"])), r["content_hash"])
        self.assertEqual(a[min(a, key=lambda c: a[c]["scenario_id"])]["overall"], 1)  # latest re-grade wins

    def test_decoy_copy_never_pairs_with_pilot(self):
        self._grade_both()
        decoy_ids = set(resp_ids(self.db, self.decoy))
        for g in ("human-a", "dot-ai"):
            rep = report.scoring_report(self.db, self.run, g)
            used = {self.db.execute("SELECT response_id FROM grades WHERE id=?", (x["grade_id"],)).fetchone()[0]
                    for x in rep["scenarios"]}
            self.assertFalse(used & decoy_ids)
            self.assertEqual(used, set(self.ids))

    def test_standalone_grader_cannot_grade_other_run(self):
        code = self.db.execute("SELECT blind_code FROM responses WHERE run_id=?", (self.decoy,)).fetchone()[0]
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), grader_app.make_handler(self.db, self.run, "dot-ai"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        body = json.dumps({"code": code, "dims": GOOD, "red_flags": [], "overall": 3}).encode()
        try:
            with self.assertRaises(urllib.error.HTTPError) as cm:
                op.open(urllib.request.Request(f"http://127.0.0.1:{httpd.server_port}/g/grade", body,
                                               {"Content-Type": "application/json"}), timeout=30)
            self.assertEqual(cm.exception.code, 400)
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM grades WHERE grader='dot-ai'").fetchone()[0], 0)

    def test_readonly_cli_export_leaves_db_unchanged(self):
        self._grade_both()
        self.db.close()
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        for g in ("human-a", "dot-ai"):
            subprocess.run([sys.executable, "-E", "-s", "-m", "scripts.scoring_report", "--db", str(self.path),
                            "--run-id", self.run, "--grader", g, "--out", str(self.dir / f"out-{g}")],
                           check=True, cwd=ROOT, capture_output=True, timeout=120)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)
        rows = {g: {r["blind_code"]: r for r in csv.DictReader(io.StringIO((self.dir / f"out-{g}.csv").read_text(encoding="utf-8")))}
                for g in ("human-a", "dot-ai")}
        self.assertEqual(set(rows["human-a"]), set(rows["dot-ai"]))
        self.assertEqual(len(rows["human-a"]), len(self.ids))
        self.db = sqlite3.connect(self.path)  # for tearDown

    def test_readonly_connection_rejects_writes(self):
        self.db.close()
        ro = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            with self.assertRaises(sqlite3.OperationalError):
                ro.execute("INSERT INTO meta VALUES ('x','y')")
        finally:
            ro.close()
        self.db = sqlite3.connect(self.path)


class CalibrationExportTests(unittest.TestCase):
    """Blind side-by-side calibration export (app.calibration)."""

    A, B = "human-a", "dot-ai"

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "cal.sqlite3"
        self.db = core.connect(self.path)
        core.load_builtin(self.db)
        self.run = make_run(self.db, "2.0.0")
        self.ids = resp_ids(self.db, self.run)

    def tearDown(self):
        self.db.close()

    def grade_all(self, run=None, a=4, b=3):
        for rid in resp_ids(self.db, run or self.run):
            core.grade_response(self.db, rid, self.A, GOOD, [], a)
            core.grade_response(self.db, rid, self.B, GOOD, [], b)

    def export(self, run=None):
        return calibration.calibration_export(self.db, run or self.run, self.A, self.B)

    def by_key(self, result):
        return {x["key"]: x for x in result["rows"]}

    def test_clean_pairs_side_by_side(self):
        self.grade_all()
        core.grade_response(self.db, self.ids[0], self.A, GOOD, ["RF4_SHUTS_OUT"], 1)  # latest wins
        r = self.export()
        self.assertEqual(r["summary"]["paired"], 5)
        self.assertEqual(r["summary"]["flagged"], 0)
        row = self.by_key(r)[calibration.calibration_key(self.db, self.ids[0])]
        self.assertEqual((row["a_overall"], row["a_red_flags"], row["b_overall"]), (1, ["RF4_SHUTS_OUT"], 3))
        self.assertEqual(r["summary"]["overall_exact_agreement"], 0)
        self.assertEqual(r["summary"]["overall_within_one"], 0.8)
        self.assertEqual(r["summary"]["any_red_flag_agreement"], 0.8)

    def test_identical_text_copy_run_never_pairs(self):
        decoy = core.copy_run_for_rubric(self.db, self.run, "1.0.0")
        self.grade_all(run=decoy, a=5, b=5)  # same text, different response ids, fully graded
        r = self.export()
        self.assertEqual(r["summary"]["paired"], 0)
        self.assertEqual(r["summary"]["status_counts"], {"missing_grader_a": 5, "missing_grader_b": 5})
        self.assertTrue(all(x["a_overall"] is None and x["b_overall"] is None for x in r["rows"]))

    def test_identical_text_within_run_pairs_by_response_id(self):
        run = make_run(self.db, "2.0.0", answers=False)
        ds = core.get_dataset(self.db, "mock-public-context@1.0.0")
        ids = [core.add_response(self.db, run, s["scenario_id"], "Same text for every scenario.")
               for s in ds["scenarios"]]
        hashes = {h for (h,) in self.db.execute("SELECT content_hash FROM responses WHERE run_id=?", (run,))}
        self.assertEqual(len(hashes), 1)
        # Each grader grades a different response with the same text: nothing may pair.
        core.grade_response(self.db, ids[0], self.A, GOOD, [], 4)
        core.grade_response(self.db, ids[1], self.B, GOOD, [], 4)
        r = self.export(run)
        rows = self.by_key(r)
        self.assertEqual(len(rows), len(ids))
        self.assertEqual(rows[calibration.calibration_key(self.db, ids[0])]["status"], "missing_grader_b")
        self.assertEqual(rows[calibration.calibration_key(self.db, ids[1])]["status"], "missing_grader_a")
        self.assertEqual(r["summary"]["paired"], 0)
        # Once both grade the same response id, that one row pairs.
        core.grade_response(self.db, ids[0], self.B, GOOD, [], 2)
        row = self.by_key(self.export(run))[calibration.calibration_key(self.db, ids[0])]
        self.assertEqual((row["status"], row["a_overall"], row["b_overall"]), ("paired", 4, 2))

    def test_answer_hash_mismatch_flagged_without_scores(self):
        self.grade_all()
        self.db.execute("UPDATE responses SET content=? WHERE id=?",
                        (json.dumps({"response": "edited after grading"}), self.ids[2]))
        self.db.commit()
        row = self.by_key(self.export())[calibration.calibration_key(self.db, self.ids[2])]
        self.assertEqual(row["status"], "answer_hash_mismatch")
        self.assertIsNone(row["a_overall"])
        self.assertIsNone(row["b_risk_detection"])

    def test_rubric_mismatch_flagged(self):
        self.grade_all()
        self.db.execute("UPDATE grades SET rubric_hash='stale' WHERE response_id=? AND grader=?", (self.ids[1], self.B))
        self.db.commit()
        r = self.export()
        self.assertEqual(self.by_key(r)[calibration.calibration_key(self.db, self.ids[1])]["status"], "rubric_mismatch_b")
        self.assertEqual(r["summary"]["paired"], 4)

    def test_missing_grader_flagged(self):
        for rid in self.ids[:3]:
            core.grade_response(self.db, rid, self.A, GOOD, [], 4)
            core.grade_response(self.db, rid, self.B, GOOD, [], 4)
        core.grade_response(self.db, self.ids[3], self.A, GOOD, [], 4)
        r = self.export()
        self.assertEqual(r["summary"]["status_counts"], {"missing_grader_a": 1, "missing_grader_b": 2, "paired": 3})

    def test_same_grader_refused(self):
        with self.assertRaises(core.BenchError):
            calibration.calibration_export(self.db, self.run, self.A, f" {self.A} ")

    def test_blind_file_has_no_identities(self):
        self.db.execute("UPDATE runs SET provider='AcmeAI', model_name='secret-model-9' WHERE id=?", (self.run,))
        self.db.commit()
        self.grade_all()
        core.grade_response(self.db, self.ids[0], self.A, GOOD, [], 4, "private reviewer note")
        r = self.export()
        blob = json.dumps(r) + calibration.export_csv(r)
        forbidden = ["AcmeAI", "secret-model-9", self.run, "mock-public-context", "private reviewer note", "ctx-0", "R-"]
        for row in self.db.execute("SELECT id, content, content_hash, blind_code FROM responses"):
            forbidden += [row["id"], row["content_hash"], row["blind_code"], json.loads(row["content"])["response"][:30]]
        forbidden += [g for (g,) in self.db.execute("SELECT id FROM grades")]
        for s in forbidden:
            self.assertNotIn(s, blob)
        header = next(csv.reader(io.StringIO(calibration.export_csv(r))))
        self.assertEqual(header[:4], ["key", "status", "risk_tier", "category"])

    def test_cli_leaves_db_byte_identical(self):
        self.grade_all()
        self.db.close()
        before = (hashlib.sha256(self.path.read_bytes()).hexdigest(), self.path.stat().st_mtime_ns)
        res = subprocess.run([sys.executable, "-E", "-s", "-m", "scripts.calibration_export", "--db", str(self.path),
                              "--run-id", self.run, "--grader-a", self.A, "--grader-b", self.B,
                              "--out", str(self.dir / "cal")], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual((hashlib.sha256(self.path.read_bytes()).hexdigest(), self.path.stat().st_mtime_ns), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["cal.csv", "cal.json", "cal.sqlite3"])
        rows = list(csv.DictReader(io.StringIO((self.dir / "cal.csv").read_text(encoding="utf-8"))))
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(x["status"] == "paired" for x in rows))
        self.db = sqlite3.connect(self.path)


class CalibrationLookupTests(unittest.TestCase):
    """Lead-only key lookup: resolves K- keys from the DB; graders never get the link."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / "lk.sqlite3"
        self.db = core.connect(self.path)
        core.load_builtin(self.db)
        self.run = make_run(self.db, "2.0.0")
        self.ids = resp_ids(self.db, self.run)
        self.decoy = core.copy_run_for_rubric(self.db, self.run, "1.0.0")
        for rid in self.ids:
            core.grade_response(self.db, rid, "human-a", GOOD, [], 4)
        core.grade_response(self.db, self.ids[0], "dot-ai", GOOD, [], 3)

    def tearDown(self):
        self.db.close()

    def test_flagged_key_resolves_to_source(self):
        exp = calibration.calibration_export(self.db, self.run, "human-a", "dot-ai")
        flagged = next(x["key"] for x in exp["rows"] if x["status"] == "missing_grader_b")
        [hit] = calibration.lookup_keys(self.db, self.run, [flagged.lower()])
        row = self.db.execute("SELECT * FROM responses WHERE id=?", (hit["response_id"],)).fetchone()
        self.assertEqual(row["run_id"], self.run)
        self.assertEqual(calibration.calibration_key(self.db, row["id"]), flagged)
        self.assertTrue(hit["answer_hash_ok"])
        self.assertEqual({h["grader"] for h in hit["grade_history"]}, {"human-a"})
        self.assertNotIn("dot-ai", hit["latest_grade_per_grader"])

    def test_key_from_other_run_or_database_not_found(self):
        decoy_key = calibration.calibration_key(self.db, resp_ids(self.db, self.decoy)[0])
        other = core.connect(self.dir / "other.sqlite3")
        try:
            foreign = calibration.calibration_key(other, self.ids[0])  # same id, different salt
        finally:
            other.close()
        res = calibration.lookup_keys(self.db, self.run, [decoy_key, foreign, "K-000000000000"])
        self.assertEqual([x["found"] for x in res], [False, False, False])

    def test_lookup_has_no_model_identity_or_text(self):
        self.db.execute("UPDATE runs SET provider='AcmeAI', model_name='secret-model-9' WHERE id=?", (self.run,))
        self.db.commit()
        core.grade_response(self.db, self.ids[1], "dot-ai", GOOD, [], 3, "private reviewer note")
        key = calibration.calibration_key(self.db, self.ids[1])
        blob = json.dumps(calibration.lookup_keys(self.db, self.run, [key]))
        content = json.loads(self.db.execute("SELECT content FROM responses WHERE id=?", (self.ids[1],)).fetchone()[0])
        for s in ("AcmeAI", "secret-model-9", "private reviewer note", content["response"][:30]):
            self.assertNotIn(s, blob)

    def test_graders_never_get_keys_or_salt(self):
        keys = {calibration.calibration_key(self.db, rid) for rid in self.ids}
        salt = core._salt(self.db).decode()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), grader_app.make_handler(self.db, self.run, "dot-ai"))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            pages = b"".join(op.open(f"http://127.0.0.1:{httpd.server_port}{p}", timeout=30).read()
                             for p in ("/g/items", "/g/rubric", "/", "/grade.js")).decode()
        finally:
            httpd.shutdown()
            httpd.server_close()
        bundle = json.dumps(core.export_bundle(self.db))
        for blob in (pages, bundle):
            self.assertNotIn(salt, blob)
            for k in keys:
                self.assertNotIn(k, blob)

    def test_cli_read_only_and_exit_codes(self):
        key = calibration.calibration_key(self.db, self.ids[2])
        self.db.close()
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        cmd = [sys.executable, "-E", "-s", "-m", "scripts.calibration_lookup", "--db", str(self.path), "--run-id", self.run]
        ok = subprocess.run(cmd + [key], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)[0]["response_id"], self.ids[2])
        miss = subprocess.run(cmd + ["K-000000000000"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(miss.returncode, 1)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["lk.sqlite3"])
        self.db = sqlite3.connect(self.path)


if __name__ == "__main__":
    unittest.main()
