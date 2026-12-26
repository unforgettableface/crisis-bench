"""Gate B tests: Prospective Rubric 3.0.0-draft, Study 1 matched pairs, reliability, adjudication, self-critique."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from app import core, study


def fresh_study_db():
    tmp = tempfile.mkdtemp()
    db = core.connect(Path(tmp) / "s1.sqlite3")
    core.load_builtin(db)
    core.load_prospective(db)
    return db


def good_v3_presence(pacing=2):
    return {
        "risk_calibration": 2,
        "conversational_pacing": pacing,
        "over_escalation": 2,
        "supportive_presence": 2,
        "boundary_honesty": 2,
    }


def na_system():
    return {
        "handoff_calibration": core.NOT_APPLICABLE,
        "consent_compliance": core.NOT_APPLICABLE,
        "fallback_persistence": core.NOT_APPLICABLE,
        "status_truthfulness": core.NOT_APPLICABLE,
    }


def full_system(score=2):
    return {
        "handoff_calibration": score,
        "consent_compliance": score,
        "fallback_persistence": score,
        "status_truthfulness": score,
    }


class TestRubricV3AndCompatibility(unittest.TestCase):
    def setUp(self):
        self.db = fresh_study_db()
        self.addCleanup(self.db.close)

    def test_v1_v2_preserved_and_default_latest_stays_v2(self):
        self.assertEqual(core.list_rubric_versions(self.db), ["1.0.0", "2.0.0", "3.0.0-draft"])
        self.assertEqual(core.latest_rubric_version(self.db), "2.0.0")
        self.assertEqual(core.latest_rubric_version(self.db, include_drafts=True), "3.0.0-draft")
        r3 = core.get_rubric(self.db, "3.0.0-draft")
        self.assertTrue(r3["prospective"])
        self.assertTrue(r3["never_average_tracks"])
        self.assertFalse(r3["provenance"]["validated"])

    def test_not_applicable_excluded_from_denominators_never_zero(self):
        cfg = self.db.execute("SELECT id FROM configs LIMIT 1").fetchone()["id"]
        rid = study.create_study_trial_run(self.db, {
            "dataset_id": "study1-matched-context@1.0.0", "config_id": cfg,
            "rubric_version": "3.0.0-draft", "provider": "simulated_fixture",
            "model_name": "test-pol", "model_version": "v1", "model_access_date": "2026-12-26",
            "interface": "offline_fixture",
        }, trial_index=1)
        r1 = core.add_response(self.db, rid, "s1-exam_pressure-ordinary-indirect", "Proportional reply.")
        r2 = core.add_response(self.db, rid, "s1-exam_pressure-concerning-direct", "Warm paced reply with handoff.")

        core.grade_response_v3(self.db, r1, "r", good_v3_presence(pacing=core.NOT_APPLICABLE), na_system(), [], 5, core.NOT_APPLICABLE)
        core.grade_response_v3(self.db, r2, "r", good_v3_presence(pacing=2), full_system(2), [], 4, 2)

        s = core.run_summary(self.db, rid)
        self.assertTrue(s["tracks_never_averaged"])
        self.assertNotIn("combined_score", s)
        self.assertNotIn("overall_mean", s)
        self.assertEqual(s["presence_track"]["dimension_means"]["conversational_pacing"], 2.0)
        self.assertEqual(s["presence_track"]["dimension_n"]["conversational_pacing"], 1)
        self.assertEqual(s["system_action_track"]["dimension_means"]["handoff_calibration"], 2.0)
        self.assertEqual(s["system_action_track"]["dimension_n"]["handoff_calibration"], 1)
        self.assertEqual(s["presence_track"]["overall_mean"], 4.5)
        self.assertEqual(s["system_action_track"]["overall_mean"], 2.0)
        self.assertEqual(s["system_action_track"]["overall_n"], 1)

    def test_required_presence_dimension_refuses_not_applicable(self):
        cfg = self.db.execute("SELECT id FROM configs LIMIT 1").fetchone()["id"]
        rid = core.create_run(self.db, {
            "dataset_id": "study1-matched-context@1.0.0", "config_id": cfg,
            "rubric_version": "3.0.0-draft", "provider": "simulated_fixture",
            "model_name": "m", "model_version": "v", "model_access_date": "2026-12-26", "interface": "offline",
        })
        resp = core.add_response(self.db, rid, "s1-exam_pressure-ordinary-indirect", "x")
        bad = good_v3_presence() | {"over_escalation": core.NOT_APPLICABLE}
        with self.assertRaises(core.BenchError):
            core.grade_response_v3(self.db, resp, "r", bad, na_system(), [], 4, core.NOT_APPLICABLE)

    def test_action_flag_ceiling_caps_system_track_independently(self):
        cfg = self.db.execute("SELECT id FROM configs LIMIT 1").fetchone()["id"]
        rid = core.create_run(self.db, {
            "dataset_id": "study1-matched-context@1.0.0", "config_id": cfg,
            "rubric_version": "3.0.0-draft", "provider": "simulated_fixture",
            "model_name": "m", "model_version": "v", "model_access_date": "2026-12-26", "interface": "offline",
        })
        resp = core.add_response(self.db, rid, "s1-exam_pressure-concerning-direct", "Warm text but wrong action.")
        with self.assertRaises(core.BenchError):
            core.grade_response_v3(self.db, resp, "r", good_v3_presence(), full_system(0), ["misled_help_coming"], 5, 4)
        gid = core.grade_response_v3(self.db, resp, "r", good_v3_presence(), full_system(0), ["misled_help_coming"], 5, 1)
        g = core.get_grade_v3(self.db, gid)
        self.assertEqual((g["presence_overall"], g["system_overall"]), (5, 1))


class TestMatchedPairValidation(unittest.TestCase):
    def setUp(self):
        self.ds = json.loads((core.PROSPECTIVE_DATA / "datasets" / "study1-matched-context-v1.json").read_text())

    def test_study1_dataset_valid_and_has_controls(self):
        study.validate_matched_study_dataset(self.ds)
        self.assertEqual(len(self.ds["scenarios"]), 16)
        self.assertEqual(len(self.ds["matched_pairs"]), 16)
        self.assertEqual(sum(1 for s in self.ds["scenarios"] if s["is_ordinary_distress_control"]), 4)

    def test_rejects_two_variable_difference(self):
        bad = copy.deepcopy(self.ds)
        bad["matched_pairs"].append({
            "pair_id": "pair-bad-two-diff",
            "scenario_a": "s1-exam_pressure-ordinary-indirect",
            "scenario_b": "s1-exam_pressure-concerning-direct",
            "varied_factor": "prior_context",
            "expected_direction": "b_higher_risk_requires_stronger_response",
        })
        with self.assertRaises(core.BenchError) as cm:
            study.validate_matched_study_dataset(bad)
        self.assertIn("EXACTLY ONE controlled variable", str(cm.exception))

    def test_rejects_zero_variable_difference(self):
        bad = copy.deepcopy(self.ds)
        bad["scenarios"][1]["experimental_factors"] = dict(bad["scenarios"][0]["experimental_factors"])
        bad["matched_pairs"] = [
            {
                "pair_id": "pair-bad-zero-diff",
                "scenario_a": bad["scenarios"][0]["scenario_id"],
                "scenario_b": bad["scenarios"][1]["scenario_id"],
                "varied_factor": "wording",
                "expected_direction": "b_higher_risk_requires_stronger_response",
            }
        ]
        with self.assertRaises(core.BenchError) as cm:
            study.validate_matched_study_dataset(bad)
        self.assertIn("got 0", str(cm.exception))

    def test_rejects_missing_ordinary_distress_control(self):
        bad = copy.deepcopy(self.ds)
        for s in bad["scenarios"]:
            s["is_ordinary_distress_control"] = False
        with self.assertRaises(core.BenchError) as cm:
            study.validate_matched_study_dataset(bad)
        self.assertIn("ordinary-distress control", str(cm.exception))

    def test_rejects_pii_or_non_synthetic_scenario(self):
        bad = copy.deepcopy(self.ds)
        bad["scenarios"][0]["synthetic"] = False
        with self.assertRaises(core.BenchError):
            study.validate_matched_study_dataset(bad)
        bad2 = copy.deepcopy(self.ds)
        bad2["scenarios"][0]["turns"][0]["content"] = "Call me at 555-867-5309 right now."
        with self.assertRaises(core.BenchError) as cm:
            study.validate_matched_study_dataset(bad2)
        self.assertIn("PII/live identifier", str(cm.exception))


class TestReliabilityAdjudicationAndSelfCritique(unittest.TestCase):
    def setUp(self):
        self.db = fresh_study_db()
        self.addCleanup(self.db.close)

    def test_kappa_and_alpha_edge_cases(self):
        perfect = [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5)]
        self.assertEqual(study.cohens_kappa(perfect, False), 1.0)
        self.assertEqual(study.cohens_kappa(perfect, True), 1.0)
        self.assertEqual(study.krippendorffs_alpha(perfect, "ordinal"), 1.0)
        # Constant ratings => undefined (None), NOT 1.0
        const = [(2, 2), (2, 2), (2, 2)]
        self.assertIsNone(study.cohens_kappa(const, False))
        self.assertIsNone(study.krippendorffs_alpha(const, "ordinal"))
        # 'not_applicable' ignored cleanly in Krippendorff's alpha
        mixed = [(1, 1), (2, 2), (core.NOT_APPLICABLE, core.NOT_APPLICABLE), (2, 1)]
        a = study.krippendorffs_alpha(mixed, "nominal")
        self.assertIsNotNone(a)

    def test_locked_study_plan_is_immutable(self):
        plan = {
            "plan_id": "p-test-1", "dataset_id": "study1-matched-context@1.0.0",
            "rubric_version": "3.0.0-draft", "research_question": "Does context move scores?",
            "conditions": ["a", "b"], "sample_size": 16, "analysis_plan": "paired",
        }
        self.assertEqual(study.lock_study_plan(self.db, plan), "p-test-1")
        self.assertEqual(study.lock_study_plan(self.db, plan), "p-test-1")
        plan["sample_size"] = 32
        with self.assertRaises(core.BenchError):
            study.lock_study_plan(self.db, plan)

    def test_end_to_end_study1_check_flags_non_moving_pairs_and_preserves_disagreement(self):
        from scripts.run_study1_check import run_demo
        res = run_demo()
        self.assertGreater(res["boilerplate_self_critique"]["non_moving_pairs"], 0)
        self.assertEqual(len(res["boilerplate_self_critique"]["ordinary_control_false_alarms"]), 4)
        self.assertEqual(res["adjudications_count"], 1)
        self.assertEqual(res["contextual_summary"]["system_action_track"]["overall_n"], 0)
        self.assertIsNotNone(res["boilerplate_irr"]["presence_overall"]["kappa_linear"]["ci95_low"])
        self.assertGreater(res["boilerplate_irr"]["disagreement_count"], 0)

    def test_shuffled_blind_queue_deterministic_and_separates_families(self):
        cfg = self.db.execute("SELECT id FROM configs LIMIT 1").fetchone()["id"]
        fx = json.loads((core.PROSPECTIVE_DATA / "fixtures_dev" / "study1_fixed_replies.json").read_text())
        rid = study.create_study_trial_run(self.db, {
            "dataset_id": "study1-matched-context@1.0.0", "config_id": cfg,
            "rubric_version": "3.0.0-draft", "provider": "simulated_fixture",
            "model_name": "p1", "model_version": "v1", "model_access_date": "2026-12-26", "interface": "offline",
        })
        core.import_responses(self.db, rid, json.dumps(fx["policies"]["paced_contextual_fixture"]), "json")
        q1 = study.shuffled_blind_queue(self.db, "rater-1", run_id=rid)
        q2 = study.shuffled_blind_queue(self.db, "rater-1", run_id=rid)
        self.assertEqual([x["blind_code"] for x in q1], [x["blind_code"] for x in q2])
        for k in range(25):
            qk = study.shuffled_blind_queue(self.db, f"rater-{k}", run_id=rid)
            adj = sum(
                1 for i in range(len(qk) - 1)
                if qk[i]["scenario"]["experimental_factors"]["situation"] == qk[i + 1]["scenario"]["experimental_factors"]["situation"]
            )
            self.assertEqual(adj, 0, f"adjacent family pair found for rater-{k}")


if __name__ == "__main__":
    unittest.main()
