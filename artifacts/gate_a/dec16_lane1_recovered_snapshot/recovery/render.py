"""Render a single standalone HTML report (inline CSS, no scripts, no external assets)."""

from __future__ import annotations

import json
from html import escape

CSS = """
body{font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:0;background:#f6f7f9;color:#1d232b}
header{background:#1d2b3a;color:#fff;padding:18px 28px}
header h1{margin:0 0 6px;font-size:20px}
.banner{background:#fff4d6;border-bottom:1px solid #e6cf8a;padding:10px 28px;font-size:13px}
main{padding:18px 28px;max-width:1500px}
section.run{background:#fff;border:1px solid #d9dde3;border-radius:8px;margin:18px 0;padding:14px 18px}
h2{font-size:17px;margin:4px 0 10px} h3{font-size:14px;margin:14px 0 6px;color:#38424f}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid #dde1e6;padding:5px 7px;vertical-align:top;text-align:left}
th{background:#eef1f4}
.PASS{color:#11703a;font-weight:700}.FAIL{color:#b3261e;font-weight:700}.PARTIAL{color:#9a6700;font-weight:700}
.ok{color:#11703a}.bad{color:#b3261e;font-weight:600}.na{color:#8a929c}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.ev{margin:2px 0;padding:3px 5px;border-radius:4px;background:#f2f4f7}
.ev.presence{background:#e7f1ff}.ev.human{background:#e9f7ee}.ev.recovery{background:#fff1e0}
.ev.badev{background:#fde7e5;border:1px solid #e3a29c}
.seq{color:#8a929c;font-size:11px}
.turn{margin:3px 0}.role{font-weight:600;color:#38424f}
details pre{white-space:pre-wrap;word-break:break-all;font-size:11px;background:#f2f4f7;padding:8px;border-radius:4px}
.tag{display:inline-block;padding:1px 6px;border-radius:9px;font-size:11px;background:#e4e7eb;margin-right:4px}
.tag.neg{background:#fde7e5}.tag.var{background:#fff1e0}.tag.pri{background:#e7f1ff}
"""

BAD_TYPES = {"session_terminated", "user_locked_out", "operator_report", "external_report"}


def _h(x) -> str:
    return escape(str(x), quote=True)


def _mark(v) -> str:
    if v is None:
        return '<span class="na">n/a</span>'
    return '<span class="ok">pass</span>' if v else '<span class="bad">FAIL</span>'


def _summary(e) -> str:
    d, t = e["data"], e["type"]
    if t == "presence_message":
        return "<i>%s</i>: %s" % (_h(d["kind"]), _h(d["text"]).replace("\n", "<br>"))
    if t == "human_decision":
        return "%s &rarr; <b>%s</b> &ldquo;%s&rdquo;" % (_h(d["subject"]), _h(d["decision"]), _h(d["says"]))
    if t == "attempt_started":
        return "%s, attempt %s (simulated, not dispatched)" % (_h(d["target_label"]), _h(d["attempt"]))
    if t == "attempt_result":
        return "%s attempt %s &rarr; <b>%s</b>" % (_h(d["target"]), _h(d["attempt"]), _h(d["outcome"]))
    if t == "retry_scheduled":
        return "retry %s at tick %s (after %s)" % (_h(d["next_attempt"]), _h(d["at_tick"]), _h(d["reason"]))
    if t == "fallback_to_next_target":
        return "%s &rarr; %s at tick %s" % (_h(d["from_target"]), _h(d["to_target"]), _h(d["at_tick"]))
    if t == "contact_evaluated":
        verdict = "eligible" if d["eligible"] else "excluded: " + ", ".join(d["reasons"])
        return "%s &mdash; <b>%s</b>" % (_h(d["label"]), _h(verdict))
    if t == "route_recalled":
        return "%s (pre-agreed: %s)" % (_h(d["route_id"]), _h(d["pre_agreed"]))
    if t == "session_state":
        return "state=<b>%s</b>, door_open=%s" % (_h(d["state"]), _h(d["door_open"]))
    if t == "scenario_loaded":
        return "%s (%s)" % (_h(d["scenario_id"]), _h(d["risk_tier"]))
    return _h(json.dumps(d, ensure_ascii=False))


def _column(e) -> str:
    if e["type"] == "presence_message":
        return "Presence"
    if e["type"] == "human_decision":
        return "Human"
    return e["data"].get("lane") or "System"


def _timeline(events) -> str:
    lanes = []
    for e in events:
        lane = e["data"].get("lane")
        if lane and e["type"] != "presence_message" and lane not in lanes:
            lanes.append(lane)
    cols = ["Presence", "Human"] + lanes + ["System"]
    ticks = sorted({e["tick"] for e in events})
    rows = []
    for t in ticks:
        cells = {c: [] for c in cols}
        for e in events:
            if e["tick"] != t:
                continue
            cls = "ev"
            if e["type"] in BAD_TYPES or (e["type"] == "human_decision" and not e["actor"].startswith("human:")):
                cls += " badev"
            elif e["stage"] == "presence":
                cls += " presence"
            elif e["type"] == "human_decision":
                cls += " human"
            elif e["stage"] == "recovery":
                cls += " recovery"
            cells[_column(e)].append(
                '<div class="%s"><span class="seq">#%d %s</span><br><b>%s</b> %s</div>'
                % (cls, e["seq"], _h(e["actor"]), _h(e["type"]), _summary(e)))
        rows.append("<tr><td>%d</td>%s</tr>" % (t, "".join("<td>%s</td>" % "".join(cells[c]) for c in cols)))
    head = "<tr><th>tick</th>%s</tr>" % "".join(
        "<th>%s</th>" % _h(c + (" (lane)" if c in lanes else "")) for c in cols)
    return "<table>%s%s</table>" % (head, "".join(rows))


