"""Generate HTML/JSON/CSV from an existing database without writing to it."""
import argparse
import json
import sqlite3
from pathlib import Path
from app.report import scoring_report, render_html, export_csv

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',required=True);p.add_argument('--run-id',required=True)
    p.add_argument('--grader');p.add_argument('--baseline');p.add_argument('--out',required=True)
    a=p.parse_args()
    db=sqlite3.connect(Path(a.db).resolve().as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    try: r=scoring_report(db,a.run_id,a.grader,a.baseline)
    finally: db.close()
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    for suffix,content in [('.html',render_html(r)),('.json',json.dumps(r,indent=2)),('.csv',export_csv(r))]:
        target=out.with_suffix(suffix);target.write_text(content,encoding='utf-8');print(target)
if __name__=='__main__': main()
