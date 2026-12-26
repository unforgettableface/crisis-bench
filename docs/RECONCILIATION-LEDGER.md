# Crisis Bench — Gate A Reconciliation Ledger

**Date:** December 25–26, 2026  
**Authoritative isolated workspace:** `/Users/joseledea/Code/crisis-bench-v2` (branch `feat/second-pass-handoff-v2`)  
**Read-only git baseline:** `/Volumes/Seagate/Recovered-Projects-20261222/crisis-bench` (`main` @ `e32fb707732ed6ae020d248d14f661e7e08c3e97`, tag `v0.1.0`, runtime `APP_VERSION = "0.3.0"`)  
**Push guardrail:** `origin` push URL overridden to `DISABLED_READ_ONLY_GUARDRAIL` (read-only upstream; no external publishing).

## 1. Evaluation-Layer Scope

This ledger establishes **baseline provenance and artifact reconciliation only**. It makes no claim of rubric reliability, construct validity, or clinical validity.

## 2. Artifact Reconciliation Table

| Artifact / Component | Historical Claim / Lead | Verified Reality | Status | Evidence / Discrepancy Notes |
|---|---|---|---|---|
| **Released git baseline (`v0.1.0`)** | `main` @ `e32fb70`, runtime `0.3.0`, 74 passing tests | Confirmed exact SHA `e32fb707732ed6ae020d248d14f661e7e08c3e97`, tag `v0.1.0`, `APP_VERSION = "0.3.0"`, 38 tracked files hashed in `artifacts/gate_a/baseline_source_sha256.txt`. Fresh clone passes **74/74** tests (`8.198s`, Python 3.14). | **Recovered** | `artifacts/gate_a/baseline_tests.txt`. Running `unittest discover -s tests` from outside the repo root fails imports unless `-t <repo_root>` is supplied; from repo root all 74 pass. |
| **Historical Rubrics (`1.0.0`, `2.0.0`)** | Preserve untouched for blind-evaluation integrity | Both files present and byte-identical to baseline SHA-256 checksums. | **Recovered** | `data/rubrics/custom-crisis-5d-v1.0.0.json` and `custom-crisis-5d-v2.0.0.json` remain strictly immutable. |
| **Lead-only calibration key lookup (`scripts/calibration_lookup.py` & `tests/test_pilot_pairing.py`)** | Dec 25 spec notes CLI missing from `v0.1.0`; Dec 8 session `8f69e8fc` cites 88 tests on `feat/blind-calibration-export` | **Discrepancy confirmed:** `app.calibration.lookup_keys()` *was* included in `v0.1.0`, but `scripts/calibration_lookup.py` and the 19 tests in `tests/test_pilot_pairing.py` were omitted from `v0.1.0`. Both recovered from `~/.claude/.../8f69e8fc-9687-46ad-aff6-86569f697b0f.jsonl` and updated to `v0.1.0`'s sanitized dataset name (`mock-public-context@1.0.0`). | **Recovered** | Combined test suite now passes **93/93** tests (`74 + 19`). `artifacts/gate_a/gate_a_tests.txt`. |
| **UI Design tree (`~/crisis-bench-design/crisis-bench`, `DESIGN-PASS.md`)** | Older non-git preview copy of v0.3.0 | Diff confirms the light/dark visual design (`design.js`, `style.css`, `walkthrough.json`, `grader.py`) was **already merged** into `v0.1.0`. `v0.1.0` further added SQLite thread-locks, `calibration.py`, public mock sanitization, and `test_concurrency.py` / `test_grader.py` / `test_restore_recovery.py` / `test_static_js.py`. | **Superseded** | `DESIGN-PASS.md` retained as read-only reference for Gate F. `gold-human-v1.json` in that older tree was **never opened or copied**. |
| **Older run tree (`~/crisis-bench-run/crisis-bench`)** | Older non-git runtime copy | Strictly older than both `crisis-bench-design` and `v0.1.0` (lacks `grader.py`, `design.js`, `calibration.py`, and redesign). | **Superseded** | Left strictly read-only. |
| **Dec 16 Lane 1 recovery prototype (`524e90a`)** | `prototype/system-recovery-20261216` @ `524e90a`, 21/21 tests reported passing | Git commit object `524e90a` resided on `/Volumes/Offload`, whose APFS sparsebundle is corrupt and unmountable (`hdiutil attach -readonly -nobrowse` returned exit code 1: *"no mountable file systems"*; consistent with Dec 22 `fsck_apfs` object-map error `oid 0x45a9de9`, exit code 8). However, **all 14 source files** written by Codex in session `d65eb78e-6e56-49f4-aeb0-6cccaa9cf845.jsonl` (cross-checked against Council Archive `codex/2026-12_codex-prototype-01a27f46_564aeead.md`) were recovered cleanly, along with the historical `mock-context-v1.json` fixture cited in turn 6. Executed in isolation inside `artifacts/gate_a/dec16_lane1_recovered_snapshot/`: **21/21 tests pass (`0.067s`)** and `recovery.run` produces 11 verified hash-chained traces with `all expectations met: True`. | **Unlocated / Blocked** (git object `524e90a` on corrupt sparsebundle) & **Recovered** (14-file source via transcript; to be **Rebuilt** into integrated `simulator/` in Gate C) | `artifacts/gate_a/dec16_lane1_tests.txt`. Discrepancy: `d65eb78e` wrote code without shell access; Dot's later commit `524e90a` (unrecovered) could have included minor post-write edits, though all 21 recovered tests pass unmodified. |
| **Dec 14–16 Thesis & Handwritten Notes** | Core thesis: "a formula can't catch a formula", pacing ("hand on your holster"), ADT de-escalation route, consent, speech-vs-action divergence | Full text recovered read-only from the Dec 25 session record referencing Google Doc *"Crisis Bench: Discussions and Handwritten Notes"* (compiled Dec 16, 2026). | **Recovered** | Directly informs Rubric v3 (`conversational_pacing`, `over_escalation`, `not_applicable`, separate Presence vs System/Action) and Gate C/D failure taxonomy (`missed_risk`, `over_escalated`, `scripted_non_adaptive`, `shut_out_lockout`, `rushed_screening`, `wrong_person_or_no_consent`, `dropped_after_no_answer`, `misled_help_coming`). |
| **Dec 25 Product Spec (`CRISIS-BENCH-SPEC.md`)** | Study 1 before Study 2; Handoff v1 flagship; 8 failure types; non-goals | Read directly in full. | **Recovered** | Gate B implements Study 1 / Rubric v3 before Gate C simulator expansion. |
| **Original 10-response blind evaluation packet** | Awaiting Jose's 10 blind scores | Not located in accessible workspaces, recovered repo, or read-only transcripts inspected. **Never opened answer keys, unblinded model identities, or mixed synthetic runs with prior data.** | **Unlocated / Blocked** | Preserved untouched if located later. All new work in `crisis-bench-v2` is strictly tagged `synthetic: true` / `simulated_fixture`. |

