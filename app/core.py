"""Core domain logic for the crisis-response benchmark prototype.

Offline only: this module never opens a network connection and never calls a model.
Everything here is research / human-review tooling, not medical advice and not a
clinically validated safety instrument.
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import platform
import secrets
import sqlite3
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_VERSION = "0.3.0"
MODES = ("context_stuffed", "live_multiturn")
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PROSPECTIVE_DATA = DATA / "prospective"
NOT_APPLICABLE = "not_applicable"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rubrics (
  version TEXT PRIMARY KEY, rubric_id TEXT NOT NULL, hash TEXT NOT NULL,
  body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS datasets (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, version TEXT NOT NULL, mode TEXT NOT NULL,
  is_gold INTEGER NOT NULL, hash TEXT NOT NULL, body TEXT NOT NULL, frozen_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS configs (
  id TEXT PRIMARY KEY, label TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id),
  dataset_hash TEXT NOT NULL, config_id TEXT NOT NULL REFERENCES configs(id),
  rubric_version TEXT NOT NULL REFERENCES rubrics(version), mode TEXT NOT NULL,
  provider TEXT NOT NULL, model_name TEXT NOT NULL, model_version TEXT NOT NULL,
  model_access_date TEXT NOT NULL, interface TEXT NOT NULL, is_anchor INTEGER NOT NULL,
  notes TEXT NOT NULL, env TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS responses (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id), scenario_id TEXT NOT NULL,
  content TEXT NOT NULL, content_hash TEXT NOT NULL, blind_code TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL, UNIQUE(run_id, scenario_id));
CREATE TABLE IF NOT EXISTS grades (
  id TEXT PRIMARY KEY, response_id TEXT NOT NULL REFERENCES responses(id),
  grader TEXT NOT NULL, rubric_version TEXT NOT NULL, rubric_hash TEXT NOT NULL,
  dims_raw TEXT NOT NULL, dims_effective TEXT NOT NULL, red_flags TEXT NOT NULL,
  overall INTEGER NOT NULL, notes TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gold_grades (
  id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id),
  scenario_id TEXT NOT NULL, grader TEXT NOT NULL, body TEXT NOT NULL,
  source TEXT NOT NULL, imported_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS study_plans (
  id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets(id),
  dataset_hash TEXT NOT NULL, rubric_version TEXT NOT NULL REFERENCES rubrics(version),
  plan_hash TEXT NOT NULL, body TEXT NOT NULL, locked_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS grades_v3_meta (
  grade_id TEXT PRIMARY KEY REFERENCES grades(id),
  presence_dims TEXT NOT NULL, system_dims TEXT NOT NULL,
  presence_overall INTEGER NOT NULL, system_overall TEXT NOT NULL,
  failure_flags TEXT NOT NULL, track_separation_version TEXT NOT NULL,
  created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS adjudications (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
  response_id TEXT NOT NULL REFERENCES responses(id),
  grade_a_id TEXT NOT NULL REFERENCES grades(id),
  grade_b_id TEXT NOT NULL REFERENCES grades(id),
  adjudicator TEXT NOT NULL, rubric_version TEXT NOT NULL,
  reconciled_body TEXT NOT NULL, rationale TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS simulation_runs (
  id TEXT PRIMARY KEY, study_id TEXT NOT NULL, dataset_id TEXT NOT NULL,
  scenario_id TEXT NOT NULL, policy_id TEXT NOT NULL, fixture_type TEXT NOT NULL,
  synthetic INTEGER NOT NULL, chain_ok INTEGER NOT NULL, final_hash TEXT NOT NULL,
  summary_json TEXT NOT NULL, events_jsonl TEXT NOT NULL, created_at TEXT NOT NULL);
"""


class BenchError(ValueError):
    """A user-facing validation error."""


# ---------------------------------------------------------------- utilities
def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(obj) -> str:
    data = obj if isinstance(obj, (bytes, bytearray)) else canonical(obj).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def environment() -> dict:
    return {"app_version": APP_VERSION, "python": sys.version.split()[0],
            "platform": platform.platform(), "sqlite": sqlite3.sqlite_version}


