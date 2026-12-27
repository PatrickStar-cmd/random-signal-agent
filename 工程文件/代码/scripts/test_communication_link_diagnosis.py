"""Diagnosis tests use the actual desktop compiler and retained node samples."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_graph_v0411 as graph
from src.communication_link_diagnosis import diagnose, causes


class LinkDiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.doc={'document_schema':2,'program':deepcopy(c.PRESETS['digital']['program'])}
        self.blocks=self.doc['program']['blocks']

    def test_measure_before_and_after_decoding_and_verify_trial(self):
        self.blocks[4]['params']['esn0_db']=2
        result=diagnose(self.doc)
        self.assertAlmostEqual(result['stages'][4]['observed_snr_db'],-1,delta=.8)
        for i,name in [(5,'coded_bit_errors'),(6,'bit_errors')]:
            self.assertEqual(result['stages'][i]['errors'],result['metrics'][name])
        repair=result['repair']
        self.assertEqual(repair['input_hash'],result['input_hash'])
        self.assertLess(repair['metrics']['ber'],result['metrics']['ber'])
        for m in (result['metrics'],repair['metrics']):
            self.assertGreater(m['resources'],0)
            self.assertGreater(m['latency_ms'],0)
            self.assertAlmostEqual(m['throughput'],m['net_bit_rate']*(1-m['ber']))
        self.assertEqual(diagnose(repair['document'])['metrics'],repair['metrics'])
        self.assertEqual(self.blocks[2]['kind'],'mod_qpsk')

    def test_rank_factors_and_check_joint_effect(self):
        self.blocks[4]['params']['esn0_db']=2
        report=causes(self.doc)
        rows=report['rows']
        self.assertEqual({r['kind'] for r in rows},{'repair','factor','combined'})
        self.assertEqual({r['input_hash'] for r in rows},{report['input_hash']})
        self.assertEqual(rows,sorted(rows,key=lambda r:r['change'],reverse=True))
        both=next(r for r in rows if r['kind']=='combined')
        self.assertAlmostEqual(both['interaction'],both['change']-sum(r['change'] for r in rows if r['kind']=='factor'))
        self.assertEqual(self.blocks[4]['params']['esn0_db'],2)
        self.assertGreater(both['metrics']['throughput'],report['metrics']['throughput'])

    def test_mismatched_and_missing_receiver(self):
        self.blocks[5]['kind']='demod_bpsk'
        result=diagnose(self.doc)
        self.assertFalse(result['valid'])
        self.assertEqual(result['findings'][0]['node'],'linear/block-5')
        self.assertEqual(result['repair']['document']['program']['blocks'][5]['kind'],'demod_qpsk')
        del self.blocks[5:7]
        self.assertTrue(diagnose(diagnose(self.doc)['repair']['document'])['valid'])

    def test_shared_nodes_and_both_receivers(self):
        result=diagnose({'document_schema':2,'graph':graph.demo()})
        nodes=[r['node'] for r in result['stages']]
        self.assertEqual(len(nodes),len(set(nodes)))
        self.assertEqual({n.split('/')[0] for n in nodes},{'shared','rx1','rx2','tail','merge'})
        self.assertEqual(len([f for f in result['findings'] if '独立判决' in f['title']]),2)

    def test_device_and_reference_same_frame(self):
        def trace(bit):
            return {'trace':{'index':2,'attempt':1,'nodes':{'block-0':[0,1,bit],'block-2':[[1,1],[1,bit]]}}}
        record=dict(document=self.doc,source='device',reference=trace(0),result=trace(1))
        rows=diagnose(self.doc,record)['board']
        self.assertEqual(rows[0]['errors'],1)
        self.assertEqual(rows[1]['rmse'],.5)
        record['result']['trace']['attempt']=2
        with self.assertRaisesRegex(ValueError,'帧号'):
            diagnose(self.doc,record)

    def test_observations_and_metrics_are_serializable(self):
        for name in ('complete_receiver','digital','rf_adc'):
            with self.subTest(preset=name):
                result=diagnose({'document_schema':2,'program':c.PRESETS[name]['program']})
                self.assertTrue(result['valid'])
                self.assertGreater(len(result['stages']),1)
                json.dumps(result,allow_nan=False)
                if name=='complete_receiver':
                    self.assertTrue(any(f['title']=='信道频偏' for f in result['findings']))


if __name__=='__main__':
    unittest.main()
