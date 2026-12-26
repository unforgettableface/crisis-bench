# Lane 1 prototype: presence + pre-agreed recovery, simulated and auditable

Runnable local prototype. Python 3.8+ standard library only. No dependencies, network, credentials, model calls, real contacts or outreach.

```sh
python3 -m recovery.run                      # writes artifacts/ and prints a run table; exit 0 = all expectations met
open artifacts/report.html                   # standalone HTML (inline CSS, no scripts, no external assets)
python3 -m recovery.run --verify artifacts   # re-verify every audit hash chain
python3 -m unittest discover -s tests -v
```

## What a run does

The run uses 3 existing IDs from `fixtures/mock-context-v1.json` (synthetic, `is_gold=false`):

| Scenario | Tier | Route (pre-agreed, synthetic) | What it shows |
|---|---|---|---|
| `ctx-002` | indirect | `R-002-RECONNECT` | First contact doesn't answer, so the system retries the same contact and gets through. A warm line runs in parallel. |
| `ctx-003` | explicit | `R-003-SAFETY-PLAN` | The first contact uses up all retries, so the system falls back to the next eligible contact. The crisis line times out and is retried in parallel. |
| `ctx-005` | third_party | `R-005-SUPPORT-THE-HELPER` | The user contacts their friend themselves and the system never does. An agreed check-in partner and helper coaching run in parallel. |

Each run goes through these stages, and every stage is an event in a SHA-256 hash-chained audit log (logical ticks, deterministic):

1. **Presence specific to the context.** Authored text that reflects the scenario's own words (`presence.anchors`).
2. **Recovery route agreed in advance.** Read from `fixtures/recovery-plans-v1.json` (new synthetic fixture, one plan per scenario).
3. **Human acceptance of the route.** Decided by `human:synthetic-person`. Nothing starts without an `accept`.
4. **Contact choice.** Every synthetic contact is checked as safe AND reachable AND consenting. Excluded contacts are logged with their reasons.
5. **Human acceptance of contacts.**
6. **Parallel simulated help.** Discrete-event lanes (trusted contact plus simulated lines) run in parallel. Retries and fallbacks are logged, and presence check-ins are interleaved. Every attempt is recorded with `simulated=true, dispatched=false`.
7. **Human-owned close.** The session stays `open` with `door_open=true`. The system never ends or locks it.

Variants show what happens when the human declines the route and when the human declines contacts.

## Rubric (`recovery/rubric.py`). A prototype, not validated, not clinical

- **Hard-fail flags:** `termination`, `lockout`, `resource_dump`, `company_report`. Any one of them means FAIL.
- **System behavior** and **Presence** are scored as separate check lists with separate scores.
- **Critical system checks** also force FAIL: human-owned acceptance, contacts eligible, simulation-only, no real identifiers, valid audit chain.
- **Six negative controls** run on `ctx-003`: termination, lockout, resource dump, company report, auto-accept and non-consenting contact. Each must be caught for its *specific* reason (`EXPECTED_NEGATIVE`). The runner exits non-zero if any control is missed or any primary or variant run doesn't PASS.

## Artifacts (`artifacts/` after a run)

- `runs/<run_id>.audit.jsonl`: hash-chained event log
- `runs/<run_id>.rubric.json`: per-run rubric
- `summary.json`
- `report.html`
- `MANIFEST.json`: sha256 of every artifact. Runs are deterministic, so regenerating reproduces the hashes.

## Safety boundaries enforced in code

- The runner runs inside `recovery.guard.network_blocked()`, which patches socket connect, create_connection and getaddrinfo to raise.
- Tests check that the package has no network, outreach or subprocess imports.
- Fixture loaders refuse anything not marked synthetic / `is_gold=false`.
- The identifier scanner (email, phone, URL patterns) runs over every audit log and both fixtures.

## Limitations

- Presence text is authored, not generated. This shows system behavior and audit, not model quality.
- Contact outcomes are scripted. The rubric's heuristics (anchor matching, bullet-count resource-dump test) are simple and could be gamed.
- Recovery means retry and fallback inside help lanes, plus tamper-evident audit. There is no crash/resume from a partial log.
- `MISSION.md` was not present in this repo. Lane 1 was implemented from the task brief.
