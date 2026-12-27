"""End-to-end statistical design and replay against the Scratch simulator."""
from copy import deepcopy
from math import log10
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import communications as c, communication_workbench_v0412 as wb
from src.communication_analysis import analyze


def link(db=2):
    return dict(document_schema=2,name='QPSK', program=c.preset(
        ['random_bits','mod_qpsk','awgn','demod_qpsk','sink'], {2:{'esn0_db':db}}))


class AnalysisTest(unittest.TestCase):
    def test_seeded_pair_and_exact_replay(self):
        a, b = link(), link(12)
        r = analyze(dict(mode='paired', a=a, b=b, seed=42, trials=10))
        self.assertEqual((r['completed'],r['matched']), (20,10))
        stats = r['summaries']
        self.assertGreater(stats['delta']['ci'][0],0)
        self.assertEqual(stats['b']['pass_rate'],1)
        self.assertLess(stats['b']['pass_interval'][0],1)
        f = r['frames'][r['max_index']]
        self.assertEqual(f['delta'],max(abs(row['delta']) for row in r['frames']))
        replay = deepcopy(r['documents'][0])
        replay['program']['seed'] = f['seed']
        self.assertEqual(wb.run_document(replay)['metrics']['ber'],f['a'])
        self.assertEqual(a,link())

    def test_same_candidate_wrap_and_strict_axis(self):
        args = dict(mode='candidate',a=link(),params={'design/coding':1,'design/modulation':1})
        doc = analyze(args)['document']
        self.assertIn('hamming_encode',[b['kind'] for b in doc['program']['blocks']])
        r = analyze(dict(mode='paired',a=doc,b=doc,metric='throughput',target=100,
                         trials=3,seed=4294967294))
        self.assertEqual([f['seed'] for f in r['frames']],[4294967294,0,1])
        self.assertEqual(r['summaries']['delta']['ci'],[0,0])
        self.assertEqual(r['summaries']['a']['pass_rate'],1)
        with self.assertRaises(ValueError):
            analyze({**args,'params':{'design/coding':99}})

    def test_adaptive_search_and_holdout(self):
        r = analyze(dict(mode='adaptive',strategy='coding',a=link(),seed=42,
                         objective='db',budget=120,trials=2,verify=10))
        raw,ham,conv = r['grids']
        self.assertAlmostEqual(raw['offset'],10*log10(2))
        self.assertAlmostEqual(ham['offset'],10*log10(8/7))
        self.assertAlmostEqual(conv['gain_db'],raw['threshold']['db']-conv['threshold']['db'])
        measured = [p for g in r['grids'] for p in g['points']]
        self.assertTrue(any(p['stage']=='refine' for p in measured))
        self.assertTrue(any(p['trials']>2 for p in measured))
        self.assertTrue(all(g['sensitivity'] for g in r['grids']))
        held = r['verification']
        self.assertEqual(r['completed'],sum(p['trials'] for p in measured)+held['trials'])
        self.assertLessEqual(r['completed'],120)
        self.assertEqual(held['trials'],10)
        self.assertTrue(set(held['seeds']).isdisjoint(s for p in measured for s in p['seeds']))
        self.assertEqual(r['verified'],held['feasible'])
        self.assertTrue(all(p['metrics']['ber_interval'][1]<=.01 for p in measured if p['feasible']))

    def test_constraints_and_budget(self):
        args = dict(mode='adaptive',strategy='modulation',a=link(),budget=20,
                    verify=5,trials=1,throughput=1e8,resources=1,criterion='estimate')
        r = analyze(args)
        self.assertEqual(len(r['grids']),3)
        self.assertEqual(r['completed'],20)
        self.assertFalse(r['verified'])
        for invalid in [dict(trials=2),dict(strategy='coding',scale='es'),dict(step=0)]:
            with self.assertRaises(ValueError):
                analyze({**args,**invalid})


if __name__ == '__main__':
    unittest.main()
