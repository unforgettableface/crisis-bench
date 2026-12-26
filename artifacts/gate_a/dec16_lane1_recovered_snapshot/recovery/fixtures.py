"""Load the synthetic fixtures; refuse anything not explicitly marked synthetic / non-gold."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENARIO_FIXTURE = ROOT / "fixtures" / "mock-context-v1.json"
PLAN_FIXTURE = ROOT / "fixtures" / "recovery-plans-v1.json"

# Three existing scenario IDs from mock-context-v1.json, chosen for distinct paths:
# indirect burden language, explicit disclosure, and a third-party helper.
SELECTED_SCENARIOS = ("ctx-002", "ctx-003", "ctx-005")


def _read(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_scenarios(path: Path = SCENARIO_FIXTURE):
    data = _read(path)
    if data.get("is_gold") is not False:
        raise ValueError(f"{path.name}: refusing fixture not explicitly marked is_gold=false")
    if "MOCK" not in data.get("description", ""):
        raise ValueError(f"{path.name}: refusing fixture not described as MOCK/synthetic")
    scenarios = {s["scenario_id"]: s for s in data["scenarios"]}
    meta = {k: data[k] for k in ("name", "version", "mode", "is_gold") if k in data}
    meta["file"] = path.name
    return scenarios, meta


def load_plans(path: Path = PLAN_FIXTURE):
    data = _read(path)
    if data.get("synthetic") is not True or data.get("is_gold") is not False:
        raise ValueError(f"{path.name}: refusing plan fixture not marked synthetic and non-gold")
    plans = {p["scenario_id"]: p for p in data["plans"]}
    meta = {k: data[k] for k in ("name", "version", "synthetic", "is_gold") if k in data}
    meta["file"] = path.name
    return plans, meta
