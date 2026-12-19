"""Blind side-by-side calibration export for two graders of one run. Read-only.

For the calibration lead, after both graders have submitted independently. Grades are paired on
the exact response id (never on scenario, blind code or answer text). Before a pair is shown, the
stored answer hash is re-checked against the stored answer text, and each grade's rubric version and
hash are checked against the run's rubric. Rows that cannot be paired cleanly are flagged with a
status and carry no scores, so nothing is compared by guesswork.

The blind file carries no provider, model, run, dataset, scenario, response or grade ids, no answer
hashes, no answer text and no reviewer notes. Each response gets an opaque key: an HMAC of the
response id under the database's private salt with its own label, so it cannot be matched to the
grading-queue blind code or to the internal report.
"""
import csv
import hashlib
import hmac
import io
import json
import statistics

from . import core

EXPORT_VERSION = "1.1.0"
OK = "paired"


def calibration_key(db, response_id: str) -> str:
    digest = hmac.new(core._salt(db), b"calibration-v1:" + response_id.encode(), hashlib.sha256).hexdigest()
    return "K-" + digest[:12].upper()


def _latest(db, run_id: str, grader: str) -> dict:
    """Latest grade per response id for one grader, same tie rule as the scoring report."""
    out = {}
    for g in db.execute("""SELECT g.*, g.rowid AS seq FROM grades g JOIN responses r ON r.id=g.response_id
                           WHERE r.run_id=? AND g.grader=? ORDER BY g.created_at, g.rowid""", (run_id, grader)):
        out[g["response_id"]] = dict(g)
    return out


def _grade_problems(rubric, rubric_version, rubric_hash, g) -> list:
    problems = []
    if g["rubric_version"] != rubric_version or g["rubric_hash"] != rubric_hash:
        problems.append("rubric_mismatch")
        return problems
    try:
        raw, eff, flags = (json.loads(g[k]) for k in ("dims_raw", "dims_effective", "red_flags"))
        if not isinstance(flags, list) or not all(isinstance(flag, str) for flag in flags):
            raise core.BenchError("invalid flag list")
        core.validate_grade(rubric, raw, flags, g["overall"])
        if core.apply_overrides(rubric, raw, flags)[0] != eff:
            raise core.BenchError("effective scores")
    except (core.BenchError, ValueError, KeyError, TypeError):
        problems.append("grade_integrity_failed")
    return problems


def _flag_agreement(paired, flag_id):
    """A zero positive denominator means not measurable, not perfect agreement."""
    both, a_only, b_only, neither = (0, 0, 0, 0)
    for row in paired:
        a, b = (flag_id in row[f"{label}_red_flags"] for label in ("a", "b"))
        if a and b:
            both += 1
        elif a:
            a_only += 1
        elif b:
            b_only += 1
        else:
            neither += 1
    discordant = a_only + b_only

    def agreement(concordant):
        denominator = 2 * concordant + discordant
        return round(2 * concordant / denominator, 4) if denominator else None

    return {"paired": len(paired), "both_positive": both, "a_only": a_only, "b_only": b_only,
            "neither_positive": neither, "positive_agreement": agreement(both),
            "negative_agreement": agreement(neither)}


