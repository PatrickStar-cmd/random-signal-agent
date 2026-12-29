"""Integrated catalog, experiment state, guidance and portable lab records."""
from collections import Counter
from copy import deepcopy
from csv import DictReader
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import capstone as cp, communication_graph_v0411 as graph, knowledge
from src.communication_studio import validate_document
from src.workbench import ExperimentStore


class CapstoneTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.library = knowledge.Library(ExperimentStore(Path(root.name)), None, None, None)
        self.doc = self.call('mission', mission='02', action='start')['document']
        self.project = dict(id='buoy', title='浮标链路', mission='', mode='guided', step=2,
                            document=self.doc, scenario='normal', goal='比较两个方案的 BER',
                            steps=cp.DEFAULT_STEPS, notes=['预测', '设计', '对照', '改进', '结论'],
                            completed=[0, 1], evidence=[], checkpoints=[])

    def call(self, op, session='a', **data):
        return cp.handle(self.library, session, op, data)

    def record(self, kind):
        result = self.call('mission', action=kind, document=self.doc)
        rows = self.project['evidence']
        row = dict(id=str(len(rows)), kind=kind, document=deepcopy(self.doc), scenario='normal',
                   title=kind, details=result, metrics=result['metrics'], summary=result['summary'])
        rows.append(row)
        return row

    def test_catalog_routes(self):
        catalog = self.call('catalog')
        rows = catalog['resources']
        self.assertEqual(len(rows), 219)
        self.assertEqual(len({(r['type'], r['key']) for r in rows}), len(rows))
        self.assertEqual(Counter(r['type'] for r in rows),
                         dict(mission=6, course=12, lesson=12, training=12, study=12, preset=122, board=43))
        self.assertEqual({r['stage'] for r in rows}, set(range(1, 8)))
        self.assertEqual({m['rig'] for m in catalog['missions']}, set(catalog['rigs']))
        self.assertTrue(all(set(r['nodes']) <= catalog['nodes'].keys() for r in rows))
        self.assertTrue(any('mod_qpsk' in r['search'] and 'QPSK' in r['search'] for r in rows))

    def test_custom_measurement_and_acceptance_rule(self):
        rule = dict(metric='ber', op='<=', value=.01)
        reading = self.call('mission', action='measure', document=self.doc, rule=rule)
        self.assertEqual(reading['metrics']['ber'], 29 / 512)
        self.assertFalse(reading['passed'])
        rule['value'] = reading['metrics']['ber']
        replay = self.call('mission', action='measure', document=self.doc, rule=rule)
        self.assertTrue(replay['passed'])
        self.assertEqual(reading['input_hash'], replay['input_hash'])
        with self.assertRaisesRegex(ValueError, 'missing_metric'):
            self.call('mission', action='measure', document=self.doc, rule=dict(rule, metric='missing_metric'))

    def test_custom_graph_verification_preserves_original(self):
        assertion = dict(id='quality', kind='assertion', metric='merged.ber', operator='<', value=0)
        doc = validate_document(dict(document_schema=2, graph=graph.demo(), tools=[assertion]))
        before = deepcopy(doc)
        result = self.call('mission', action='verify', document=doc)
        rows = result['trials']
        self.assertEqual(doc, before)
        self.assertEqual(len({t['seed'] for t in rows} | {doc['program']['seed']}), 4)
        self.assertEqual(len({t['input_hash'] for t in rows}), 3)
        self.assertFalse(result['passed'])
        self.assertTrue(all(t['checks'][0]['label'] == 'quality' and not t['passed'] for t in rows))
        self.assertAlmostEqual(result['metrics']['ber'], sum(t['metrics']['ber'] for t in rows) / 3)

    def test_coach_levels_and_assignment_override(self):
        row = self.record('measure')
        self.project.update(mission='02', baseline=row['id'])
        for mode, limit in [('guided', 4), ('independent', 3), ('design', 2), ('exam', 0)]:
            result = self.call('coach', project=dict(self.project, mode=mode), level=4)
            self.assertEqual(result['limit'], limit)
            if limit:
                self.assertEqual(result['level'], limit)
                self.assertIn('ber', result['question'])
                self.assertTrue(result['nodes'] and result['resources'])
            else:
                self.assertFalse(result['question'] or result['nodes'] or result['resources'])
        self.project['assignment'] = dict(mode='exam', hints=1)
        self.assertEqual(self.call('coach', project=self.project, level=4)['level'], 1)

    def test_evidence_revision_and_checklist(self):
        first = self.record('measure')
        self.project['baseline'] = first['id']
        self.doc['program']['blocks'][3]['params']['esn0_db'] = 6
        second = self.record('measure')
        verified = self.record('verify')
        self.doc['name'] = '更名后的实验'
        self.assertEqual([cp.state_of(self.project, r) for r in [first, second, verified]],
                         ['历史对照基线', '当前结果', '独立复验结果'])
        checks = self.call('check', project=self.project)['checks']
        self.assertEqual(len(checks), 9)
        self.assertEqual([c['label'] for c in checks if not c['passed']], ['图表和图注'])
        self.project['scenario'] = 'stress'
        self.assertEqual(cp.state_of(self.project, verified), '待复测')
        self.project['scenario'] = 'normal'
        self.doc['program']['seed'] += 1
        self.assertEqual(cp.state_of(self.project, second), '待复测')
        self.assertIn('重测', ''.join(self.call('coach', project=self.project)['diagnostics']))

    def test_report_and_portable_measurements(self):
        row = self.record('verify')
        row['note'] = '三组独立输入'
        archive, mime = self.call('export', project=self.project, format='zip')
        self.assertEqual(mime, 'application/zip')
        with ZipFile(BytesIO(archive)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(json.loads(z.read('scratch/document.json')), self.doc)
            self.assertEqual(json.loads(z.read('evidence/001/observation.json')), row['details'])
            self.assertIn(row['note'], z.read('report.md').decode())
            self.assertTrue(z.read('report.pdf').startswith(b'%PDF'))
            table = DictReader(StringIO(z.read('measurements.csv').decode('utf-8-sig')))
            self.assertEqual({int(r['seed']): float(r['value']) for r in table if r['metric'] == 'ber'},
                             {t['seed']: t['metrics']['ber'] for t in row['details']['trials']})
        header = self.call('import', data=archive)
        self.assertNotEqual(header['id'], self.project['id'])
        self.assertEqual(self.call('get', id=header['id'])['evidence'], [row])

    def test_session_isolation_and_overwrite(self):
        self.call('save', project=self.project)
        self.assertEqual(self.call('list', session='b')['items'], [])
        with self.assertRaises(KeyError):
            self.call('get', session='b', id='buoy')
        self.call('save', session='b', project=dict(self.project, title='另一课堂'))
        self.record('measure')
        header = self.call('save', project=self.project)
        self.assertEqual(header['count'], 1)
        self.assertEqual(self.call('list')['items'], [header])
        self.assertEqual(self.call('get', id='buoy'), self.project)
        self.assertEqual(self.call('get', session='b', id='buoy')['title'], '另一课堂')


if __name__ == '__main__':
    unittest.main()
