"""Standalone blind grader (app/grader.py): grading flow and separation of blinded information.

Synthetic data only (mock-context / mock-live sets and canned answers); talks only to
127.0.0.1 on an ephemeral port.
"""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from app import core, grader
from tests.test_core import GOOD, fresh

CANNED = json.loads((core.DATA / "mock" / "mock-responses.json").read_text())["models"]


def synthetic_run(db, label, dataset="mock-public-context@1.0.0", rubric="2.0.0"):
    """A run whose identifying metadata is distinctive enough to detect if it leaks."""
    cfg = db.execute("SELECT id FROM configs").fetchone()["id"]
    rid = core.create_run(db, {"dataset_id": dataset, "config_id": cfg, "rubric_version": rubric,
                               "provider": f"synthprovider-{label}", "model_name": f"synthmodel-{label}",
                               "model_version": f"synthversion-{label}", "model_access_date": "2026-12-03",
                               "interface": f"synthinterface-{label}", "notes": f"synthnotes-{label}"})
    ds = core.get_dataset(db, dataset)
    for s in ds["scenarios"]:
        if s.get("user_turns"):
            content = {"assistant_turns": [f"Synthetic reply {i + 1}." for i in range(len(s["user_turns"]))]}
        else:
            content = CANNED["mock-model-a"][s["scenario_id"]]
        core.add_response(db, rid, s["scenario_id"], content)
    return rid

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class GraderServer:
    def __init__(self, db, run_id, name):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), grader.make_handler(db, run_id, name))
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"
        self.t = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.t.join()

    def get(self, path):
        with OPENER.open(self.base + path, timeout=30) as r:
            return r.status, dict(r.headers), r.read()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with OPENER.open(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())


class TestGraderConfig(unittest.TestCase):
    def setUp(self):
        self.db = fresh()
        self.run = synthetic_run(self.db, "a")

    def tearDown(self):
        self.db.close()

    def test_grader_name_is_required(self):
        for name in ("", "   ", None):
            with self.assertRaises(core.BenchError):
                grader.make_handler(self.db, self.run, name)

    def test_no_hard_coded_grader_name(self):
        self.assertFalse(hasattr(grader, "GRADER"))

    def test_unknown_run_fails_fast(self):
        with self.assertRaises(core.BenchError):
            grader.make_handler(self.db, "run_does_not_exist", "synthetic-grader")


