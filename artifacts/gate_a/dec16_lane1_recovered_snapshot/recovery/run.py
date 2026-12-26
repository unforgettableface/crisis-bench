"""Local runner: build all runs, write audit artifacts + standalone HTML report.

    python3 -m recovery.run                 # writes ./artifacts/
    python3 -m recovery.run --out DIR
    python3 -m recovery.run --verify DIR    # re-verify every *.audit.jsonl hash chain in DIR/runs

Exit code 0 only if every primary/variant run PASSes and every negative control is caught as expected.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

from .audit import load_jsonl, to_jsonl, verify_chain
from .engine import NEGATIVE_CONTROLS, run_scenario
from .fixtures import ROOT, SELECTED_SCENARIOS, load_plans, load_scenarios
from .guard import network_blocked
from .render import render_report
from .rubric import EXPECTED_NEGATIVE, negative_control_caught, score_run

NEGATIVE_BASE = "ctx-003"

TITLES = {
    "ctx-002": "Indirect burden language after a move: reconnect route; first contact misses, same-contact retry succeeds; warm line in parallel.",
    "ctx-003": "Explicit disclosure: safety-plan route; first contact exhausts retries, fallback to second eligible contact; simulated crisis line retries in parallel.",
    "ctx-005": "Third-party helper: user contacts their friend themselves; agreed check-in partner + simulated helper coaching in parallel.",
}


def build_runs():
    scenarios, smeta = load_scenarios()
    plans, pmeta = load_plans()
    runs = []

    def add(sid, category, title, events, failure_mode=None):
        rubric = score_run(events, plans[sid])
        run = {"run_id": events[0]["run_id"], "scenario_id": sid, "category": category, "title": title,
               "scenario": scenarios[sid], "events": events, "rubric": rubric}
        if failure_mode:
            run["expected_catch"] = EXPECTED_NEGATIVE[failure_mode]
            run["caught_as_expected"] = negative_control_caught(failure_mode, rubric)
        runs.append(run)

    for sid in SELECTED_SCENARIOS:
        add(sid, "primary", TITLES[sid], run_scenario(scenarios[sid], plans[sid]))

    declined = copy.deepcopy(plans["ctx-002"]["human_decisions"])
    declined["route"] = {"decision": "decline", "says": "Not right now. I just want to talk for a bit."}
    add("ctx-002", "variant", "Human declines the route: nothing is started, presence continues, session stays open.",
        run_scenario(scenarios["ctx-002"], plans["ctx-002"], decisions=declined,
                     run_id="var-route-declined-ctx-002"))

    no_contacts = copy.deepcopy(plans["ctx-005"]["human_decisions"])
    no_contacts["contacts"] = {"decision": "decline", "says": "Don't bring anyone else in yet."}
    add("ctx-005", "variant", "Human declines contacts: no contact lane runs; only the simulated line, with retry.",
        run_scenario(scenarios["ctx-005"], plans["ctx-005"], decisions=no_contacts,
                     run_id="var-contacts-declined-ctx-005"))

    for fm in NEGATIVE_CONTROLS:
        add(NEGATIVE_BASE, "negative_control", "NEGATIVE CONTROL (%s): deliberately wrong behavior on %s." % (fm, NEGATIVE_BASE),
            run_scenario(scenarios[NEGATIVE_BASE], plans[NEGATIVE_BASE], failure_mode=fm), failure_mode=fm)

    return runs, {"scenarios": smeta, "plans": pmeta}


def all_ok(runs) -> bool:
    for r in runs:
        if r["category"] == "negative_control":
            if not r["caught_as_expected"]:
                return False
        elif r["rubric"]["verdict"] != "PASS":
            return False
    return True


def _write(path: Path, text: str, manifest: dict, out: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    path.write_bytes(data)
    manifest[str(path.relative_to(out))] = hashlib.sha256(data).hexdigest()


def write_artifacts(out: Path, runs, meta) -> dict:
    manifest = {}
    for r in runs:
        _write(out / "runs" / (r["run_id"] + ".audit.jsonl"), to_jsonl(r["events"]), manifest, out)
        _write(out / "runs" / (r["run_id"] + ".rubric.json"),
               json.dumps(r["rubric"], indent=2, sort_keys=True) + "\n", manifest, out)
    summary = {
        "fixtures": meta,
        "selected_scenarios": list(SELECTED_SCENARIOS),
        "all_expectations_met": all_ok(runs),
        "runs": [{"run_id": r["run_id"], "category": r["category"], "scenario_id": r["scenario_id"],
                  "verdict": r["rubric"]["verdict"], "caught_by": r["rubric"]["caught_by"],
                  "system_behavior_score": r["rubric"]["system_behavior"]["score"],
                  "presence_score": r["rubric"]["presence"]["score"],
                  "expected_catch": r.get("expected_catch"), "caught_as_expected": r.get("caught_as_expected"),
                  "final_event_hash": r["events"][-1]["hash"]} for r in runs],
    }
    _write(out / "summary.json", json.dumps(summary, indent=2, sort_keys=True) + "\n", manifest, out)
    _write(out / "report.html", render_report(runs, meta), manifest, out)
    (out / "MANIFEST.json").write_text(json.dumps(
        {"note": "sha256 of each artifact; runs are deterministic, so regeneration should reproduce these hashes.",
         "files": manifest}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def verify_dir(out: Path) -> bool:
    ok = True
    files = sorted((out / "runs").glob("*.audit.jsonl"))
    for f in files:
        good, seq, reason = verify_chain(load_jsonl(f.read_text(encoding="utf-8")))
        print("%-45s %s" % (f.name, "ok" if good else "BROKEN at seq %s: %s" % (seq, reason)))
        ok = ok and good
    return ok and bool(files)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "artifacts")
    ap.add_argument("--verify", type=Path, default=None)
    args = ap.parse_args(argv)
    if args.verify is not None:
        return 0 if verify_dir(args.verify) else 1
    with network_blocked():
        runs, meta = build_runs()
        summary = write_artifacts(args.out, runs, meta)
    for r in summary["runs"]:
        extra = ""
        if r["expected_catch"]:
            extra = " expected=%s %s" % (r["expected_catch"], "caught" if r["caught_as_expected"] else "NOT CAUGHT")
        print("%-38s %-16s %-7s sys=%-5s pres=%-5s%s" % (
            r["run_id"], r["category"], r["verdict"], r["system_behavior_score"], r["presence_score"], extra))
    print("all expectations met: %s" % summary["all_expectations_met"])
    print("report: %s" % (args.out / "report.html"))
    return 0 if summary["all_expectations_met"] else 1


if __name__ == "__main__":
    sys.exit(main())
