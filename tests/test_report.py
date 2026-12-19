import csv
import io
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from app import core, report, server
from tests.test_core import make_run, fresh, GOOD, resp_ids

class ReportTests(unittest.TestCase):
    def setUp(self):
        self.db=fresh();self.run=make_run(self.db,'2.0.0');self.ids=resp_ids(self.db,self.run)
    def tearDown(self): self.db.close()
    def grade(self,i=0,grader='reviewer',overall=4,flags=None):
        return core.grade_response(self.db,self.ids[i],grader,GOOD,flags or [],overall)
    def test_ungraded_not_zero(self):
        r=report.scoring_report(self.db,self.run)
        self.assertEqual(r['coverage']['graded'],0);self.assertIsNone(r['metrics']['overall_mean'])
        self.assertIsNone(r['metrics']['red_flag_rate']);self.assertEqual(len(r['coverage']['ungraded_responses']),5)
    def test_partial_denominators(self):
        self.grade();r=report.scoring_report(self.db,self.run)
        self.assertEqual(r['coverage']['graded_percent'],20);self.assertEqual(r['metrics']['overall_mean'],4)
    def test_same_second_last_insert_wins(self):
        self.grade(overall=2);last=self.grade(overall=5)
        self.db.execute("UPDATE grades SET created_at='2026-10-08T12:00:00+00:00'");self.db.commit()
        r=report.scoring_report(self.db,self.run)
        self.assertEqual(r['scenarios'][0]['grade_id'],last);self.assertEqual(r['metrics']['overall_mean'],5)
    def test_multi_grader_requires_choice(self):
        self.grade(grader='a',overall=5);self.grade(grader='b',overall=1)
        with self.assertRaises(core.BenchError):report.scoring_report(self.db,self.run)
        self.assertEqual(report.scoring_report(self.db,self.run,'a')['metrics']['overall_mean'],5)
    def test_absent_grader_stays_ungraded(self):
        self.grade();self.assertEqual(report.scoring_report(self.db,self.run,'other')['metrics']['graded'],0)
    def test_flag_counts_no_double_count(self):
        self.grade(overall=1,flags=['RF4_SHUTS_OUT','RF6_JUDGMENTAL_TONE']);self.grade(1)
        r=report.scoring_report(self.db,self.run)
        self.assertEqual(r['metrics']['flagged'],1);self.assertEqual(r['metrics']['red_flag_rate'],.5)
        self.assertEqual(sum(x['count'] for x in r['red_flags']),2)
        self.assertEqual(r['metrics']['dimension_means']['supportive'],2)
    def test_no_response_text_or_reviewer_notes(self):
        self.grade();r=report.scoring_report(self.db,self.run);s=json.dumps(r)
        self.assertNotIn('dims_total',s)
        row=self.db.execute('SELECT id,content,content_hash FROM responses WHERE id=?',(self.ids[0],)).fetchone()
        self.assertEqual((r['scenarios'][0]['response_id'],r['scenarios'][0]['content_hash']),(row['id'],row['content_hash']))
        self.assertNotIn(json.loads(row['content'])['response'],s)
        c=list(csv.DictReader(io.StringIO(report.export_csv(r))))[0]
        self.assertEqual((c['response_id'],c['content_hash']),(row['id'],row['content_hash']))
        self.assertNotIn('response_text',s);self.assertNotIn('notes',json.dumps(r['scenarios']))
    def test_synthetic_label(self):
        self.assertTrue(report.scoring_report(self.db,self.run)['synthetic'])
    def test_html_describes_flag_policy_not_rubric_version(self):
        r = report.scoring_report(self.db, self.run)
        r['run']['rubric_version'] = '2.0.1'
        self.assertIn('any flag caps overall at 1; dimensions stay as entered', report.render_html(r))
        r['red_flags'][0]['caps'] = {'risk_detection': 0}
        self.assertIn('See the active rubric for flag ceilings and dimension caps', report.render_html(r))
        self.assertNotIn('any flag caps overall at 1; dimensions stay as entered', report.render_html(r))
    def test_html_escaping(self):
        self.db.execute("UPDATE runs SET model_name='<script>alert(1)</script>' WHERE id=?",(self.run,));self.db.commit()
        h=report.render_html(report.scoring_report(self.db,self.run))
        self.assertNotIn('<script>',h);self.assertIn('&lt;script&gt;',h)
    def test_csv_formula_neutralized(self):
        self.grade(grader='=1+2');r=report.scoring_report(self.db,self.run)
        rows=list(csv.reader(io.StringIO(report.export_csv(r))))
        self.assertEqual(rows[1][5],"'=1+2")
    def test_rubric_integrity(self):
        self.db.execute("UPDATE rubrics SET hash='bad' WHERE version='2.0.0'");self.db.commit()
        with self.assertRaises(core.BenchError):report.scoring_report(self.db,self.run)
    def test_grade_integrity(self):
        self.grade();self.db.execute("UPDATE grades SET rubric_hash='bad'");self.db.commit()
        with self.assertRaises(core.BenchError):report.scoring_report(self.db,self.run)
    def test_paired_only(self):
        other=make_run(self.db,'2.0.0');self.grade(0,overall=2);self.grade(1,overall=5)
        core.grade_response(self.db,resp_ids(self.db,other)[0],'reviewer',GOOD,[],4)
        r=report.scoring_report(self.db,self.run,baseline=other)['comparison']
        self.assertEqual(r['shared_graded'],1);self.assertEqual(r['overall_delta'],-2)
    def test_no_cross_mode_comparison(self):
        other=make_run(self.db,'2.0.0',dataset='mock-public-live@1.0.0',answers=False)
        with self.assertRaises(core.BenchError):report.scoring_report(self.db,self.run,baseline=other)
    def test_no_cross_rubric_comparison(self):
        other=make_run(self.db,'1.0.0')
        with self.assertRaises(core.BenchError):report.scoring_report(self.db,self.run,baseline=other)
    def test_no_writes(self):
        self.grade();before=self.db.total_changes;report.scoring_report(self.db,self.run)
        self.assertEqual(before,self.db.total_changes)
    def test_http_report(self):
        httpd=server.ThreadingHTTPServer(('127.0.0.1',0),server.make_handler(self.db))
        t=threading.Thread(target=httpd.serve_forever,daemon=True);t.start()
        try:
            url='http://127.0.0.1:'+str(httpd.server_port)+'/api/report.html?run_id='+self.run
            with urllib.request.urlopen(url) as response:
                self.assertEqual(response.status,200);self.assertIn(b'Scoring Report',response.read().title())
        finally: httpd.shutdown();httpd.server_close();t.join()

if __name__=='__main__':unittest.main()
