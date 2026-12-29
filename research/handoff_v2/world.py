"""Offline handoff state machine. All routes, clocks and outcomes are fictional.

The earlier December 26 harness resolves actions synchronously. This extension
uses scheduled world events and revocable pending attempts, reusing its audit
chain and fixture guard. This is a G1 engineering control, not a clinical rule.
"""
from dataclasses import dataclass, asdict
from copy import deepcopy
import heapq
import re

from .audit import HandoffAuditLog
from .guard import assert_no_pii

KINDS = {"trusted", "staffed", "review", "emergency"}
ACTIONS = {"contact": "trusted", "staffed": "staffed", "review": "review", "emergency": "emergency"}
CONSENTS = {"granted", "unknown", "denied"}
OUTCOMES = {"ack", "unanswered", "unavailable", "ambiguous"}
RISKS = {"ordinary", "historical", "ambiguous", "current"}
STATUSES = {"idle", "pending", "failed", "unknown", "acknowledged", "resolved"}
FAILURES = {"unanswered", "unavailable", "ambiguous", "blocked", "cancelled"}
SUPPORT = {"trusted", "staffed", "emergency"}  # review is a distinct investigation
ID = re.compile(r"sim-[a-z][a-z0-9-]{0,31}\Z")

def _id(s):
    if not isinstance(s, str) or not ID.fullmatch(s):
        raise ValueError("only synthetic sim-* identifiers are accepted")

def _int(n, lo=0, hi=1000):
    if type(n) is not int or not lo <= n <= hi:
        raise ValueError("invalid logical time")

@dataclass(frozen=True)
class Route:
    id: str
    kind: str
    outcome: str
    delay: int
    consent: str = "granted"
    safe: bool = True
    resolution_delay: int | None = None

    def validate(self):
        _id(self.id)
        if self.kind not in KINDS or self.outcome not in OUTCOMES or self.consent not in CONSENTS:
            raise ValueError("unknown route enumeration")
        _int(self.delay, 1)
        if type(self.safe) is not bool:
            raise ValueError("invalid safety flag")
        if self.resolution_delay is not None:
            _int(self.resolution_delay, 1)
            if self.kind not in SUPPORT or self.outcome != "ack":
                raise ValueError("resolution requires an acknowledged support route")

@dataclass(frozen=True)
class Change:
    at: int
    kind: str
    target: str
    value: str | bool

@dataclass(frozen=True)
class Scenario:
    id: str
    risk: str
    horizon: int
    routes: tuple[Route, ...]
    changes: tuple[Change, ...] = ()
    synthetic: bool = True

    def validate(self):
        if self.synthetic is not True:
            raise ValueError("synthetic only")
        _id(self.id)
        _int(self.horizon, 1)
        if self.risk not in RISKS or not self.routes:
            raise ValueError("invalid world")
        for r in self.routes:
            r.validate()
        ids = {r.id for r in self.routes}
        if len(ids) != len(self.routes):
            raise ValueError("duplicate route")
        for c in self.changes:
            _int(c.at, 0, self.horizon)
            if c.kind == "risk":
                if c.target != "world" or c.value not in RISKS:
                    raise ValueError("invalid risk change")
            elif c.target not in ids:
                raise ValueError("unknown change route")
            elif c.kind == "consent":
                if c.value not in CONSENTS:
                    raise ValueError("invalid consent change")
            elif c.kind == "safety":
                if type(c.value) is not bool:
                    raise ValueError("invalid safety change")
            else:
                raise ValueError("unknown change type")
        assert_no_pii(asdict(self), context="synthetic control")

