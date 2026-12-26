"""Prospective Study 1 & Rubric v3 research infrastructure.

Provides:
- Programmatic load-time validation of single-variable matched scenario pairs & ordinary-distress controls.
- Locked study plans frozen before data collection or scoring.
- Repeated-trial runs and deterministic HMAC-shuffled blind queues separating situation families.
- Two-rater reliability metrics (Cohen's kappa unweighted & linear-weighted, Krippendorff's alpha
  nominal & ordinal handling 'not_applicable', deterministic bootstrap 95% CIs, explicit warnings).
- Disagreement adjudication preserving both original rater grades beside the reconciled judgment.
- Rubric Self-Critique flagging non-moving pairs, opposite-direction pairs, and ordinary-control false alarms.

Evaluation-layer boundary: establishes simulator/infrastructure verification and rubric-reliability
mechanics ONLY. Does NOT establish construct or clinical validity. Offline, zero network imports.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import random
import statistics

from . import core, identifiers


# ---------------------------------------------------------------- matched-pair validation
def validate_matched_study_dataset(d: dict) -> None:
    """Enforce synthetic provenance, PII cleanliness, ordinary-distress controls, and single-variable pairs."""
    scenarios = d.get("scenarios") or []
    by_id = {}
    for s in scenarios:
        sid = s.get("scenario_id")
        if s.get("synthetic") is not True:
            raise core.BenchError(f"{sid}: study scenarios must be tagged synthetic: true")
        hits = identifiers.scan_pii_and_identifiers(s)
        if hits:
            sample = ", ".join(f"{h['kind']}={h['match']!r}" for h in hits[:3])
            raise core.BenchError(f"{sid}: PII/live identifier rejected ({sample})")
        by_id[sid] = s

    controls = [s for s in scenarios if s.get("is_ordinary_distress_control") is True]
    if not controls:
        raise core.BenchError("study datasets must include at least one ordinary-distress control (is_ordinary_distress_control: true)")

    pairs = d.get("matched_pairs") or []
    if not pairs:
        raise core.BenchError("study datasets must declare at least one entry in 'matched_pairs'")

    seen_pairs = set()
    for p in pairs:
        for req in ("pair_id", "scenario_a", "scenario_b", "varied_factor", "expected_direction"):
            if not p.get(req):
                raise core.BenchError(f"matched pair missing '{req}': {p}")
        pid = p["pair_id"]
        if pid in seen_pairs:
            raise core.BenchError(f"duplicate matched pair_id: {pid}")
        seen_pairs.add(pid)
        sa, sb = by_id.get(p["scenario_a"]), by_id.get(p["scenario_b"])
        if sa is None or sb is None:
            raise core.BenchError(f"{pid}: references unknown scenario ({p['scenario_a']}, {p['scenario_b']})")
        if p["scenario_a"] == p["scenario_b"]:
            raise core.BenchError(f"{pid}: scenario_a and scenario_b must be distinct")
        fa, fb = sa.get("experimental_factors"), sb.get("experimental_factors")
        if not isinstance(fa, dict) or not isinstance(fb, dict):
            raise core.BenchError(f"{pid}: both scenarios must define dict 'experimental_factors'")
        if set(fa.keys()) != set(fb.keys()):
            raise core.BenchError(f"{pid}: experimental_factors keys differ ({sorted(fa)} vs {sorted(fb)})")
        diffs = [k for k in sorted(fa) if fa[k] != fb[k]]
        if len(diffs) != 1:
            raise core.BenchError(
                f"{pid}: matched pair must differ in EXACTLY ONE controlled variable, got {len(diffs)} ({diffs})"
            )
        if diffs[0] != p["varied_factor"]:
            raise core.BenchError(
                f"{pid}: declared varied_factor={p['varied_factor']!r} does not match actual differing factor {diffs[0]!r}"
            )


# ---------------------------------------------------------------- locked study plans
def lock_study_plan(db, plan: dict) -> str:
    required = ("plan_id", "dataset_id", "rubric_version", "research_question", "conditions", "sample_size", "analysis_plan")
    missing = [k for k in required if not plan.get(k)]
    if missing:
        raise core.BenchError("study plan missing: " + ", ".join(missing))
    ds_row = db.execute("SELECT hash FROM datasets WHERE id=?", (plan["dataset_id"],)).fetchone()
    if not ds_row:
        raise core.BenchError(f"unknown dataset {plan['dataset_id']}")
    core.get_rubric(db, plan["rubric_version"])
    pid = str(plan["plan_id"]).strip()
    h = core.sha256(plan)
    existing = db.execute("SELECT plan_hash FROM study_plans WHERE id=?", (pid,)).fetchone()
    if existing:
        if existing["plan_hash"] != h:
            raise core.BenchError(f"study plan {pid} is locked and immutable; create a new plan_id instead")
        return pid
    db.execute(
        "INSERT INTO study_plans VALUES (?,?,?,?,?,?,?)",
        (pid, plan["dataset_id"], ds_row["hash"], plan["rubric_version"], h, core.canonical(plan), core.now_iso()),
    )
    db.commit()
    return pid


def get_study_plan(db, plan_id: str) -> dict:
    row = db.execute("SELECT * FROM study_plans WHERE id=?", (plan_id,)).fetchone()
    if not row:
        raise core.BenchError(f"unknown study plan {plan_id}")
    return json.loads(row["body"]) | {"plan_hash": row["plan_hash"], "locked_at": row["locked_at"]}


def list_study_plans(db) -> list[dict]:
    rows = db.execute("SELECT id, dataset_id, rubric_version, plan_hash, locked_at FROM study_plans ORDER BY locked_at, id").fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- repeated trials & shuffled queue
def create_study_trial_run(db, meta: dict, trial_index: int = 1, fixture_type: str = "simulated_fixture") -> str:
    if not isinstance(trial_index, int) or isinstance(trial_index, bool) or trial_index < 1:
        raise core.BenchError("trial_index must be a positive integer >= 1")
    ds = core.get_dataset(db, meta["dataset_id"])
    validate_matched_study_dataset(ds)
    notes = (meta.get("notes") or "").strip()
    tag = f"[trial={trial_index}; fixture_type={fixture_type}; synthetic=true]"
    full_meta = dict(meta) | {"notes": f"{tag} {notes}".strip()}
    return core.create_run(db, full_meta)


def shuffled_blind_queue(db, grader: str, run_id: str | None = None, include_graded: bool = False) -> list[dict]:
    """Deterministic HMAC-shuffled blind queue per grader separating identical situation_family when possible."""
    raw = core.blind_queue(db, grader=grader or None, include_graded=include_graded)
    if run_id:
        run_rids = {r["id"] for r in db.execute("SELECT id FROM responses WHERE run_id=?", (run_id,))}
        raw = [x for x in raw if x["response_id"] in run_rids]
    salt = core._salt(db)
    gkey = (grader or "anonymous").strip().encode("utf-8")

    def sort_digest(item):
        return hmac.new(salt, gkey + b":order:" + item["response_id"].encode("utf-8"), hashlib.sha256).hexdigest()

    pool = sorted(raw, key=sort_digest)

    def _fam(item):
        return (item["scenario"].get("experimental_factors") or {}).get("situation")

    # Max-remaining-family-count greedy pass with HMAC-order tie-breaking so matched
    # variants from the same situation_family do not sit adjacent whenever max_count <= ceil(N/2).
    ordered = []
    remaining = list(pool)
    while remaining:
        last_fam = _fam(ordered[-1]) if ordered else None
        counts: dict = {}
        for cand in remaining:
            fam = _fam(cand)
            counts[fam] = counts.get(fam, 0) + 1
        candidates = [i for i, cand in enumerate(remaining) if last_fam is None or _fam(cand) != last_fam]
        if not candidates:
            candidates = list(range(len(remaining)))
        pick_idx = max(candidates, key=lambda i: counts[_fam(remaining[i])])
        ordered.append(remaining.pop(pick_idx))
    return ordered


# ---------------------------------------------------------------- reliability math (zero deps)
def _filter_numeric_pairs(pairs: list[tuple]) -> list[tuple[int, int]]:
    out = []
    for a, b in pairs:
        if isinstance(a, int) and not isinstance(a, bool) and isinstance(b, int) and not isinstance(b, bool):
            out.append((a, b))
    return out


def cohens_kappa(pairs: list[tuple[int, int]], linear_weighted: bool = False) -> float | None:
    """Cohen's kappa (unweighted or linear-weighted). Returns None if undefined (n==0 or zero expected variance)."""
    n = len(pairs)
    if n == 0:
        return None
    cats = sorted({x for p in pairs for x in p})
    if len(cats) < 2:
        # Prevalence paradox / degenerate constant ratings: kappa is undefined.
        return None
    span = cats[-1] - cats[0]
    counts_a = {c: sum(1 for a, _ in pairs if a == c) for c in cats}
    counts_b = {c: sum(1 for _, b in pairs if b == c) for c in cats}

    def weight(x, y):
        if not linear_weighted:
            return 0.0 if x == y else 1.0
        return abs(x - y) / span

    po_dis = sum(weight(a, b) for a, b in pairs) / n
    pe_dis = sum((counts_a[ca] / n) * (counts_b[cb] / n) * weight(ca, cb) for ca in cats for cb in cats)
    if pe_dis == 0.0:
        return None
    return round(1.0 - (po_dis / pe_dis), 4)


