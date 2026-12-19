"""Local-only HTTP server for the crisis-response benchmark prototype.

Binds to 127.0.0.1 by default. Makes no outbound network requests and calls no models.
Run:  python -m app.server   (from the project root)
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import core, report

STATIC = Path(__file__).resolve().parent / "static"


def make_handler(db):
    # ThreadingHTTPServer runs each request on its own thread, but every request shares
    # this one sqlite3 connection. Serialise database work so overlapping requests
    # (e.g. report preview + downloads) cannot interleave on the connection.
    db_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "crisis-bench/" + core.APP_VERSION

        def log_message(self, fmt, *args):  # keep the console quiet
            pass

        # -------------------------------------------------- helpers
        def _send(self, status, body, ctype="application/json", filename=None):
            data = body if isinstance(body, bytes) else (
                body.encode() if isinstance(body, str) else json.dumps(body, indent=2).encode())
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(data)

        def _json(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def _route(self, method):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                with db_lock:
                    result = self.dispatch(method, url.path, q)
            except core.BenchError as e:
                return self._send(400, {"error": str(e)})
            except (KeyError, json.JSONDecodeError, TypeError) as e:
                return self._send(400, {"error": f"bad request: {e}"})
            if result is None:
                return self._send(404, {"error": "not found"})
            if isinstance(result, tuple):
                return self._send(200, result[0], result[1], result[2])
            return self._send(200, result)

        def do_GET(self):
            url = urlparse(self.path)
            if not url.path.startswith("/api/"):
                rel = "index.html" if url.path in ("", "/") else url.path.lstrip("/")
                f = (STATIC / rel).resolve()
                if STATIC in f.parents and f.is_file():
                    return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "text/plain")
                return self._send(404, {"error": "not found"})
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        # -------------------------------------------------- API
        def dispatch(self, m, path, q):
            if m == "GET":
                if path in ("/api/report", "/api/report.html", "/api/report.csv"):
                    result = report.scoring_report(db, q["run_id"], q.get("grader") or None, q.get("baseline") or None)
                    if path.endswith(".html"):
                        return (report.render_html(result), "text/html; charset=utf-8", "scoring-report.html" if q.get("download") else None)
                    if path.endswith(".csv"):
                        return (report.export_csv(result), "text/csv; charset=utf-8", "scoring-report.csv")
                    return result
                if path == "/api/overview":
                    return {"app_version": core.APP_VERSION, "datasets": core.list_datasets(db),
                            "runs": core.list_runs(db),
                            "rubrics": [dict(db.execute("SELECT * FROM rubrics WHERE version=?", (v,)).fetchone())
                                        | {"body": json.loads(db.execute("SELECT body FROM rubrics WHERE version=?",
                                                                         (v,)).fetchone()["body"])}
                                        for v in core.list_rubric_versions(db)],
                            "latest_rubric": core.latest_rubric_version(db),
                            "configs": [dict(r) | {"body": json.loads(r["body"])} for r in
                                        db.execute("SELECT * FROM configs ORDER BY created_at")],
                            "gold": core.gold_status(db)}
                if path == "/api/dataset":
                    return core.get_dataset(db, q["id"])
                if path == "/api/queue":
                    return core.blind_queue(db, q.get("grader") or None, q.get("all") == "1")
                if path == "/api/summary":
                    return core.run_summary(db, q["run_id"])
                if path == "/api/drift":
                    return core.drift_report(db, q["new"], q["baseline"])
                if path == "/api/manifest":
                    return core.run_manifest(db, q["run_id"])
                if path == "/api/export/bundle":
                    return (json.dumps(core.export_bundle(db), indent=2), "application/json",
                            "crisis-bench-bundle.json")
                if path == "/api/export/grades.csv":
                    return (core.export_grades_csv(db, q.get("unblind") == "1"), "text/csv",
                            "grades.csv")
                return None
            body = self._json()
            if path == "/api/datasets":
                return {"id": core.freeze_dataset(db, body)}
            if path == "/api/rubrics":
                return {"version": core.add_rubric(db, body)}
            if path == "/api/configs":
                return {"id": core.add_config(db, body)}
            if path == "/api/runs":
                return {"id": core.create_run(db, body)}
            if path == "/api/runs/copy":
                return {"id": core.copy_run_for_rubric(db, body["run_id"], body["rubric_version"])}
            if path == "/api/responses":
                return {"id": core.add_response(db, body["run_id"], body["scenario_id"], body["content"])}
            if path == "/api/responses/import":
                return core.import_responses(db, body["run_id"], body["text"], body["format"])
            if path == "/api/grades":
                return {"id": core.grade_response(db, body["response_id"], body.get("grader", ""),
                                                  body["dims"], body.get("red_flags", []),
                                                  body.get("overall"), body.get("notes", ""))}
            if path == "/api/gold/import":
                return {"imported": core.import_gold_grades(db, body["dataset_id"], body["rows"],
                                                            body.get("source", ""))}
            if path == "/api/import/bundle":
                return core.import_bundle(db, body)
            return None

    return Handler


def serve(db_path, host="127.0.0.1", port=8765):
    db = core.connect(db_path)
    core.load_builtin(db)
    httpd = ThreadingHTTPServer((host, port), make_handler(db))
    return httpd


def main():
    ap = argparse.ArgumentParser(description="Crisis-response benchmark (offline prototype)")
    ap.add_argument("--db", default=os.environ.get("CRISIS_BENCH_DB", "crisis_bench.sqlite3"))
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1",
                    help="keep 127.0.0.1 so the tool is never exposed on your network")
    a = ap.parse_args()
    httpd = serve(a.db, a.host, a.port)
    print(f"crisis-bench {core.APP_VERSION}: open http://{a.host}:{a.port}  (db: {a.db}, Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
