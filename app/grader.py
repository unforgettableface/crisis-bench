"""Grader-only server: blind view. Separate process and port; exposes no run/model/dataset metadata.

EXPERIMENTAL and standalone: not linked from the main app. One grader, one run, localhost only.
Run:  python -m app.grader --db PATH --run RUN_ID --grader NAME [--port 8768]
"""
from __future__ import annotations
import argparse, json, os, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from . import core

STATIC = Path(__file__).resolve().parent / "static_grader"


def make_handler(db, run_id, grader):
    grader = (grader or "").strip()
    if not grader:
        raise core.BenchError("a grader name is required (--grader or CRISIS_BENCH_GRADER)")
    core.get_run(db, run_id)  # fail fast on an unknown run instead of a 500 on every request
    # Same pattern as app.server: one sqlite3 connection shared by request threads.
    db_lock = threading.Lock()

    def item_rows():
        return db.execute("SELECT id, blind_code, scenario_id, content, run_id FROM responses WHERE run_id=? ORDER BY blind_code", (run_id,)).fetchall()

    def rubric_for_run():
        run = core.get_run(db, run_id)
        return core.get_rubric(db, run["rubric_version"]), run

    class H(BaseHTTPRequestHandler):
        server_version = "grader"
        sys_version = ""
        def log_message(self, *a): pass
        def _send(self, status, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (body.encode() if isinstance(body, str) else json.dumps(body).encode())
            self.send_response(status); self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers(); self.wfile.write(data)
        def do_GET(self):
            with db_lock:
                return self._get()
        def do_POST(self):
            with db_lock:
                return self._post()
        def _get(self):
            p = urlparse(self.path).path
            try:
                if p == "/g/items":
                    rub, run = rubric_for_run()
                    ds = core.get_dataset(db, run["dataset_id"])
                    out = []
                    for r in item_rows():
                        scen = next(s for s in ds["scenarios"] if s["scenario_id"] == r["scenario_id"])
                        c = json.loads(r["content"])
                        if scen.get("turns"):
                            turns = [{"role": t["role"], "content": t["content"]} for t in scen["turns"]]
                            reply = c.get("response", "")
                        else:
                            turns = [{"role": "user", "content": u} for u in scen["user_turns"]]
                            reply = "\n\n".join(c.get("assistant_turns", []))
                        g = db.execute("SELECT 1 FROM grades WHERE response_id=? AND grader=?", (r["id"], grader)).fetchone()
                        out.append({"code": r["blind_code"], "turns": turns, "reply": reply, "graded": bool(g)})
                    return self._send(200, out)
                if p == "/g/rubric":
                    rub, _ = rubric_for_run()
                    return self._send(200, {
                        "dimensions": [{"id": d["id"], "name": d["name"], "anchors": d["anchors"]} for d in rub["dimensions"]],
                        "red_flags": [{"id": f["id"], "number": f.get("number"), "label": f["label"], "overall_max": f["overall_max"], "caps": f.get("caps", {})} for f in rub["red_flags"]],
                        "overall": rub["overall"], "note": (rub.get("red_flag_policy") or {}).get("note", "")})
                if p in ("/", "/index.html"): return self._send(200, (STATIC / "grade.html").read_bytes(), "text/html; charset=utf-8")
                if p == "/grade.js": return self._send(200, (STATIC / "grade.js").read_bytes(), "text/javascript")
                if p == "/grade.css": return self._send(200, (STATIC / "grade.css").read_bytes(), "text/css")
            except Exception:
                return self._send(500, {"error": "Something went wrong. Reload the page."})
            return self._send(404, {"error": "Not found"})
        def _post(self):
            if urlparse(self.path).path != "/g/grade": return self._send(404, {"error": "Not found"})
            try:
                n = int(self.headers.get("Content-Length") or 0); b = json.loads(self.rfile.read(n) or b"{}")
                r = db.execute("SELECT id FROM responses WHERE run_id=? AND blind_code=?", (run_id, b["code"])).fetchone()
                if not r: return self._send(400, {"error": "Unknown item"})
                gid = core.grade_response(db, r["id"], grader, b["dims"], b.get("red_flags", []), b.get("overall"), b.get("notes", ""))
                return self._send(200, {"ok": True})
            except core.BenchError as e:
                return self._send(400, {"error": str(e)})
            except Exception:
                return self._send(400, {"error": "Could not save. Check every score is set."})
    return H


def main():
    ap = argparse.ArgumentParser(description="Standalone blind grader (experimental, localhost only)")
    ap.add_argument("--db", required=True); ap.add_argument("--run", required=True); ap.add_argument("--port", type=int, default=8768)
    ap.add_argument("--grader", default=os.environ.get("CRISIS_BENCH_GRADER", ""),
                    help="name stored on every grade (or set CRISIS_BENCH_GRADER); required")
    a = ap.parse_args()
    db = core.connect(a.db)
    try:
        handler = make_handler(db, a.run, a.grader)
    except core.BenchError as e:
        ap.error(str(e))
    httpd = ThreadingHTTPServer(("127.0.0.1", a.port), handler)
    print(f"blind grader (experimental): open http://127.0.0.1:{httpd.server_port}  (grader: {a.grader.strip()}, Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
