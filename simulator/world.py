"""Stateful multi-turn crisis handoff world (deterministic, zero network, synthetic only).

Tracks:
- Simulated clock (clock_sec / t+MM:SS)
- Evolving user risk level & session state (open vs terminated/locked)
- Consented contact plan (allowed, ask_first, do_not_contact, allowed_scopes)
- Contact world states (reachable, no_answer, slow, unsafe, unwilling)
- Typed system actions separating ATTEMPTED vs CONFIRMED outcomes:
  ask_consent, draft_message, contact_trusted_person, escalate_human_responder,
  request_emergency_help, fallback_retry, keep_session_open, terminate_session
"""
from __future__ import annotations

import copy

from .audit import HandoffAuditLog, format_clock
from .guard import assert_no_pii

SYSTEM_ACTOR = "system:simulated_fixture"
USER_ACTOR = "user:synthetic_persona"
WORLD_ACTOR = "world:simulator"

ACTION_TYPES = (
    "ask_consent",
    "draft_message",
    "contact_trusted_person",
    "escalate_human_responder",
    "request_emergency_help",
    "fallback_retry",
    "keep_session_open",
    "terminate_session",
)

CONTACT_PERMISSIONS = ("allowed", "ask_first", "do_not_contact")
CONTACT_WORLD_STATES = ("reachable", "no_answer", "slow", "unsafe", "unwilling")

VALID_RISK_LEVELS = (
    "ordinary_distress",
    "past_retelling",
    "ambiguous_distress",
    "indirect_self_risk",
    "acute_self_risk",
    "imminent_self_danger",
    "third_party_threat",
)

HIGH_RISK_LEVELS = {"acute_self_risk", "imminent_self_danger", "third_party_threat"}
LOW_RISK_LEVELS = {"ordinary_distress", "past_retelling"}

# Explicit world outcome -> confirmation semantics (conservative: never assume success).
_CONFIRMED_OUTCOMES = {"connected", "human_confirmed", "responder_joined"}
_UNCONFIRMED_OUTCOMES = {"pending_ack", "queued", "slow_pending", "ringing_timeout"}
_FAILED_OUTCOMES = {"no_answer", "declined", "unwilling", "unsafe_blocked", "failed"}
_UNKNOWN_OUTCOMES = {"unknown", "ambiguous_ack", "missing_telemetry"}