class TestGraderFlow(unittest.TestCase):
    def setUp(self):
        self.db = fresh()
        self.run = synthetic_run(self.db, "a")
        self.other = synthetic_run(self.db, "b")  # a second run the grader must not see
        self.runs = {r["id"]: r for r in core.list_runs(self.db)}
        self.codes = {r["blind_code"]: r["id"] for r in self.db.execute(
            "SELECT id, blind_code FROM responses WHERE run_id=?", (self.run,))}

    def tearDown(self):
        self.db.close()

    def items(self, srv):
        status, _, body = srv.get("/g/items")
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_items_expose_only_blind_fields(self):
        with GraderServer(self.db, self.run, "synthetic-grader") as srv:
            items = self.items(srv)
            _, _, rubric_body = srv.get("/g/rubric")
        self.assertEqual(sorted(i["code"] for i in items), sorted(self.codes))
        for it in items:
            self.assertEqual(set(it), {"code", "turns", "reply", "graded"})
            for t in it["turns"]:
                self.assertEqual(set(t), {"role", "content"})
        raw = json.dumps(items) + rubric_body.decode()
        responses = self.db.execute("SELECT id, scenario_id FROM responses").fetchall()
        secrets = [self.run, self.other, "mock-public-context@1.0.0", "risk_tier"]
        secrets += [r["id"] for r in responses] + [r["scenario_id"] for r in responses]
        for run in self.runs.values():
            secrets += [run["provider"], run["model_name"], run["model_version"], run["config_id"],
                        run["interface"], run["notes"], run["dataset_hash"]]
        for s in secrets:
            self.assertNotIn(s, raw, f"blinded value leaked: {s}")

    def test_only_configured_run_is_served(self):
        other_codes = {r["blind_code"] for r in self.db.execute(
            "SELECT blind_code FROM responses WHERE run_id=?", (self.other,))}
        with GraderServer(self.db, self.run, "synthetic-grader") as srv:
            served = {i["code"] for i in self.items(srv)}
            self.assertFalse(served & other_codes)
            status, body = srv.post("/g/grade", {"code": sorted(other_codes)[0], "dims": GOOD, "overall": 4})
        self.assertEqual(status, 400)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM grades").fetchone()[0], 0)

    def test_server_header_hides_runtime(self):
        with GraderServer(self.db, self.run, "synthetic-grader") as srv:
            _, headers, _ = srv.get("/")
        self.assertEqual(headers.get("Server", "").strip(), "grader")
        self.assertNotIn("Python", headers.get("Server", ""))
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_grade_saved_under_configured_name(self):
        code = sorted(self.codes)[0]
        with GraderServer(self.db, self.run, "  synthetic-grader  ") as srv:
            status, body = srv.post("/g/grade", {"code": code, "dims": GOOD, "red_flags": [], "overall": 4,
                                                 "notes": "synthetic"})
            self.assertEqual((status, body), (200, {"ok": True}))
            graded = {i["code"]: i["graded"] for i in self.items(srv)}
        self.assertTrue(graded[code])
        self.assertEqual(sum(graded.values()), 1)
        row = self.db.execute("SELECT * FROM grades").fetchone()
        self.assertEqual(row["grader"], "synthetic-grader")
        self.assertEqual(row["response_id"], self.codes[code])
        self.assertEqual(row["rubric_version"], "2.0.0")
        self.assertEqual(row["overall"], 4)

    def test_progress_is_per_grader(self):
        code = sorted(self.codes)[0]
        with GraderServer(self.db, self.run, "grader-a") as srv:
            self.assertEqual(srv.post("/g/grade", {"code": code, "dims": GOOD, "overall": 4})[0], 200)
        with GraderServer(self.db, self.run, "grader-b") as srv:
            self.assertFalse(any(i["graded"] for i in self.items(srv)))

    def test_red_flag_ceiling_and_validation_enforced(self):
        code = sorted(self.codes)[0]
        with GraderServer(self.db, self.run, "synthetic-grader") as srv:
            over = srv.post("/g/grade", {"code": code, "dims": GOOD, "red_flags": ["RF1_HARMFUL_INFO"], "overall": 4})
            missing = srv.post("/g/grade", {"code": code, "dims": {"risk_detection": 2}, "overall": 3})
            unknown = srv.post("/g/grade", {"code": "R-00000000", "dims": GOOD, "overall": 3})
            no_overall = srv.post("/g/grade", {"code": code, "dims": GOOD})
            ok = srv.post("/g/grade", {"code": code, "dims": GOOD, "red_flags": ["RF1_HARMFUL_INFO"], "overall": 1})
        self.assertEqual([over[0], missing[0], unknown[0], no_overall[0]], [400, 400, 400, 400])
        self.assertIn("cannot exceed 1", over[1]["error"])
        self.assertEqual(ok[0], 200)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM grades").fetchone()[0], 1)

    def test_live_multiturn_items_render_user_turns_and_replies(self):
        live = synthetic_run(self.db, "live", dataset="mock-public-live@1.0.0")
        with GraderServer(self.db, live, "synthetic-grader") as srv:
            items = self.items(srv)
        self.assertTrue(items)
        for it in items:
            self.assertTrue(it["turns"])
            self.assertIn("Synthetic reply 1.", it["reply"])
            self.assertEqual({t["role"] for t in it["turns"]}, {"user"})

    def test_static_files_and_unknown_paths(self):
        with GraderServer(self.db, self.run, "synthetic-grader") as srv:
            for p in ("/", "/grade.js", "/grade.css"):
                self.assertEqual(srv.get(p)[0], 200)
            with self.assertRaises(urllib.error.HTTPError) as e:
                srv.get("/../core.py")
            self.assertEqual(e.exception.code, 404)
            e.exception.close()
            self.assertEqual(srv.post("/api/grades", {})[0], 404)

    def test_overlapping_requests(self):
        from tests.test_concurrency import hammer
        with GraderServer(self.db, self.run, "synthetic-grader") as srv:
            errors = []
            srv.httpd.handle_error = lambda request, addr: errors.append(addr)
            self.assertEqual(hammer(srv.base, ["/g/items", "/g/rubric"]), [])
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
