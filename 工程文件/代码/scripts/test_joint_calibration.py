"""Known answers for calibrated comparisons and independent front-end batches."""
import copy
import json
import unittest

import numpy as np

from src import joint_calibration as lab, joint_validation as joint
from src import communication_board_online as online, communication_board_wave as board
from src import communication_wave_capture as capture


class JointCalibrationTests(unittest.TestCase):
    def test_timing(self):
        for baud in range(20,101):
            for sps in (4,6,8):
                plan = lab._timing(baud*sps,4096,None,None)
                self.assertLessEqual(plan['max_error_us'],.50000001)
        for ppm in (-100, 0, 100):
            values = [lab.calibrate(dict(ppm=ppm, seed=i)) for i in range(5)]
            error = [abs(m['ppm']-ppm) for m in values]
            self.assertLess(np.quantile(error,.95), 5)
            result = values[0]
            self.assertAlmostEqual(result['delay'], 3.25, delta=.02)
            self.assertAlmostEqual(result['gain'], .84, delta=.005)
            self.assertAlmostEqual(result['phase_deg'], np.rad2deg(.27), delta=.1)
            np.testing.assert_allclose(result['dc'], [.012,-.018], atol=.002)
            self.assertLess(result['aligned_nmse'], -28)
            self.assertLess(abs(result['end_error']), .02)
            self.assertTrue(result['anchors'][-1]['held'])
            self.assertTrue(result['response'])
            json.dumps(result,allow_nan=False)
        self.assertIsNone(lab.calibrate(dict(count=236))['ppm'])

    def test_contiguous_windows_and_ambiguity(self):
        demo = lab._clock_demo({})
        stamps = np.arange(4096)*1250
        stamps[2500:] += 7000
        result = lab.calibrate(dict(source='pairs', **demo, timestamps_us=stamps))
        self.assertEqual([0,2500], result['valid'])
        self.assertEqual(result['timing']['local_hz'],800)
        self.assertEqual(result['timing']['max_jitter_us'],0)
        periodic = lab._array(np.exp(1j*np.arange(1024)*.25))
        result = lab.calibrate(dict(source='pairs',x=periodic,y=periodic,rate=800,continuous=True))
        self.assertIsNone(result['ppm'])
        self.assertIsNone(result['delay'])
        self.assertIn('歧义',result['note'])

    def test_digital_edges_and_valid_interval(self):
        edges = np.array(capture.EDGES)
        steps = .75*(-1)**np.searchsorted(edges, np.arange(4096), side='right')
        stream = lab._array(steps*(1-1j))
        rx = dict(edge_us=(edges*1250*1.0001+50).tolist(), edge_bracket_us=[4]*9,
                  timestamps_us=(np.arange(4096)*1250).tolist(), missed_deadlines=2)
        rx['edge_us'][2] = None
        row = dict(source='board_calibration', rate=800, sent=stream, samples=stream, edges=edges.tolist(),
                   tx_acquisition=dict(edge_us=(edges*1250).tolist()), acquisition=rx)
        result = lab.calibrate(dict(source='board',record=row))
        self.assertAlmostEqual(result['ppm'],100,places=6)
        self.assertEqual(result['timing']['missed'],2)
        self.assertFalse(result['anchors'][2]['valid'])
        self.assertIsNone(result['imbalance_db'])
        record = joint.demo('loop')
        w = record['result']['trace']['wave']
        rx = w['acquisition']
        rx['valid_start'] = 4
        rx['counts'] = rx['counts'][4:]
        rx['counts'][5][0] = 1
        voltage = [[100,30,1100,330],[100,20,1100,420]]
        result = lab.calibrate(dict(source='board',record=record,voltage=voltage))
        self.assertEqual(result['clipped'],1)
        self.assertEqual(result['valid'],[4,len(w['samples'])])
        self.assertAlmostEqual(result['gain'],1.,places=5)
        np.testing.assert_allclose(result['adc']['mv_per_count'], [.3,.4])
        for pt in result['trace']:
            i,q = pt['counts']
            np.testing.assert_allclose(pt['mv'], [i*.3,q*.4-20])
        with self.assertRaisesRegex(ValueError, '递增'):
            lab.calibrate(dict(source='board',record=record,voltage=[voltage[0],[1,0,1,20]]))

    def test_gain_skew_and_holdout(self):
        d = lab._clock_demo({})
        x = np.asarray(d['x'])
        d['y'] = (x @ np.array([[1,.1],[0,.8]])).tolist()
        a = lab.calibrate(dict(source='pairs', **d))
        self.assertAlmostEqual(a['imbalance_db'], -10*np.log10(.65), delta=.03)
        self.assertAlmostEqual(a['crosstalk_db'], 20*np.log10(.1/np.sqrt(.65)), delta=.6)
        for p in d['y'][a['held_start']:]:
            p[0] += 2
        b = lab.calibrate(dict(source='pairs', **d))
        for key in ('ppm','delay','gain','dc'):
            self.assertEqual(a[key], b[key])
        self.assertLess(a['aligned_nmse'],b['aligned_nmse'])

    def test_frozen_models_and_scratch_replay(self):
        for shaped, rank, key in [(False,1,'fir'),(True,3,'poly')]:
            result = lab.models({'rrc':shaped})
            self.assertEqual(result['rank'],rank)
            self.assertEqual(result['selected'],key)
            self.assertEqual(result['measured']['bits'],84)
            self.assertTrue(result['measured']['locked'])
            self.assertEqual(result['measured']['payload_bits'],32)
            if shaped:
                self.assertAlmostEqual(result['condition'],44.66,delta=.01)
            else:
                self.assertIsNone(result['models'][-1]['test'])
            t = result['test_input']
            program = copy.deepcopy(t['program'])
            blocks = program['blocks']
            index = next(i for i,b in enumerate(blocks) if b['kind']=='wave_link')
            blocks.insert(index, dict(id='frozen',kind='tx_identified_model',params=result['params']))
            built = online.build(lab.c.normalize(program))
            _,trace,_ = board.reference(built,online.parameters(built))
            np.testing.assert_allclose(trace['wave']['samples'],t['prediction'],atol=1e-10)
            json.dumps(result,allow_nan=False)

    def test_blind_selection(self):
        records = [{k:r[k] for k in ('x','y','id','rate')} for r in lab._demo_batches(True)]
        a = lab.models(dict(source='pairs',records=records))
        records[-1]['y'] = (-np.array(records[-1]['y'])).tolist()
        b = lab.models(dict(source='pairs',records=records))
        for key in ('selected','identity','params'):
            self.assertEqual(a[key],b[key])
        self.assertLess(a['models'][-1]['test'],b['models'][-1]['test'])
        self.assertIsNone(b['measured']['evm'])
        records[-1] = records[1]
        with self.assertRaisesRegex(ValueError,'独立采集'):
            lab.models(dict(source='pairs',records=records))

    def test_record_decoding(self):
        records = [joint.demo(case) for case in ('loop','clean','front')]
        item = lab.models(dict(source='board',records=records))
        self.assertEqual(item['measured']['bit_errors'],1)
        self.assertEqual(item['measured']['payload_errors'],0)


if __name__ == '__main__':
    unittest.main()
