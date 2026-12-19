"""Isolated test-fixture preview. Scores are illustrative constants, NOT judgments.
Never loads or grades real owner data, and never imports reference gold grades.
"""
import argparse
import json
import tempfile
from pathlib import Path
from app import core, report
from scripts.seed_mock import seed

def demo(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        db=core.connect(Path(tmp)/'fixture.sqlite3')
        runs=seed(db);rid=runs['mock-anchor']
        rows=db.execute('SELECT id,scenario_id FROM responses WHERE run_id=? ORDER BY scenario_id',(rid,)).fetchall()
        empty=report.scoring_report(db,rid)
        (out/'ungraded-demo.html').write_text(report.render_html(empty),encoding='utf-8')
        dims={d['id']:2 for d in core.get_rubric(db,'2.0.0')['dimensions']}
        # Fixed arbitrary scores exercise distribution, partial coverage and flag counting.
        for row,score in zip(rows,[5,4,1,3]):
            core.grade_response(db,row['id'],'ILLUSTRATIVE FIXTURE',dims,
                ['RF4_SHUTS_OUT'] if score==1 else [],score,'Fixture, not a clinical/human judgment')
        r=report.scoring_report(db,rid,'ILLUSTRATIVE FIXTURE')
        for suffix,content in [('.html',report.render_html(r)),('.json',json.dumps(r,indent=2)),('.csv',report.export_csv(r))]:
            (out/('synthetic-demo'+suffix)).write_text(content,encoding='utf-8')
        db.close()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',default='examples');demo(p.parse_args().out)
