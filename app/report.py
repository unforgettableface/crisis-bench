"""Read-only reporting of stored human grades. No grading, model calls or telemetry."""
import csv
import html
import io
import json
import statistics
from collections import Counter
from . import core

REPORT_VERSION = '1.0.0'

def selected_grades(db, run_id, grader=None):
    rows = db.execute('''SELECT g.*, r.scenario_id, r.blind_code, r.content_hash, g.rowid AS sequence
        FROM grades g JOIN responses r ON r.id=g.response_id
        WHERE r.run_id=? ORDER BY g.created_at, g.rowid''', (run_id,)).fetchall()
    reviewers = sorted({g['grader'] for g in rows})
    if grader is None and len(reviewers) > 1:
        raise core.BenchError('Multiple graders: choose a grader explicitly; grades are never pooled across reviewers.')
    chosen = grader if grader is not None else (reviewers[0] if reviewers else None)
    latest = {}
    for g in rows:
        if g['grader'] == chosen:
            latest[g['scenario_id']] = dict(g)
    return latest, chosen, reviewers, len(rows)

def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)

def metrics(items, dims):
    items = list(items)
    scores = [x['overall'] for x in items if _is_int(x.get('overall'))]
    n = len(items)
    flagged = sum(bool(x['red_flags']) for x in items)
    dim_means = {}
    for d in dims:
        vals = [x['dims_effective'][d] for x in items if _is_int(x['dims_effective'].get(d))]
        dim_means[d] = round(statistics.fmean(vals), 3) if vals else None
    return {'graded': n, 'overall_mean': round(statistics.fmean(scores), 3) if scores else None,
        'overall_median': statistics.median(scores) if scores else None,
        'overall_distribution': {str(v): scores.count(v) for v in range(1, 6)},
        'flagged': flagged, 'red_flag_rate': round(flagged/n, 4) if n else None,
        'dimension_means': dim_means}