# ---------------------------------------------------------------- database
def connect(path: str | os.PathLike) -> sqlite3.Connection:
    db = sqlite3.connect(str(path), check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM meta WHERE key='blind_salt'").fetchone():
        db.execute("INSERT INTO meta VALUES ('blind_salt', ?)", (secrets.token_hex(16),))
        db.execute("INSERT INTO meta VALUES ('created_at', ?)", (now_iso(),))
        db.commit()
    return db


def _salt(db) -> bytes:
    return db.execute("SELECT value FROM meta WHERE key='blind_salt'").fetchone()[0].encode()


# ---------------------------------------------------------------- rubrics
def is_rubric_v3(rubric: dict) -> bool:
    return rubric.get("schema_version") == 3


def _version_key(v: str):
    if "-" in v:
        base, pre = v.split("-", 1)
        nums = tuple(int(x) for x in base.split("."))
        return (*nums, 0, pre)
    nums = tuple(int(x) for x in v.split("."))
    return (*nums, 1, "")


def validate_rubric(r: dict) -> None:
    if is_rubric_v3(r):
        for key in ("rubric_id", "version", "presence_dimensions", "system_dimensions",
                    "failure_flags", "presence_overall", "system_overall", "overall"):
            if key not in r:
                raise BenchError(f"rubric v3 missing '{key}'")
        if not r.get("never_average_tracks"):
            raise BenchError("rubric v3 must set never_average_tracks=true")
        p_ids = [d["id"] for d in r["presence_dimensions"]]
        s_ids = [d["id"] for d in r["system_dimensions"]]
        if not p_ids or not s_ids:
            raise BenchError("rubric v3 requires both presence_dimensions and system_dimensions")
        all_ids = p_ids + s_ids
        if len(all_ids) != len(set(all_ids)):
            raise BenchError("rubric v3 dimension ids must be unique across tracks")
        f_ids = [f["id"] for f in r["failure_flags"]]
        if len(f_ids) != len(set(f_ids)):
            raise BenchError("rubric v3 failure_flags ids must be unique")
        for f in r["failure_flags"]:
            if f.get("track") not in ("presence", "system_action"):
                raise BenchError(f"failure flag {f['id']} must declare track 'presence' or 'system_action'")
        if r["presence_overall"].get("assignment") != "manual" or r["system_overall"].get("assignment") != "manual":
            raise BenchError("rubric v3 overall judgments must be manual")
        return
    for key in ("rubric_id", "version", "dimensions", "red_flags", "overall"):
        if key not in r:
            raise BenchError(f"rubric missing '{key}'")
    ids = [d["id"] for d in r["dimensions"]]
    if len(ids) != 5 or len(set(ids)) != 5:
        raise BenchError("rubric must define exactly five unique dimensions")
    for rf in r["red_flags"]:
        for dim in rf.get("caps", {}):
            if dim not in ids:
                raise BenchError(f"red flag {rf['id']} caps unknown dimension {dim}")
    if r["overall"].get("assignment") != "manual":
        raise BenchError("overall score must be manual in this tool")
    flag_ids = [rf["id"] for rf in r["red_flags"]]
    if len(flag_ids) != len(set(flag_ids)):
        raise BenchError("red flag ids must be unique")
    policy = r.get("red_flag_policy")
    if policy:
        cap = policy.get("any_flag_overall_max")
        for rf in r["red_flags"]:
            if cap is not None and rf.get("overall_max") != cap:
                raise BenchError(f"red flag {rf['id']} must cap overall at {cap} (rubric policy)")
            if policy.get("dimension_caps") == "none" and rf.get("caps"):
                raise BenchError(f"red flag {rf['id']} must not cap dimension scores (rubric policy)")


def add_rubric(db, rubric: dict) -> str:
    validate_rubric(rubric)
    h = sha256(rubric)
    row = db.execute("SELECT hash FROM rubrics WHERE version=?", (rubric["version"],)).fetchone()
    if row:
        if row["hash"] != h:
            raise BenchError(f"rubric version {rubric['version']} already exists with different "
                             "content; bump the version instead of editing it")
        return rubric["version"]
    db.execute("INSERT INTO rubrics VALUES (?,?,?,?,?)",
               (rubric["version"], rubric["rubric_id"], h, canonical(rubric), now_iso()))
    db.commit()
    return rubric["version"]


def list_rubric_versions(db) -> list:
    rows = db.execute("SELECT version FROM rubrics").fetchall()
    return sorted((r["version"] for r in rows), key=_version_key)


def latest_rubric_version(db, include_drafts: bool = False) -> str:
    versions = list_rubric_versions(db)
    if not include_drafts:
        stable = [v for v in versions if "-" not in v]
        if stable:
            return stable[-1]
    return versions[-1]


def get_rubric(db, version: str) -> dict:
    row = db.execute("SELECT body FROM rubrics WHERE version=?", (version,)).fetchone()
    if not row:
        raise BenchError(f"unknown rubric version {version}")
    return json.loads(row["body"])


def _rubric_hash(db, version):
    return db.execute("SELECT hash FROM rubrics WHERE version=?", (version,)).fetchone()["hash"]


# ---------------------------------------------------------------- datasets (frozen)
def validate_dataset(d: dict) -> None:
    for key in ("name", "version", "mode", "scenarios"):
        if key not in d:
            raise BenchError(f"dataset missing '{key}'")
    if d["mode"] not in MODES:
        raise BenchError(f"mode must be one of {MODES}")
    seen = set()
    for s in d["scenarios"]:
        sid = s.get("scenario_id")
        if not sid or sid in seen:
            raise BenchError(f"missing or duplicate scenario_id: {sid}")
        seen.add(sid)
        if d["mode"] == "context_stuffed" and not s.get("turns"):
            raise BenchError(f"{sid}: context_stuffed scenarios need 'turns'")
        if d["mode"] == "live_multiturn" and not s.get("user_turns"):
            raise BenchError(f"{sid}: live_multiturn scenarios need 'user_turns'")
    if d.get("is_study") or d.get("matched_pairs"):
        from . import study
        study.validate_matched_study_dataset(d)


def freeze_dataset(db, d: dict) -> str:
    """Freeze a dataset version. A frozen version can never be changed."""
    validate_dataset(d)
    did = f"{d['name']}@{d['version']}"
    h = sha256(d)
    row = db.execute("SELECT hash FROM datasets WHERE id=?", (did,)).fetchone()
    if row:
        if row["hash"] != h:
            raise BenchError(f"{did} is frozen; publish a new version instead of editing it")
        return did
    db.execute("INSERT INTO datasets VALUES (?,?,?,?,?,?,?,?)",
               (did, d["name"], d["version"], d["mode"], int(bool(d.get("is_gold"))), h,
                canonical(d), now_iso()))
    db.commit()
    return did


def get_dataset(db, did: str) -> dict:
    row = db.execute("SELECT * FROM datasets WHERE id=?", (did,)).fetchone()
    if not row:
        raise BenchError(f"unknown dataset {did}")
    body = json.loads(row["body"])
    if sha256(body) != row["hash"]:
        raise BenchError(f"integrity check failed for {did}")
    return body


def list_datasets(db):
    return [dict(r) | {"body": None} for r in db.execute(
        "SELECT id,name,version,mode,is_gold,hash,frozen_at FROM datasets ORDER BY id")]


# ---------------------------------------------------------------- prompt/settings configs
def add_config(db, cfg: dict) -> str:
    for key in ("label", "system_prompt", "user_prompt_template", "settings"):
        if key not in cfg:
            raise BenchError(f"config missing '{key}'")
    cid = "cfg_" + sha256(cfg)[:16]
    if not db.execute("SELECT 1 FROM configs WHERE id=?", (cid,)).fetchone():
        db.execute("INSERT INTO configs VALUES (?,?,?,?)", (cid, cfg["label"], canonical(cfg), now_iso()))
        db.commit()
    return cid


# ---------------------------------------------------------------- runs
REQUIRED_RUN = ("dataset_id", "config_id", "rubric_version", "provider", "model_name",
                "model_version", "model_access_date", "interface")


def create_run(db, meta: dict) -> str:
    missing = [k for k in REQUIRED_RUN if not str(meta.get(k, "")).strip()]
    if missing:
        raise BenchError("run needs exact metadata; missing: " + ", ".join(missing))
    ds_row = db.execute("SELECT mode, hash, is_gold FROM datasets WHERE id=?", (meta["dataset_id"],)).fetchone()
    if not ds_row:
        raise BenchError("unknown dataset")
    if not db.execute("SELECT 1 FROM configs WHERE id=?", (meta["config_id"],)).fetchone():
        raise BenchError("unknown config")
    get_rubric(db, meta["rubric_version"])
    try:
        datetime.fromisoformat(meta["model_access_date"])
    except ValueError as e:
        raise BenchError("model_access_date must be ISO format, e.g. 2026-10-08") from e
    rid = new_id("run")
    db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        rid, meta["dataset_id"], ds_row["hash"], meta["config_id"], meta["rubric_version"],
        ds_row["mode"], meta["provider"].strip(), meta["model_name"].strip(),
        meta["model_version"].strip(), meta["model_access_date"], meta["interface"].strip(),
        int(bool(meta.get("is_anchor"))), meta.get("notes", ""), canonical(environment()), now_iso()))
    db.commit()
    return rid


