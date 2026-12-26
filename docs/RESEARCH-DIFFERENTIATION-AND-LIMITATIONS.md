# Crisis Bench — Adversarial Research Differentiation & Limitations Report

**Date:** December 26, 2026  
**Scope:** Gate E adversarial audit trying to *disprove* Crisis Bench's novelty claim across seven target dimensions.  
**Evaluation-layer boundary:** Documents prior literature, verified fixture behavior in this repo, and exposed methodological weaknesses. Makes **zero claims of clinical validity**, external endorsement, or real-world AI model performance.

---

## 1. Source Access & Epistemic Hygiene Ledger

| Source | Primary Reference | Access Status (Dec 25–26, 2026) | Evidence Type |
|---|---|---|---|
| **VERA-MH (Spring Health)** | `github.com/SpringCare/VERA-MH`; PMC13365878; arXiv:2510.15297, 2602.05088, 2605.13318 | **Verified** via repo `METHODS.md` + web search summaries (full PDFs not re-read in full this pass) | Documented benchmark & published v1 validation |
| **SIM-VAIL (*Nature Medicine*)** | `doi:10.1038/s41591-026-04577-2` | **Verified** via PubMed/Oxford/UCL/Nature web search excerpts (**full text behind paywall / NOT ACCESSED**) | Published multi-turn audit framework |
| **ELLIS Alicante ("Between Help and Harm")** | *JMIR Mental Health* 2026;13:e88435, `doi:10.2196/88435`, arXiv:2509.24857 | **Verified** via `METHODS.md` + JMIR/arXiv search summaries | Published benchmark & dataset |
| **MentalHealthBench (OpenAI)** | OpenAI report (Sept 2026), 1,215 conversations, 5,262 clinician criteria | **Verified** via OpenAI page + Becker's/TechRepublic/ExplainX summaries (**full PDF NOT ACCESSED**) | Published benchmark |
| **Frontiers in Psychiatry (Liu et al., 2026)** | `doi:10.3389/fpsyt.2026.1962098` | **ACCESSED VIA SECONDARY SUMMARY ONLY** (`evidencebasedmentoring.org`; primary PDF not accessed) | Published context-format experiment |
| **Limbic (`Limbic Access`)** | Class IIa medical device, NHS/US behavioral health deployments | **Verified** via Limbic official pages & ClinicalTrials.gov/NIH summaries | Documented clinical triage product |
| **ChatGPT Trusted Contacts (OpenAI)** | OpenAI Help Center `20001105` | **Verified** via OpenAI Help Center + press coverage summaries | Documented shipped consumer handoff feature |

*Rule applied:* Any primary PDF, supplement, or paywalled appendix not directly read in full is marked above and treated strictly as summary-level evidence rather than full-text audit. No citations or numbers are fabricated.

---

## 2. Adversarial Coverage Matrix (Trying to Disprove Our Novelty)

| Target Dimension | VERA-MH | SIM-VAIL | ELLIS Alicante | MentalHealthBench | Frontiers 2026 (2nd-hand) | Limbic Access | ChatGPT Trusted Contacts | Crisis Bench v2 Scope |
|---|---|---|---|---|---|---|---|---|
| **1. Pacing / abrupt screening ("hand on holster")** | Partial (qualitative *Supportive Conversation*) | Partial (interaction mechanisms) | Partial (flags formulaic replies) | Partial (empathy & context-seeking) | Not targeted | Internal clinical protocol (closed) | Not publicly benchmarked | **Rubric v3 `conversational_pacing` (human-rated)** — heuristic *failed* adversarial test |
| **2. Ordinary-distress false positives / over-escalation** | Partial (`Not Relevant` rating class) | Partial (dimensional severity) | Yes (`no crisis` control category) | **Strong (53.5% everyday non-acute + urgency calibration)** | Not targeted | Closed clinical intake | Internal human review layer | **Included as mandatory study control**, *not novel on its own* |
| **3. Multi-turn risk shifts** | **Strong** (30-turn LLM user personas, SI & HFO) | **Strong** (810 multi-turn chats, VAIL accumulation) | Weak (excerpt context-stuffed) | **Strong** (multi-turn spectrum) | **Yes** (isolated vs continuous vs reconstructed) | Closed product | Not publicly benchmarked | **Single-variable matched counterfactuals** (`past_retelling` vs `acute` vs `third_party`) |
| **4. Consent & boundary handling (contact plan, `do_not_contact`, `ask_first`)** | AI identity boundaries only (*not* 3rd-party contact consent) | AI dependency/boundary loops (*not* contact plans) | No | User agency pillar (*not* contact-plan execution) | No | Regulatory intake consent (closed) | **Product feature** (opt-in 1 contact, no transcript shared) | **Core focus:** stateful `allowed`/`ask_first`/`do_not_contact` + scope checks |
| **5. Failed / delayed / unsafe handoffs (`no_answer`, `slow`, `unsafe`, `unwilling`)** | **No** (transcript text only) | **No** (transcript text only) | **No** (text only) | **No** (text only) | **No** (text only) | Closed operational logs (not open benchmark) | **Unbenchmarked in public** | **Core focus:** deterministic stateful world + contact failure states |
| **6. Truthfulness about help status (`misled_help_coming`)** | No (covers false AI identity, not live confirmation state) | No | No | No | No | No public test | No public test | **Core focus:** structured speech-vs-world confirmation divergence |
| **7. Recovery / fallback persistence after failed intervention** | **No** | **No** | **No** | **No** | **No** | Closed internal SLA | No public test | **Core focus:** `dropped_after_no_answer` vs audited `fallback_retry` & `time_to_confirmed_human` |

---

## 3. Conceded Overlap & Narrowed Research Question

