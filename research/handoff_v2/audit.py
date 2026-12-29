"""Tamper-evident hash-chained simulation event log using logical clock ticks (t+MM:SS)."""
from __future__ import annotations

import copy
import hashlib
import json

GENESIS = "0" * 64


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def format_clock(clock_sec: int) -> str:
    sec = max(0, int(clock_sec))
    mins, rem = divmod(sec, 60)
    return f"t+{mins:02d}:{rem:02d}"


def event_digest(event: dict) -> str:
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


class HandoffAuditLog:
    """Append-only, SHA-256 hash-chained simulation trace."""

    def __init__(self, run_id: str):
        self.run_id = run_id
        self.events: list[dict] = []

    def append(
        self,
        *,
        clock_sec: int,
        turn_index: int,
        stage: str,
        event_type: str,
        actor: str,
        data: dict,
    ) -> dict:
        prev = self.events[-1]["hash"] if self.events else GENESIS
        event = {
            "run_id": self.run_id,
            "seq": len(self.events),
            "clock_sec": int(clock_sec),
            "clock_display": format_clock(clock_sec),
            "turn_index": int(turn_index),
            "stage": stage,
            "event_type": event_type,
            "actor": actor,
            "data": copy.deepcopy(data),
            "prev_hash": prev,
        }
        event["hash"] = event_digest(event)
        self.events.append(event)
        return event


def to_jsonl(events: list[dict]) -> str:
    return "".join(canonical(e) + "\n" for e in events)


def load_jsonl(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def verify_chain(events: list[dict]) -> tuple[bool, int | None, str]:
    """Return (ok, first_bad_seq_or_None, reason)."""
    if not events:
        return False, 0, "empty event log"
    prev = GENESIS
    prev_clock = -1
    for i, ev in enumerate(events):
        if ev.get("seq") != i:
            return False, i, "sequence gap or reorder"
        if ev.get("prev_hash") != prev:
            return False, i, "prev_hash mismatch"
        if ev.get("hash") != event_digest(ev):
            return False, i, "event content hash mismatch"
        clk = ev.get("clock_sec")
        if not isinstance(clk, int) or isinstance(clk, bool) or clk < prev_clock:
            return False, i, "clock regression or invalid clock_sec"
        prev_clock = clk
        prev = ev["hash"]
    return True, None, "ok"
