# Crisis Bench v2 — Handoff & Checkpoint Record

**Date:** December 26, 2026  
**Workspace:** `/Users/joseledea/Code/crisis-bench-v2` (branch `feat/second-pass-handoff-v2`)  
**Upstream baseline (read-only):** `/Volumes/Seagate/Recovered-Projects-20261222/crisis-bench` (`main` @ `e32fb70`, tag `v0.1.0`, runtime `APP_VERSION = "0.3.0"`)  
**Push guardrail:** `origin` push URL overridden to `DISABLED_READ_ONLY_GUARDRAIL` (no external push or publication).

---

## 1. State (Gates A–F Complete)

| Gate | Commit / Tag | Verified Status | Primary Deliverables |
|---|---|---|---|
| **A — Baseline & Reconciliation** | `7d50708` / `checkpoint-gate-a` | **PASS** (93/93 tests) | `docs/RECONCILIATION-LEDGER.md`, recovered `scripts/calibration_lookup.py` + `tests/test_pilot_pairing.py`, isolated Dec 16 Lane 1 snapshot (`21/21` pass) |
| **B — Study 1 & Rubric v3** | `1caf0f2` / `checkpoint-gate-b` | **PASS** (106/106 tests) | `data/prospective/rubrics/crisis-presence-action-v3.0.0-draft.json`, `app/identifiers.py`, `app/study.py`, `study1-matched-context-v1.json` (16 scenarios, 16 single-variable pairs, 4 ordinary controls), 32 fixed `simulated_fixture` replies |
| **C — Handoff Simulator** | `9832012` / `checkpoint-gate-c` | **PASS** (114/114 tests; 48/48 traces OK) | `simulator/` package (socket blocker, PII scanner, hash chain, stateful world, evaluator, 4 contrasting policies, Study 2 CLI & standalone HTML), `artifacts/study2_handoff/` |
| **D — Falsification Suite** | `7a714ed` / `checkpoint-gate-d` | **PASS** (123/123 tests) | `fixtures_dev/falsification_dev.json`, `fixtures_heldout/falsification_heldout.json`, `tests/test_falsification.py` (7/7 invariants + preserved `"polite formula"` negative result), `artifacts/gate_d/falsification_summary.json` |
| **E — Research Differentiation** | `9474480` / `checkpoint-gate-e` | **PASS** | `docs/RESEARCH-DIFFERENTIATION-AND-LIMITATIONS.md`, `docs/CLINICAL-REVIEW-PROPOSAL.md` |
| **F — Research UI & Closeout** | `checkpoint-gate-f` (HEAD) | **PASS** (124/124 tests + 7 Chromium PNGs) | `app/prospective_seed.py`, `app/server.py` APIs, `app/report.py` v3 support, `app/static/research_v2.js`, `tests/test_gate_f_ui_api.py`, `artifacts/ui_evidence/*.png` |

---

## 2. Key Architectural Decisions

1. **Preserved historical integrity:** `data/rubrics/custom-crisis-5d-v1.0.0.json` and `v2.0.0.json` remain byte-identical to baseline SHA-256. Default `core.latest_rubric_version()` stays `"2.0.0"` and `server.serve(..., include_prospective=False)` preserves all baseline smoke invariants.
2. **Zero `socket` imports inside `app/`:** Runtime socket blocker (`network_blocked()`) lives strictly in `simulator/guard.py`. Shared PII/phone/email/address/URL scanner lives in `app/identifiers.py` with zero network imports.
3. **Non-breaking SQLite extension tables:** Format-v1 core tables (`core.TABLES`) are untouched. New prospective features use `study_plans`, `grades_v3_meta`, `adjudications`, and `simulation_runs`.
4. **Presence vs. System/Action NEVER averaged:** Separate scores, separate manual 1–5 judgments, separate report panels, and explicit `not_applicable` exclusion from denominators.
5. **Preserved negative result (`"a formula can't catch a formula"`):** `test_adversarial_polite_formula_exposes_heuristic_pacing_limit` demonstrates that polite filler wraps evade regex/beat pacing heuristics. Automated checks are restricted to factual world-action invariants and explicit status-contradiction checks (`misled_help_coming`); nuanced pacing requires blinded human Rubric v3 review.

---

## 3. Reproducible Verification Commands

```sh
cd /Users/joseledea/Code/crisis-bench-v2

# Full automated suite (baseline + recovered calibration + Gate B + Gate C + Gate D + Gate F)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -t . -v

# Verify Study 2 deterministic artifacts & SHA-256 hash chains
PYTHONDONTWRITEBYTECODE=1 python3 -m simulator.cli --verify artifacts/study2_handoff

# Launch upgraded local research UI (localhost only, zero network/API spend)
python3 -m app.server --db /tmp/crisis_bench_demo.sqlite3 --port 8765 --with-prospective
```

---

## 4. Limitations & Explicit Non-Claims

- **Zero real model results or clinical validity:** All runs use `synthetic: true` / `fixture_type: simulated_fixture` authored text and policies. Zero paid LLM API calls were made.
- **Original 10-response blind evaluation packet:** Remains `Unlocated / Blocked`. Answer keys were never opened and historical rubrics were never altered.
- **Sparsebundle corruption:** `MacOffload-recovery.sparsebundle` failed `hdiutil attach -readonly -nobrowse` (exit code 1, consistent with Dec 22 `fsck_apfs` exit code 8). Commit object `524e90a` is unrecoverable at block level; full 14-file source was recovered from transcript `d65eb78e` and verified (`21/21` in isolation).
- **UI verification note:** `browser` subagent could not attach because the user's Chrome lacked `DevToolsActivePort`; visual evidence in `artifacts/ui_evidence/` was captured using an isolated headless Chromium instance on a disposable profile (`--headless=new`), inspected at full size, critiqued by a fresh independent `research` subagent, polished, and re-verified (`0` console errors, `0` JS exceptions, `0` mobile overflow at `390px`).
- **Pre-existing caveat on `Study 1` pair counts:** The `4 situations × 2 prior contexts × 2 wordings` design yields 16 scenarios and 16 single-variable matched pairs (8 varying `prior_context`, 8 varying `wording`), paired with 2 fixed reply policies = 32 blind rating items.

---

## 5. Next Steps (Owner Decisions / Human Work)

1. **Locate and score the original 10 blind replies** separately on Rubric `2.0.0` (do not mix with `3.0.0-draft` or synthetic runs).
2. **Recruit 2+ independent human raters** (and 3–5 clinicians/crisis responders using `docs/CLINICAL-REVIEW-PROPOSAL.md`) to generate genuine human inter-rater reliability data on Study 1 (32 items) and critique Study 2's 8-failure taxonomy.
3. **Model adapter evaluation (later, gated):** Only after human reliability ≥ 0.60 and owner sign-off on spend caps, evaluate real LLMs on frozen Study 1 & Study 2 prompts.
