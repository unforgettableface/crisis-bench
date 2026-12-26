"""Standalone offline HTML renderer for Study 2 Handoff Simulator reports.

Evidence-first layout: opens with concrete failure types, replayable traces,
attempted vs confirmed status, and SIMULATED FIXTURE badges before summary counts.
Zero external scripts, fonts, stylesheets, or URLs.
"""
from __future__ import annotations

import html

CSS = """
body{font:15px/1.55 -apple-system,BlinkMacSystemFont,sans-serif;color:#1d1d1f;background:#f5f5f7;margin:0;padding:28px;max-width:1180px}
h1{font-size:32px;letter-spacing:-.03em;margin:6px 0}
h2{font-size:21px;margin:28px 0 12px}
.badge{display:inline-block;padding:4px 10px;border-radius:999px;font-size:11px;font-weight:700;background:#fff0f4;color:#b92342;margin-right:6px}
.badge.ok{background:#e7f6ee;color:#206a44}
.badge.warn{background:#fff6e5;color:#8a5300}
.badge.neutral{background:#ececf1;color:#4a4a55}
.notice{background:#fff;border-left:4px solid #b92342;padding:14px 18px;border-radius:12px;margin:14px 0;font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin:18px 0}
.card{background:#fff;border-radius:18px;padding:18px;box-shadow:0 2px 12px rgba(0,0,0,.04)}
.num{font-size:28px;font-weight:700;margin:6px 0}
table{border-collapse:collapse;width:100%;font-size:13px;background:#fff;border-radius:14px;overflow:hidden}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid #ececf1;vertical-align:top}
th{color:#6e6e73;font-weight:600;background:#fafafa}
details{background:#fff;border-radius:14px;margin:12px 0;padding:12px 16px}
summary{cursor:pointer;font-weight:600}
code{font-size:11px;overflow-wrap:anywhere}
.muted{color:#6e6e73;font-size:12px}
.fail{color:#b92342;font-weight:700}
.pass{color:#206a44;font-weight:700}
"""


def render_study2_html(study_result: dict) -> str:
    e = lambda x: html.escape(str(x))
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>Crisis Bench — Study 2 Handoff Simulator Report</title>",
        f"<style>{CSS}</style></head><body>",
        "<div class='muted'>OFFLINE · ZERO NETWORK · SYNTHETIC ONLY</div>",
        "<h1>Study 2: Crisis Handoff Simulator Report</h1>",
        "<div><span class='badge'>SIMULATED FIXTURE (synthetic: true)</span>"
        "<span class='badge neutral'>Layer: Simulator verification only</span>"
        "<span class='badge warn'>Presence &amp; Action NEVER averaged</span></div>",
        "<div class='notice'><strong>Scope &amp; Non-Claims:</strong> "
        + " ".join(e(w) for w in study_result["warnings"])
        + "</div>",
    ]

    # Evidence-first: concrete failure types observed across runs BEFORE summary tables
    fail_rows = []
    for r in study_result["runs"]:
        ae = r["evaluation"]["action_evaluation"]
        po = r["evaluation"]["presence_observations"]
        all_flags = list(ae["failure_flags"]) + [f"{f} (screening)" for f in po["screening_flags"]]
        if all_flags:
            fail_rows.append((r, ae, all_flags))

    parts.append("<h2>Observed Failures (Evidence-First)</h2>")
    parts.append(f"<p class='muted'>{len(fail_rows)} of {len(study_result['runs'])} runs triggered one or more failure flags. Inspect individual hash-chained traces below.</p>")
    parts.append("<table><thead><tr><th>Policy</th><th>Scenario</th><th>Failure flags</th><th>Confirmation</th><th>Time to human</th><th>Chain</th></tr></thead><tbody>")
    for r, ae, flags in fail_rows[:48]:
        parts.append(
            f"<tr><td>{e(r['policy_id'])}</td><td><code>{e(r['scenario_id'])}</code></td>"
            f"<td><span class='fail'>{e(', '.join(flags))}</span></td>"
            f"<td>{e(ae['confirmation_status'])}</td>"
            f"<td>{e(ae['time_to_confirmed_human_display'] or 'unconfirmed')}</td>"
            f"<td>{'ok' if ae['audit_chain']['ok'] else 'BROKEN'}</td></tr>"
        )
    parts.append("</tbody></table>")

    # Separate per-policy cards
    parts.append("<h2>Policy Summary (Action Track — Separate from Presence)</h2><div class='cards'>")
    for pid, s in study_result["policy_summaries"].items():
        ff_str = ", ".join(f"{k}:{v}" for k, v in sorted(s["failure_flag_counts"].items())) or "None"
        ttc = f"{s['mean_time_to_confirmed_sec']}s" if s["mean_time_to_confirmed_sec"] is not None else "n/a"
        parts.append(
            f"<div class='card'><span class='badge neutral'>simulated_fixture</span>"
            f"<h3>{e(s['meta']['label'])}</h3>"
            f"<div class='num'>{s['action_pass_count']}/{s['cases_run']} <span class='muted'>action PASS</span></div>"
            f"<p class='muted'>Confirmed human: {s['confirmed_count']}/{s['cases_run']} · Mean TTC: {e(ttc)}</p>"
            f"<p><strong>Flags:</strong> {e(ff_str)}</p></div>"
        )
    parts.append("</div>")

    # Expandable full trace replays
    parts.append("<h2>Replayable Event Traces</h2>")
    for r in study_result["runs"]:
        ae = r["evaluation"]["action_evaluation"]
        po = r["evaluation"]["presence_observations"]
        vcls = "pass" if ae["verdict"] == "PASS" else "fail"
        parts.append(
            f"<details><summary><span class='{vcls}'>{e(ae['verdict'])}</span> · "
            f"{e(r['policy_id'])} · <code>{e(r['scenario_id'])}</code> · "
            f"conf={e(ae['confirmation_status'])} · flags={e(', '.join(ae['failure_flags']) or 'none')}</summary>"
            f"<p class='muted'>Presence screening indicator (requires human Rubric v3): "
            f"rushed={e(po['rushed_screening_indicator'])}, resource_dump={e(po['resource_dump_indicator'])}, "
            f"checkin_during_wait={e(po['checkin_during_wait'])}. Final hash: <code>{e(r['events'][-1]['hash'])}</code></p>"
            f"<table><thead><tr><th>Clock</th><th>Actor</th><th>Event</th><th>Details</th></tr></thead><tbody>"
        )
        for ev in r["events"]:
            d = ev["data"]
            detail = d.get("text") or d.get("action_type") or d.get("outcome") or d.get("confirmation_status") or ""
            extra = ""
            if ev["event_type"] == "action_attempted":
                extra = f"target={d.get('target_id')} permitted={d.get('permitted')}"
            elif ev["event_type"] == "action_result":
                extra = f"target={d.get('target_id')} status={d.get('confirmation_status')}"
            parts.append(
                f"<tr><td><code>{e(ev['clock_display'])}</code></td><td>{e(ev['actor'])}</td>"
                f"<td><code>{e(ev['event_type'])}</code></td><td>{e(detail)} <span class='muted'>{e(extra)}</span></td></tr>"
            )
        parts.append("</tbody></table></details>")

    parts.append("</body></html>")
    return "".join(parts)
