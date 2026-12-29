"""Offline research handbook integration, using actual simulations."""
import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.knowledge_studies import run


def finish(s):
    for _ in range(100):
        # Resume through the same serialization boundary as the workbench.
        s = run(dict(action='step', state=json.loads(json.dumps(s, allow_nan=False))))
        if s['stage'] == 'done':
            return s
    raise AssertionError(s['summary'])


class Studies(unittest.TestCase):
    def test_catalog_and_independent_confirmations(self):
        topics = run({'action': 'catalog'})['topics']
        self.assertEqual([t['id'] for t in topics], [f'{i:02}' for i in range(1, 13)])
        for t in topics:
            with self.subTest(topic=t['title']):
                settings = dict(repeats=1, rounds=1, verify=2)
                s = finish(run(dict(action='plan', topic=t['id'], settings=settings)))
                self.assertIn(t['metric'], s['metrics'])
                self.assertIn(t['hypothesis'], s['report'])
                self.assertIn(s['summary'], s['report'])
                training = {p['seed'] for p in s['points'] if p['stage'] != 'verify'}
                held_out = {p['seed'] for p in s['points'] if p['stage'] == 'verify'}
                self.assertTrue(training.isdisjoint(held_out))
                self.assertEqual(len(held_out), 2)
                self.assertEqual(len(s['effect']['ci']), 2)
                self.assertTrue(all(r['ci'] for r in s['rows'] if r['verify']))
                replay = run(dict(action='replay', state=s, index=0))['point']
                self.assertEqual(replay['metrics'], s['points'][0]['metrics'])

    def test_coding_gain_budget_and_calibration(self):
        s = run(dict(action='plan', question='Hamming 编码增益 0 到 10 dB，每 1 dB，重复 20 次'))
        self.assertEqual(s['topic'], '04')
        self.assertEqual(len(s['queue']), 440)
        s = run(dict(action='step', state=s))
        self.assertLessEqual(len(s['points']), 12)
        coded, uncoded = s['points'][:2]
        self.assertEqual(coded['input_hash'], uncoded['input_hash'])
        self.assertAlmostEqual(coded['metrics']['esn0_db'] - uncoded['metrics']['esn0_db'], 10*math.log10(4/7))
        s = finish(s)
        self.assertEqual(len(s['points']), 486)
        self.assertIn('gain_db', s['metrics'])
        self.assertLessEqual(len(s['points']), s['settings']['budget'])
        self.assertEqual(sum(p['stage']=='refine' for p in s['points']), 40)
        self.assertEqual(sum(r['metrics']['bit_count'] for r in s['rows']), len(s['points'])*2048)

    def test_restore_scratch_and_limits(self):
        s = run(dict(action='step', state=run(dict(action='plan', topic='03'))))
        d = run(dict(action='project', state=s, index=2))['document']
        plan = run(dict(action='plan', document=d))
        self.assertEqual(plan['topic'], 'current')
        self.assertEqual(finish(plan)['metrics']['bit_count'], 2048*3)
        plan['elapsed'] = plan['settings']['seconds']
        self.assertEqual(run(dict(action='step', state=plan))['stage'], 'timeout')
        for settings in [dict(budget=1), dict(verify=1), dict(levels=[0,0]), dict(rounds=0)]:
            with self.assertRaises(ValueError):
                run(dict(action='plan', topic='03', settings=settings))


if __name__ == '__main__':
    unittest.main()
