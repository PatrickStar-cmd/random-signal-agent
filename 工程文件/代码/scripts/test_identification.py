"""Independent holdouts and a real Scratch model, with public OpenDPD as an opt-in check."""
import base64
import json
import os
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_runtime as runtime, communication_waveform_v049 as wave
from src import identification as lab


def pairs(x, y):
    return base64.b64encode(np.column_stack((x, y)).astype('<c8').tobytes()).decode()


def verify(p, fit, index=None):
    model = fit['models'][fit['selected'] if index is None else index]
    return lab.run(dict(p, op='verify', identity=fit['identity'], model=model))


class IdentificationTests(unittest.TestCase):
    def test_run_model_and_preserve_history(self):
        p = {'source': 'demo'}
        fit = lab.run(p)
        self.assertNotIn('test', fit)
        result = verify(p, fit)
        self.assertLess(result['test'], -42)
        self.assertEqual((result['start'], result['count']), (3280, 816))
        self.assertGreater(result['high_fraction'], .02)
        values = np.frombuffer(base64.b64decode(result['trace']), dtype='<c8').reshape(-1,3)
        energy = abs(values[:,1]-values[:,2])**2
        windows = np.convolve(energy, np.ones(64), mode='valid')
        spot = result['hotspot']
        self.assertEqual((spot['first'], spot['width']), (windows.argmax(), 64))
        self.assertAlmostEqual(spot['share'], windows.max()/energy.sum(), places=5)
        json.dumps(result, allow_nan=False)
        program = result['program']
        built = c.build(program)
        report = c.run(program, built['token'])
        self.assertEqual(report['metrics']['bit_count'], 512)
        self.assertIn('tx_identified_model', report['advanced']['wireless'])
        block = program['blocks'][3]
        q = block['params']
        x = lab._source(p)[0]
        target = lab.apply_model(q, x, {})
        parts = []
        with runtime.execution(runtime.Observer(built, states={})):
            for data in np.split(x, [1,3,29,152,3920]):
                runtime.enter(block)
                y, _, _ = wave.run_stage(block['kind'], data, q, {}, None, 48000)
                parts.append(y)
        np.testing.assert_allclose(np.concatenate(parts), target, atol=1e-12)
        q['coefficients'] = '[[1,0]]'
        with self.assertRaises(ValueError):
            c.build(program)

    def test_training_alignment_and_score_isolation(self):
        x = np.random.default_rng(72).normal(size=1200)
        y = np.r_[np.zeros(7), x[:-7]*1.4]
        p = dict(source='csv', sample_rate=8000, pairs=pairs(x, y), lag='auto', origin=800, ends=[600,900])
        fit = lab.run(p)
        self.assertEqual(fit['lag'], 7)
        self.assertEqual(verify(p, fit)['start'], 1711)
        y[908:] *= -.5
        p['pairs'] = pairs(x, y)
        self.assertEqual(lab.run(p), fit)
        self.assertGreater(verify(p, fit)['test'], 1)
        p['sample_rate'] = 16000
        with self.assertRaises(ValueError):
            verify(p, fit)

    def test_ab_roles(self):
        x = np.random.default_rng(42).normal(size=400)
        p = dict(source='capture', sample_rate=4096, channels=[{'i':(x*.5).tolist()}, {'i':x.tolist()}])
        fit = lab.run(p)
        self.assertAlmostEqual(json.loads(fit['models'][0]['coefficients'])[0][0], .5)
        self.assertLess(verify(p, fit, 0)['test'], -250)

    @unittest.skipUnless(os.getenv('OPENDPD_DATASETS'), 'Set OPENDPD_DATASETS to run public measurements')
    def test_opendpd(self):
        for band, scores in [(200, [-19.8053,-25.1848,-20.7604,-20.7615,-30.0172,-30.0267]),
                             (160, [-19.284,-28.8546,-19.7235,-19.7242,-37.2942,-37.3147])]:
            folder = Path(os.environ['OPENDPD_DATASETS'])/f'DPA_{band}MHz'
            fs = json.loads((folder/'spec.json').read_text())['input_signal_fs']
            def column(split, side):
                i, q = np.loadtxt(folder/f'{split}_{side}.csv', delimiter=',', skiprows=1).T
                return i + 1j*q
            rows = [np.column_stack([column(split,s) for s in ('input','output')])
                    for split in ('train','val','test')]
            p = dict(source='csv', sample_rate=fs, pairs=pairs(*np.vstack(rows).T),
                     ends=np.cumsum(list(map(len,rows)))[:2].tolist())
            fit = lab.run(p)
            for idx, target in zip([0,1,2,3,5,6], scores):
                self.assertAlmostEqual(verify(p, fit, idx)['test'], target, delta=.05)
            self.assertEqual(fit['models'][fit['selected']]['order'], 7)


if __name__ == '__main__':
    unittest.main()
