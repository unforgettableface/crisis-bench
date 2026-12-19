"""Blind side-by-side calibration export for two graders of one run. Opens the database read-only.

    python3 -m scripts.calibration_export --db your.sqlite3 --run-id run_EXACT_ID \\
        --grader-a first-reviewer --grader-b second-reviewer --out reports/calibration
Writes <out>.csv and <out>.json. Run it only after both graders have submitted independently.
"""
import argparse
import json
import sqlite3
from pathlib import Path

from app import core
from app.calibration import calibration_export, export_csv


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--grader-a", required=True)
    p.add_argument("--grader-b", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    path = Path(a.db).resolve()
    if not path.is_file():
        p.error(f"no database at {path}")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")  # one read snapshot for runs, answers, and both graders
        r = calibration_export(db, a.run_id, a.grader_a, a.grader_b)
    except core.BenchError as e:
        p.error(str(e))
    finally:
        db.close()
    out = Path(a.out)
    targets = [(out.with_suffix(".csv"), export_csv(r)),
               (out.with_suffix(".json"), json.dumps(r, indent=2))]
    created = []
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        for target, content in targets:
            # Exclusive creation protects existing reports and the input database even if the
            # requested output path (or a link at that path) points to the database.
            with target.open("x", encoding="utf-8", newline="") as f:
                created.append(target)
                f.write(content)
    except OSError as e:
        for target in created:
            target.unlink(missing_ok=True)
        p.error(f"cannot create fresh calibration outputs: {e}")
    for target, _ in targets:
        print(target)
    s = r["summary"]
    print(f"{s['paired']} paired, {s['flagged']} flagged of {s['responses']} responses: {s['status_counts']}")


if __name__ == "__main__":
    main()
