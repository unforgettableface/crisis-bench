"""Tests for SQLite WAL/index setup, single-query blind_queue, and tamper-evident dataset cache."""
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from app import core
from tests.test_core import V2, make_run


class CrisisBenchComputeWinsTests(unittest.TestCase):
    def test_file_db_enables_wal_and_indexes(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "bench.sqlite3"
            with closing(core.connect(db_path)) as db:
                mode = db.execute("PRAGMA journal_mode").fetchone()[0].lower()
                self.assertEqual(mode, "wal")
                indexes = {
                    r[0]
                    for r in db.execute(
                        "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
                    ).fetchall()
                }
                self.assertTrue(
                    {
                        "idx_responses_run_id",
                        "idx_grades_response_grader",
                        "idx_runs_anchor_lookup",
                        "idx_gold_grades_dataset_id",
                    } <= indexes
                )

    def test_blind_queue_avoids_n_plus_1_queries_and_dataset_cache_detects_tampering(self):
        with closing(core.connect(":memory:")) as db:
            core.load_builtin(db)
            r1 = make_run(db, V2)
            r2 = make_run(db, V2)
            total_resps = db.execute("SELECT COUNT(*) FROM responses").fetchone()[0]
            self.assertGreaterEqual(total_resps, 10)

            executed: list[str] = []
            db.set_trace_callback(executed.append)
            try:
                queue = core.blind_queue(db, grader="alice", include_graded=False)
            finally:
                db.set_trace_callback(None)
            self.assertEqual(len(queue), total_resps)
            # Single JOIN query + 1 dataset lookup regardless of response count (was 3*N + 1).
            self.assertLessEqual(len(executed), 4)

            # Corrupting datasets.body in SQLite must still fail integrity verification even after cache warm-up.
            did = core.get_run(db, r1)["dataset_id"]
            db.execute("UPDATE datasets SET body = ? WHERE id = ?", ('{"corrupted":true}', did))
            with self.assertRaises(core.BenchError):
                core.get_dataset(db, did)
            self.assertNotEqual(r1, r2)


if __name__ == "__main__":
    unittest.main()
