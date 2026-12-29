"""Exercise real designs, controlled impairments and independent classroom replay."""
from copy import deepcopy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import capstone_missions as labs, knowledge_atlas


def build(mid, design='baseline'):
    return labs.run(dict(action='start',mission=mid,design=design))['document']


def measure(mid,doc,scenario='normal'):
    return labs.run(dict(action='measure',mission=mid,document=doc,scenario=scenario))


def verify(mid,doc,**options):
    return labs.run(dict(action='verify',mission=mid,document=doc,**options))


class CapstoneMissions(unittest.TestCase):
    def test_catalog_and_real_runs(self):
        catalog = labs.catalog()
        nodes = {n['id'] for n in knowledge_atlas.catalog()['nodes']}
        self.assertEqual([m['id'] for m in catalog],['01','02','03','04','05','06'])
        self.assertNotIn(chr(183),str(catalog))
        self.assertEqual(sum(m['hours'] for m in catalog),24)
        for case in catalog:
            mid = case['id']
            self.assertTrue(case['nodes'] and set(case['nodes'])<=nodes)
            self.assertEqual((len(case['steps']),len(case['guidance'])),(5,4))
            self.assertEqual(tuple(d['id'] for d in case['designs']),labs.DESIGNS)
            self.assertEqual(tuple(d['id'] for d in case['scenarios']),labs.SCENARIOS)
            for design in labs.DESIGNS:
                doc = build(mid,design)
                before = deepcopy(doc)
                for scenario in labs.SCENARIOS:
                    with self.subTest(mid=mid,design=design,scenario=scenario):
                        row = measure(mid,doc,scenario)
                        json.dumps(row,allow_nan=False)
                        self.assertTrue(row['input_hash'] and row['token'] and row['checks'])
                        self.assertTrue(all(type(v) in (int,float) for v in row['metrics'].values()))
                        self.assertEqual(row['passed'],all(c['passed'] for c in row['checks']))
                        self.assertEqual(doc,before)
            result = verify(mid,build(mid,'alternative'))
            self.assertTrue(result['passed'],mid)
            self.assertEqual(len(result['trials']),3)
            json.dumps(result,allow_nan=False)

    def test_buoy_fixed_comparison_and_independent_seeds(self):
        base = measure('02',build('02'))
        doc = build('02','alternative')
        robust = measure('02',doc)
        self.assertEqual(base['metrics']['ber'],29/512)
        self.assertEqual(robust['metrics']['ber'],3/512)
        self.assertAlmostEqual(robust['metrics']['throughput'],509/.896)
        self.assertFalse(base['passed'])
        self.assertTrue(robust['passed'])
        reference = verify('02',doc,seeds=[7,11])
        doc['program']['blocks'][3]['params']['esn0_db']=60
        self.assertEqual(reference,verify('02',doc,seeds=[7,11]))
        self.assertEqual([s['seed'] for s in reference['trials']],[7,11])
        self.assertEqual(reference['metrics']['bit_count'],1024)
        self.assertEqual(measure('02',doc)['metrics']['bit_errors'],0)
        doc['program']['symbol_rate']=2000
        self.assertFalse(measure('02',doc)['passed'])
        with self.assertRaises(ValueError):
            verify('02',doc,seeds=[7,7])

    def test_signal_processing(self):
        ocean = measure('01',build('01','alternative'))['metrics']
        self.assertEqual(ocean['peak_hz'],8)
        self.assertLess(ocean['filtered_rmse'],ocean['raw_rmse'])
        self.assertFalse(measure('03',build('03'))['metrics']['sync_rate'])
        self.assertTrue(measure('03',build('03','alternative'),'stress')['metrics']['sync_rate'])
        self.assertFalse(measure('04',build('04'),'stress')['passed'])
        self.assertTrue(measure('04',build('04','alternative'),'stress')['passed'])

    def test_adaptive_retry(self):
        doc = build('05')
        row = measure('05',doc,'stress')
        attempts = row['extra']['attempts']
        self.assertEqual([a['crc_pass'] for a in attempts],[0,1])
        self.assertEqual([a['modulation'] for a in attempts],['mod_qam16','mod_qpsk'])
        self.assertAlmostEqual(row['metrics']['throughput'],512/sum(a['seconds'] for a in attempts))
        self.assertAlmostEqual(row['metrics']['tx_energy'],sum(a['energy'] for a in attempts))
        self.assertEqual(measure('05',doc,'recovery')['metrics']['retries'],0)

    def test_relay_failover_and_scheduling(self):
        doc = build('06')
        normal = measure('06',doc)
        down = measure('06',doc,'stress')
        up = measure('06',doc,'recovery')
        self.assertEqual(down['metrics']['lost_packets'],3)
        self.assertEqual(down['extra']['hops'][0],up['extra']['hops'][0])
        self.assertEqual(up['metrics']['delivered_bits'],1024)
        self.assertEqual(up['metrics']['latency_ms'],normal['metrics']['latency_ms']+down['metrics']['latency_ms']+5)
        self.assertEqual(len({h['seed'] for h in up['extra']['hops']}),4)
        weighted = measure('06',build('06','alternative'))
        self.assertLess(weighted['metrics']['sensor_delay_ms'],normal['metrics']['sensor_delay_ms'])
        source = doc['program']['blocks'][0]['params']
        source['pattern'] = str(1-int(source['pattern'][0]))+source['pattern'][1:]
        with self.assertRaisesRegex(ValueError,'CRC'):
            measure('06',doc)


if __name__ == '__main__':
    unittest.main()
