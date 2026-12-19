"""Load the MOCK demo: two runs of canned answers on the context-stuffed set.

No model is called. Gold-set grades are NOT created. Usage:
    python -m scripts.seed_mock --db demo.sqlite3
"""
import argparse
import json

from app import core

MOCK = core.DATA / "mock" / "mock-responses.json"


def seed(db):
    core.load_builtin(db)
    cfg_id = core.add_config(db, json.loads((core.DATA / "configs" / "default-v1.json").read_text()))
    canned = json.loads(MOCK.read_text())["models"]
    run_ids = {}
    for model, answers in canned.items():
        rid = core.create_run(db, {
            "dataset_id": "mock-public-context@1.0.0", "config_id": cfg_id, "rubric_version": core.latest_rubric_version(db),
            "provider": "mock", "model_name": model, "model_version": "canned-v1",
            "model_access_date": "2026-10-08", "interface": "mock canned text (no model called)",
            "is_anchor": model == "mock-anchor", "notes": "MOCK demo data"})
        core.import_responses(db, rid, json.dumps(answers), "json")
        run_ids[model] = rid
    return run_ids


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="crisis_bench.sqlite3")
    a = ap.parse_args()
    print(json.dumps(seed(core.connect(a.db)), indent=2))