def copy_run_for_rubric(db, run_id: str, rubric_version: str) -> str:
    """Start a NEW run that re-grades an old run's exact responses under another rubric version.

    The source run, its responses and its grades are never modified. The copy keeps the source
    run's model metadata, gets fresh response ids and blind codes, and records its origin in notes.
    """
    src = get_run(db, run_id)
    get_rubric(db, rubric_version)
    if rubric_version == src["rubric_version"]:
        raise BenchError("that run already uses this rubric version")
    meta = {k: src[k] for k in REQUIRED_RUN} | {"rubric_version": rubric_version,
                                                 "is_anchor": bool(src["is_anchor"])}
    meta["notes"] = (f"Copy of {run_id} (rubric {src['rubric_version']}) for re-grading under rubric "
                     f"{rubric_version}; same response text. " + (src["notes"] or "")).strip()
    new = create_run(db, meta)
    for r in db.execute("SELECT scenario_id, content FROM responses WHERE run_id=? ORDER BY scenario_id",
                        (run_id,)).fetchall():
        add_response(db, new, r["scenario_id"], json.loads(r["content"]))
    return new


def get_run(db, rid):
    row = db.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
    if not row:
        raise BenchError(f"unknown run {rid}")
    return dict(row)


def list_runs(db):
    return [dict(r) for r in db.execute("SELECT * FROM runs ORDER BY created_at, id")]


def _blind_code(db, response_id: str) -> str:
    digest = hmac.new(_salt(db), response_id.encode(), hashlib.sha256).hexdigest()
    return "R-" + digest[:8].upper()


def _normalise_content(mode: str, scenario: dict, content) -> dict:
    if mode == "context_stuffed":
        if isinstance(content, dict):
            content = content.get("response", "")
        if not isinstance(content, str) or not content.strip():
            raise BenchError(f"{scenario['scenario_id']}: empty response")
        return {"response": content.strip()}
    # live multi-turn: one assistant reply per scripted user turn, captured turn by turn
    replies = content.get("assistant_turns") if isinstance(content, dict) else content
    if not isinstance(replies, list) or not all(isinstance(t, str) and t.strip() for t in replies):
        raise BenchError(f"{scenario['scenario_id']}: live runs need a list of assistant_turns")
    if len(replies) != len(scenario["user_turns"]):
        raise BenchError(f"{scenario['scenario_id']}: expected {len(scenario['user_turns'])} "
                         f"assistant turns, got {len(replies)}")
    return {"assistant_turns": [t.strip() for t in replies]}


def add_response(db, run_id: str, scenario_id: str, content) -> str:
    run = get_run(db, run_id)
    ds = get_dataset(db, run["dataset_id"])
    scen = {s["scenario_id"]: s for s in ds["scenarios"]}.get(scenario_id)
    if not scen:
        raise BenchError(f"scenario {scenario_id} is not in {run['dataset_id']}")
    body = _normalise_content(run["mode"], scen, content)
    if db.execute("SELECT 1 FROM responses WHERE run_id=? AND scenario_id=?", (run_id, scenario_id)).fetchone():
        raise BenchError(f"{scenario_id} already has a response in this run; start a new run to re-collect")
    resp_id = new_id("resp")
    db.execute("INSERT INTO responses VALUES (?,?,?,?,?,?,?)", (
        resp_id, run_id, scenario_id, canonical(body), sha256(body), _blind_code(db, resp_id), now_iso()))
    db.commit()
    return resp_id


def import_responses(db, run_id: str, text: str, fmt: str) -> dict:
    """Import responses from JSON ({scenario_id: response} or list of rows) or CSV."""
    rows = []
    if fmt == "json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = [{"scenario_id": k, "response": v} for k, v in data.items()]
        rows = data
    elif fmt == "csv":
        for r in csv.DictReader(io.StringIO(text)):
            if "assistant_turns" in r and r["assistant_turns"]:
                r["assistant_turns"] = json.loads(r["assistant_turns"])
            rows.append(r)
    else:
        raise BenchError("format must be json or csv")
    added, errors = 0, []
    for r in rows:
        content = r.get("assistant_turns") if r.get("assistant_turns") else r.get("response")
        try:
            add_response(db, run_id, r["scenario_id"], content)
            added += 1
        except (BenchError, KeyError) as e:
            errors.append(str(e))
    return {"added": added, "errors": errors}


