"""Crisis Handoff Simulator — offline, deterministic, synthetic-only research module.

Strictly separate from app/ so app/ never imports socket.
All fixtures must carry synthetic: true and fixture_type: "simulated_fixture".
Never performs real outreach, never makes paid LLM API calls, and establishes
simulator verification only (NOT clinical validity).
"""
from .audit import HandoffAuditLog, format_clock, load_jsonl, to_jsonl, verify_chain
from .guard import NetworkBlocked, assert_synthetic_fixture, network_blocked

__all__ = [
    "HandoffAuditLog",
    "NetworkBlocked",
    "assert_synthetic_fixture",
    "format_clock",
    "load_jsonl",
    "network_blocked",
    "to_jsonl",
    "verify_chain",
]
