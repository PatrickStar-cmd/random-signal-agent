"""v0.6.6 joint measurements: validate each axis against the actual receiver."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import capstone_missions as missions, capstone_rigs as rigs


def project(mid,design='baseline'):
    return missions.run(dict(action='start',mission=mid,design=design))['document']


class CapstoneRigs(unittest.TestCase):
    def test_mission_conditions_preserve_draft_and_exact_trial(self):
        for mission in missions.catalog():
            mid=mission['id']
            doc=project(mid)
            for scenario in missions.SCENARIOS:
                with self.subTest(mid=mid,scenario=scenario):
                    condition=dict(mission=mid,scenario=scenario)
                    expected=missions.run(dict(action='measure',document=doc,**condition))
                    result=rigs.run(dict(rig=mission['rig'],document=doc,condition=condition))
                    shot=result['current']
                    self.assertEqual(shot['token'],expected['token'])
                    self.assertEqual(shot['input_hash'],expected['input_hash'])
                    self.assertEqual(shot['condition']['scenario'],scenario)
                    self.assertEqual(shot['delivery'],expected['extra'])
                    self.assertTrue(shot['measured_at'])
                    self.assertEqual(result['document']['program'],doc['program'])
                    for metric,value in expected['metrics'].items():
                        self.assertEqual(shot['metrics'][metric],value)
        pair=rigs.run(dict(rig='coding',document=project('02'),baseline=project('02'),
                           condition=dict(mission='02',scenario='stress'),
                           baseCondition=dict(mission='02',scenario='recovery')))
        self.assertEqual(pair['current']['metrics']['esn0_db'],1)
        self.assertEqual(pair['baseline']['metrics']['esn0_db'],3)
        self.assertTrue(pair['current']['condition']['parameters'])

    def test_every_mission_has_real_readings(self):
        groups=('modulation','coding','sync','equalizer','ofdm','system')
        for i,rig in enumerate(groups,1):
            for design in missions.DESIGNS:
                with self.subTest(rig=rig,design=design):
                    result=rigs.run(dict(rig=rig,document=project(f'{i:02}',design)))
                    json.dumps(result,allow_nan=False)
                    s=result['current']
                    self.assertEqual(len(s['data']['i']),s['count'])
                    self.assertEqual(len(s['data']['eye']['values']),s['count'])
                    self.assertEqual(s['data']['bit_origin'],0)
                    self.assertIn('ber',s['metrics'])
                    self.assertTrue(s['version'] and s['token'])

    def test_window_and_hamming_coordinates(self):
        s=rigs.run(dict(rig='coding',example=True,count=512))['current']
        d=s['data']
        self.assertEqual(s['metrics']['coded_bit_errors'],len(d['wrong']))
        self.assertEqual(s['metrics']['hamming_syndromes'],np.count_nonzero(d['syndromes']))
        a=rigs.run(dict(rig='coding',example=True,offset=25,count=17))['current']['data']
        self.assertEqual(a['bit_origin'],50)
        self.assertEqual(a['received'],d['received'][50:84])
        self.assertEqual(a['syndromes'],d['syndromes'][7:12])
        self.assertEqual(a['wrong'],[i-50 for i in d['wrong'] if 50<=i<84])
        b=rigs.run(dict(rig='coding',example=True,offset=s['total']-1))['current']
        self.assertEqual(b['count'],1)
        for key,n in [('frame',0),('offset',s['total']),('count',513)]:
            with self.assertRaises(ValueError):
                rigs.run(dict(rig='coding',example=True,**{key:n}))

    def test_receiver_sampling(self):
        doc=rigs.example('sync')
        _,result,ctx,_=rigs._capture(doc,1)
        eye=rigs._eye(result,ctx,21,52)
        blocks={b['kind']:b for b in ctx.compiled['program']['blocks']}
        first=result['advanced']['recovery']['frame']['start_symbol']+blocks['tx_frame']['params']['length']
        expected=ctx.values[blocks['rx_timing']['id']].real[first+21:first+52]
        np.testing.assert_allclose(np.array(eye['values'])[:,8],expected)
        _,result,ctx,_=rigs._capture(rigs.example('equalizer'),1)
        eye=rigs._eye(result,ctx,50,75)
        np.testing.assert_allclose(np.array(eye['values'])[:,8],result['baseband']['before_equalizer'][50:75])
        data=rigs.run(dict(rig='equalizer',example=True))['current']['data']
        self.assertTrue(data['training'] and data['taps'])

    def test_subcarriers(self):
        for doc in [rigs.example('ofdm'),project('05')]:
            s=rigs.run(dict(rig='ofdm',document=doc,count=512))['current']
            d=s['data']
            o=d['ofdm']
            self.assertEqual(len(o['magnitude']),o['nfft'])
            self.assertEqual(o['carriers'],o['evm']['carriers'])
            self.assertEqual(s['total'],s['count'])
            ids=np.arange(s['total'])//o.get('streams',1)%len(o['carriers'])
            tx=np.array(d['tx_i'])+1j*np.array(d['tx_q'])
            evm=100*np.sqrt(np.bincount(ids,d['error_power'])/np.bincount(ids,abs(tx)**2))
            np.testing.assert_allclose(o['evm']['percent'],evm)

    def test_reproducible_comparison(self):
        doc=project('03','alternative')
        pair=rigs.run(dict(rig='sync',document=doc,baseline=project('03'),offset=27,frame=4))
        now,old=pair['current'],pair['baseline']
        self.assertEqual(now['data']['sent'],old['data']['sent'])
        self.assertNotEqual(now['data']['wrong'],old['data']['wrong'])
        self.assertTrue(now['data']['sync']['correlation'])
        changed=deepcopy(doc)
        changed['program']['seed']+=1
        with self.assertRaises(ValueError):
            rigs.run(dict(rig='sync',document=doc,baseline=changed))

    def test_frames(self):
        s=rigs.run(dict(rig='system',example=True,frame=7))['current']
        self.assertEqual([v['frame'] for v in s['frames']],[5,6,7,8])
        self.assertEqual(len({v['seed'] for v in s['frames']}),4)
        self.assertEqual(s['metrics'],s['frames'][2]['metrics'])
        repeat=rigs.run(dict(rig='system',example=True,frame=6))['current']
        self.assertEqual(s['frames'],repeat['frames'])


if __name__=='__main__':
    unittest.main()