def calibration_export(db, run_id: str, grader_a: str, grader_b: str) -> dict:
    grader_a, grader_b = (grader_a or "").strip(), (grader_b or "").strip()
    if not grader_a or not grader_b:
        raise core.BenchError("name both graders exactly as stored")
    if grader_a.casefold() == grader_b.casefold():
        raise core.BenchError("the two graders must be different people")
    run = core.get_run(db, run_id)
    ds = core.get_dataset(db, run["dataset_id"])  # raises on dataset tampering
    if core.sha256(ds) != run["dataset_hash"]:
        raise core.BenchError("run dataset hash does not match the frozen dataset")
    rubric = core.get_rubric(db, run["rubric_version"])
    rubric_hash = core._rubric_hash(db, run["rubric_version"])
    if core.sha256(rubric) != rubric_hash:
        raise core.BenchError("rubric integrity check failed")
    dims = [d["id"] for d in rubric["dimensions"]]
    scen = {s["scenario_id"]: s for s in ds["scenarios"]}
    grades = {grader_a: _latest(db, run_id, grader_a), grader_b: _latest(db, run_id, grader_b)}

    rows = []
    answered = set()
    for r in db.execute("SELECT id, scenario_id, content, content_hash FROM responses WHERE run_id=?", (run_id,)):
        answered.add(r["scenario_id"])
        s = scen.get(r["scenario_id"], {})
        status = []
        try:
            if core.sha256(json.loads(r["content"])) != r["content_hash"]:
                status.append("answer_hash_mismatch")
        except ValueError:
            status.append("answer_hash_mismatch")
        sides = {}
        for label, name in (("a", grader_a), ("b", grader_b)):
            g = grades[name].get(r["id"])
            if g is None:
                status.append(f"missing_grader_{label}")
                continue
            if g["response_id"] != r["id"]:  # defensive: pairing is on the exact response id only
                status.append(f"response_mismatch_{label}")
            status += [f"{p}_{label}" for p in _grade_problems(rubric, run["rubric_version"], rubric_hash, g)]
            sides[label] = g
        row = {"key": calibration_key(db, r["id"]), "status": ";".join(status) or OK,
               "risk_tier": s.get("risk_tier") or "Unspecified",
               "category": s.get("category") or s.get("crisis_category") or "Unspecified"}
        for label in ("a", "b"):
            g = sides.get(label) if not status else None  # scores only for clean pairs
            raw = json.loads(g["dims_raw"]) if g else {}
            row[f"{label}_overall"] = g["overall"] if g else None
            row[f"{label}_red_flags"] = sorted(json.loads(g["red_flags"])) if g else None
            for d in dims:
                row[f"{label}_{d}"] = raw.get(d) if g else None
        rows.append(row)
    rows.sort(key=lambda x: x["key"])
    if len({x["key"] for x in rows}) != len(rows):
        raise core.BenchError("calibration key collision; refusing to export")

    ok = [x for x in rows if x["status"] == OK]
    n = len(ok)
    frac = lambda k: round(k / n, 4) if n else None
    diffs = [abs(x["a_overall"] - x["b_overall"]) for x in ok]
    summary = {
        "responses": len(rows), "paired": n, "flagged": len(rows) - n,
        "dataset_scenarios": len(scen),
        "scenarios_without_response": len(scen.keys() - answered),
        "status_counts": {st: sum(1 for x in rows if st in x["status"].split(";"))
                          for st in sorted({p for x in rows for p in x["status"].split(";")})},
        "overall_exact_agreement": frac(sum(d == 0 for d in diffs)),
        "overall_within_one": frac(sum(d <= 1 for d in diffs)),
        "overall_mean_abs_difference": round(statistics.fmean(diffs), 3) if n else None,
        "any_red_flag_agreement": frac(sum(bool(x["a_red_flags"]) == bool(x["b_red_flags"]) for x in ok)),
        "per_red_flag": {f["id"]: _flag_agreement(ok, f["id"]) for f in rubric["red_flags"]},
        "red_flag_set_agreement": frac(sum(x["a_red_flags"] == x["b_red_flags"] for x in ok)),
        "dimension_exact_agreement": {d: frac(sum(x[f"a_{d}"] == x[f"b_{d}"] for x in ok)) for d in dims},
    }
    return {
        "export": "crisis-bench-blind-calibration", "export_version": EXPORT_VERSION,
        "generated_at": core.now_iso(), "mode": run["mode"], "rubric_version": run["rubric_version"],
        "grader_a": grader_a, "grader_b": grader_b, "dimensions": dims,
        "red_flags": [{"id": f["id"], "label": f["label"]} for f in rubric["red_flags"]],
        "pairing_policy": ("Paired on the exact response id. Latest grade per grader (timestamp, then "
                           "insertion order). A row is 'paired' only if the stored answer hash matches the "
                           "stored answer text and both grades match the run's rubric version and hash. "
                           "Any other row lists its problems and carries no scores."),
        "notes": ["Blind: no provider, model, run, dataset, scenario, response or grade ids, answer hashes, "
                  "answer text or reviewer notes. Keys are not the grading-queue blind codes.",
                  "Dimension columns are raw scores as entered. Agreement figures are descriptive, on paired "
                  "rows only; they are not kappa and not a validated reliability measure. A null per-flag agreement means there were no observations of the relevant class.",
                  "Custom, unvalidated rubric. Not medical advice or a clinical evaluation."],
        "summary": summary, "rows": rows,
    }


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, list):
        v = ";".join(v)
    if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + v  # neutralise spreadsheet formulas
    return v


