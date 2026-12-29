"""End-to-end student packages, classroom grading and reveal permissions."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.communication_training import run

TEMP = TemporaryDirectory()


def tearDownModule():
    TEMP.cleanup()


def request(action, **payload):
    data = run(dict(action=action, **payload), TEMP.name)
    return json.loads(json.dumps(data, allow_nan=False))


def diagnosis():
    return dict(student='小鱼', guesses=[dict(id='frequency', location='channel', start=1, end=8, confidence=95)],
                blocks=[dict(kind='rx_frequency')], evidence=[dict(instrument='phase', frame=2,
                blocks=[], claim='导频相位逐步增长', metrics=dict(ber=1))], attempts=1, elapsed=25,
                history=[dict(time=3, event='测量', blocks=[])], control='只开频偏补偿', reflection='比较校验率')


class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.config = dict(seed=42, case_id='02', instruments=['phase'], allowed_blocks=['rx_frequency'],
                           locked_params=['rx_frequency.hz'])

    def test_exam_package_isolation(self):
        package = request('publish', config=self.config, count=2)
        first, second = package['tasks']
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(first['capture'], second['capture'])
        self.assertEqual(request('check', task=first)['task'], first)
        measured = request('measure', task=first, blocks=[], frame=3)
        self.assertEqual([p['id'] for p in measured['plots']], ['phase'])
        submission = request('submit', task=first, answer=diagnosis())
        self.assertEqual(set(submission), {'submission'})
        public = json.dumps([first, measured, submission], ensure_ascii=False)
        for field in ('spec', 'seed', 'faults', 'solution', 'truth', 'ber', 'bit_errors', 'case_id', 'validation_seeds'):
            self.assertNotIn('"' + field + '"', public)
        with self.assertRaises(ValueError):
            request('hint', task=first, level=1)
        with self.assertRaises(ValueError):
            request('reveal', task=first, answer=diagnosis())
        with self.assertRaises(ValueError):
            request('measure', task=first, blocks=[dict(kind='rx_phase')])
        with self.assertRaises(ValueError):
            request('measure', task=first, blocks=[dict(kind='rx_frequency', params=dict(hz=3))])
        with self.assertRaises(ValueError):
            request('submit', task=first, answer=dict(diagnosis(), attempts=2))

    def test_teacher_recheck(self):
        package = request('publish', config=self.config)
        student = request('submit', task=package['tasks'][0], answer=diagnosis())['submission']
        wrong = dict(student, answer=dict(student['answer'], student='小虾', guesses=[], blocks=[]), score=100)
        result = request('grade', key=package['key'], submissions=[student, wrong])
        good, poor = result['reviews']
        self.assertEqual(good['score'], 100)
        self.assertLess(poor['score'], good['score'])
        self.assertEqual(good['validation']['passed'], 2)
        self.assertEqual(good['answer']['evidence'][0]['metrics']['frame'], 2)
        self.assertEqual(result['stats']['accuracy'], .5)
        self.assertEqual(result['stats']['confusion']['frequency'], dict(frequency=1, normal=1))
        self.assertEqual(good, request('grade', key=[package['key']], submissions=[student])['reviews'][0])
        with self.assertRaises(ValueError):
            request('grade', key=package['key'], submissions=[dict(student, id='other')])
        with self.assertRaises(ValueError):
            request('grade', key=package['key'], submissions=[dict(student, answer=dict(diagnosis(), blocks=[dict(kind='rx_iq')]))])
        with self.assertRaises(ValueError):
            request('grade', key=package['key'], submissions=[student] * 65)

    def test_classroom_uses_original_permissions(self):
        package = request('publish', config=self.config)
        edited = dict(package['tasks'][0], allowed_blocks=['rx_phase'])
        forged = dict(diagnosis(), blocks=[dict(kind='rx_phase')])
        work = request('submit', task=edited, answer=forged)
        with self.assertRaises(ValueError):
            request('grade', key=package['key'], submissions=[work['submission']])
        weights = dict(diagnosis=50, evidence=30, control=15, repair=0, validation=0, reflection=5)
        quiz = request('publish', config=dict(self.config, allowed_blocks=[], weights=weights))
        answer = dict(diagnosis(), blocks=[], evidence=[dict(instrument='phase', frame=i, blocks=[], note='观察斜率')
                                                      for i in (1, 2)])
        sub = request('submit', task=quiz['tasks'][0], answer=answer)['submission']
        row = request('grade', key=quiz['key'], submissions=[sub])['reviews'][0]
        self.assertEqual(row['score'], 100)
        self.assertTrue(row['passed'])

    def test_all_cases_and_alternate_repair(self):
        catalog = request('catalog')
        info = {f['id']: f for f in catalog['faults']}
        self.assertEqual((len(catalog['cases']), len(info)), (12, 15))
        for case in catalog['cases']:
            with self.subTest(case=case['id']):
                package = request('publish', config=dict(case_id=case['id'], seed=42))
                spec = package['key']['assignments'][0]['spec']
                guesses = [dict(f, location=info[f['id']]['location']) for f in spec['faults']]
                blocks = [dict(kind='rx_linear')] if case['id'] == '05' else spec['solution']
                instruments = [info[f['id']]['instruments'][0] for f in spec['faults']] or ['quality']
                evidence = [dict(instrument=k, blocks=[], frame=0, claim='前后对照') for k in instruments]
                evidence.append(dict(instrument=instruments[0], blocks=[], frame=1))
                answer = dict(diagnosis(), guesses=guesses, blocks=blocks, evidence=evidence)
                work = request('submit', task=package['tasks'][0], answer=answer)
                review = request('grade', key=package['key'], submissions=[work['submission']])['reviews'][0]
                self.assertTrue(review['passed'])
                self.assertEqual(review['score'], 100)
                for item in review['answer']['evidence']:
                    self.assertEqual(item['plot']['id'], item['instrument'])
                    self.assertLessEqual(len(item['plot']['x']), 320)

    def test_reveal_modes(self):
        guide = request('create', config=dict(self.config, mode='guide'))
        self.assertTrue(request('reveal', **guide, answer=diagnosis())['review']['passed'])
        session = request('create', config=dict(self.config, mode='practice', max_attempts=1))
        with self.assertRaises(ValueError):
            request('reveal', **session, answer=diagnosis())
        tips = [request('hint', task=session['task'], level=n, answer=diagnosis())['text'] for n in (1, 2, 3)]
        self.assertEqual(len(set(tips)), 3)
        graded = request('submit', **session, answer=diagnosis())
        self.assertEqual(graded['review'], request('reveal', **session, answer=diagnosis())['review'])
        with self.assertRaises(ValueError):
            request('submit', task=session['task'], token='../', answer=diagnosis())
        with self.assertRaises(ValueError):
            request('submit', **session, answer=diagnosis())

    def test_parameterized_class(self):
        config = dict(seed=56, faults=[dict(id='coding', min=2, max=4, start=2, end=5)], frames=6)
        package = request('publish', config=config, count=2)
        for entry in package['key']['assignments']:
            f = entry['spec']['faults'][0]
            self.assertIn(f['value'], [2, 3, 4])
            self.assertEqual([f['start'], f['end']], [2, 5])
        config = dict(seed=82, case_id='random', choices=['frequency', 'coding'], fault_count=2)
        repeat = request('publish', config=config)
        ids = {f['id'] for f in repeat['key']['assignments'][0]['spec']['faults']}
        self.assertEqual(ids, set(config['choices']))
        with self.assertRaises(ValueError):
            request('publish', config=dict(self.config, weights={'repair': 10}))
        with self.assertRaises(ValueError):
            request('publish', config=dict(self.config, allowed_blocks=[]))


if __name__ == '__main__':
    unittest.main()