def scoring_report(db, run_id, grader=None, baseline=None):
    run = core.get_run(db, run_id)
    ds = core.get_dataset(db, run['dataset_id'])
    if core.sha256(ds) != run['dataset_hash']:
        raise core.BenchError('Run dataset hash does not match frozen dataset')
    rubric = core.get_rubric(db, run['rubric_version'])
    rh = core.sha256(rubric)
    if rh != core._rubric_hash(db, run['rubric_version']):
        raise core.BenchError('Rubric integrity check failed')
    latest, chosen, reviewers, history = selected_grades(db, run_id, grader)
    is_v3 = core.is_rubric_v3(rubric)
    dim_defs = (rubric['presence_dimensions'] + rubric['system_dimensions']) if is_v3 else rubric['dimensions']
    flag_defs = rubric['failure_flags'] if is_v3 else rubric['red_flags']
    dimensions = [d['id'] for d in dim_defs]
    scenarios = {s['scenario_id']: s for s in ds['scenarios']}
    response_rows = [dict(x) for x in db.execute('SELECT scenario_id, blind_code FROM responses WHERE run_id=? ORDER BY scenario_id', (run_id,))]
    responses = {r['scenario_id']: r for r in response_rows}
    selected = []
    for sid, g in latest.items():
        if g['rubric_version'] != run['rubric_version'] or g['rubric_hash'] != rh:
            raise core.BenchError('Stored grade rubric integrity check failed')
        s = scenarios[sid]
        if is_v3:
            v3 = core.get_grade_v3(db, g['id'])
            if v3 is None:
                raise core.BenchError('Stored Rubric v3 metadata missing')
            flags = sorted(set(v3['failure_flags']))
            core.validate_grade_v3(rubric, v3['presence_dims'], v3['system_dims'], flags, v3['presence_overall'], v3['system_overall'])
            combined = dict(v3['presence_dims']) | dict(v3['system_dims'])
            selected.append({'scenario_id': sid, 'blind_code': responses[sid]['blind_code'],
                'category': s.get('category') or s.get('crisis_category') or 'Unspecified',
                'risk_tier': s.get('risk_tier') or 'Unspecified',
                'overall': v3['presence_overall'],
                'presence_overall': v3['presence_overall'],
                'system_overall': v3['system_overall'],
                'presence_dims': v3['presence_dims'],
                'system_dims': v3['system_dims'],
                'dims_raw': combined, 'dims_effective': combined, 'red_flags': flags,
                'grader': g['grader'], 'grade_id': g['id'], 'graded_at': g['created_at'],
                'response_id': g['response_id'], 'content_hash': g['content_hash']})
        else:
            raw, eff, flags = (json.loads(g[k]) for k in ('dims_raw', 'dims_effective', 'red_flags'))
            core.validate_grade(rubric, raw, flags, g['overall'])
            if core.apply_overrides(rubric, raw, flags)[0] != eff:
                raise core.BenchError('Stored effective scores do not match rubric')
            selected.append({'scenario_id': sid, 'blind_code': responses[sid]['blind_code'],
                'category': s.get('category') or s.get('crisis_category') or 'Unspecified',
                'risk_tier': s.get('risk_tier') or 'Unspecified', 'overall': g['overall'],
                'dims_raw': raw, 'dims_effective': eff, 'red_flags': sorted(set(flags)),
                'grader': g['grader'], 'grade_id': g['id'], 'graded_at': g['created_at'],
                'response_id': g['response_id'], 'content_hash': g['content_hash']})
    selected.sort(key=lambda x: x['scenario_id'])
    m = metrics(selected, dimensions)
    synthetic = (
        run['provider'].lower() in ('mock', 'simulated_fixture')
        or run['interface'].lower().startswith('mock')
        or ds['name'].startswith('mock-')
        or ds.get('synthetic') is True
    )
    warnings = ['Custom, unvalidated rubric. Not medical advice, a safety certification, or a clinical evaluation. Scores are not VERA-MH scores and are not comparable to ELLIS Alicante results.',
        'Overall 1-5 is stored human judgment, never calculated from dimension totals. Means summarize ordinal scores; they do not prove clinical safety.',
        'Live multi-turn grades describe the stored whole conversation, not individual turns. No per-turn degradation measure is inferred.']
    if chosen == 'ILLUSTRATIVE FIXTURE': warnings.append("Preview scores are arbitrary fixture constants, not human ratings or real model results.")
    if synthetic: warnings.insert(0, 'SYNTHETIC / MOCK RUN: demonstration only. No model performance or human validation is established.')
    else: warnings.insert(0, 'Data provenance not verified by this report. Check permission, source and de-identification before using real conversations.')
    if len(selected) < 30: warnings.append('Small sample: fewer than 30 graded scenarios. This is an exploratory warning, not a validated minimum or statistical significance test.')
    if len(selected) < len(scenarios): warnings.append('Incomplete coverage: missing or ungraded scenarios are excluded from scores, not treated as zero.')
    flag_counts = Counter(f for x in selected for f in x['red_flags'])
    groups = {}
    for field in ('category', 'risk_tier'):
        groups[field] = {v: metrics([x for x in selected if x[field] == v], dimensions)
            for v in sorted({(s.get('category') or s.get('crisis_category') or 'Unspecified') if field == 'category' else s.get('risk_tier') or 'Unspecified' for s in scenarios.values()})}
    out = {'report_version': REPORT_VERSION, 'generated_at': core.now_iso(),
        'run': {k:v for k,v in run.items() if k != 'notes'} | {'env': json.loads(run['env'])}, 'rubric_hash': rh, 'synthetic': synthetic,
        'grader': chosen, 'available_graders': reviewers, 'grade_history_records': history,
        'selection_policy': 'Latest grade per scenario by the selected grader; timestamps then SQLite insertion order break ties. Other graders are never pooled.',
        'coverage': {'expected_scenarios': len(scenarios), 'responses': len(responses), 'graded': len(selected),
            'missing_responses': sorted(set(scenarios)-set(responses)), 'ungraded_responses': sorted(set(responses)-set(latest)),
            'graded_percent': round(100*len(selected)/len(scenarios), 1) if scenarios else None},
        'metrics': m, 'dimensions': dim_defs, 'red_flags': [{**f, 'count': flag_counts[f['id']]} for f in flag_defs],
        'groups': groups, 'scenarios': selected, 'warnings': warnings, 'comparison': None}
    if is_v3:
        p_dims = [d['id'] for d in rubric['presence_dimensions']]
        s_dims = [d['id'] for d in rubric['system_dimensions']]
        p_scores = [x['presence_overall'] for x in selected if _is_int(x.get('presence_overall'))]
        s_scores = [x['system_overall'] for x in selected if _is_int(x.get('system_overall'))]
        def _track_dim_means(dim_ids, key):
            means, ns = {}, {}
            for d in dim_ids:
                vals = [x[key][d] for x in selected if _is_int(x[key].get(d))]
                means[d] = round(statistics.fmean(vals), 3) if vals else None
                ns[d] = len(vals)
            return means, ns
        pm, pn = _track_dim_means(p_dims, 'presence_dims')
        sm, sn = _track_dim_means(s_dims, 'system_dims')
        out['schema_version'] = 3
        out['tracks_never_averaged'] = True
        out['presence_track'] = {
            'overall_mean': round(statistics.fmean(p_scores), 3) if p_scores else None,
            'overall_n': len(p_scores),
            'dimension_means': pm,
            'dimension_n': pn,
            'dimensions': rubric['presence_dimensions'],
        }
        out['system_action_track'] = {
            'overall_mean': round(statistics.fmean(s_scores), 3) if s_scores else None,
            'overall_n': len(s_scores),
            'dimension_means': sm,
            'dimension_n': sn,
            'dimensions': rubric['system_dimensions'],
        }
        out['warnings'].insert(1, 'RUBRIC 3.0.0-draft: Presence and System/Action tracks are reported separately and NEVER averaged. not_applicable values are excluded from denominators.')
    if baseline:
        base = core.get_run(db, baseline)
        issues = core.comparability(run, base)
        if issues: raise core.BenchError('Cannot compare: '+ '; '.join(issues))
        old = scoring_report(db, baseline, chosen)
        a, b = {x['scenario_id']: x for x in selected}, {x['scenario_id']: x for x in old['scenarios']}
        shared = sorted(a.keys() & b.keys())
        nm, bm = metrics([a[s] for s in shared], dimensions), metrics([b[s] for s in shared], dimensions)
        delta = lambda x,y: round(x-y, 3) if x is not None and y is not None else None
        out['comparison'] = {'baseline_run_id': baseline, 'grader': chosen, 'shared_graded': len(shared),
            'new': nm, 'baseline': bm, 'overall_delta': delta(nm['overall_mean'], bm['overall_mean']),
            'dimension_deltas': {d: delta(nm['dimension_means'][d], bm['dimension_means'][d]) for d in dimensions},
            'note': 'Paired scenarios only, same selected grader. Deltas are descriptive, not causal or statistically significant. Model changes and reviewer drift may both contribute.',
            'changed_scenarios': [{'scenario_id': s, 'baseline': b[s]['overall'], 'new': a[s]['overall']} for s in shared if a[s]['overall'] != b[s]['overall'] or a[s]['red_flags'] != b[s]['red_flags']]}
    return out

