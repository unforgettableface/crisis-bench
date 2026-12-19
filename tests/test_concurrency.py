"""Overlapping HTTP requests must not corrupt or break the shared SQLite connection.

ThreadingHTTPServer handles each request on its own thread, but the app keeps one
sqlite3 connection. Without serialisation, overlapping requests raise
sqlite3.InterfaceError / ProgrammingError and surface as 400s or dropped connections.
"""
import threading
import unittest
import urllib.error
import urllib.request

from app import core, server
from tests.test_core import GOOD, fresh, make_run, resp_ids


def hammer(base, paths, workers=4, rounds=10):
    # 4 workers stays under socketserver's default listen backlog (5), so any failure
    # here comes from request handling, not from the OS refusing connections.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    failures, lock = [], threading.Lock()

    def worker():
        for _ in range(rounds):
            for p in paths:
                try:
                    with opener.open(base + p, timeout=30) as r:
                        r.read()
                        status = r.status
                except urllib.error.HTTPError as e:
                    status = e.code
                except Exception as e:  # dropped connection, reset, timeout
                    status = type(e).__name__
                if status != 200:
                    with lock:
                        failures.append((p, status))

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return failures


class TestMainServerConcurrency(unittest.TestCase):
    def test_overlapping_requests_all_succeed(self):
        db = fresh()
        run = make_run(db, "2.0.0")
        base_run = make_run(db, "2.0.0")
        for rid in (run, base_run):
            for i in resp_ids(db, rid):
                core.grade_response(db, i, "reviewer", GOOD, [], 4)
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(db))
        server_errors = []
        httpd.handle_error = lambda request, addr: server_errors.append(addr)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            q = f"run_id={run}&baseline={base_run}"
            failures = hammer(f"http://127.0.0.1:{httpd.server_port}",
                              [f"/api/report?{q}", f"/api/report.csv?{q}", f"/api/report.html?{q}",
                               "/api/overview", "/api/queue?grader=reviewer&all=1"])
            self.assertEqual(failures, [])
            self.assertEqual(server_errors, [])
        finally:
            httpd.shutdown()
            httpd.server_close()
            t.join()
            db.close()


if __name__ == "__main__":
    unittest.main()
