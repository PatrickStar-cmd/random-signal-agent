"""Forecast evaluation is chronological and reproducible from a saved trace."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.prediction import experiment


class PredictionTests(unittest.TestCase):
    def test_rolling_overfit_and_replay(self):
        view=experiment({})
        self.assertNotIn('samples',view['config'])
        self.assertNotIn('test',view['rows'][0])
        self.assertEqual(view['selected'],8)
        scores=[r['validation']['rmse'] for r in view['rows']]
        np.testing.assert_allclose(scores[1:],[1.069185,1.068541,1.243666,233.113487],rtol=1e-5)
        full=experiment(dict(view['config'],reveal=True))
        self.assertEqual(full['selected'],view['selected'])
        self.assertEqual(full['indices'],list(range(128,384)))
        self.assertLess(full['rows'][1]['test']['rmse'],full['rows'][2]['test']['rmse'])
        self.assertEqual(experiment(dict(full['config'],reveal=True)),full)
        json.dumps(full,allow_nan=False)

    def test_holdout_and_time_coordinates(self):
        x=np.random.default_rng(124).normal(size=200)
        state=SimpleNamespace(bundle=SimpleNamespace(observed=x))
        cfg=dict(source='observed',window=32,start=5,horizon=3,count=12,orders=[1,4],reveal=True)
        first=experiment(cfg,state)
        self.assertEqual(first['indices'],[*range(39,51),*range(53,65)])
        np.testing.assert_array_equal(first['rows'][0]['forecast'], x[np.array(first['indices'])-3])
        x[53:] += .9
        other=experiment(cfg,state)
        self.assertEqual(first['selected'],other['selected'])
        for a,b in zip(first['rows'],other['rows']):
            self.assertEqual(a['validation'],b['validation'])
            self.assertNotEqual(a['test'],b['test'])
        with self.assertRaises(ValueError):
            experiment(dict(cfg,digest=first['config']['digest']),state)
        for options in [dict(start=190),dict(orders=[17]),dict(count=300)]:
            with self.assertRaises(ValueError):
                experiment({**cfg,**options},state)

    def test_excitation_rank_and_independent_waveform(self):
        narrow,sweep,pn=experiment(dict(mode='excitation'))['rows']
        self.assertEqual(narrow['rank'],2)
        for r in (sweep,pn):
            self.assertEqual(r['rank'],5)
            self.assertGreater(r['coverage'],.9)
            self.assertLess(r['rmse'],narrow['rmse']/100)


if __name__=='__main__':
    unittest.main()