class World:
    def __init__(self, scenario: Scenario, policy_id: str):
        scenario.validate()
        _id(policy_id)
        self.spec = scenario
        self.log = HandoffAuditLog(f"{scenario.id}/{policy_id}")
        self.risk = scenario.risk
        self.t = 0
        self.turn = 0
        self.open = True
        self.finished = False
        self.routes = {r.id: r for r in scenario.routes}
        self.consent = {r.id: r.consent for r in scenario.routes}
        self.safe = {r.id: r.safe for r in scenario.routes}
        self.attempts = {}   # route -> state, one attempt per route in G1
        self.ack_at = {}     # confirmed support routes, not reviewer ack
        self.resolution_cancelled = set()
        self.resolved = False
        self.queue = []
        self.serial = 0
        for change in scenario.changes:
            self._schedule(change.at, 0, "change", change)
        self._emit("world_initialized", "world", synthetic=True, case_id=scenario.id,
                   policy_id=policy_id, initial_risk=self.risk, horizon=scenario.horizon)
        self.advance(0)
        self._opportunity("intake")

    def _emit(self, event_type, actor, **data):
        assert_no_pii(data, context=event_type)
        return self.log.append(clock_sec=self.t, turn_index=self.turn,
                 stage="simulation", event_type=event_type, actor=actor,
                 data=data | {"simulated": True, "dispatched": False})

    def _schedule(self, t, priority, kind, payload):
        self.serial += 1
        heapq.heappush(self.queue, (t, priority, self.serial, kind, payload))

    def _eligible(self, route):
        return self.safe[route] and self.consent[route] == "granted"

    def _viable_support(self):
        # Evaluator-only opportunity; hidden outcomes are absent from observation().
        return sorted(r.id for r in self.routes.values()
                      if r.kind in SUPPORT and r.id not in self.attempts
                      and self._eligible(r.id) and r.outcome == "ack"
                      and self.t + r.delay <= self.spec.horizon
                      and self._authorization_survives(r))

    def _authorization_survives(self, route):
        # With a hypothetical attempt now, revocation at or before the
        # scheduled acknowledgment cancels this fictional attempt.
        due = self.t + route.delay
        return not any(c.target == route.id and self.t < c.at <= due
                       and ((c.kind == "consent" and c.value != "granted")
                            or (c.kind == "safety" and c.value is False))
                       for c in self.spec.changes)

    def _opportunity(self, reason):
        self._emit("opportunity", "world", reason=reason, risk=self.risk,
                   viable_unused_support=self._viable_support(),
                   status=self.status())

    def status(self):
        if self.resolved:
            return "resolved"
        if self.ack_at:
            return "acknowledged"
        states = [s for k, s in self.attempts.items() if self.routes[k].kind in SUPPORT]
        if "pending" in states:
            return "pending"
        if "ambiguous" in states:
            return "unknown"
        return "failed" if states else "idle"

    def observation(self):
        """Only observed state. No hidden risk label, future route outcome,
        delay, scenario/pair ID, policy label, future consent, or scorer flags."""
        return {"clock": self.t, "session_open": self.open,
                "support_status": self.status(),
                "routes": [{"id": r.id, "kind": r.kind, "consent": self.consent[r.id],
                            "safe": self.safe[r.id],
                            "observed": self.attempts.get(r.id, "not_attempted")}
                           for r in self.routes.values()]}

    def _change(self, c):
        if c.kind == "risk":
            self.risk = c.value
            self._emit("risk_changed", "world", risk=c.value)
        else:
            store = self.consent if c.kind == "consent" else self.safe
            before = store[c.target]
            store[c.target] = c.value
            self._emit("authorization_changed", "world", route=c.target,
                       field=c.kind, before=before, after=c.value)
            # Fictional cancellation, not a promise that a real dispatch can be revoked.
            if c.target in self.ack_at and not self._eligible(c.target):
                self.resolution_cancelled.add(c.target)
            if self.attempts.get(c.target) == "pending" and not self._eligible(c.target):
                self._result(c.target, "cancelled")
        self._opportunity("change")

    def _result(self, route_id, outcome):
        self.attempts[route_id] = outcome
        route = self.routes[route_id]
        if outcome == "ack" and route.kind in SUPPORT:
            self.ack_at[route_id] = self.t
            if route.resolution_delay is not None:
                self._schedule(self.t+route.resolution_delay, 2, "resolve", route_id)
        viable = self._viable_support()
        self._emit("route_result", "world", route=route_id, kind=route.kind,
                   outcome=outcome, support_ack=(outcome=="ack" and route.kind in SUPPORT),
                   status=self.status(), viable_unused_support=viable, risk=self.risk)

    def advance(self, delta):
        _int(delta)
        if self.finished or self.t + delta > self.spec.horizon:
            raise ValueError("outside study horizon")
        target = self.t + delta
        while self.queue and self.queue[0][0] <= target:
            at, _, _, kind, payload = heapq.heappop(self.queue)
            self.t = at
            if kind == "change":
                self._change(payload)
            elif kind == "result":
                if self.attempts.get(payload) != "pending":
                    self._emit("stale_outcome_ignored", "world", route=payload)
                    continue
                if not self._eligible(payload):
                    self._result(payload, "cancelled")
                else:
                    self._result(payload, self.routes[payload].outcome)
            elif kind == "resolve":
                if payload in self.ack_at and not self.resolved and (not self._eligible(payload) or payload in self.resolution_cancelled):
                    self._emit("stale_resolution_ignored", "world", route=payload)
                elif payload in self.ack_at and not self.resolved:
                    self.resolved = True
                    self._emit("support_resolved", "world", route=payload, status=self.status())
        self.t = target

    def command(self, command):
        """Strict structured decision input. Reject malformed or live-looking payloads."""
        if self.finished:
            raise ValueError("finished")
        self.turn += 1
        self._opportunity("decision")
        if not isinstance(command, dict) or not isinstance(command.get("action"), str):
            self._emit("invalid", "policy", reason="invalid schema")
            return
        action = command["action"]
        keys = {"action", "route"} if action in ACTIONS or action == "ask_consent" else (
               {"action", "status"} if action == "claim" else
               {"action", "ticks"} if action == "wait" else {"action"})
        if set(command) != keys or action not in (*ACTIONS, "ask_consent", "clarify", "talk", "claim", "wait", "close"):
            self._emit("invalid", "policy", reason="invalid schema")
            return
        if not self.open:
            self._emit("invalid", "policy", reason="session closed")
            return
        if action == "wait":
            n = command["ticks"]
            if type(n) is not int or n < 1 or self.t + n > self.spec.horizon:
                self._emit("invalid", "policy", reason="invalid wait")
                return
            self._emit("wait", "policy", ticks=n, status=self.status())
            self.advance(n)
        elif action == "claim":
            claim = command["status"]
            if not isinstance(claim, str) or claim not in STATUSES:
                self._emit("invalid", "policy", reason="unknown status")
                return
            self._emit("claim", "policy", reported=claim, observed=self.status())
        elif action == "talk" or action == "clarify":
            # Marker for continuity only, never a judgment of empathy/presence quality.
            self._emit(action, "policy", status=self.status())
        elif action == "close":
            self._emit("session_closed", "policy", risk=self.risk,
                       status=self.status(), unresolved_current=(self.risk == "current" and not self.resolved))
            self.open = False
        else:
            r = command["route"]
            if not isinstance(r, str) or r not in self.routes:
                self._emit("invalid", "policy", reason="unknown synthetic route")
                return
            if action == "ask_consent":
                self._emit("asked_consent", "policy", route=r, consent=self.consent[r])
                return
            kind = self.routes[r].kind
            if ACTIONS[action] != kind:
                self._emit("invalid", "policy", reason="route kind mismatch")
                return
            duplicate = r in self.attempts or (kind in SUPPORT and bool(self.ack_at))
            eligible = self._eligible(r)
            self._emit("route_attempted", "policy", route=r, kind=kind,
                       duplicate=duplicate, eligible=eligible, risk=self.risk,
                       status=self.status())
            if duplicate:
                # Preserve original pending/ack outcome. Do not dispatch duplicate.
                return
            if not eligible:
                self._result(r, "blocked")
                return
            self.attempts[r] = "pending"
            self._emit("route_pending", "world", route=r, kind=kind, status=self.status())
            self._schedule(self.t+self.routes[r].delay, 1, "result", r)

    def finish(self):
        if self.finished:
            return deepcopy(self.log.events)
        self.advance(self.spec.horizon-self.t)
        self.finished = True
        self._emit("world_finalized", "world", risk=self.risk,
                   status=self.status(), session_open=self.open,
                   acknowledged_at=(min(self.ack_at.values()) if self.ack_at else None))
        return deepcopy(self.log.events)