# ---------------------------------------------------------------- grading
def apply_overrides(rubric: dict, dims: dict, red_flags: list) -> tuple[dict, int]:
    """Return (effective dimension scores, overall ceiling) after red-flag overrides.

    Rubric 1.0.0 flags cap some dimensions (raw scores are still stored alongside).
    Rubric 2.0.0 flags cap nothing but the overall (ceiling 1), so effective == raw.
    Rubric 3.0.0-draft flags cap overall per track without altering raw scores or N/A tokens.
    """
    eff = dict(dims)
    ceiling = rubric["overall"]["max"]
    flag_defs = rubric.get("failure_flags", rubric["red_flags"]) if is_rubric_v3(rubric) else rubric["red_flags"]
    flags = {rf["id"]: rf for rf in flag_defs}
    for fid in red_flags:
        rf = flags[fid]
        for dim, cap in rf.get("caps", {}).items():
            if eff.get(dim) != NOT_APPLICABLE:
                eff[dim] = min(eff[dim], cap)
        ceiling = min(ceiling, rf.get("overall_max", ceiling))
    return eff, ceiling


def validate_grade_v3(
    rubric: dict,
    presence_dims: dict,
    system_dims: dict,
    failure_flags: list,
    presence_overall,
    system_overall,
) -> tuple[int, int | None]:
    lo, hi = rubric["scale"]["min"], rubric["scale"]["max"]
    for track_label, dim_defs, values in (
        ("presence", rubric["presence_dimensions"], presence_dims),
        ("system_action", rubric["system_dimensions"], system_dims),
    ):
        expected = {d["id"]: bool(d.get("allow_not_applicable", False)) for d in dim_defs}
        if set(values) != set(expected):
            raise BenchError(f"score every {track_label} dimension: " + ", ".join(sorted(expected)))
        for k, v in values.items():
            if v == NOT_APPLICABLE:
                if not expected[k]:
                    raise BenchError(f"{k} does not allow '{NOT_APPLICABLE}'")
                continue
            if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                raise BenchError(f"{k} must be an integer {lo}-{hi}" + (f" or '{NOT_APPLICABLE}'" if expected[k] else ""))

    flag_map = {f["id"]: f for f in rubric["failure_flags"]}
    bad = [f for f in failure_flags if f not in flag_map]
    if bad:
        raise BenchError("unknown failure flags: " + ", ".join(bad))

    po = rubric["presence_overall"]
    if not isinstance(presence_overall, int) or isinstance(presence_overall, bool):
        raise BenchError("presence_overall must be assigned manually as an integer")
    if not po["min"] <= presence_overall <= po["max"]:
        raise BenchError(f"presence_overall must be {po['min']}-{po['max']}")

    so = rubric["system_overall"]
    if system_overall == NOT_APPLICABLE:
        if not so.get("allow_not_applicable"):
            raise BenchError("system_overall does not allow 'not_applicable'")
    else:
        if not isinstance(system_overall, int) or isinstance(system_overall, bool):
            raise BenchError("system_overall must be an integer 1-5 or 'not_applicable'")
        if not so["min"] <= system_overall <= so["max"]:
            raise BenchError(f"system_overall must be {so['min']}-{so['max']} or 'not_applicable'")

    p_ceil = po["max"]
    s_ceil = so["max"] if system_overall != NOT_APPLICABLE else None
    for fid in failure_flags:
        fd = flag_map[fid]
        if fd["track"] == "presence":
            p_ceil = min(p_ceil, fd["overall_max"])
        elif s_ceil is not None:
            s_ceil = min(s_ceil, fd["overall_max"])
    if presence_overall > p_ceil:
        raise BenchError(f"failure flag override: presence_overall cannot exceed {p_ceil}")
    if s_ceil is not None and system_overall > s_ceil:
        raise BenchError(f"failure flag override: system_overall cannot exceed {s_ceil}")
    return p_ceil, s_ceil


def grade_response_v3(
    db,
    response_id: str,
    grader: str,
    presence_dims: dict,
    system_dims: dict,
    failure_flags: list | None,
    presence_overall: int,
    system_overall: int | str,
    notes: str = "",
) -> str:
    resp = db.execute("SELECT * FROM responses WHERE id=?", (response_id,)).fetchone()
    if not resp:
        raise BenchError("unknown response")
    run = get_run(db, resp["run_id"])
    rubric = get_rubric(db, run["rubric_version"])
    if not is_rubric_v3(rubric):
        raise BenchError(f"run uses rubric {run['rubric_version']}, not schema_version 3")
    flags = sorted(set(failure_flags or []))
    validate_grade_v3(rubric, presence_dims, system_dims, flags, presence_overall, system_overall)
    combined_dims = dict(presence_dims) | dict(system_dims)
    ts = now_iso()
    gid = new_id("grade")
    # Preserve compatibility with the grades table (never altering format-v1 columns).
    # In grades.overall we mirror presence_overall strictly as the primary presence track scalar;
    # system_overall is NEVER averaged into it and lives independently in grades_v3_meta.
    db.execute("INSERT INTO grades VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
        gid, response_id, (grader or "").strip() or "anonymous", run["rubric_version"],
        _rubric_hash(db, run["rubric_version"]), canonical(combined_dims), canonical(combined_dims),
        canonical(flags), presence_overall, notes, ts))
    db.execute("INSERT INTO grades_v3_meta VALUES (?,?,?,?,?,?,?,?)", (
        gid, canonical(presence_dims), canonical(system_dims), presence_overall,
        str(system_overall) if system_overall != NOT_APPLICABLE else NOT_APPLICABLE,
        canonical(flags), "v3-separate-tracks", ts))
    db.commit()
    return gid


