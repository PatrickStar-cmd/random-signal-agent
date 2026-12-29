"""Research design, replay, threshold estimates and hands-on labs."""
import itertools
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communication_research as research
from src.communication_workbench_v0412 import run_document


def execute(plan):
    tasks=[dict(point=p,stage='first',seed=42) for p in plan['points']]
    frames=[]
    for j in range(0,len(tasks),10):
        frames.extend(research.run({**plan,'op':'measure','tasks':tasks[j:j+10]}))
    summary=research.run(dict(op='review',settings=plan['settings'],frames=frames))
    json.dumps(summary,allow_nan=False)
    return frames,summary


class StudyTests(unittest.TestCase):
    def test_orthogonal_balance(self):
        for n,k in ((3,4),(2,6)):
            rows=research._design([dict(values=list(range(n)))]*k,'orthogonal',12,42)
            for i,j in itertools.combinations(range(k),2):
                self.assertEqual(len({(r[i],r[j]) for r in rows}),n*n)

    def test_goal_and_limits(self):
        p=research.run(dict(prompt='研究 QPSK 频偏和多径下的可靠工作范围，BER 小于 0.001，尽量提高吞吐率'))
        self.assertEqual((p['settings']['objective'],p['settings']['target'],p['initial']),('throughput',.001,80))
        with self.assertRaises(ValueError):
            research.run(dict(topic='range',settings=dict(budget=30)))
        with self.assertRaises(ValueError):
            research.run({**p,'op':'point','tasks':[dict(seed=42,point=[99,0,1])]})

    def test_planning_controls(self):
        blank=dict(document_schema=2,program={'blocks':[{'kind':'sink'}]})
        self.assertEqual(research.run({'document':blank})['settings']['topic'],'range')
        p=research.run(dict(prompt='未编码 QPSK 理论基准，0 至 10 dB 每 1 dB'))
        self.assertEqual(len(p['points']),11)
        p=research.run(dict(topic='burst',axes=[dict(path='linear/block-1/width',values=[16,32])]))
        self.assertEqual(len([r for r in p['catalog'] if r['path'].endswith('/columns')]),1)
        self.assertEqual(len(execute(p)[0]),2)
        p=research.run(dict(topic='theory',settings=dict(budget=18)))
        self.assertEqual(p['settings']['extra'],0)

    def test_methods(self):
        for method in ('lhs','random','grid','orthogonal','surface','ablation'):
            p=research.run(dict(topic='theory',method=method,settings=dict(size=6)))
            self.assertEqual(research.run(dict(topic='theory',method=method,settings=dict(size=6)))['points'],p['points'])
            frames,r=execute(p)
            self.assertGreater(len(frames),1)
            if method=='grid':
                self.assertTrue(any(row['reason']=='加密达标边界' for row in r['extra']))
                self.assertIsNotNone(r['curves'][0]['shift'])
                for row in r['rows']:
                    self.assertAlmostEqual(row['point'][0]-row['eb'],3.01029995664)
                    self.assertGreater(row['metrics']['ber_interval'][1],0)
                hold=research.run({**p,'op':'measure','tasks':[dict(stage='verify',seed=12345,point=r['rows'][r['order'][0]]['point'])]})
                extra=research.run(dict(op='review',settings=p['settings'],frames=frames+hold))
                self.assertEqual(extra['order'],r['order'])
                self.assertEqual(extra['verification']['seed'],12345)

    def test_surface_and_replay(self):
        p=research.run(dict(topic='phase',method='surface'))
        frames,r=execute(p)
        self.assertEqual(r['model']['rank'],6)
        self.assertGreaterEqual(r['interactions'][0]['contrast'],0)
        point=r['rows'][r['worst']]
        doc=research.run({**p,'op':'point','tasks':[point]})
        self.assertEqual(run_document(doc)['metrics']['bit_errors'],point['metrics']['bit_errors'])
        self.assertEqual(len(r['effects']),2)

    def test_course_projects(self):
        cards=research.run(dict(op='lessons'))
        self.assertEqual(len(cards),12)
        for card in cards:
            lesson=research.run(dict(op='lesson',number=card['number']))
            result=run_document(lesson['document'])
            if card['number']<=5:
                self.assertEqual(result['metrics']['bit_errors'],[29,29,0,14,3][card['number']-1])


if __name__=='__main__':
    unittest.main()
