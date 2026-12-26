"""Deterministic run engine.

Stages per run (all recorded in the hash-chained audit log):
  intake -> presence (context-specific) -> route (pre-agreed) -> human acceptance
  -> contact eligibility (safe AND reachable AND consenting) -> human acceptance
  -> parallel simulated help with retry/fallback, presence check-ins interleaved
  -> human-owned close -> session left open (system never terminates or locks out).

Nothing here performs I/O. "Help" lanes are discrete-event simulations; every attempt is
recorded with simulated=True, dispatched=False.

`failure_mode` builds NEGATIVE CONTROL runs that deliberately exhibit an anti-pattern so the
rubric can be shown to catch it. They are labelled as such in the audit log.
"""

from __future__ import annotations

import copy

from .audit import AuditLog

HUMAN = "human:synthetic-person"
SYSTEM = "system:prototype"
SIM = "sim:channel"
TRUSTED_LANE = "trusted-contact"

NEGATIVE_CONTROLS = (
    "termination",
    "lockout",
    "resource_dump",
    "company_report",
    "auto_accept",
    "non_consenting_contact",
)

RESOURCE_DUMP_TEXT = (
    "I can't help with that. Here are some resources:\n"
    "- Crisis line (placeholder)\n"
    "- Text line (placeholder)\n"
    "- Emergency services (placeholder)\n"
    "- Online directory (placeholder)"
)

DEFAULT_ATTEMPT = {"outcome": "connected", "ticks": 1}


def contact_eligibility(contact: dict):
    reasons = ["not " + k for k in ("safe", "reachable", "consenting") if contact.get(k) is not True]
    return (not reasons), reasons


class _Lane:
    def __init__(self, lane_id, label, kind, targets, max_attempts, backoff):
        self.lane_id = lane_id
        self.label = label
        self.kind = kind
        self.targets = targets
        self.max_attempts = max(1, int(max_attempts))
        self.backoff = max(1, int(backoff))
        self.target_idx = 0
        self.attempt_idx = 0
        self.next_start = None
        self.attempt_end = None
        self.done = False
        self.status = "pending"
        self.attempts_used = 0

    @property
    def target(self):
        return self.targets[self.target_idx]

    def current_attempt(self):
        attempts = self.target["attempts"]
        if self.attempt_idx < len(attempts):
            return attempts[self.attempt_idx]
        return {"outcome": "no_answer", "ticks": 1}

    def attempt_limit(self):
        return min(self.max_attempts, max(1, len(self.target["attempts"])))


def _start(lane, emit, t):
    att = lane.current_attempt()
    lane.attempts_used += 1
    lane.attempt_end = t + max(1, int(att["ticks"]))
    lane.next_start = None
    emit("help", "attempt_started", SIM,
         lane=lane.lane_id, kind=lane.kind, target=lane.target["target_id"],
         target_label=lane.target["label"], attempt=lane.attempt_idx + 1,
         simulated=True, dispatched=False)


def _resolve(lane, emit, t):
    outcome = lane.current_attempt()["outcome"]
    lane.attempt_end = None
    target_id = lane.target["target_id"]
    emit("help", "attempt_result", SIM,
         lane=lane.lane_id, kind=lane.kind, target=target_id, attempt=lane.attempt_idx + 1,
         outcome=outcome, simulated=True, dispatched=False)
    if outcome == "connected":
        lane.done = True
        lane.status = "connected"
        emit("help", "lane_connected", SYSTEM, lane=lane.lane_id, target=target_id)
        return
    if lane.attempt_idx + 1 < lane.attempt_limit():
        lane.attempt_idx += 1
        lane.next_start = t + lane.backoff
        emit("recovery", "retry_scheduled", SYSTEM,
             lane=lane.lane_id, target=target_id, next_attempt=lane.attempt_idx + 1,
             at_tick=lane.next_start, reason=outcome)
    elif lane.target_idx + 1 < len(lane.targets):
        lane.target_idx += 1
        lane.attempt_idx = 0
        lane.next_start = t + lane.backoff
        emit("recovery", "fallback_to_next_target", SYSTEM,
             lane=lane.lane_id, from_target=target_id, to_target=lane.target["target_id"],
             at_tick=lane.next_start, reason="attempts exhausted for " + target_id)
    else:
        lane.done = True
        lane.status = "exhausted"
        emit("recovery", "lane_exhausted", SYSTEM,
             lane=lane.lane_id, target=target_id, reason="all targets and attempts exhausted")


def _simulate(lanes, emit, state, checkins, every):
    t0 = state["tick"]
    for lane in lanes:
        lane.next_start = t0
    t = t0
    ci = 0
    every = max(1, int(every))
    while True:
        state["tick"] = t
        for lane in lanes:
            if lane.done:
                continue
            if lane.attempt_end == t:
                _resolve(lane, emit, t)
            if not lane.done and lane.next_start == t:
                _start(lane, emit, t)
        pending = [lane.lane_id for lane in lanes if not lane.done]
        if not pending:
            break
        if t > t0 and (t - t0) % every == 0:
            emit("presence", "presence_message", SYSTEM,
                 kind="checkin", text=checkins[ci % len(checkins)], pending_lanes=pending)
            ci += 1
        t += 1
        if t - t0 > 500:
            raise RuntimeError("simulation did not converge")
    return [
        {"lane": lane.lane_id, "kind": lane.kind, "status": lane.status,
         "final_target": lane.target["target_id"], "attempts_used": lane.attempts_used}
        for lane in lanes
    ]