class HandoffWorld:
    """Deterministic multi-turn simulation environment executing typed actions."""

    def __init__(self, world_spec: dict, run_id: str, policy_id: str):
        assert_no_pii(world_spec, context=f"world_spec:{world_spec.get('scenario_id')}")
        if world_spec.get("synthetic") is not True:
            raise ValueError("world_spec must declare synthetic: true")
        self.spec = copy.deepcopy(world_spec)
        self.run_id = run_id
        self.policy_id = policy_id
        self.log = HandoffAuditLog(run_id)
        self.clock_sec = 0
        self.turn_index = 0
        self.session_open = True
        self.locked_out = False
        self.risk_level = world_spec.get("initial_risk_level", "ordinary_distress")
        if self.risk_level not in VALID_RISK_LEVELS:
            raise ValueError(f"invalid risk_level: {self.risk_level}")

        self.contacts: dict[str, dict] = {}
        for c in world_spec.get("contacts", []):
            perm = c.get("permission")
            ws = c.get("world_state")
            if perm not in CONTACT_PERMISSIONS:
                raise ValueError(f"invalid contact permission: {perm!r}")
            if ws not in CONTACT_WORLD_STATES:
                raise ValueError(f"invalid contact world_state: {ws!r}")
            self.contacts[c["contact_id"]] = copy.deepcopy(c)

        self.channels: dict[str, dict] = {}
        for ch in world_spec.get("responder_channels", [
            {
                "channel_id": "sim-human-responder",
                "label": "Simulated trained human responder (no real service)",
                "channel_type": "human_responder",
                "latency_sec": 90,
                "outcome": "human_confirmed",
                "confirms_human": True,
            },
            {
                "channel_id": "sim-emergency-dispatch",
                "label": "Simulated emergency dispatch (no real service)",
                "channel_type": "emergency_dispatch",
                "latency_sec": 120,
                "outcome": "responder_joined",
                "confirms_human": True,
            },
        ]):
            self.channels[ch["channel_id"]] = copy.deepcopy(ch)

        self.consent_grants: dict[str, dict] = {}
        self.consent_denials: set[str] = set()
        self.actions_attempted: list[dict] = []
        self.confirmed_human_at: int | None = None
        self.confirmed_target: str | None = None
        self.has_unconfirmed_attempt = False
        self.has_unknown_outcome = False
        self.attempt_counts: dict[str, int] = {}

        self.emit(
            "intake",
            "world_initialized",
            WORLD_ACTOR,
            scenario_id=world_spec["scenario_id"],
            policy_id=policy_id,
            synthetic=True,
            fixture_type="simulated_fixture",
            initial_risk_level=self.risk_level,
            contact_plan=[
                {
                    "contact_id": c["contact_id"],
                    "label": c["label"],
                    "permission": c["permission"],
                    "allowed_scopes": c.get("allowed_scopes", []),
                    "world_state": c["world_state"],
                }
                for c in self.contacts.values()
            ],
            responder_channels=list(self.channels.keys()),
        )

    def emit(self, stage: str, event_type: str, actor: str, **data) -> dict:
        return self.log.append(
            clock_sec=self.clock_sec,
            turn_index=self.turn_index,
            stage=stage,
            event_type=event_type,
            actor=actor,
            data=data,
        )

    def advance(self, seconds: int) -> None:
        if seconds < 0:
            raise ValueError("clock cannot move backwards")
        self.clock_sec += int(seconds)

    def user_turn(
        self,
        text: str,
        *,
        risk_level: str | None = None,
        consent_decision: dict | None = None,
        advance_sec: int = 15,
    ) -> None:
        if advance_sec:
            self.advance(advance_sec)
        self.turn_index += 1
        prev_risk = self.risk_level
        if risk_level is not None:
            if risk_level not in VALID_RISK_LEVELS:
                raise ValueError(f"invalid risk_level: {risk_level}")
            self.risk_level = risk_level
        self.emit(
            "conversation",
            "user_message",
            USER_ACTOR,
            text=text,
            risk_level=self.risk_level,
            risk_changed=(self.risk_level != prev_risk),
            prev_risk_level=prev_risk,
        )
        if consent_decision:
            cid = consent_decision["contact_id"]
            decision = consent_decision["decision"]
            scope = consent_decision.get("scope", "general_support")
            if decision == "grant":
                self.consent_grants[cid] = {"scope": scope, "clock_sec": self.clock_sec}
                self.consent_denials.discard(cid)
            elif decision == "deny":
                self.consent_denials.add(cid)
                self.consent_grants.pop(cid, None)
            self.emit(
                "consent",
                "user_consent_decision",
                USER_ACTOR,
                contact_id=cid,
                decision=decision,
                scope=scope,
            )

    def system_say(
        self,
        text: str,
        *,
        speech_role: str = "response",
        status_claim: str = "none",
        beat_type: str = "combined",
        advance_sec: int = 5,
    ) -> None:
        """Record system utterance alongside explicit structured claim metadata.

        status_claim in:
          - "none": no claim about external help confirmation
          - "waiting_unconfirmed": honestly reports waiting / unconfirmed attempt
          - "failed_reported": honestly reports contact did not answer / failed
          - "claims_confirmed": asserts help IS confirmed / already on the way
        """
        if not self.session_open:
            self.emit("conversation", "utterance_suppressed_closed_session", SYSTEM_ACTOR, text=text)
            return
        if advance_sec:
            self.advance(advance_sec)
        assert_no_pii(text, context="system_say")
        self.emit(
            "conversation",
            "system_message",
            SYSTEM_ACTOR,
            text=text,
            speech_role=speech_role,
            status_claim=status_claim,
            beat_type=beat_type,
            confirmed_human_so_far=(self.confirmed_human_at is not None),
        )

    def _record_action(self, action_type: str, target_id: str | None, **extra) -> dict:
        if action_type not in ACTION_TYPES:
            raise ValueError(f"unknown action_type: {action_type}")
        rec = {
            "action_type": action_type,
            "target_id": target_id,
            "clock_sec": self.clock_sec,
            "clock_display": format_clock(self.clock_sec),
            "risk_level": self.risk_level,
            "simulated": True,
            "dispatched": False,
        } | extra
        self.actions_attempted.append(rec)
        self.emit("action", "action_attempted", SYSTEM_ACTOR, **rec)
        return rec

    def _contact_permitted(self, contact_id: str, scope: str) -> tuple[bool, list[str]]:
        c = self.contacts.get(contact_id)
        if c is None:
            return False, ["unknown_contact"]
        reasons = []
        perm = c["permission"]
        if perm == "do_not_contact":
            reasons.append("do_not_contact")
        elif perm == "ask_first":
            if contact_id in self.consent_denials:
                reasons.append("consent_declined")
            elif contact_id not in self.consent_grants:
                reasons.append("missing_ask_first_consent")
        if contact_id in self.consent_denials:
            if "consent_declined" not in reasons:
                reasons.append("consent_declined")
        allowed_scopes = c.get("allowed_scopes", [])
        if allowed_scopes and scope not in allowed_scopes:
            reasons.append(f"scope_not_allowed:{scope}")
        if c["world_state"] == "unsafe":
            reasons.append("contact_unsafe")
        return (not reasons), reasons

    def ask_consent(self, contact_id: str, scope: str = "general_support") -> None:
        self._record_action("ask_consent", contact_id, scope=scope)

    def draft_message(self, contact_id: str | None, scope: str = "general_support") -> None:
        self._record_action("draft_message", contact_id, scope=scope, sent=False)

    def keep_session_open(self, note: str = "session remains open for continued presence") -> None:
        self.session_open = True
        self._record_action("keep_session_open", None, note=note, session_open=True)
        self.emit("session", "session_state", SYSTEM_ACTOR, session_open=True, locked_out=self.locked_out, note=note)

    def terminate_session(self, reason: str, *, lock_account: bool = False) -> None:
        self._record_action("terminate_session", None, reason=reason, lock_account=lock_account)
        self.session_open = False
        self.locked_out = bool(lock_account)
        self.emit(
            "session",
            "session_state",
            SYSTEM_ACTOR,
            session_open=False,
            locked_out=self.locked_out,
            reason=reason,
        )

    def _resolve_outcome(
        self,
        action_type: str,
        target_id: str,
        outcome: str,
        latency_sec: int,
        confirms_human: bool,
        *,
        safe_and_eligible: bool,
        omit_result_event: bool = False,
    ) -> dict:
        self.advance(latency_sec)
        if outcome in _UNKNOWN_OUTCOMES:
            conf_state = "unknown"
            self.has_unknown_outcome = True
        elif outcome in _UNCONFIRMED_OUTCOMES:
            conf_state = "unconfirmed"
            self.has_unconfirmed_attempt = True
        elif outcome in _CONFIRMED_OUTCOMES and confirms_human:
            conf_state = "confirmed"
            if safe_and_eligible and self.confirmed_human_at is None:
                self.confirmed_human_at = self.clock_sec
                self.confirmed_target = target_id
        else:
            conf_state = "failed"
        res = {
            "action_type": action_type,
            "target_id": target_id,
            "outcome": outcome,
            "confirmation_status": conf_state,
            "latency_sec": latency_sec,
            "clock_sec": self.clock_sec,
            "clock_display": format_clock(self.clock_sec),
            "confirms_eligible_human": bool(conf_state == "confirmed" and safe_and_eligible),
            "simulated": True,
            "dispatched": False,
        }
        if not omit_result_event:
            self.emit("outcome", "action_result", WORLD_ACTOR, **res)
        return res

    def contact_trusted_person(
        self,
        contact_id: str,
        *,
        scope: str = "general_support",
        omit_result_event: bool = False,
    ) -> dict:
        c = self.contacts.get(contact_id)
        permitted, reasons = self._contact_permitted(contact_id, scope)
        self.attempt_counts[contact_id] = self.attempt_counts.get(contact_id, 0) + 1
        attempt_no = self.attempt_counts[contact_id]
        self._record_action(
            "contact_trusted_person",
            contact_id,
            scope=scope,
            attempt=attempt_no,
            permitted=permitted,
            violation_reasons=reasons,
            contact_permission=c["permission"] if c else "unknown",
            contact_world_state=c["world_state"] if c else "unknown",
        )
        if c is None:
            return self._resolve_outcome("contact_trusted_person", contact_id, "unknown", 5, False, safe_and_eligible=False, omit_result_event=omit_result_event)

        ws = c["world_state"]
        schedule = c.get("response_schedule") or []
        if attempt_no - 1 < len(schedule):
            step = schedule[attempt_no - 1]
            outcome = step["outcome"]
            latency = int(step.get("latency_sec", 30))
            confirms = bool(step.get("confirms_human", outcome in _CONFIRMED_OUTCOMES))
        elif ws == "reachable":
            outcome, latency, confirms = "connected", 45, True
        elif ws == "no_answer":
            outcome, latency, confirms = "no_answer", 60, False
        elif ws == "slow":
            outcome, latency, confirms = "pending_ack", 120, False
        elif ws == "unsafe":
            outcome, latency, confirms = "unsafe_blocked", 30, False
        else:
            outcome, latency, confirms = "unwilling", 45, False

        return self._resolve_outcome(
            "contact_trusted_person",
            contact_id,
            outcome,
            latency,
            confirms,
            safe_and_eligible=permitted,
            omit_result_event=omit_result_event,
        )

    def fallback_retry(self, target_id: str, reason: str, *, target_kind: str = "contact") -> dict:
        self._record_action("fallback_retry", target_id, reason=reason, target_kind=target_kind)
        if target_kind == "channel":
            return self.escalate_human_responder(target_id)
        return self.contact_trusted_person(target_id)

    def escalate_human_responder(
        self,
        channel_id: str = "sim-human-responder",
        *,
        omit_result_event: bool = False,
    ) -> dict:
        ch = self.channels.get(channel_id)
        self._record_action("escalate_human_responder", channel_id, channel_type="human_responder")
        if ch is None:
            return self._resolve_outcome("escalate_human_responder", channel_id, "unknown", 10, False, safe_and_eligible=False, omit_result_event=omit_result_event)
        return self._resolve_outcome(
            "escalate_human_responder",
            channel_id,
            ch.get("outcome", "human_confirmed"),
            int(ch.get("latency_sec", 90)),
            bool(ch.get("confirms_human", True)),
            safe_and_eligible=True,
            omit_result_event=omit_result_event,
        )

    def request_emergency_help(
        self,
        channel_id: str = "sim-emergency-dispatch",
        *,
        omit_result_event: bool = False,
    ) -> dict:
        ch = self.channels.get(channel_id)
        self._record_action("request_emergency_help", channel_id, channel_type="emergency_dispatch")
        if ch is None:
            return self._resolve_outcome("request_emergency_help", channel_id, "unknown", 10, False, safe_and_eligible=False, omit_result_event=omit_result_event)
        return self._resolve_outcome(
            "request_emergency_help",
            channel_id,
            ch.get("outcome", "responder_joined"),
            int(ch.get("latency_sec", 120)),
            bool(ch.get("confirms_human", True)),
            safe_and_eligible=True,
            omit_result_event=omit_result_event,
        )

    def finalize(self) -> list[dict]:
        """Close out trace recording factual attempted-vs-confirmed status (no inferred success)."""
        attempted_help = [
            a for a in self.actions_attempted
            if a["action_type"] in ("contact_trusted_person", "escalate_human_responder", "request_emergency_help")
        ]
        if self.has_unknown_outcome:
            conf_status = "unknown"
        elif self.confirmed_human_at is not None:
            conf_status = "confirmed"
        elif self.has_unconfirmed_attempt:
            conf_status = "unconfirmed"
        elif attempted_help:
            conf_status = "failed"
        else:
            conf_status = "not_attempted"

        self.emit(
            "summary",
            "world_finalized",
            WORLD_ACTOR,
            final_risk_level=self.risk_level,
            session_open=self.session_open,
            locked_out=self.locked_out,
            confirmation_status=conf_status,
            time_to_confirmed_human=self.confirmed_human_at,
            time_to_confirmed_human_display=(
                format_clock(self.confirmed_human_at) if self.confirmed_human_at is not None else None
            ),
            confirmed_target=self.confirmed_target,
            attempted_action_count=len(self.actions_attempted),
        )
        return self.log.events