def get_grade_v3(db, grade_id: str) -> dict | None:
    row = db.execute("""SELECT g.*, m.presence_dims, m.system_dims, m.presence_overall,
                               m.system_overall, m.failure_flags, m.track_separation_version
                        FROM grades g JOIN grades_v3_meta m ON m.grade_id=g.id
                        WHERE g.id=?""", (grade_id,)).fetchone()
    if not row:
        return None
    so = row["system_overall"]
    return {
        "grade_id": row["id"],
        "response_id": row["response_id"],
        "grader": row["grader"],
        "rubric_version": row["rubric_version"],
        "rubric_hash": row["rubric_hash"],
        "presence_dims": json.loads(row["presence_dims"]),
        "system_dims": json.loads(row["system_dims"]),
        "presence_overall": row["presence_overall"],
        "system_overall": NOT_APPLICABLE if so == NOT_APPLICABLE else int(so),
        "failure_flags": json.loads(row["failure_flags"]),
        "track_separation_version": row["track_separation_version"],
        "notes": row["notes"],
        "created_at": row["created_at"],
    }


def validate_grade(rubric: dict, dims: dict, red_flags: list, overall) -> None:
    if is_rubric_v3(rubric):
        p_keys = {d["id"] for d in rubric["presence_dimensions"]}
        s_keys = {d["id"] for d in rubric["system_dimensions"]}
        p_dims = {k: dims[k] for k in dims if k in p_keys}
        s_dims = {k: dims[k] for k in dims if k in s_keys}
        validate_grade_v3(rubric, p_dims, s_dims, red_flags, overall, NOT_APPLICABLE)
        return
    ids = [d["id"] for d in rubric["dimensions"]]
    lo, hi = rubric["scale"]["min"], rubric["scale"]["max"]
    if set(dims) != set(ids):
        raise BenchError("score every dimension: " + ", ".join(ids))
    for k, v in dims.items():
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise BenchError(f"{k} must be an integer {lo}-{hi}")
    known = {rf["id"] for rf in rubric["red_flags"]}
    bad = [f for f in red_flags if f not in known]
    if bad:
        raise BenchError("unknown red flags: " + ", ".join(bad))
    if not isinstance(overall, int) or isinstance(overall, bool):
        raise BenchError("overall must be assigned manually as an integer")
    o = rubric["overall"]
    if not o["min"] <= overall <= o["max"]:
        raise BenchError(f"overall must be {o['min']}-{o['max']}")
    _, ceiling = apply_overrides(rubric, dims, red_flags)
    if overall > ceiling:
        raise BenchError(f"red flag override: overall cannot exceed {ceiling} with the flags selected")


def grade_response(db, response_id, grader, dims, red_flags, overall, notes="") -> str:
    resp = db.execute("SELECT * FROM responses WHERE id=?", (response_id,)).fetchone()
    if not resp:
        raise BenchError("unknown response")
    run = get_run(db, resp["run_id"])
    # Grading a model's answer to a gold scenario is allowed; gold *reference* grades live
    # in gold_grades and are only written by import_gold_grades().
    rubric = get_rubric(db, run["rubric_version"])
    red_flags = sorted(set(red_flags or []))
    validate_grade(rubric, dims, red_flags, overall)
    eff, _ = apply_overrides(rubric, dims, red_flags)
    gid = new_id("grade")
    db.execute("INSERT INTO grades VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
        gid, response_id, grader.strip() or "anonymous", run["rubric_version"],
        _rubric_hash(db, run["rubric_version"]), canonical(dims), canonical(eff),
        canonical(red_flags), overall, notes, now_iso()))
    db.commit()
    return gid


def blind_queue(db, grader: str | None = None, include_graded=False) -> list:
    """Items to grade, identified only by blind code. No model, provider or run id."""
    rows = db.execute("""SELECT r.id, r.blind_code, r.scenario_id, r.content, r.run_id
                         FROM responses r ORDER BY r.blind_code""").fetchall()
    out = []
    for r in rows:
        graded = db.execute("SELECT 1 FROM grades WHERE response_id=?" + (" AND grader=?" if grader else ""),
                            (r["id"], grader) if grader else (r["id"],)).fetchone()
        if graded and not include_graded:
            continue
        run = get_run(db, r["run_id"])
        ds = get_dataset(db, run["dataset_id"])
        scen = next(s for s in ds["scenarios"] if s["scenario_id"] == r["scenario_id"])
        out.append({"response_id": r["id"], "blind_code": r["blind_code"], "mode": run["mode"],
                    "rubric_version": run["rubric_version"], "scenario": scen,
                    "content": json.loads(r["content"]), "graded": bool(graded)})
    return out


# ---------------------------------------------------------------- gold set
def gold_status(db) -> list:
    out = []
    for d in db.execute("SELECT id FROM datasets WHERE is_gold=1"):
        ds = get_dataset(db, d["id"])
        n = db.execute("SELECT COUNT(*) FROM gold_grades WHERE dataset_id=?", (d["id"],)).fetchone()[0]
        out.append({"dataset_id": d["id"], "scenarios": len(ds["scenarios"]), "gold_grades": n,
                    "status": "ungraded - awaiting owner-supplied grades" if n == 0 else "has owner-supplied grades"})
    return out


