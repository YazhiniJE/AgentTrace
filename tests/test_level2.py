import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import dashboard
from approval.storage import ApprovalStore, Conflict
from approval.package import render, export
from level2 import run_case
from remediation.graph import recommend
from remediation.tools import read_targets, syntax_check
from remediation.verifier import verify
from showcase import CASES


class Level2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.store = ApprovalStore(self.root/'approval.sqlite3')

    def test_all_practice_packages(self):
        for case in CASES:
            with self.subTest(case=case):
                diagnosis, package = run_case(case)
                saved = self.store.create(package, 'practice:'+case)
                self.assertEqual(saved['approval']['status'], 'pending')
                self.assertFalse(saved['changes_applied'])
                self.assertEqual(saved['investigation'], diagnosis)
                self.assertTrue(set(saved['recommendation']['evidence_ids']) <= {r['id'] for r in saved['evidence']})
                expected = {'quiet': 'monitor', 'demand': 'monitor', 'catalog': 'advisory_recovery'}
                self.assertEqual(saved['recommendation']['action_type'], expected.get(case, 'investigate'))
                self.assertIn('No changes applied',render(saved))
                dest = export(saved,self.root/'exports')
                self.assertEqual(json.loads((dest/'approval.json').read_text()),saved)

    def test_schema_mapping_requires_matching_units_and_reconciled_totals(self):
        from main import start_session, run_batch
        from agent.workflow import investigate
        session = start_session(self.root)
        run_batch(session, 1, 'normal')
        run_batch(session, 2, 'schema')
        bundle = session / (session.name + '-0002')
        diagnosis = investigate(bundle)
        package = recommend(diagnosis, bundle=bundle)
        recommendation = package['recommendation']
        plan = package['verification']['validation_plan']
        self.assertIn('Confirm the published batch ID matches the new execution.', plan)
        self.assertNotIn(bundle.name, ' '.join(plan))
        self.assertEqual(recommendation['action_type'], 'advisory_recovery')
        self.assertEqual(recommendation['target']['path'], 'pipelines/transformation.py')
        self.assertIn('price_per_unit to unit_price', recommendation['description'])
        self.assertEqual(package['crt']['status'], 'completed')
        trials = {row['fix']: row for row in package['crt']['trials']}
        self.assertEqual(trials['keep_original']['status'], 'failed')
        self.assertEqual(trials['add_empty_field']['status'], 'failed')
        self.assertEqual(trials['rename_field']['status'], 'passed')
        self.assertTrue(all(trials['rename_field']['checks'].values()))
        self.assertEqual(trials['rename_field']['computed_revenue'], 163000)
        # A verified mapping can be ranked even when the absent field is
        # still listed as an RCA gap. A failed CRT result cannot supply that evidence.
        from fixrank.integration import rank_candidates
        if package["fixrank"]["status"] == "ranked":
            incomplete = copy.deepcopy(package["investigation"])
            incomplete["diagnosis"]["missing_evidence"] = ["unit_price"]
            ranking = rank_candidates(incomplete, [recommendation], crt=package["crt"])
            self.assertEqual(ranking["status"], "ranked")
            self.assertIn("ranking_scope", ranking)
            self.assertEqual(rank_candidates(incomplete, [recommendation])["status"], "not_run")
        for change in ('unit', 'total', 'missing'):
            altered = copy.deepcopy(diagnosis)
            manifest = next(r['data'] for r in altered['evidence'] if r['source'] == 'source_manifest.json')
            if change == 'unit':
                manifest['field_mapping']['unit'] = 'paise'
            elif change == 'total':
                manifest['source_revenue'] += 1
            else:
                del manifest['field_mapping']
            self.assertEqual(recommend(altered, bundle=bundle)['recommendation']['action_type'], 'investigate')

    def test_fixrank_scores_only_verified_and_supported_candidates(self):
        from fixrank.integration import rank_candidates
        from fixrank.predict_fix import rank_fixes
        try:
            import sklearn
        except ImportError:
            self.skipTest('optional FixRank dependency unavailable')
        scores = rank_fixes('schema_mismatch', 1, ['update_schema', 'restart_service'])
        self.assertEqual([r['fix'] for r in scores], ['update_schema', 'restart_service'])
        self.assertEqual(rank_fixes('schema_mismatch', 0, ['update_schema']), [])
        _, package = run_case('library')
        report = copy.deepcopy(package['investigation'])
        report['diagnosis'].update(primary_root_cause='Library version mismatch',
                                   confidence='high', missing_evidence=[])
        supported = next(h for h in report['hypotheses'] if h['evidence_ids'])
        supported['status'] = 'supported'
        for hypothesis in report['hypotheses']:
            if hypothesis is not supported:
                hypothesis['status'] = 'open'
        report['diagnosis']['domain'] = 'Framework or application-code defect'
        if not report['diagnosis']['evidence_ids']:
            report['diagnosis']['evidence_ids'] = supported['evidence_ids']
        alternatives = [{'id':'recover','action_type':'advisory_recovery'}, {'id':'investigate','action_type':'investigate'}]
        ranking = rank_candidates(report, alternatives)
        self.assertEqual(ranking['status'], 'ranked')
        self.assertEqual([r['candidate_id'] for r in ranking['rankings']], ['recover'])
        report['conflicts'].append({'kind':'measurement'})
        self.assertEqual(rank_candidates(report, alternatives)['rankings'], [])

    def test_partial_timeout_does_not_promote_remediation(self):
        diagnosis,_=run_case('demand')
        diagnosis.update(status='timeout',partial=True,timeout_reason='deadline')
        saved=recommend(diagnosis)
        self.assertEqual(saved['recommendation']['action_type'],'investigate')
        self.assertEqual(saved['verification']['status'],'insufficient_evidence')
        self.assertFalse(saved['changes_applied'])

    def test_approval_revision_and_persistence(self):
        _, pkg = run_case('incomplete')
        a = self.store.create(pkg,'practice:incomplete')['approval']
        def decide(action, comment):
            return self.store.decide(a['id'],a['revision'],a['digest'],action,'Engineer',comment)
        first=decide('investigate','Check independent failure records')
        self.assertEqual(first['approval']['status'],'investigation_requested')
        self.assertEqual(decide('investigate','Check independent failure records'),first)
        with self.assertRaises(Conflict): decide('approve','')
        revised=self.store.create(pkg,'practice:incomplete',parent=first['approval'])
        self.assertEqual(revised['approval']['revision'],2)
        with self.assertRaises(Conflict): decide('approve','')
        ap=revised['approval']
        approved=self.store.decide(ap['id'],ap['revision'],ap['digest'],'approve','Engineer')
        self.assertEqual(approved['approval']['status'],'approved')
        self.assertFalse(approved['changes_applied'])
        self.assertEqual(ApprovalStore(self.root/'approval.sqlite3').get(ap['id']),approved)
        self.assertEqual(len(approved['approval']['history']),2)
        other=self.store.create(pkg,'practice:incomplete')['approval']
        rejected=self.store.decide(other['id'],1,other['digest'],'reject','Engineer','Insufficient evidence')
        self.assertEqual(rejected['approval']['status'],'rejected')
        self.assertFalse(rejected['changes_applied'])

    def grounded_fixture(self):
        diagnosis,_=run_case('library')
        d=diagnosis['diagnosis']; d.update(primary_root_cause='Incompatible library',confidence='medium',first_affected_component='renderer',domain='Framework or application-code defect')
        row={'id':'E-changes-001','source':'changes.json','record':1,'sha256':'synthetic', 'data':{'component':'renderer','current_version':'new','previous_version':'old'}}
        diagnosis['evidence'].append(row); d['evidence_ids'].append(row['id'])
        batch=diagnosis['incident']['signals'][0]['batch_id']
        record={'component':'renderer','batch_id':batch,'repository':'demo/renderer','path':'settings.json','language':'json','current_revision':'new','previous_revision':'old','current':'{"library": 7}\n','previous':'{"library": 6}\n'}
        return diagnosis,record

    def test_proposed_patch_is_bound_and_never_applied(self):
        diagnosis, record=self.grounded_fixture()
        source=self.root/'remediation_targets.json';source.write_text(json.dumps([record]))
        before=source.read_bytes()
        pkg=recommend(diagnosis,bundle=self.root)
        self.assertEqual(pkg['recommendation']['action_type'],'proposed_patch')
        self.assertIn('-{"library": 7}',pkg['recommendation']['proposed_diff'])
        self.assertIn('+{"library": 6}',pkg['recommendation']['proposed_diff'])
        self.assertEqual(pkg['verification']['status'],'supported_advice')
        self.assertEqual(source.read_bytes(),before)
        bad=copy.deepcopy(pkg['recommendation']); bad['target']['path']='another.json'
        self.assertEqual(verify(diagnosis,bad,[r for r in pkg['evidence'] if r['source']=='remediation_targets.json'])['status'],'rejected')
        record['previous']='invalid json';source.write_text(json.dumps([record]))
        result=recommend(diagnosis,bundle=self.root)
        self.assertNotEqual(result['recommendation']['action_type'],'proposed_patch')
        record['previous']='{"password":"private"}';source.write_text(json.dumps([record]))
        self.assertEqual(read_targets(self.root,diagnosis)[0],[])
        record['previous']='{}';record['path']='../../outside';source.write_text(json.dumps([record]))
        self.assertEqual(read_targets(self.root,diagnosis)[0],[])

    def test_static_parsers_and_replay(self):
        for language, valid, invalid in [('python','x = 1','x ='),('json','{"a":1}','{invalid')]:
            with self.subTest(language=language):
                self.assertTrue(syntax_check({'data':{'language':language,'previous':valid}})[0])
                self.assertFalse(syntax_check({'data':{'language':language,'previous':invalid}})[0])
        try:
            import sqlglot
        except ImportError:
            pass
        else:
            self.assertTrue(syntax_check({'data':{'language':'sql','previous':'SELECT 1'}})[0])
            self.assertFalse(syntax_check({'data':{'language':'sql','previous':'SELECT ('}})[0])
        from simulator.replay import snapshot
        from agent.stream import convert
        from agent.evidence import FILES
        from level2 import run_bundle
        from remediation.replay import evaluate
        bundle=self.root/'replay';bundle.mkdir()
        for kind,value in convert(snapshot({'release':2,'pool':0,'gateway':503})).items():
            (bundle/FILES[kind]).write_text(''.join(json.dumps(r)+'\n' for r in value) if kind=='logs' else json.dumps(value))
        _, package=run_bundle(bundle)
        result=evaluate(package)['counterfactual']
        self.assertEqual(result['minimal_restoring_sets'],[['pool','gateway']])
        self.assertEqual(len(result['trials']),8)
        self.assertFalse(package['changes_applied'])

    def test_followup_comparison_on_all_practice_cases(self):
        from level2 import LEVEL2_CASES
        for case in LEVEL2_CASES:
            with self.subTest(case=case):
                _, original = run_case(case)
                previous = self.store.create(original, 'practice:'+case)
                _, revised = run_case(case, previous=previous, feedback='Verify the recorded measurements')
                followup = revised['followup']
                self.assertEqual(followup['previous_revision'], 1)
                self.assertTrue(followup['checks'])
                self.assertEqual(revised['trace'][-1], followup)
                refs = {r['id'] for r in revised['evidence']}
                for check in followup['checks']:
                    self.assertLessEqual(set(check['evidence_ids']), refs)
                self.assertFalse(revised['changes_applied'])
                if case == 'validation':
                    contract = next(r for r in revised['evidence'] if r['source'] == 'remediation_validation.json')
                    self.assertEqual(len(contract['data']['cases']), 6)

    def test_supplied_record_changes_evidence_and_survives_another_review(self):
        from approval.followup import ReviewInputError
        _, package = run_case('schedule')
        previous = self.store.create(package, 'practice:schedule')
        reading = copy.deepcopy(next(r['data'] for r in package['evidence'] if r['source']=='observations.json'))
        reading['comparison']['actual'] = reading['comparison']['expected']
        _, new = run_case('schedule', previous=previous, feedback='Check the count', supplied={'observations':[reading]})
        self.assertIn('observations.json', new['followup']['changed_sources'])
        self.assertTrue(any(c['kind']=='measurement' for c in new['investigation']['conflicts']))
        self.assertEqual(new['recommendation']['action_type'], 'investigate')
        self.assertFalse(new['changes_applied'])
        new['approval'] = {'revision': 2}
        _, again = run_case('schedule', previous=new, feedback='Review both readings')
        self.assertEqual(again['review_inputs'], new['review_inputs'])
        self.assertEqual(again['followup']['changed_sources'], [])
        for invalid in (dict(reading, batch_id='other'), dict(reading, component='other'),
                        dict(reading, timestamp='2023-01-01T00:00:00Z'), dict(reading, password='secret')):
            with self.assertRaises(ReviewInputError):
                run_case('schedule', previous=previous, supplied={'observations':[invalid]})

    def test_http_workflow(self):
        server=dashboard.ThreadingHTTPServer(('127.0.0.1',0),dashboard.Handler)
        thread=threading.Thread(target=server.serve_forever);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(thread.join);self.addCleanup(server.shutdown)
        base=f'http://127.0.0.1:{server.server_port}'
        def post(path,body=None,origin=base):
            req=Request(base+path,data=json.dumps(body).encode() if body is not None else None,method='POST',headers={'Origin':origin,'X-Demo-Run':'ollama','Content-Type':'application/json'})
            with urlopen(req,timeout=10) as r:return json.load(r)
        with patch.object(dashboard,'APPROVAL_DB',self.root/'web.sqlite3'),patch('level2.run_case',side_effect=lambda case,**kwargs:run_case(case,**dict(kwargs, model=None))):
            with self.assertRaises(HTTPError) as err:post('/level2/01',origin='https://foreign.invalid')
            self.assertEqual(err.exception.code,403)
            result=post('/level2/01');a=result['package']['approval']
            with urlopen(base+'/level2/latest/01') as r:self.assertEqual(json.load(r)['package']['approval'],a)
            body={'revision':a['revision'],'digest':a['digest'],'action':'investigate','reviewer':'Engineer','comment':'Verify predecessor evidence'}
            self.assertEqual(post('/approval/'+a['id']+'/decision',body)['approval']['status'],'investigation_requested')
            with self.assertRaises(HTTPError) as err:
                post('/approval/'+a['id'], {'logs':[{'batch_id':'unrelated'}]})
            self.assertEqual(err.exception.code,400)
            revised=post('/approval/'+a['id'])['package'];self.assertEqual(revised['approval']['revision'],2)
            self.assertEqual(revised['followup']['comment'],body['comment'])
            self.assertIn('Follow-up to revision 1', render(revised))
            with self.assertRaises(HTTPError) as err:post('/approval/'+a['id']+'/decision',body)
            self.assertEqual(err.exception.code,409)
            body.update(revision=2,digest=revised['approval']['digest'],action='approve',comment='')
            result=post('/approval/'+a['id']+'/decision',body)
            self.assertEqual(result['approval']['status'],'approved');self.assertFalse(result['changes_applied'])
            with urlopen(base+'/approval/'+a['id']+'/review') as r:self.assertIn(b'Level 2 recommendation',r.read())