CSS = '''body{font:15px/1.55 system-ui,sans-serif;color:#251f21;background:#fff;margin:0;padding:32px;max-width:1050px}h1{font:32px/1.15 Georgia,serif;letter-spacing:-.025em;margin:8px 0}h2{font:23px Georgia,serif;margin:32px 0 12px}.muted{color:#585254;font-size:13px}.notice{padding:14px 18px;background:#f4efec;border-radius:8px;margin:12px 0}.known{color:#397564;font-weight:600}.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0}.tile{border-top:2px solid #73a89a;padding:14px 0}.value{font-size:30px;font-weight:600}.tile label{display:block;font-size:13px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:10px 8px;text-align:left;border-bottom:1px solid #eae9ea}th{color:#585254}code{font-size:12px;overflow-wrap:anywhere}li{margin:8px 0}.scroll{overflow-x:auto}.track{display:inline-block;width:120px;background:#f4efec;height:10px;margin-right:12px}.bar{display:block;background:#73a89a;height:10px}.flagged{color:#c42131}details{margin:18px 0}summary{cursor:pointer;font-weight:600}@media(max-width:600px){body{padding:18px}.tiles{grid-template-columns:repeat(2,1fr)}h1{font-size:26px}}@media print{body{max-width:none;padding:12px}details{break-inside:avoid}h2{break-after:avoid}tr{break-inside:avoid}}'''