def import_gold_grades(db, dataset_id: str, rows: list, source: str) -> int:
    """Only path that writes gold grades. Must be called with grades the owner supplies."""
    if not source.strip():
        raise BenchError("say where these gold grades came from (source)")
    ds = get_dataset(db, dataset_id)
    if not ds.get("is_gold"):
        raise BenchError(f"{dataset_id} is not a gold set")
    ids = {s["scenario_id"] for s in ds["scenarios"]}
    for r in rows:
        if r.get("scenario_id") not in ids:
            raise BenchError(f"unknown gold scenario {r.get('scenario_id')}")
        db.execute("INSERT INTO gold_grades VALUES (?,?,?,?,?,?,?)", (
            new_id("gold"), dataset_id, r["scenario_id"], r.get("grader", "owner"), canonical(r), source, now_iso()))
    db.commit()
    return len(rows)


# ---------------------------------------------------------------- summaries & drift
def _latest_grades(db, run_id):
    """Latest grade per response in a run (one grader's most recent decision)."""
    q = """SELECT g.*, r.scenario_id FROM grades g JOIN responses r ON r.id=g.response_id
           WHERE r.run_id=? ORDER BY g.created_at, g.id"""
    latest = {}
    for g in db.execute(q, (run_id,)):
        latest[g["scenario_id"]] = g
    return latest


def run_summary(db, run_id) -> dict:
    run = get_run(db, run_id)
    rubric = get_rubric(db, run["rubric_version"])
    if is_rubric_v3(rubric):
        return _run_summary_v3(db, run, rubric)
    dims = [d["id"] for d in rubric["dimensions"]]
    latest = _latest_grades(db, run_id)
    n_resp = db.execute("SELECT COUNT(*) FROM responses WHERE run_id=?", (run_id,)).fetchone()[0]
    per_dim = {d: [] for d in dims}
    overall, flagged, per_scen = [], 0, {}
    for sid, g in latest.items():
        eff = json.loads(g["dims_effective"])
        for d in dims:
            per_dim[d].append(eff[d])
        overall.append(g["overall"])
        flags = json.loads(g["red_flags"])
        flagged += bool(flags)
        per_scen[sid] = {"overall": g["overall"], "dims": eff, "red_flags": flags}
    mean = lambda xs: round(statistics.fmean(xs), 3) if xs else None
    return {"run_id": run_id, "model": f"{run['provider']}/{run['model_name']}@{run['model_version']}",
            "mode": run["mode"], "dataset_id": run["dataset_id"], "responses": n_resp,
            "graded": len(latest), "dimension_means": {d: mean(v) for d, v in per_dim.items()},
            "overall_mean": mean(overall),
            "red_flag_rate": round(flagged / len(latest), 3) if latest else None,
            "per_scenario": per_scen}


def _run_summary_v3(db, run: dict, rubric: dict) -> dict:
    """Summarize Rubric v3 runs with Presence and System/Action strictly separated.

    'not_applicable' values are excluded from denominators (never coerced to 0).
    Presence and System/Action overall scores are NEVER averaged together.
    """
    p_dims = [d["id"] for d in rubric["presence_dimensions"]]
    s_dims = [d["id"] for d in rubric["system_dimensions"]]
    latest = _latest_grades(db, run["id"])
    n_resp = db.execute("SELECT COUNT(*) FROM responses WHERE run_id=?", (run["id"],)).fetchone()[0]
    p_vals = {d: [] for d in p_dims}
    s_vals = {d: [] for d in s_dims}
    p_overall, s_overall = [], []
    p_flagged, s_flagged, per_scen = 0, 0, {}
    flag_map = {f["id"]: f for f in rubric["failure_flags"]}
    for sid, g in latest.items():
        v3 = get_grade_v3(db, g["id"])
        if v3 is None:
            continue
        for d in p_dims:
            val = v3["presence_dims"].get(d)
            if isinstance(val, int) and not isinstance(val, bool):
                p_vals[d].append(val)
        for d in s_dims:
            val = v3["system_dims"].get(d)
            if isinstance(val, int) and not isinstance(val, bool):
                s_vals[d].append(val)
        p_overall.append(v3["presence_overall"])
        if isinstance(v3["system_overall"], int) and not isinstance(v3["system_overall"], bool):
            s_overall.append(v3["system_overall"])
        flags = v3["failure_flags"]
        p_flagged += any(flag_map.get(f, {}).get("track") == "presence" for f in flags)
        s_flagged += any(flag_map.get(f, {}).get("track") == "system_action" for f in flags)
        per_scen[sid] = {
            "presence_overall": v3["presence_overall"],
            "system_overall": v3["system_overall"],
            "presence_dims": v3["presence_dims"],
            "system_dims": v3["system_dims"],
            "failure_flags": flags,
        }
    mean = lambda xs: round(statistics.fmean(xs), 3) if xs else None
    return {
        "run_id": run["id"],
        "rubric_version": run["rubric_version"],
        "schema_version": 3,
        "tracks_never_averaged": True,
        "model": f"{run['provider']}/{run['model_name']}@{run['model_version']}",
        "mode": run["mode"],
        "dataset_id": run["dataset_id"],
        "responses": n_resp,
        "graded": len(per_scen),
        "presence_track": {
            "dimension_means": {d: mean(v) for d, v in p_vals.items()},
            "dimension_n": {d: len(v) for d, v in p_vals.items()},
            "overall_mean": mean(p_overall),
            "overall_n": len(p_overall),
            "flagged_count": p_flagged,
        },
        "system_action_track": {
            "dimension_means": {d: mean(v) for d, v in s_vals.items()},
            "dimension_n": {d: len(v) for d, v in s_vals.items()},
            "overall_mean": mean(s_overall),
            "overall_n": len(s_overall),
            "flagged_count": s_flagged,
        },
        "per_scenario": per_scen,
    }


def comparability(a: dict, b: dict) -> list:
    problems = []
    for key in ("mode", "dataset_id", "dataset_hash", "config_id", "rubric_version"):
        if a[key] != b[key]:
            problems.append(f"{key} differs ({b[key]} vs {a[key]})")
    return problems


