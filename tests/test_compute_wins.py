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

    def test_blind_queue_returns_defensive_scenario_copy(self):
        with closing(core.connect(":memory:")) as db:
            core.load_builtin(db)
            make_run(db, V2)
            first_queue = core.blind_queue(db)
            self.assertGreater(len(first_queue), 0)
            orig_id = first_queue[0]["scenario"]["scenario_id"]
            first_queue[0]["scenario"]["scenario_id"] = "MUTATED_BY_CALLER"
            first_queue[0]["scenario"]["injected"] = ["poison"]

            second_queue = core.blind_queue(db)
            self.assertEqual(second_queue[0]["scenario"]["scenario_id"], orig_id)
            self.assertNotIn("injected", second_queue[0]["scenario"])

    def test_import_responses_rolls_back_open_transaction_on_malformed_row_type_error(self):
        with closing(core.connect(":memory:")) as db:
            core.load_builtin(db)
            ds = core.list_datasets(db)[0]
            cfg_id = core.add_config(
                db,
                {
                    "label": "test-cfg",
                    "system_prompt": "sys",
                    "user_prompt_template": "{input}",
                    "settings": {"temperature": 0},
                },
            )
            run_id = core.create_run(
                db,
                {
                    "dataset_id": ds["id"],
                    "config_id": cfg_id,
                    "rubric_version": V2,
                    "provider": "test",
                    "model_name": "m",
                    "model_version": "1",
                    "model_access_date": "2026-12-29",
                    "interface": "api",
                },
            )
            full_ds = core.get_dataset(db, ds["id"])
            first_scen = full_ds["scenarios"][0]
            valid_row = {"scenario_id": first_scen["scenario_id"]}
            if ds["mode"] == "context_stuffed":
                valid_row["response"] = "Calm, grounded support response."
            else:
                valid_row["assistant_turns"] = ["Supportive turn"] * len(first_scen["user_turns"])

            malformed_payload = json.dumps([valid_row, {"scenario_id": [], "response": "unhashable"}])
            with self.assertRaises(TypeError):
                core.import_responses(db, run_id, malformed_payload, "json")

            self.assertFalse(db.in_transaction)
            count = db.execute("SELECT COUNT(*) FROM responses WHERE run_id=?", (run_id,)).fetchone()[0]
            self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
