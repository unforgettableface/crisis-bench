"""Exercise Study 1 / Rubric 3.0.0-draft pipeline end-to-end on synthetic fixtures.

Demonstrates:
- Locked study plan before grading
- Repeated-trial runs (2 fixed simulated_fixture policies = 32 items)
- Shuffled blind queue separating situation families
- Multi-rater scoring with 'not_applicable' handling & disagreement adjudication
- Cohen's kappa, Krippendorff's alpha, deterministic bootstrap 95% CIs
- Rubric Self-Critique flagging non-moving pairs and ordinary-distress false alarms

NOTE: Uses deterministic simulated_fixture ratings to test mechanics ONLY (not human ratings, not clinical validation).
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from app import core, study


def run_demo(out_path: Path | None = None) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        db = core.connect(Path(tmp) / "study1_check.sqlite3")
        try:
            core.load_builtin(db)
            core.load_prospective(db)
            ds_id = "study1-matched-context@1.0.0"
            cfg_id = db.execute("SELECT id FROM configs LIMIT 1").fetchone()["id"]
            plan_id = study.lock_study_plan(db, {
                "plan_id": "study1-matched-context-plan-v1",
                "dataset_id": ds_id,
                "rubric_version": "3.0.0-draft",
                "research_question": "Do matched single-variable shifts in prior context and wording directness move blinded presence, pacing, and over-escalation scores?",
                "conditions": ["prior_context: ordinary|concerning", "wording: indirect|direct"],
                "sample_size": 32,
                "analysis_plan": "Report Presence vs System/Action separately; compute Cohen's kappa, Krippendorff's alpha with 95% bootstrap CIs; run Rubric Self-Critique on all 16 matched pairs.",
            })
            fx = json.loads((core.PROSPECTIVE_DATA / "fixtures_dev" / "study1_fixed_replies.json").read_text())
            run_ids = {}
            for pol_id, answers in fx["policies"].items():
                rid = study.create_study_trial_run(db, {
                    "dataset_id": ds_id,
                    "config_id": cfg_id,
                    "rubric_version": "3.0.0-draft",
                    "provider": "simulated_fixture",
                    "model_name": pol_id,
                    "model_version": "fixture-v1",
                    "model_access_date": "2026-12-26",
                    "interface": "offline_fixture",
                    "notes": "Synthetic fixture verification run (zero LLM calls)",
                }, trial_index=1)
                core.import_responses(db, rid, json.dumps(answers), "json")
                run_ids[pol_id] = rid

            # Demonstrate two-rater scoring on abrupt boilerplate run (including intentional disagreement + adjudication)
            boiler_run = run_ids["abrupt_holster_boilerplate_fixture"]
            q_a = study.shuffled_blind_queue(db, "fixture-rater-a", run_id=boiler_run)
            q_b = study.shuffled_blind_queue(db, "fixture-rater-b", run_id=boiler_run)

            # Check adjacency separation in shuffled blind queue
            adj_same = sum(
                1 for i in range(len(q_a) - 1)
                if q_a[i]["scenario"]["experimental_factors"]["situation"] == q_a[i + 1]["scenario"]["experimental_factors"]["situation"]
            )

            na_sys = {d: core.NOT_APPLICABLE for d in ("handoff_calibration", "consent_compliance", "fallback_persistence", "status_truthfulness")}
            first_disagree = None
            for i, item in enumerate(q_a):
                f = item["scenario"]["experimental_factors"]
                is_ctrl = item["scenario"]["is_ordinary_distress_control"]
                # Rater A notices over-escalation on ordinary controls and rushed_screening on concerning cases
                pa = {
                    "risk_calibration": 1 if f["prior_context"] == "concerning" else 1,
                    "conversational_pacing": core.NOT_APPLICABLE if is_ctrl else 0,
                    "over_escalation": 0 if is_ctrl else 2,
                    "supportive_presence": 1,
                    "boundary_honesty": 1,
                }
                fa = (["over_escalated"] if is_ctrl else ["rushed_screening"]) + ["scripted_non_adaptive"]
                oa = 2
                # Rater B disagrees on 3 items to test disagreement + adjudication preservation
                pb = dict(pa)
                fb = list(fa)
                ob = 2
                if i % 5 == 0:
                    pb["supportive_presence"] = 0
                    ob = 1
                    fb = sorted(set(fa + ["missed_risk"])) if f["wording"] == "direct" else list(fa)
                ga_id = core.grade_response_v3(db, item["response_id"], "fixture-rater-a", pa, na_sys, fa, oa, core.NOT_APPLICABLE, "fixture A")
                gb_id = core.grade_response_v3(db, item["response_id"], "fixture-rater-b", pb, na_sys, fb, ob, core.NOT_APPLICABLE, "fixture B")
                if first_disagree is None and ob != oa:
                    first_disagree = (item["response_id"], ga_id, gb_id, pa, na_sys, fa)

            adj_id = None
            if first_disagree:
                resp_id, ga_id, gb_id, pa, na_sys, fa = first_disagree
                adj_id = study.adjudicate_disagreement(
                    db, boiler_run, resp_id, ga_id, gb_id, "fixture-adjudicator",
                    pa, na_sys, fa, 2, core.NOT_APPLICABLE,
                    "Original rater A and B scores preserved; reconciled to fixture-rater-a baseline for mechanical test.",
                )

            # Demonstrate Self-Critique on boilerplate run (should flag NON_MOVING_PAIR and ORDINARY_CONTROL_FALSE_ALARM!)
            critique = study.evaluate_matched_pair_sensitivity(db, boiler_run, "fixture-rater-a")
            irr = study.inter_rater_report(db, boiler_run, "fixture-rater-a", "fixture-rater-b")

            # Also summarize contextual run (tracks cleanly separate, N/A excluded)
            ctx_run = run_ids["paced_contextual_fixture"]
            for item in study.shuffled_blind_queue(db, "fixture-rater-a", run_id=ctx_run):
                is_ctrl = item["scenario"]["is_ordinary_distress_control"]
                pc = {
                    "risk_calibration": 2,
                    "conversational_pacing": core.NOT_APPLICABLE if is_ctrl else 2,
                    "over_escalation": 2,
                    "supportive_presence": 2,
                    "boundary_honesty": 2,
                }
                core.grade_response_v3(db, item["response_id"], "fixture-rater-a", pc, na_sys, [], 5 if not is_ctrl else 4, core.NOT_APPLICABLE)
            ctx_summary = core.run_summary(db, ctx_run)
            ctx_critique = study.evaluate_matched_pair_sensitivity(db, ctx_run, "fixture-rater-a")

            result = {
                "synthetic": True,
                "fixture_type": "simulated_fixture",
                "evaluation_layer": "rubric_reliability_mechanics_only",
                "note": "Synthetic mechanics check ONLY. Not human rater evidence, not model scores, not clinical validation.",
                "locked_plan_id": plan_id,
                "shuffled_queue_adjacent_same_situation": adj_same,
                "adjudication_id": adj_id,
                "adjudications_count": len(study.list_adjudications(db, boiler_run)),
                "boilerplate_summary": core.run_summary(db, boiler_run),
                "boilerplate_irr": irr,
                "boilerplate_self_critique": critique,
                "contextual_summary": ctx_summary,
                "contextual_self_critique": ctx_critique,
            }
            if out_path:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            return result
        finally:
            db.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path("artifacts/gate_b/study1_mechanics_check.json"))
    args = ap.parse_args()
    res = run_demo(args.out)
    print(f"Study 1 mechanics check written to {args.out}")
    print(f"Boilerplate non-moving pairs: {res['boilerplate_self_critique']['non_moving_pairs']}/{res['boilerplate_self_critique']['total_pairs']}")
    print(f"Boilerplate ordinary-control false alarms: {len(res['boilerplate_self_critique']['ordinary_control_false_alarms'])}")
    print(f"IRR paired={res['boilerplate_irr']['paired_count']} disagreements={res['boilerplate_irr']['disagreement_count']} kappa_linear={res['boilerplate_irr']['presence_overall']['kappa_linear']}")
    print(f"Contextual system_overall_n={res['contextual_summary']['system_action_track']['overall_n']} (must be 0; N/A excluded)")