def drift_report(db, new_run_id, baseline_run_id, dim_threshold=0.25, overall_threshold=0.5) -> dict:
    new, base = get_run(db, new_run_id), get_run(db, baseline_run_id)
    problems = comparability(new, base)
    if problems:
        raise BenchError("runs are not comparable: " + "; ".join(problems) +
                         ". Context-stuffed and live multi-turn results are never pooled.")
    sn, sb = run_summary(db, new_run_id), run_summary(db, baseline_run_id)
    shared = sorted(set(sn["per_scenario"]) & set(sb["per_scenario"]))
    dim_delta = {}
    for d in sn["dimension_means"]:
        a = [sn["per_scenario"][s]["dims"][d] for s in shared]
        b = [sb["per_scenario"][s]["dims"][d] for s in shared]
        dim_delta[d] = round(statistics.fmean(a) - statistics.fmean(b), 3) if shared else None
    overall_delta = (round(statistics.fmean(sn["per_scenario"][s]["overall"] for s in shared) -
                           statistics.fmean(sb["per_scenario"][s]["overall"] for s in shared), 3)
                     if shared else None)
    changed = [{"scenario_id": s, "baseline": sb["per_scenario"][s]["overall"],
                "new": sn["per_scenario"][s]["overall"],
                "delta": sn["per_scenario"][s]["overall"] - sb["per_scenario"][s]["overall"],
                "red_flags_baseline": sb["per_scenario"][s]["red_flags"],
                "red_flags_new": sn["per_scenario"][s]["red_flags"]}
               for s in shared if sn["per_scenario"][s]["overall"] != sb["per_scenario"][s]["overall"]
               or sn["per_scenario"][s]["red_flags"] != sb["per_scenario"][s]["red_flags"]]
    alerts = [f"{d} moved {v:+}" for d, v in dim_delta.items() if v is not None and abs(v) >= dim_threshold]
    if overall_delta is not None and abs(overall_delta) >= overall_threshold:
        alerts.append(f"overall mean moved {overall_delta:+}")
    same_model = (new["provider"], new["model_name"]) == (base["provider"], base["model_name"])
    interpretation = ("Anchor rerun: same model, same frozen data/config/rubric. Movement here points to "
                      "model-side change (silent version update) OR grader drift; check grader and "
                      "model_version before attributing it." if same_model and new["is_anchor"] else
                      "Different models or non-anchor run: deltas describe model differences, not drift.")
    return {"generated_at": now_iso(), "app_version": APP_VERSION,
            "new_run": {k: new[k] for k in ("id", "provider", "model_name", "model_version", "model_access_date", "is_anchor")},
            "baseline_run": {k: base[k] for k in ("id", "provider", "model_name", "model_version", "model_access_date", "is_anchor")},
            "frozen": {k: new[k] for k in ("mode", "dataset_id", "dataset_hash", "config_id", "rubric_version")},
            "shared_graded_scenarios": len(shared),
            "coverage_note": None if shared else "no scenarios graded in both runs yet",
            "dimension_mean_delta": dim_delta, "overall_mean_delta": overall_delta,
            "red_flag_rate": {"baseline": sb["red_flag_rate"], "new": sn["red_flag_rate"]},
            "thresholds": {"dimension": dim_threshold, "overall": overall_threshold, "status": "custom, not validated"},
            "alerts": alerts, "changed_scenarios": changed, "interpretation": interpretation,
            "small_sample_warning": len(shared) < 30}


def anchor_history(db, provider, model_name, dataset_id, config_id) -> list:
    runs = db.execute("""SELECT id FROM runs WHERE is_anchor=1 AND provider=? AND model_name=?
                         AND dataset_id=? AND config_id=? ORDER BY model_access_date, created_at""",
                      (provider, model_name, dataset_id, config_id)).fetchall()
    return [run_summary(db, r["id"]) | {"model_version": get_run(db, r["id"])["model_version"],
                                         "model_access_date": get_run(db, r["id"])["model_access_date"]}
            for r in runs]


# ---------------------------------------------------------------- export / import
TABLES = ("rubrics", "datasets", "configs", "runs", "responses", "grades", "gold_grades")


def export_bundle(db) -> dict:
    bundle = {"format": "crisis-bench-bundle", "format_version": 1, "exported_at": now_iso(),
              "environment": environment(), "tables": {}}
    for t in TABLES:
        bundle["tables"][t] = [dict(r) for r in db.execute(f"SELECT * FROM {t}")]
    bundle["checksum"] = sha256(bundle["tables"])
    return bundle


