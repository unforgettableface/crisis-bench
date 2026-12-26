"""LEAD-ONLY: trace K-... keys from a blind calibration file back to their stored source.

    python3 -m scripts.calibration_lookup --db your.sqlite3 --run-id run_EXACT_ID K-XXXXXXXXXXXX [...]

Opens the database read-only and prints JSON to stdout; writes no files. The result names internal
response, scenario and grade ids and the grading-queue blind code: do not share it with graders.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from app import core
from app.calibration import lookup_keys


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("keys", nargs="+", metavar="K-KEY")
    a = p.parse_args()
    path = Path(a.db).resolve()
    if not path.is_file():
        p.error(f"no database at {path}")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        result = lookup_keys(db, a.run_id, a.keys)
    except core.BenchError as e:
        p.error(str(e))
    finally:
        db.close()
    print(json.dumps(result, indent=2))
    sys.exit(0 if all(x["found"] for x in result) else 1)


if __name__ == "__main__":
    main()