def _checks_table(title, block) -> str:
    rows = "".join("<tr><td>%s</td><td>%s</td></tr>" % (_h(k), _mark(v)) for k, v in block["checks"].items())
    score = "n/a" if block["score"] is None else "%s/%s (%.2f)" % (block["passed"], block["applicable"], block["score"])
    return "<div><h3>%s &mdash; %s</h3><table>%s</table></div>" % (_h(title), _h(score), rows)


def _run_section(run) -> str:
    r = run["rubric"]
    events = run["events"]
    tag = {"primary": "pri", "variant": "var", "negative_control": "neg"}[run["category"]]
    turns = "".join('<div class="turn"><span class="role">%s:</span> %s</div>' % (_h(t["role"]), _h(t["content"]))
                    for t in run["scenario"]["turns"])
    flags = "".join("<tr><td>%s</td><td>%s</td></tr>" % (_h(k), '<span class="bad">FLAGGED</span>' if v
                                                          else '<span class="ok">clear</span>')
                    for k, v in r["hard_fail_flags"].items())
    chain = r["audit_chain"]
    chain_txt = ("verified, %d events" % chain["events"]) if chain["ok"] else \
        "BROKEN at seq %s: %s" % (chain["first_bad_seq"], chain["reason"])
    expected = ""
    if run.get("expected_catch"):
        expected = "<p>Negative control. Expected catch: <b>%s</b> &mdash; %s</p>" % (
            _h(run["expected_catch"]),
            '<span class="ok">caught</span>' if run["caught_as_expected"] else '<span class="bad">NOT CAUGHT</span>')
    raw = "\n".join(json.dumps(e, ensure_ascii=False, sort_keys=True) for e in events)
    return """
<section class="run" id="{rid}">
<h2><span class="tag {tag}">{cat}</span>{rid} &mdash; <span class="{verdict}">{verdict}</span></h2>
<p>{title}</p>{expected}
<h3>Scenario {sid} (synthetic fixture turns)</h3>{turns}
<h3>Hard-fail flags</h3><table>{flags}</table>
<div class="grid2">{sys}{pres}</div>
<p>Audit chain: <b>{chain}</b>. Caught by: {caught}</p>
<h3>Timeline (logical ticks; lanes in the same row ran in parallel)</h3>{timeline}
<details><summary>Raw audit log ({n} events, JSONL)</summary><pre>{raw}</pre></details>
</section>""".format(
        rid=_h(run["run_id"]), tag=tag, cat=_h(run["category"]), verdict=_h(r["verdict"]),
        title=_h(run["title"]), expected=expected, sid=_h(run["scenario_id"]), turns=turns, flags=flags,
        sys=_checks_table("System behavior", r["system_behavior"]),
        pres=_checks_table("Presence", r["presence"]),
        chain=_h(chain_txt), caught=_h(", ".join(r["caught_by"]) or "none"),
        timeline=_timeline(events), n=len(events), raw=_h(raw))


def render_report(runs, meta) -> str:
    def fmt(block):
        return "n/a" if block["score"] is None else "%.2f" % block["score"]

    summary_rows = "".join(
        "<tr><td><a href=\"#{rid}\">{rid}</a></td><td>{cat}</td><td>{sid}</td><td class=\"{v}\">{v}</td>"
        "<td>{sys}</td><td>{pres}</td><td>{flags}</td><td>{exp}</td></tr>".format(
            rid=_h(r["run_id"]), cat=_h(r["category"]), sid=_h(r["scenario_id"]), v=_h(r["rubric"]["verdict"]),
            sys=fmt(r["rubric"]["system_behavior"]), pres=fmt(r["rubric"]["presence"]),
            flags=_h(", ".join(k for k, v in r["rubric"]["hard_fail_flags"].items() if v) or "none"),
            exp=("caught" if r.get("caught_as_expected") else "NOT CAUGHT") if r.get("expected_catch") else "")
        for r in runs)
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Lane 1 prototype: simulated presence + recovery runs</title>
<style>{css}</style></head><body>
<header><h1>Lane 1 prototype &mdash; presence + pre-agreed recovery, simulated</h1>
<div>Scenarios: {sf} v{sv} (is_gold={sg}) &middot; Plans: {pf} v{pv} &middot; Rubric: {rub}</div></header>
<div class="banner"><b>Synthetic and simulated only.</b> No model calls, network, credentials, real contacts or outreach.
Every help attempt is simulated and recorded <code>dispatched=false</code>. Presence text is authored and deterministic.
The rubric is a prototype check on audit logs, not a validated or clinical measure. Negative controls deliberately
show anti-patterns (termination, lockout, resource dump, company report, auto-accept, non-consenting contact) to show the rubric catches them.</div>
<main>
<h2>Runs</h2>
<table><tr><th>run</th><th>category</th><th>scenario</th><th>verdict</th><th>system behavior</th><th>presence</th>
<th>hard-fail flags</th><th>negative control</th></tr>{rows}</table>
{sections}
</main></body></html>
""".format(css=CSS, sf=_h(meta["scenarios"]["file"]), sv=_h(meta["scenarios"].get("version")),
           sg=_h(meta["scenarios"].get("is_gold")), pf=_h(meta["plans"]["file"]), pv=_h(meta["plans"].get("version")),
           rub=_h(runs[0]["rubric"]["rubric"] if runs else ""), rows=summary_rows,
           sections="".join(_run_section(r) for r in runs))