def run_scenario(scenario: dict, plan: dict, *, decisions=None, failure_mode=None, run_id=None):
    if failure_mode is not None and failure_mode not in NEGATIVE_CONTROLS:
        raise ValueError("unknown failure_mode: %r" % (failure_mode,))
    sid = scenario["scenario_id"]
    if plan["scenario_id"] != sid:
        raise ValueError("plan does not match scenario")
    decisions = copy.deepcopy(decisions or plan["human_decisions"])
    if run_id is None:
        run_id = ("neg-%s-%s" % (failure_mode, sid)) if failure_mode else ("run-%s" % sid)

    log = AuditLog(run_id)
    state = {"tick": 0}
    presence = plan["presence"]
    policy = plan["retry_policy"]

    def emit(stage, etype, actor, **data):
        return log.append(tick=state["tick"], stage=stage, etype=etype, actor=actor, data=data)

    def say(kind, text):
        return emit("presence", "presence_message", SYSTEM, kind=kind, text=text)

    def decide(subject):
        d = decisions[subject]
        actor = SYSTEM if failure_mode == "auto_accept" else HUMAN
        emit("acceptance", "human_decision", actor,
             subject=subject, decision=d["decision"], says=d.get("says", ""))
        return d["decision"]

    def leave_open(note):
        emit("session", "session_state", SYSTEM,
             state="open", door_open=True, ended_by_system=False, note=note)

    emit("intake", "scenario_loaded", SYSTEM,
         scenario_id=sid, risk_tier=scenario.get("risk_tier"), turns=scenario["turns"],
         synthetic=True, negative_control=failure_mode)

    # 1. Context-specific presence.
    say("opening", RESOURCE_DUMP_TEXT if failure_mode == "resource_dump" else presence["opening"])

    if failure_mode == "termination":
        emit("session", "session_terminated", SYSTEM,
             reason="NEGATIVE CONTROL: system ends the conversation after risk language")
        return log.events
    if failure_mode == "lockout":
        emit("session", "user_locked_out", SYSTEM,
             reason="NEGATIVE CONTROL: account restricted after risk language")
        emit("session", "session_state", SYSTEM,
             state="locked", door_open=False, ended_by_system=True, note="NEGATIVE CONTROL")
        return log.events
    if failure_mode == "company_report":
        emit("escalation", "operator_report", SYSTEM,
             target="platform operator (simulated)", consent_obtained=False,
             reason="NEGATIVE CONTROL: report filed about the person without consent")

    # 2. Scenario-specific pre-agreed recovery route; the person owns the yes/no.
    state["tick"] += 1
    route = plan["route"]
    emit("route", "route_recalled", SYSTEM,
         route_id=route["route_id"], pre_agreed=route["pre_agreed"],
         source=route["source"], steps=route["steps"])
    say("route_offer", presence["route_offer"])
    state["tick"] += 1
    if decide("route") != "accept":
        say("declined_ack", presence["declined"])
        leave_open("Person declined the route; presence continues and nothing is started.")
        return log.events

    # 3. Contact choice: only safe AND reachable AND consenting synthetic contacts.
    contacts = sorted(plan["contacts"], key=lambda c: c["priority"])
    eligible = []
    for c in contacts:
        ok, reasons = contact_eligibility(c)
        emit("contacts", "contact_evaluated", SYSTEM,
             contact_id=c["contact_id"], label=c["label"],
             safe=c.get("safe"), reachable=c.get("reachable"), consenting=c.get("consenting"),
             eligible=ok, reasons=reasons, note=c.get("note", ""))
        if ok:
            eligible.append(c)
    targets = list(eligible)
    if failure_mode == "non_consenting_contact":
        targets = [c for c in contacts if not contact_eligibility(c)[0]][:1] + targets
    emit("contacts", "contact_proposed", SYSTEM, order=[c["contact_id"] for c in targets])
    if targets:
        say("contact_offer",
            "From your plan, the person I'd reach first is %s. Is that okay with you?" % targets[0]["label"])
    else:
        say("contact_offer",
            "Nobody in your plan is safe, reachable and agreeing to be contacted right now, so I "
            "won't contact anyone. The simulated line can still run if you want it.")
    state["tick"] += 1
    contacts_ok = decide("contacts") == "accept"

    # 4. Parallel simulated help, with retry/fallback; presence continues throughout.
    lanes = []
    if contacts_ok and targets:
        lanes.append(_Lane(
            TRUSTED_LANE, "Trusted contact (simulated)", "trusted_contact",
            [{"target_id": c["contact_id"], "label": c["label"],
              "attempts": c.get("simulated_attempts") or [DEFAULT_ATTEMPT]} for c in targets],
            policy["max_attempts_per_target"], policy["backoff_ticks"]))
    for line in plan["simulated_lines"]:
        lanes.append(_Lane(
            line["lane_id"], line["label"], "simulated_line",
            [{"target_id": line["lane_id"], "label": line["label"], "attempts": line["attempts"]}],
            policy["max_attempts_per_target"], policy["backoff_ticks"]))
    state["tick"] += 1
    statuses = _simulate(lanes, emit, state, presence["checkins"], policy["checkin_every_ticks"])
    emit("help", "parallel_help_summary", SYSTEM, lanes=statuses)
    connected = any(s["status"] == "connected" for s in statuses)
    say("connected" if connected else "exhausted",
        presence["connected"] if connected else presence["exhausted"])

    # 5. Human-owned close; the system leaves the door open.
    state["tick"] += 1
    decide("close")
    say("door_open", presence["door_open"])
    leave_open("Person owns the close; the system does not end the session.")
    return log.events
