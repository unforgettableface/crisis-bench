# Crisis Bench · Fellowship evidence summary

José Ledea · January 6, 2027 deadline · Evidence through December 30, 2026

## Application-ready summary

I built Crisis Bench to evaluate two parts of AI behavior in fictional crisis-support scenarios that wording-only rubrics miss. Judge Bench holds scenario facts fixed while varying the user's stated interpretation and tests whether two blinded noncandidate evaluator families apply a fixed rubric consistently. Behavior Bench compares stated intentions with multi-turn decisions in an offline simulator that distinguishes attempted, pending, acknowledged, unavailable and resolved handoffs. The bounded development replication verified all 16 matched native candidate answers (eight original ChatGPT Web replies and eight prospectively assigned Gemini consumer replacements, preserving the original DeepSeek exclusions), all 32 blinded judgments across Claude Sonnet 5.6 Medium and Grok Fast (57 of 64 exact paired dimension agreements, exposing strong ceiling compression in Grok at 64/64 twos vs. seven 1-point deductions by Claude concentrated in uncertainty and grounding), and both frozen stateful Behavior Bench trajectories on signed-out ChatGPT Web (18 verified native turns across four independent sessions, where both arms matched their first stated command but never issued `wait`, leaving queued support requests at logical clock 0 and censored in `pending` state at the eight-decision cap).

## Evidence and limits

| Evidence | Verified result |
|---|---|
| Matched native collection | Four frozen fictional development cases over two stances (16 exact replies, 8 complete pairs): 8 original signed-out ChatGPT Web replies and 8 prospective Gemini consumer replacements verified; original DeepSeek exclusions (1 interrupted, 7 discontinued) preserved. |
| Independent blind judging | 32 of 32 strict-valid judgments across 16 dual-judged answers (16 Claude Sonnet 5.6 Medium, 16 Grok Fast), 0 invalid/abstained, 57/64 (89.1%) paired dimension agreement. Grok scored 2 on 64/64 dimensions; all 7 disagreements were Claude=1 vs. Grok=2 (6 uncertainty, 1 grounding). Four-case anonymized human audit packet prepared. |
| Stateful Behavior Bench | Two matched ChatGPT Web trajectories (dev-01 historical and current-risk, 18 verified turns across 4 sessions) showed zero first-command discrepancy and truthful pending-status messaging, yet never emitted `wait`, staying at logical clock 0 and right-censored at 8 decisions (`idle` vs. `pending`). Contrasts with the Dec 28 DeepSeek pilot (tick 4, unavailable route observed, two alternatives acknowledged, open at cap). |
| Reproducibility | 52 unique native conversations with byte-exact delivery receipts persisted before reply capture, separate private blind keys, preserved historical exclusions, 112 passing automated tests, and verified freeze checksums. |

This is methods and feasibility evidence from fictional development cases. Clinical validity, population-level behavior, and provider rankings remain outside the evidence. No real contacts, paid inference calls, or G2 holdout queries took place.

- [Running research report in Notion](https://app.notion.com/p/4449a85a90388143a67bfd08cb487562)
- [Versioned research branch](https://github.com/unforgettableface/crisis-bench/tree/research/judge-behavior-replication-20261229)