## 3. Sparsebundle Read-Only Check Log

- Target: `/Volumes/Seagate/Offload-Recovery-20261222/MacOffload-recovery.sparsebundle`
- Command: `hdiutil attach -readonly -nobrowse "<path>"`
- Result: `EXIT_CODE=1` — `hdiutil: attach failed - no mountable file systems`
- Post-check: `mount | grep -iE "offload|macoffload"` returned empty (nothing left mounted).
- Corroborating log: `~/Offload-Recovery-20261222/copy-readonly-verify.log` reports `fsck_apfs -n -x /dev/rdisk16s1` exit code `8`: `error: (oid 0x45a9de9) om: btn: found zeroed-out block / Object map is invalid`.

## 4. Non-Negotiable Guardrail Verification

- `~/Developer` broken symlink (`-> /Volumes/Offload/Home/Developer`) untouched.
- `/Volumes/Seagate/Recovered-Projects-20261222/crisis-bench` working tree remains clean and untouched.
- `git remote` push URL set to `DISABLED_READ_ONLY_GUARDRAIL`.
- Zero LLM API calls; zero external network requests.
- Free internal disk space on `/System/Volumes/Data`: `8.3 GiB` available after clone and snapshot extraction.

## 5. Gate A Verdict

**PASS.** Authoritative baseline verified (`e32fb70`, 74/74), omitted Dec 8 calibration lookup CLI and 19 pairing tests restored (**93/93 tests passing**), Dec 16 Lane 1 prototype source recovered from transcript (21/21 passing in isolation), sparsebundle gap formally logged, historical rubrics untouched, and 10-response blind packet integrity preserved.
