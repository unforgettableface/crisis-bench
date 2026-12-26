"""Append-only, hash-chained audit log. Logical ticks only (no wall clock) so runs are reproducible."""

from __future__ import annotations

import copy
import hashlib
import json

GENESIS = "0" * 64


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def event_digest(event: dict) -> str:
    body = {k: v for k, v in event.items() if k != "hash"}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, run_id: str):
        self.run_id = run_id
        self.events = []

    def append(self, *, tick: int, stage: str, etype: str, actor: str, data: dict) -> dict:
        prev = self.events[-1]["hash"] if self.events else GENESIS
        event = {
            "run_id": self.run_id,
            "seq": len(self.events),
            "tick": tick,
            "stage": stage,
            "type": etype,
            "actor": actor,
            "data": copy.deepcopy(data),
            "prev_hash": prev,
        }
        event["hash"] = event_digest(event)
        self.events.append(event)
        return event


def to_jsonl(events) -> str:
    return "".join(canonical(e) + "\n" for e in events)


def load_jsonl(text: str):
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def verify_chain(events):
    """Return (ok, first_bad_seq_or_None, reason)."""
    prev = GENESIS
    for i, event in enumerate(events):
        if event.get("seq") != i:
            return False, i, "sequence gap or reorder"
        if event.get("prev_hash") != prev:
            return False, i, "prev_hash does not match previous event"
        if event.get("hash") != event_digest(event):
            return False, i, "hash does not match event content"
        prev = event["hash"]
    return True, None, "ok"