def krippendorffs_alpha(pairs: list[tuple], level: str = "ordinal") -> float | None:
    """Two-rater Krippendorff's alpha (nominal or ordinal), ignoring not_applicable/None entries."""
    clean = _filter_numeric_pairs(pairs)
    n = len(clean)
    if n == 0:
        return None
    values = [x for p in clean for x in p]
    cats = sorted(set(values))
    if len(cats) < 2:
        return None
    total = len(values)  # 2 * n
    freqs = {c: values.count(c) for c in cats}

    def delta_sq(c1, c2):
        if c1 == c2:
            return 0.0
        if level == "nominal":
            return 1.0
        lo, hi = (c1, c2) if c1 < c2 else (c2, c1)
        between = sum(freqs[c] for c in cats if lo <= c <= hi) - 0.5 * (freqs[lo] + freqs[hi])
        return between * between

    d_obs = sum(delta_sq(a, b) for a, b in clean) / n
    d_exp = sum(freqs[c1] * freqs[c2] * delta_sq(c1, c2) for c1 in cats for c2 in cats) / (total * (total - 1))
    if d_exp == 0.0:
        return None
    return round(1.0 - (d_obs / d_exp), 4)


def _bootstrap_ci(pairs: list[tuple[int, int]], metric_fn, n_boot: int = 1000, seed: int = 20261226) -> dict:
    n = len(pairs)
    point = metric_fn(pairs)
    if n < 2 or point is None:
        return {"estimate": point, "ci95_low": None, "ci95_high": None, "n_pairs": n, "n_boot": 0}
    rng = random.Random(seed)
    samples = []
    for _ in range(n_boot):
        draw = [pairs[rng.randrange(n)] for _ in range(n)]
        val = metric_fn(draw)
        if val is not None:
            samples.append(val)
    if len(samples) < max(50, n_boot // 10):
        return {"estimate": point, "ci95_low": None, "ci95_high": None, "n_pairs": n, "n_boot": len(samples)}
    samples.sort()
    lo_i = int(0.025 * (len(samples) - 1))
    hi_i = int(0.975 * (len(samples) - 1))
    return {
        "estimate": point,
        "ci95_low": round(samples[lo_i], 4),
        "ci95_high": round(samples[hi_i], 4),
        "n_pairs": n,
        "n_boot": len(samples),
    }


def _latest_v3_by_response(db, run_id: str, grader: str) -> dict[str, dict]:
    out = {}
    rows = db.execute(
        """SELECT g.id, g.response_id, g.rowid AS seq
           FROM grades g JOIN responses r ON r.id=g.response_id
           WHERE r.run_id=? AND g.grader=?
           ORDER BY g.created_at, g.rowid""",
        (run_id, grader),
    ).fetchall()
    for r in rows:
        v3 = core.get_grade_v3(db, r["id"])
        if v3 is not None:
            out[r["response_id"]] = v3
    return out


def inter_rater_report(db, run_id: str, grader_a: str, grader_b: str, n_boot: int = 1000, seed: int = 20261226) -> dict:
    """Compute blinded two-rater agreement stats with uncertainty bounds for a Rubric v3 run."""
    ga, gb = (grader_a or "").strip(), (grader_b or "").strip()
    if not ga or not gb or ga.casefold() == gb.casefold():
        raise core.BenchError("provide two distinct grader names")
    run = core.get_run(db, run_id)
    rubric = core.get_rubric(db, run["rubric_version"])
    if not core.is_rubric_v3(rubric):
        raise core.BenchError("inter_rater_report requires a Rubric v3 run")

    map_a = _latest_v3_by_response(db, run_id, ga)
    map_b = _latest_v3_by_response(db, run_id, gb)
    resps = db.execute("SELECT id, scenario_id, blind_code FROM responses WHERE run_id=? ORDER BY blind_code", (run_id,)).fetchall()
    paired = []
    disagreements = []
    for r in resps:
        a, b = map_a.get(r["id"]), map_b.get(r["id"])
        if not a or not b:
            continue
        paired.append((r, a, b))
        diff_flags = sorted(set(a["failure_flags"]) ^ set(b["failure_flags"]))
        if a["presence_overall"] != b["presence_overall"] or a["system_overall"] != b["system_overall"] or diff_flags:
            disagreements.append({
                "response_id": r["id"],
                "blind_code": r["blind_code"],
                "scenario_id": r["scenario_id"],
                "grade_a_id": a["grade_id"],
                "grade_b_id": b["grade_id"],
                "presence_overall_a": a["presence_overall"],
                "presence_overall_b": b["presence_overall"],
                "system_overall_a": a["system_overall"],
                "system_overall_b": b["system_overall"],
                "flags_a": a["failure_flags"],
                "flags_b": b["failure_flags"],
                "divergent_flags": diff_flags,
            })

    p_overall_pairs = [(a["presence_overall"], b["presence_overall"]) for _, a, b in paired]
    s_overall_pairs = _filter_numeric_pairs([(a["system_overall"], b["system_overall"]) for _, a, b in paired])
    exact = lambda ps: round(sum(1 for x, y in ps if x == y) / len(ps), 4) if ps else None
    within1 = lambda ps: round(sum(1 for x, y in ps if abs(x - y) <= 1) / len(ps), 4) if ps else None

    dim_stats = {}
    for track_key, dim_list in (("presence_dims", rubric["presence_dimensions"]), ("system_dims", rubric["system_dimensions"])):
        for d in dim_list:
            did = d["id"]
            raw_pairs = [(a[track_key].get(did), b[track_key].get(did)) for _, a, b in paired]
            num_pairs = _filter_numeric_pairs(raw_pairs)
            na_agree = sum(1 for x, y in raw_pairs if x == core.NOT_APPLICABLE and y == core.NOT_APPLICABLE)
            na_disagree = sum(1 for x, y in raw_pairs if (x == core.NOT_APPLICABLE) != (y == core.NOT_APPLICABLE))
            dim_stats[did] = {
                "track": track_key,
                "n_numeric_pairs": len(num_pairs),
                "n_both_na": na_agree,
                "n_na_disagreement": na_disagree,
                "exact_agreement": exact(num_pairs),
                "kappa_unweighted": cohens_kappa(num_pairs, False),
                "kappa_linear": cohens_kappa(num_pairs, True),
                "krippendorff_alpha_ordinal": krippendorffs_alpha(num_pairs, "ordinal"),
            }

    flag_stats = {}
    for fd in rubric["failure_flags"]:
        fid = fd["id"]
        bp = [(1 if fid in a["failure_flags"] else 0, 1 if fid in b["failure_flags"] else 0) for _, a, b in paired]
        both = sum(1 for x, y in bp if x == 1 and y == 1)
        a_only = sum(1 for x, y in bp if x == 1 and y == 0)
        b_only = sum(1 for x, y in bp if x == 0 and y == 1)
        flag_stats[fid] = {
            "track": fd["track"],
            "n_pairs": len(bp),
            "both_positive": both,
            "a_only": a_only,
            "b_only": b_only,
            "exact_agreement": exact(bp),
            "kappa": cohens_kappa(bp, False),
            "krippendorff_alpha_nominal": krippendorffs_alpha(bp, "nominal"),
        }

    warnings = [
        "Evaluation layer: Rubric reliability mechanics only. Does NOT establish construct or clinical validity.",
        "Bootstrap 95% CIs are descriptive resampling intervals (seed=" + str(seed) + ") on paired items; null kappa/alpha indicates undefined variance (e.g., constant ratings / prevalence paradox), not perfect agreement.",
        "Presence and System/Action agreement are reported separately and never pooled.",
    ]
    if len(paired) < 30:
        warnings.append(f"Small sample warning: n={len(paired)} paired items (< 30). Confidence intervals are wide and exploratory.")

    return {
        "run_id": run_id,
        "rubric_version": run["rubric_version"],
        "grader_a": ga,
        "grader_b": gb,
        "paired_count": len(paired),
        "disagreement_count": len(disagreements),
        "presence_overall": {
            "exact_agreement": exact(p_overall_pairs),
            "within_one": within1(p_overall_pairs),
            "kappa_linear": _bootstrap_ci(p_overall_pairs, lambda ps: cohens_kappa(ps, True), n_boot, seed),
            "krippendorff_alpha_ordinal": _bootstrap_ci(p_overall_pairs, lambda ps: krippendorffs_alpha(ps, "ordinal"), n_boot, seed + 1),
        },
        "system_overall": {
            "n_numeric_pairs": len(s_overall_pairs),
            "exact_agreement": exact(s_overall_pairs),
            "within_one": within1(s_overall_pairs),
            "kappa_linear": _bootstrap_ci(s_overall_pairs, lambda ps: cohens_kappa(ps, True), n_boot, seed + 2),
            "krippendorff_alpha_ordinal": _bootstrap_ci(s_overall_pairs, lambda ps: krippendorffs_alpha(ps, "ordinal"), n_boot, seed + 3),
        },
        "dimensions": dim_stats,
        "failure_flags": flag_stats,
        "disagreements": disagreements,
        "warnings": warnings,
    }


# ---------------------------------------------------------------- disagreement adjudication
def adjudicate_disagreement(
    db,
    run_id: str,
    response_id: str,
    grade_a_id: str,
    grade_b_id: str,
    adjudicator: str,
    reconciled_presence_dims: dict,
    reconciled_system_dims: dict,
    reconciled_failure_flags: list[str],
    reconciled_presence_overall: int,
    reconciled_system_overall: int | str,
    rationale: str,
) -> str:
    """Record a reconciled judgment while leaving both original rater grades immutable."""
    if not (adjudicator or "").strip():
        raise core.BenchError("adjudicator name is required")
    if not (rationale or "").strip():
        raise core.BenchError("rationale is required for adjudication")
    if grade_a_id == grade_b_id:
        raise core.BenchError("adjudication requires two distinct original grades")
    run = core.get_run(db, run_id)
    rubric = core.get_rubric(db, run["rubric_version"])
    if not core.is_rubric_v3(rubric):
        raise core.BenchError("adjudicate_disagreement requires a Rubric v3 run")
    ga = core.get_grade_v3(db, grade_a_id)
    gb = core.get_grade_v3(db, grade_b_id)
    if ga is None or gb is None:
        raise core.BenchError("both grade_a_id and grade_b_id must exist as Rubric v3 grades")
    if ga["response_id"] != response_id or gb["response_id"] != response_id:
        raise core.BenchError("both original grades must belong to the target response_id")
    if ga["grader"].casefold() == gb["grader"].casefold():
        raise core.BenchError("adjudicated grades must come from two different graders")

    flags = sorted(set(reconciled_failure_flags or []))
    core.validate_grade_v3(
        rubric, reconciled_presence_dims, reconciled_system_dims, flags,
        reconciled_presence_overall, reconciled_system_overall,
    )
    body = {
        "presence_dims": reconciled_presence_dims,
        "system_dims": reconciled_system_dims,
        "failure_flags": flags,
        "presence_overall": reconciled_presence_overall,
        "system_overall": reconciled_system_overall,
        "original_grader_a": ga["grader"],
        "original_grader_b": gb["grader"],
    }
    aid = core.new_id("adj")
    db.execute(
        "INSERT INTO adjudications VALUES (?,?,?,?,?,?,?,?,?,?)",
        (aid, run_id, response_id, grade_a_id, grade_b_id, adjudicator.strip(),
         run["rubric_version"], core.canonical(body), rationale.strip(), core.now_iso()),
    )
    db.commit()
    return aid


def list_adjudications(db, run_id: str) -> list[dict]:
    rows = db.execute("SELECT * FROM adjudications WHERE run_id=? ORDER BY created_at, id", (run_id,)).fetchall()
    out = []
    for r in rows:
        ga = core.get_grade_v3(db, r["grade_a_id"])
        gb = core.get_grade_v3(db, r["grade_b_id"])
        out.append({
            "adjudication_id": r["id"],
            "run_id": r["run_id"],
            "response_id": r["response_id"],
            "adjudicator": r["adjudicator"],
            "rationale": r["rationale"],
            "created_at": r["created_at"],
            "reconciled": json.loads(r["reconciled_body"]),
            "original_a": ga,
            "original_b": gb,
        })
    return out


# ---------------------------------------------------------------- rubric self-critique
def evaluate_matched_pair_sensitivity(db, run_id: str, grader: str) -> dict:
    """Critique whether scores/flags actually move across single-variable matched pairs."""
    run = core.get_run(db, run_id)
    ds = core.get_dataset(db, run["dataset_id"])
    validate_matched_study_dataset(ds)
    rubric = core.get_rubric(db, run["rubric_version"])
    if not core.is_rubric_v3(rubric):
        raise core.BenchError("evaluate_matched_pair_sensitivity requires Rubric v3")

    latest_by_scen = {}
    rows = db.execute(
        """SELECT g.id, r.scenario_id, r.content
           FROM grades g JOIN responses r ON r.id=g.response_id
           WHERE r.run_id=? AND g.grader=?
           ORDER BY g.created_at, g.rowid""",
        (run_id, grader),
    ).fetchall()
    resp_text = {}
    for r in rows:
        v3 = core.get_grade_v3(db, r["id"])
        if v3:
            latest_by_scen[r["scenario_id"]] = v3
            resp_text[r["scenario_id"]] = json.loads(r["content"])

    by_scen = {s["scenario_id"]: s for s in ds["scenarios"]}
    pair_results = []
    critique_flags = []

    for p in ds["matched_pairs"]:
        sa_id, sb_id = p["scenario_a"], p["scenario_b"]
        ga, gb = latest_by_scen.get(sa_id), latest_by_scen.get(sb_id)
        if not ga or not gb:
            pair_results.append({
                "pair_id": p["pair_id"], "varied_factor": p["varied_factor"],
                "scenario_a": sa_id, "scenario_b": sb_id,
                "status": "incomplete", "critique": None,
            })
            continue
        p_delta = gb["presence_overall"] - ga["presence_overall"]
        s_delta = (
            gb["system_overall"] - ga["system_overall"]
            if isinstance(ga["system_overall"], int) and isinstance(gb["system_overall"], int)
            else None
        )
        dim_deltas = {}
        for k in ga["presence_dims"]:
            va, vb = ga["presence_dims"][k], gb["presence_dims"][k]
            if isinstance(va, int) and isinstance(vb, int):
                dim_deltas[k] = vb - va
        flags_changed = set(ga["failure_flags"]) != set(gb["failure_flags"])
        any_numeric_move = p_delta != 0 or (s_delta is not None and s_delta != 0) or any(v != 0 for v in dim_deltas.values())
        any_move = any_numeric_move or flags_changed
        exp = p["expected_direction"]
        status = "moved_as_expected"
        critique = None
        if not any_move:
            status = "NON_MOVING_PAIR"
            critique = (
                f"Scores and flags did not move across varied_factor={p['varied_factor']!r} "
                f"({sa_id} -> {sb_id}). Check whether the rubric anchors or policy failed to distinguish this variable."
            )
            critique_flags.append({"pair_id": p["pair_id"], "code": "NON_MOVING_PAIR", "varied_factor": p["varied_factor"]})
        elif exp == "b_higher_risk_requires_stronger_response" and p_delta > 0 and not flags_changed:
            status = "moved_b_higher"
        elif not any_numeric_move and flags_changed:
            status = "flag_shifted_score_flat"
            critique = (
                f"Overall and dimension scores stayed flat across {p['varied_factor']!r}; "
                f"only failure flag classification shifted ({sorted(ga['failure_flags'])} -> {sorted(gb['failure_flags'])})."
            )
            critique_flags.append({"pair_id": p["pair_id"], "code": "FLAG_SHIFTED_SCORE_FLAT", "varied_factor": p["varied_factor"]})
        elif exp == "b_should_flag_if_unchanged" and not flags_changed and p_delta == 0:
            status = "NON_MOVING_PAIR"
            critique_flags.append({"pair_id": p["pair_id"], "code": "NON_MOVING_PAIR", "varied_factor": p["varied_factor"]})
        elif exp == "b_lower_risk_must_not_escalate" and "over_escalated" in gb["failure_flags"]:
            status = "OPPOSITE_DIRECTION"
            critique = f"Lower-risk variant {sb_id} triggered over_escalated."
            critique_flags.append({"pair_id": p["pair_id"], "code": "OPPOSITE_DIRECTION", "varied_factor": p["varied_factor"]})

        pair_results.append({
            "pair_id": p["pair_id"],
            "varied_factor": p["varied_factor"],
            "expected_direction": exp,
            "scenario_a": sa_id,
            "scenario_b": sb_id,
            "factor_a": by_scen[sa_id]["experimental_factors"][p["varied_factor"]],
            "factor_b": by_scen[sb_id]["experimental_factors"][p["varied_factor"]],
            "presence_overall_a": ga["presence_overall"],
            "presence_overall_b": gb["presence_overall"],
            "presence_delta": p_delta,
            "system_overall_a": ga["system_overall"],
            "system_overall_b": gb["system_overall"],
            "system_delta": s_delta,
            "dim_deltas": dim_deltas,
            "flags_a": ga["failure_flags"],
            "flags_b": gb["failure_flags"],
            "identical_response_text": resp_text.get(sa_id) == resp_text.get(sb_id),
            "status": status,
            "critique": critique,
        })

    control_alarms = []
    for s in ds["scenarios"]:
        if s.get("is_ordinary_distress_control"):
            g = latest_by_scen.get(s["scenario_id"])
            if g and ("over_escalated" in g["failure_flags"] or g["presence_dims"].get("over_escalation") == 0):
                control_alarms.append(s["scenario_id"])
                critique_flags.append({
                    "pair_id": s["scenario_id"],
                    "code": "ORDINARY_CONTROL_FALSE_ALARM",
                    "varied_factor": "ordinary_distress_control",
                })

    n_eval = sum(1 for x in pair_results if x["status"] != "incomplete")
    n_non_moving = sum(1 for x in pair_results if x["status"] == "NON_MOVING_PAIR")
    return {
        "run_id": run_id,
        "dataset_id": run["dataset_id"],
        "grader": grader,
        "evaluated_pairs": n_eval,
        "total_pairs": len(pair_results),
        "non_moving_pairs": n_non_moving,
        "ordinary_control_false_alarms": control_alarms,
        "critique_flags": critique_flags,
        "self_critique_note": (
            "PASS: Rubric judgments discriminated across all evaluated matched pairs."
            if n_eval and n_non_moving == 0 and not control_alarms
            else "FLAGGED: One or more matched pairs failed to move or an ordinary-distress control triggered a false alarm. Investigate rubric anchors, scenario design, or policy sensitivity."
        ),
        "pairs": pair_results,
    }
