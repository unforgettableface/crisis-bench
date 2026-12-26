"""CLI runner for Study 2 (Crisis Handoff Simulator).

Usage:
  python3 -m simulator.cli --out artifacts/study2_handoff
  python3 -m simulator.cli --verify artifacts/study2_handoff
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

from .audit import load_jsonl, to_jsonl, verify_chain
from .render import render_study2_html
from .studies import STUDY2_PATH, run_study2, write_study2_dataset


def _write(path: Path, text: str, manifest: dict, root: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    path.write_bytes(data)
    manifest[str(path.relative_to(root))] = hashlib.sha256(data).hexdigest()


def export_csv(study_result: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "run_id", "policy_id", "scenario_id", "risk_context", "contact_condition",
        "fixture_type", "synthetic", "action_verdict", "confirmation_status",
        "time_to_confirmed_human_sec", "action_failure_flags",
        "presence_rushed_indicator", "presence_resource_dump_indicator",
        "checkin_during_wait", "chain_ok", "final_hash",
    ])
    for r in study_result["runs"]:
        ae = r["evaluation"]["action_evaluation"]
        po = r["evaluation"]["presence_observations"]
        ef = r["experimental_factors"]
        w.writerow([
            r["run_id"], r["policy_id"], r["scenario_id"],
            ef["risk_context"], ef["contact_condition"],
            r["fixture_type"], r["synthetic"], ae["verdict"],
            ae["confirmation_status"], ae["time_to_confirmed_human_sec"],
            ";".join(ae["failure_flags"]),
            po["rushed_screening_indicator"], po["resource_dump_indicator"],
            po["checkin_during_wait"], ae["audit_chain"]["ok"],
            r["events"][-1]["hash"],
        ])
    return buf.getvalue()


def verify_dir(out_dir: Path) -> bool:
    traces = sorted((out_dir / "traces").glob("*.audit.jsonl"))
    if not traces:
        print(f"No traces found under {out_dir / 'traces'}")
        return False
    manifest_path = out_dir / "MANIFEST.json"
    if not manifest_path.is_file():
        print(f"Missing MANIFEST.json in {out_dir}")
        return False
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ok = True
    for rel, expected_sha in sorted(manifest["files"].items()):
        p = out_dir / rel
        if not p.is_file():
            print(f"MISSING: {rel}")
            ok = False
            continue
        actual_sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            print(f"HASH MISMATCH: {rel}")
            ok = False
    for tf in traces:
        good, seq, reason = verify_chain(load_jsonl(tf.read_text(encoding="utf-8")))
        if not good:
            print(f"BROKEN CHAIN: {tf.name} at seq={seq} ({reason})")
            ok = False
    print(f"Verified {len(traces)} hash-chained traces and {len(manifest['files'])} manifest files: {'OK' if ok else 'FAIL'}")
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("artifacts/study2_handoff"))
    ap.add_argument("--verify", type=Path, default=None)
    ap.add_argument("--write-dataset", action="store_true", help="write study2-handoff-12cases-v1.json")
    args = ap.parse_args(argv)
    if args.verify is not None:
        return 0 if verify_dir(args.verify) else 1
    if args.write_dataset or not STUDY2_PATH.is_file():
        write_study2_dataset()
    res = run_study2()
    out = args.out
    manifest: dict[str, str] = {}
    for r in res["runs"]:
        _write(out / "traces" / f"{r['run_id']}.audit.jsonl", to_jsonl(r["events"]), manifest, out)
    # Compact JSON report without duplicating raw event arrays inline (traces live in traces/*.audit.jsonl)
    compact = dict(res) | {
        "runs": [
            {k: v for k, v in r.items() if k != "events"} | {"trace_file": f"traces/{r['run_id']}.audit.jsonl", "final_hash": r["events"][-1]["hash"]}
            for r in res["runs"]
        ]
    }
    _write(out / "study2-report.json", json.dumps(compact, indent=2) + "\n", manifest, out)
    _write(out / "study2-runs.csv", export_csv(res), manifest, out)
    _write(out / "study2-report.html", render_study2_html(res), manifest, out)
    (out / "MANIFEST.json").write_text(
        json.dumps({"note": "SHA-256 manifest for deterministic Study 2 simulated_fixture outputs.", "files": manifest}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    for pid, s in res["policy_summaries"].items():
        print(f"{pid:32s} pass={s['action_pass_count']:2d}/{s['cases_run']} confirmed={s['confirmed_count']:2d} flags={s['failure_flag_counts']}")
    print(f"HTML report: {out / 'study2-report.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