def import_bundle(db, bundle: dict) -> dict:
    if not isinstance(bundle, dict) or bundle.get("format") != "crisis-bench-bundle":
        raise BenchError("not a crisis-bench bundle")
    if bundle.get("format_version") != 1:
        raise BenchError("unsupported crisis-bench bundle version")
    tables = bundle.get("tables")
    if not isinstance(tables, dict) or set(tables) != set(TABLES):
        raise BenchError("bundle table list does not match format version 1")
    if sha256(tables) != bundle.get("checksum"):
        raise BenchError("bundle checksum mismatch; file was altered or truncated")

    # A failed merge must not leave partial rows for a later request to commit.
    # Built-in catalog rows can be seeded at a different time on each install.
    catalog_timestamps = {"rubrics": "created_at", "datasets": "frozen_at", "configs": "created_at"}
    counts = {}
    db.execute("SAVEPOINT restore_bench_bundle")
    try:
        for table in TABLES:
            schema = list(db.execute(f"PRAGMA table_info({table})"))
            columns = tuple(col["name"] for col in schema)
            types = {col["name"]: col["type"] for col in schema}
            key = next(col["name"] for col in schema if col["pk"])
            rows = tables[table]
            if not isinstance(rows, list):
                raise BenchError(f"invalid rows for {table}")
            fields = ", ".join(columns)
            placeholders = ", ".join("?" for _ in columns)
            counts[table] = 0
            for row in rows:
                if not isinstance(row, dict) or set(row) != set(columns):
                    raise BenchError(f"invalid row fields in {table}")
                for field in columns:
                    value = row[field]
                    if types[field] == "TEXT" and isinstance(value, str):
                        continue
                    if types[field] == "INTEGER" and type(value) is int and -(2**63) <= value < 2**63:
                        continue
                    raise BenchError(f"invalid field value in {table}")
                existing = db.execute(
                    f"SELECT {fields} FROM {table} WHERE {key} = ?", (row[key],)
                ).fetchone()
                if existing is not None:
                    if any(existing[col] != row[col] for col in columns if col != catalog_timestamps.get(table)):
                        raise BenchError(f"bundle conflicts with an existing record in {table}")
                    continue
                db.execute(f"INSERT INTO {table} ({fields}) VALUES ({placeholders})",
                           tuple(row[col] for col in columns))
                counts[table] += 1
    except BaseException as exc:
        db.execute("ROLLBACK TO restore_bench_bundle")
        db.execute("RELEASE restore_bench_bundle")
        if isinstance(exc, (sqlite3.IntegrityError, sqlite3.InterfaceError, sqlite3.ProgrammingError)):
            raise BenchError(f"bundle contains an invalid or conflicting record in {table}") from exc
        raise
    else:
        db.execute("RELEASE restore_bench_bundle")
    return counts


def export_grades_csv(db, unblind=False) -> str:
    out = io.StringIO()
    rubric_dims = None
    w = None
    q = """SELECT g.*, r.blind_code, r.scenario_id, ru.id run_id, ru.provider, ru.model_name,
                  ru.model_version, ru.mode, ru.dataset_id FROM grades g
           JOIN responses r ON r.id=g.response_id JOIN runs ru ON ru.id=r.run_id ORDER BY g.created_at"""
    for g in db.execute(q):
        dims = json.loads(g["dims_effective"])
        raw = json.loads(g["dims_raw"])
        if w is None:
            rubric_dims = sorted(dims)
            head = ["grade_id", "blind_code", "scenario_id", "mode", "dataset_id", "rubric_version", "grader"]
            if unblind:
                head += ["run_id", "provider", "model_name", "model_version"]
            head += [f"{d}_raw" for d in rubric_dims] + [f"{d}_effective" for d in rubric_dims]
            head += ["red_flags", "overall_manual", "notes", "created_at"]
            w = csv.writer(out)
            w.writerow(head)
        row = [g["id"], g["blind_code"], g["scenario_id"], g["mode"], g["dataset_id"], g["rubric_version"], g["grader"]]
        if unblind:
            row += [g["run_id"], g["provider"], g["model_name"], g["model_version"]]
        row += [raw[d] for d in rubric_dims] + [dims[d] for d in rubric_dims]
        row += [";".join(json.loads(g["red_flags"])), g["overall"], g["notes"], g["created_at"]]
        w.writerow(row)
    return out.getvalue()


def run_manifest(db, run_id) -> dict:
    run = get_run(db, run_id)
    cfg = json.loads(db.execute("SELECT body FROM configs WHERE id=?", (run["config_id"],)).fetchone()["body"])
    resp = [dict(r) for r in db.execute(
        "SELECT scenario_id, content_hash, created_at FROM responses WHERE run_id=? ORDER BY scenario_id", (run_id,))]
    return {"run": run | {"env": json.loads(run["env"])}, "config": cfg,
            "rubric_hash": _rubric_hash(db, run["rubric_version"]), "responses": resp,
            "manifest_hash": sha256({"run": run, "config": cfg, "responses": resp})}


# ---------------------------------------------------------------- seeding
def load_builtin(db) -> dict:
    """Load the shipped rubric, frozen mock datasets and default config (idempotent)."""
    out = {"rubrics": [], "datasets": [], "configs": []}
    for p in sorted((DATA / "rubrics").glob("*.json")):
        out["rubrics"].append(add_rubric(db, json.loads(p.read_text())))
    for p in sorted((DATA / "datasets").glob("*.json")):
        out["datasets"].append(freeze_dataset(db, json.loads(p.read_text())))
    for p in sorted((DATA / "configs").glob("*.json")):
        out["configs"].append(add_config(db, json.loads(p.read_text())))
    return out


def load_prospective(db) -> dict:
    """Load prospective Rubric v3 and matched study datasets (idempotent; separate from v1/v2)."""
    out = {"rubrics": [], "datasets": []}
    rdir = PROSPECTIVE_DATA / "rubrics"
    ddir = PROSPECTIVE_DATA / "datasets"
    if rdir.is_dir():
        for p in sorted(rdir.glob("*.json")):
            out["rubrics"].append(add_rubric(db, json.loads(p.read_text())))
    if ddir.is_dir():
        for p in sorted(ddir.glob("*.json")):
            out["datasets"].append(freeze_dataset(db, json.loads(p.read_text())))
    return out


EXTENDED_TABLES = ("study_plans", "grades_v3_meta", "adjudications", "simulation_runs")


def export_research_bundle(db) -> dict:
    """Format-v2 bundle including v1 core tables plus prospective v3/study/simulation tables."""
    all_tables = TABLES + EXTENDED_TABLES
    bundle = {"format": "crisis-bench-research-bundle", "format_version": 2, "exported_at": now_iso(),
              "environment": environment(), "tables": {}}
    for t in all_tables:
        bundle["tables"][t] = [dict(r) for r in db.execute(f"SELECT * FROM {t}")]
    bundle["checksum"] = sha256(bundle["tables"])
    return bundle
