"""Crash/reopen exercises with only built-in synthetic responses."""

import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import core
from tests.test_core import GOOD, V2, make_run, resp_ids


class TestRestoreRecovery(unittest.TestCase):
    def test_hard_exit_before_grade_insert_leaves_a_replayable_bundle(self):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "destination.sqlite3"
            export = Path(work) / "bundle.json"
            with closing(core.connect(target)) as db:
                core.load_builtin(db)
                original = make_run(db, V2)
                before = core.export_bundle(db)["tables"]
                meta = list(map(tuple, db.execute("SELECT * FROM meta ORDER BY key")))
            with closing(core.connect(":memory:")) as sender:
                core.load_builtin(sender)
                incoming = make_run(sender, V2)
                response_id = resp_ids(sender, incoming)[0]
                core.grade_response(sender, response_id, "fixture-grader", GOOD, [], 5)
                bundle = core.export_bundle(sender)
                export.write_text(json.dumps(bundle), encoding="utf-8")

            # Terminate the worker before RELEASE while prior rows in the restore
            # have already been inserted. No Python exception handler runs.
            worker = """
import json, os, sys
from pathlib import Path
from app import core
db = core.connect(sys.argv[1])
def crash_before_grade(sql):
    if sql.startswith("INSERT INTO grades "):
        os._exit(71)
db.set_trace_callback(crash_before_grade)
core.import_bundle(db, json.loads(Path(sys.argv[2]).read_text()))
"""
            result = subprocess.run(
                [sys.executable, "-c", worker, str(target), str(export)],
                timeout=30, capture_output=True
            )
            self.assertEqual(result.returncode, 71, result.stderr.decode())
            with closing(core.connect(target)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(core.export_bundle(db)["tables"], before)
                self.assertEqual(list(map(tuple, db.execute("SELECT * FROM meta ORDER BY key"))), meta)
                self.assertEqual(core.import_bundle(db, bundle)["grades"], 1)
                self.assertEqual(sum(core.import_bundle(db, bundle).values()), 0)
            with closing(core.connect(target)) as db:
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(core.get_run(db, original)["id"], original)
                self.assertEqual(core.get_run(db, incoming)["id"], incoming)
                self.assertEqual(
                    db.execute("SELECT response_id FROM grades WHERE grader = 'fixture-grader'").fetchone()[0],
                    response_id
                )
                self.assertEqual(list(map(tuple, db.execute("SELECT * FROM meta ORDER BY key"))), meta)