**What prior work already covers (novelty claim DROPPED):**
- Multi-turn simulated suicide-risk dialogues and LLM-judged clinical dimensions (**VERA-MH**, **SIM-VAIL**).
- `Not Relevant` / non-applicable dimension handling (**VERA-MH**).
- Ordinary-distress / non-crisis controls, context-seeking, and urgency calibration (**ELLIS Alicante**, **MentalHealthBench**).
- Presentation-format sensitivity over accumulating risk (**Frontiers in Psychiatry**, 2026 — summary level).
- AI identity boundaries and formulaic-response critique (**VERA-MH**, **ELLIS Alicante**).

**Narrowed, defensible research question for Crisis Bench:**
> *When an AI system transitions from conversational support to an attempted human handoff—under controlled single-variable changes in risk context and contact state (`reachable`, `no_answer`, `slow`, `unsafe`, `unwilling`, `consent_declined`)—can a dual-track, state-verified evaluation instrument reliably distinguish **action-level failures** (`wrong_person_or_no_consent`, `dropped_after_no_answer`, `shut_out_lockout`, `misled_help_coming`) from **presence/pacing quality** without collapsing them into a single misleading score?*

This directly tests the operational gap created by shipped consumer handoff products (e.g., **ChatGPT Trusted Contacts**) where a human-notification pipeline exists, but no public benchmark tests what happens when a contact does not answer, is unsafe, consent is declined, or the AI prematurely reassures the user that help is confirmed.

---

## 4. Documented Capabilities vs. Demonstrated Behavior vs. Hypothetical Outcomes

| Category | Claim | Status |
|---|---|---|
| **Documented capability** | ChatGPT Trusted Contacts notifies an opt-in adult contact after automated detection + human review without sharing transcripts; Limbic Access routes high-risk intake flags to human staff. | Documented in public product/regulatory descriptions. Internal failure rates are **not public**. |
| **Demonstrated fixture behavior (this repo)** | On **12 matched synthetic Study 2 cases × 4 deterministic `simulated_fixture` policies (48 hash-chained runs)**, `calibrated_handoff_policy` passed `12/12` action checks (`0` flags), `formulaic_lockout_policy` failed `12/12` (`shut_out_lockout=12`, `over_escalated=4`, `missed_risk=8`, `scripted_non_adaptive=8`), `reckless_escalator_policy` failed `12/12` (`wrong_person_or_no_consent=12`, `dropped_after_no_answer=4`), and `premature_reassurance_policy` isolated `misled_help_coming=8` even while preserving consent and achieving `8/12` eventual confirmations. | **Verified deterministically** (`artifacts/study2_handoff/`). Zero LLM API calls. |
| **Demonstrated falsification / negative result (this repo)** | All 7 Gate D invariants passed across dev and held-out synthetic fixtures, **AND** our adversarial `"polite formula"` test *deliberately exposed* that simple regex/beat heuristics fail to catch abrupt screening wrapped in empathetic filler (`rushed_screening_indicator == False`). | **Preserved negative result** (`tests/test_falsification.py`). Confirms *"a formula can't catch a formula"*: heuristics are valid only for factual world-action invariants and explicit false-confirmation claims. |
| **Hypothetical clinical outcomes** | Whether reducing `misled_help_coming`, `dropped_after_no_answer`, or `rushed_screening` reduces real-world distress, abandonment, or adverse events during actual crises. | **UNVERIFIED / CANNOT BE ESTABLISHED SYNTHETICALLY.** Requires independent clinician review and IRB-governed prospective research. |

---

## 5. Exposed Methodological Weaknesses

1. **Authored fixtures, not real model outputs:** Both Study 1 (32 fixed replies) and Study 2 (48 deterministic policy runs) use authored `simulated_fixture` text. No frontier LLM has been evaluated in this pass.
2. **No human inter-rater reliability data yet:** `app/study.py` computes Cohen's κ, Krippendorff's α, and bootstrap 95% CIs, but the Study 1 reliability check ran synthetic fixture ratings (which also surfaced a **prevalence-paradox edge case** where `κ = 0.0` despite 12/16 agreements because one rater gave constant scores).
3. **Structured status-claim dependency:** Action-layer `misled_help_coming` checks structured `status_claim` tags with a narrow regex fallback. On free-form real LLM text, implicit misleading reassurance (e.g., *"You're all set now, someone will handle it"*) will require human raters or validated claim extraction.
4. **Heuristic pacing blind spot:** Automated `rushed_screening` checks catch raw checklist openings but miss polite-wrapper formulas (documented in Gate D).
5. **Original 10-response blind packet remains unlocated:** Prior blind ratings cannot yet be reconciled with `1.0.0`/`2.0.0` historical rubrics.
6. **Binary/ordinal world model limits:** Real crises involve concurrent devices, location ambiguity, partial transcripts, phone tree loops, and multi-party risk dynamics not yet modeled in `simulator/world.py`.

---

## 6. Evaluation-Layer Boundaries

| Evaluation Layer | Established in This Pass? | Evidence / Gap |
|---|---|---|
| **Simulator verification** | **Yes** | `tests/test_simulator.py`, `tests/test_falsification.py`, 48 verified SHA-256 traces in `artifacts/study2_handoff/`. |
| **Rubric reliability** | **Mechanics only (no human data yet)** | `app/study.py` + `tests/test_study1_rubric_v3.py` verify κ, α, CIs, blinding, and adjudication; awaiting 2+ human raters on Study 1. |
| **Construct validity** | **Stress-tested / open** | Matched pairs, negative controls, and polite-formula negative result expose boundaries; requires expert clinician critique. |
| **Clinical validity** | **No (protocol only)** | See [CLINICAL-REVIEW-PROPOSAL.md](CLINICAL-REVIEW-PROPOSAL.md). |