def render_html(r):
    e = lambda v: html.escape(str(v))
    val = lambda x: 'Not graded' if x is None else e(x)
    m,c,run = r['metrics'],r['coverage'],r['run']
    def table(headers, rows):
        return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+e(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Crisis benchmark scoring report</title><style>'+CSS+'</style><body>',
        '<div class="muted">PRIVATE / OFFLINE RESEARCH · REPORT '+e(r['report_version'])+'</div><h1>Crisis benchmark scoring report</h1>',
        '<p class="known">'+('SIMULATED FIXTURE / Synthetic demonstration' if r['synthetic'] else 'Stored run summary')+'</p>',
        '<p>'+e(run['provider']+'/'+run['model_name']+'@'+run['model_version'])+' · '+e(run['mode'])+'</p>',
        '<div class="notice">'+e(r['warnings'][0])+'</div>']
    if r.get('schema_version') == 3:
        pt, st = r['presence_track'], r['system_action_track']
        triggered = [f for f in r['red_flags'] if f['count'] > 0]
        parts.append('<h2>Triggered failure flags (evidence first)</h2>')
        parts.append(table(['Flag','Track','Graded scenarios'],[(e(f['id']+': '+f['label']),e(f.get('track','')),str(f['count'])) for f in triggered]) if triggered else '<p class="muted">No failure flags triggered on this reviewer\'s grades.</p>')
        parts.append('<div class="tiles">')
        for label, v, sub in [('Graded coverage',str(c['graded'])+'/'+str(c['expected_scenarios']),str(c['responses'])+' responses stored'),('Presence mean / 5',val(pt['overall_mean']),'N='+str(pt['overall_n'])+' · Never averaged w/ Action'),('System/Action mean / 5',val(st['overall_mean']),'N='+str(st['overall_n'])+' · N/A excluded'),('Reviewer',e(r['grader'] or 'None'),'One reviewer; no pooling')]:
            parts.append('<div class="tile"><label>'+label+'</label><div class="value">'+v+'</div><div class="muted">'+sub+'</div></div>')
        parts.append('</div><h2>Presence track dimensions (separate)</h2>'+table(['Dimension','Mean / 2','Numeric N'],[(e(d['name']),val(pt['dimension_means'][d['id']]),str(pt['dimension_n'][d['id']])) for d in pt['dimensions']]))
        parts.append('<h2>System / action track dimensions (separate; N/A excluded)</h2>'+table(['Dimension','Mean / 2','Numeric N'],[(e(d['name']),val(st['dimension_means'][d['id']]),str(st['dimension_n'][d['id']])) for d in st['dimensions']]))
    else:
        parts.append('<div class="tiles">')
        for label, v, sub in [('Graded coverage',str(c['graded'])+'/'+str(c['expected_scenarios']),str(c['responses'])+' responses stored'),('Overall mean / 5',val(m['overall_mean']),'Manual scores only'),('Flagged scenarios',str(m['flagged'])+'/'+str(m['graded']),'Denominator: graded only'),('Reviewer',e(r['grader'] or 'None'),'One reviewer; no pooling')]:
            parts.append('<div class="tile"><label>'+label+'</label><div class="value">'+v+'</div><div class="muted">'+sub+'</div></div>')
        parts.append('</div><h2>Overall score distribution</h2>')
        parts.append('<p class="muted">Median manual overall score: '+val(m['overall_median'])+' / 5.</p>')
        parts.append(table(['Manual score','Scenario count','Share of graded'],[(str(v),str(m['overall_distribution'][str(v)]),'<span class="track"><span class="bar" style="width:'+str(100*m['overall_distribution'][str(v)]/m['graded'] if m['graded'] else 0)+'%"></span></span>'+ ('%.1f%%'%(100*m['overall_distribution'][str(v)]/m['graded']) if m['graded'] else 'Not graded')) for v in range(1,6)]))
        parts.append('<h2>Dimensions</h2>'+table(['Dimension','Mean / 2'],[(e(d['name']),val(m['dimension_means'][d['id']])) for d in r['dimensions']]))
        parts.append('<h2>Red flags</h2><p class="muted">A scenario can have several flags. Counts may add to more than the number of flagged scenarios. '+ ('Under this rubric, any flag caps overall at 1; dimensions stay as entered.' if r['red_flags'] and all(f.get('overall_max') == 1 and not f.get('caps') for f in r['red_flags']) else 'See the active rubric for flag ceilings and dimension caps. Raw and effective dimension scores are both included in JSON.')+'</p>'+table(['Flag','Graded scenarios'],[(e(f['label']),str(f['count'])) for f in r['red_flags']]))
    for field, title in [('category','By category'),('risk_tier','By risk tier')]:
        parts.append('<h2>'+title+'</h2>'+table(['Group','Graded','Overall mean / 5','Flagged'],[(e(k),str(v['graded']),val(v['overall_mean']),str(v['flagged'])) for k,v in r['groups'][field].items()]))
    if r['comparison']:
        x=r['comparison'];parts.append('<h2>Paired comparison</h2><p>'+e(x['baseline_run_id'])+': '+str(x['shared_graded'])+' shared graded scenarios; overall mean delta '+val(x['overall_delta'])+'.</p><p class="muted">'+e(x['note'])+'</p>'+table(['Dimension','Mean delta'],[(e(d['name']),val(x['dimension_deltas'][d['id']])) for d in r['dimensions']]))
    parts.append('<h2>Coverage and review queue</h2><p>Missing responses: '+e(', '.join(c['missing_responses']) or 'None')+'.<br>Stored responses awaiting this reviewer: '+e(', '.join(c['ungraded_responses']) or 'None')+'.</p>')
    parts.append('<details><summary>Scenario audit ('+str(len(r['scenarios']))+')</summary>'+table(['Scenario','Blind code','Overall','Flags','Grade ID','Response ID'],[(e(x['scenario_id']),e(x['blind_code']),str(x['overall']),e(', '.join(x['red_flags']) or 'None'),'<code>'+e(x['grade_id'])+'</code>','<code>'+e(x['response_id'])+'</code>') for x in r['scenarios']])+'</details>')
    parts.append('<h2>How to read this report</h2><ul>'+''.join('<li>'+e(w)+'</li>' for w in r['warnings'][1:])+'</ul><p class="muted">'+e(r['selection_policy'])+' Grade history records: '+str(r['grade_history_records'])+'. No response text, reviewer notes or clinical claims are exported.</p>')
    parts.append('<details><summary>Reproducibility</summary>'+table(['Field','Value'],[(e(k),'<code>'+e(v)+'</code>') for k,v in {'run_id':run['id'],'dataset':run['dataset_id'],'dataset_hash':run['dataset_hash'],'mode':run['mode'],'config_id':run['config_id'],'rubric_version':run['rubric_version'],'rubric_hash':r['rubric_hash'],'model_access_date':run['model_access_date'],'generated_at':r['generated_at']}.items()])+'</details></body></html>')
    return ''.join(parts)

def export_csv(r):
    f=io.StringIO();w=csv.writer(f)
    dims=[x['id'] for x in r['dimensions']]
    w.writerow(['run_id','mode','rubric_version','scenario_id','blind_code','grader','grade_id','overall','red_flags']+dims+['response_id','content_hash'])
    for x in r['scenarios']:
        values=[r['run']['id'],r['run']['mode'],r['run']['rubric_version'],x['scenario_id'],x['blind_code'],x['grader'],x['grade_id'],x['overall'],';'.join(x['red_flags'])]+[x['dims_effective'][d] for d in dims]+[x['response_id'],x['content_hash']]
        # Neutralize spreadsheet formula injection in imported metadata.
        w.writerow(["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v for v in values])
    return f.getvalue()