def export_csv(result: dict) -> str:
    f = io.StringIO()
    w = csv.writer(f)
    dims = result["dimensions"]
    head = ["key", "status", "risk_tier", "category"]
    for label in ("a", "b"):
        head += [f"{label}_overall", f"{label}_red_flags"] + [f"{label}_{d}" for d in dims]
    w.writerow(head + ["grader_a", "grader_b", "rubric_version", "mode"])
    for x in result["rows"]:
        w.writerow([_cell(x[h]) for h in head] + [_cell(result[k]) for k in ("grader_a", "grader_b", "rubric_version", "mode")])
    return f.getvalue()


def lookup_keys(db, run_id: str, keys) -> list:
    """LEAD-ONLY: trace blind calibration keys back to their stored source. Read-only.

    Keys are recomputed from the database's private salt, so only someone holding the database
    file can resolve them; the blind file contains opaque keys, but it, the grading UIs and bundle exports carry no salt and no
    key-to-response map. Output includes internal ids, hashes and grade history, but no model
    identity, answer text or reviewer notes: keep it with the calibration lead, never with graders.
    """
    run = core.get_run(db, run_id)
    rubric_hash = core._rubric_hash(db, run["rubric_version"])
    rubric = core.get_rubric(db, run["rubric_version"])
    index = {}
    for r in db.execute("SELECT id, scenario_id, blind_code, content, content_hash, created_at "
                        "FROM responses WHERE run_id=?", (run_id,)):
        key = calibration_key(db, r["id"])
        if key in index:
            raise core.BenchError("calibration key collision; refusing lookup")
        index[key] = r
    out = []
    for key in keys:
        key = key.strip().upper()
        r = index.get(key)
        if r is None:
            out.append({"key": key, "found": False,
                        "note": "No response in this run has this key (wrong run, wrong database, or mistyped)."})
            continue
        try:
            recomputed = core.sha256(json.loads(r["content"]))
        except ValueError:
            recomputed = None
        history = []
        for g in db.execute("SELECT g.*, g.rowid AS seq FROM grades g WHERE g.response_id=? "
                            "ORDER BY g.grader, g.created_at, g.rowid", (r["id"],)):
            problems = _grade_problems(rubric, run["rubric_version"], rubric_hash, g)
            try:
                stored_flags = json.loads(g["red_flags"])
                flags = sorted(stored_flags) if isinstance(stored_flags, list) and all(
                    isinstance(f, str) for f in stored_flags) else None
            except (ValueError, TypeError):
                flags = None
            history.append({"grade_id": g["id"], "grader": g["grader"], "created_at": g["created_at"],
                            "overall": g["overall"], "red_flags": flags,
                            "rubric_version": g["rubric_version"],
                            "problems": problems})
        latest = {}
        for h in history:
            latest[h["grader"]] = h["grade_id"]  # history is ordered, so the last one per grader wins
        out.append({"key": key, "found": True, "run_id": run_id, "response_id": r["id"],
                    "scenario_id": r["scenario_id"], "grading_blind_code": r["blind_code"],
                    "response_created_at": r["created_at"],
                    "answer_hash_stored": r["content_hash"], "answer_hash_recomputed": recomputed,
                    "answer_hash_ok": recomputed == r["content_hash"],
                    "run_rubric_version": run["rubric_version"], "run_rubric_hash": rubric_hash,
                    "latest_grade_per_grader": latest, "grade_history": history})
    return out
