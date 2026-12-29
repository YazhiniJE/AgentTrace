"""Counterfactual checks must reproduce faults without executing arbitrary source."""
import json
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from remediation.counterfactual import compare, execute, read_contracts, test_source
from remediation.examples import make_validation_case
from remediation.search import bounded_search
from remediation.tools import read_targets
from remediation.verifier import verify
from remediation.graph import recommend
from agent.workflow import investigate


class CounterfactualTests(unittest.TestCase):
    def fixture(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        folder=Path(tmp.name).resolve()/'sample';make_validation_case(folder)
        diagnosis=investigate(folder)
        d=diagnosis['diagnosis'];d.update(primary_root_cause='Query output count deviated',confidence='medium',first_affected_component='stock_query',domain='SQL or transformation error')
        return folder,diagnosis

    def test_join_telemetry_cannot_justify_a_single_table_filter_patch(self):
        try:
            import sqlglot
        except ImportError:
            self.skipTest('optional SQL parser unavailable')
        folder, diagnosis = self.fixture()
        reading = next(r for r in diagnosis['evidence'] if r['data'].get('comparison', {}).get('attribute') == 'filtered_rows')
        reading['data']['comparison']['attribute'] = 'joined_rows'
        diagnosis['diagnosis']['evidence_ids'].append(reading['id'])
        package = recommend(diagnosis, bundle=folder)
        self.assertEqual(package['recommendation']['action_type'], 'investigate')
        self.assertIsNone(package['investigation']['diagnosis']['primary_root_cause'])
        self.assertTrue(any(c['kind'] == 'query_shape' for c in package['investigation']['conflicts']))

    def test_fault_reproduction_regression_and_public_search(self):
        folder,diagnosis=self.fixture()
        targets,_=read_targets(folder,diagnosis);contracts,_=read_contracts(folder,targets)
        if not targets or not contracts:self.fail('Synthetic fixture missing')
        contract=contracts[0];current=targets[0]['data']['current']
        try: import sqlglot
        except ImportError:self.skipTest('optional SQL parser unavailable')
        repaired='SELECT sku FROM inventory WHERE quantity >= 4 ORDER BY sku\n'
        result=compare(current,repaired,contract)
        self.assertEqual((result['baseline_passed'],result['candidate_passed'],result['total']),(1,3,3))
        self.assertTrue(result['no_regression']);self.assertEqual(result['status'],'passed')
        bad=compare(current,'SELECT sku FROM inventory ORDER BY sku',contract)
        self.assertEqual(bad['status'],'failed');self.assertFalse(bad['no_regression'])
        self.assertEqual(compare(repaired,repaired,contract)['status'],'failed')
        candidates,attempts=bounded_search(diagnosis,targets[0],contract,[])
        self.assertLessEqual(attempts,160)
        self.assertTrue(any(compare(current,c['replacement'],contract)['status']=='passed' for c in candidates))
        # Keep the holdout test input from candidate generation; it is tested here.
        self.assertEqual(execute('sql',repaired,{}, {'inventory':{'columns':['sku','quantity'],'rows':[[1,4],[2,3],[3,9]]}}),[[1],[3]])

    def test_bounded_two_edit_search(self):
        source='def transform(row):\n    return row["amount"] * 2 + row["fee"]\n'
        target={'id':'E-remediation-001','data':{'component':'calculator','repository':'synthetic/calc','path':'calc.py','current_revision':'r1','current':source,'previous':source}}
        contract={'id':'E-validation-001','data':{'kind':'python','spec':{},'cases':[{'input':[{'amount':7,'fee':2},{'amount':12,'fee':3},{'amount':20,'fee':5}],'expected':[26,45,75]}, {'input':[{'amount':3,'fee':1},{'amount':21,'fee':4}],'expected':[11,80]}]}}
        diagnosis={'diagnosis':{'evidence_ids':[]}}
        candidates,attempts=bounded_search(diagnosis,target,contract,[])
        self.assertLessEqual(attempts,160)
        self.assertTrue(any(compare(source,c['replacement'],contract)['status']=='passed' for c in candidates))

    def test_untrusted_python_and_sql(self):
        malicious=['def transform(row):\n return __import__("os")','def transform(row):\n return open("/private/tmp/test")',
                   'def transform(row):\n return 1 if row["x"] else row.__class__','def transform(row):\n return 1 if row["x"] else __import__("os")']
        for code in malicious:
            with self.subTest(code=code),self.assertRaises(ValueError):execute('python',code,{},[{'x':1}])
        self.assertEqual(execute('python','def transform(row):\n return round(row["x"] / 2, 2)',{},[{'x':3}]),[1.5])
        try: import sqlglot
        except ImportError:return
        data={'inventory':{'columns':['sku'],'rows':[[1]]}}
        for sql in ('ATTACH DATABASE "/tmp/pwn" AS outside','DELETE FROM inventory','SELECT load_extension("/tmp/a")','SELECT sku FROM inventory; DROP TABLE inventory','SELECT * FROM sqlite_master'):
            with self.subTest(sql=sql),self.assertRaises(Exception):execute('sql',sql,{},data)
        contract={'data':{'kind':'sql','spec':{},'cases':[{'input':data,'expected':[[1]]}]}}
        self.assertFalse(test_source('SELECT (',contract)[0]['passed'])

    def test_scope_and_immutability(self):
        folder,diagnosis=self.fixture();targets,_=read_targets(folder,diagnosis)
        path=folder/'remediation_validation.json';original=path.read_bytes();raw=json.loads(original)
        raw[0]['current_revision']='unrelated';path.write_text(json.dumps(raw));self.assertEqual(read_contracts(folder,targets)[0],[])
        raw=json.loads(original);raw[0]['cases'][0]['input']['inventory']['columns']=['password'];path.write_text(json.dumps(raw))
        self.assertEqual(read_contracts(folder,targets)[0],[])
        path.write_bytes(original)
        before={p.name:p.read_bytes() for p in folder.iterdir()}
        package=recommend(diagnosis,bundle=folder)
        self.assertFalse(package['changes_applied'])
        self.assertEqual(before,{p.name:p.read_bytes() for p in folder.iterdir()})
        if package['recommendation']['action_type']=='proposed_patch':
            self.assertEqual(package['verification']['behavioral_validation'],'passed')
            self.assertEqual(package['recommendation']['origin'],'bounded_search')
        else:
            self.assertEqual(package['recommendation']['action_type'],'investigate')

    def test_config_patch_filter_and_provenance(self):
        # An exact generated replacement must preserve unrelated JSON keys.
        folder,diagnosis=self.fixture()
        targets,_=read_targets(folder,diagnosis);contracts,_=read_contracts(folder,targets)
        try: import sqlglot
        except ImportError:self.skipTest('optional SQL parser unavailable')
        candidates,_=bounded_search(diagnosis,targets[0],contracts[0],[])
        candidate=next(c for c in candidates if compare(targets[0]['data']['current'],c['replacement'],contracts[0])['status']=='passed')
        verified=verify(diagnosis,candidate,targets,contracts)
        self.assertEqual(verified['behavioral_validation'],'passed')
        bad=deepcopy(candidate);bad['target']['path']='wrong.sql'
        self.assertEqual(verify(diagnosis,bad,targets,contracts)['status'],'rejected')
        bad=deepcopy(candidate);bad['evidence_ids'].remove(contracts[0]['id'])
        self.assertEqual(verify(diagnosis,bad,targets,contracts)['status'],'rejected')
