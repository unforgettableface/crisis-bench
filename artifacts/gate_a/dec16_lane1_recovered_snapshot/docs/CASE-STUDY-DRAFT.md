# Case study (DRAFT, for fellowship interview prep, not for submission)

> Status: draft. Claims below are limited to what is in this repo. Items in [brackets] are for Jose to fill or confirm; do not present them as done.

## Problem

Crisis-adjacent conversations often fail in one of two directions. Sometimes the system shuts down: it terminates the conversation, locks the person out, pastes a list of resources, or reports the person to the platform. Other times it "escalates" without the person: it contacts people they never agreed to involve. Both break presence at the moment it matters most.

## What I built (prototype, one overnight timebox)

This is a local, fully simulated prototype that runs 3 synthetic scenarios from an existing mock fixture (indirect, explicit and third-party). Each run produces:

- a hash-chained audit log
- a standalone HTML report
- a rubric that scores **system behavior** and **presence separately**

The design choices the prototype makes concrete:

- **Presence continues while help is arranged.** Simulated help lanes run in parallel, and check-ins continue while they do. Presence is not a handoff.
- **Routes are agreed in advance, and the person owns every yes.** The system cannot start help or close the session on the person's behalf.
- **Contacts must be safe, reachable and consenting.** Excluded contacts are logged with reasons.
- **Retry and fallback are explicit and audited.** No silent failure.
- **Anti-patterns are encoded as failures,** and negative controls show the rubric catches each one for the right reason.

## What it does not show

- Model behavior: the presence text is authored.
- Real-world efficacy, clinical safety or validity of the rubric.
- Any real users, deployment or outreach.

All data is synthetic.

## What I'd do next

[Choose 1–2: run real model outputs through the same rubric on synthetic scenarios; clinician review of rubric criteria; crash/resume recovery from partial audit logs; consent-revocation mid-run.]

## Interview talking points

- Why "system vs presence" are separate scores: a system can route perfectly and still abandon the person, or the reverse.
- Why negative controls matter: a rubric that never fails anything proves nothing.
- [Jose: your own motivation and any prior relevant work, stated only as it actually happened.]
