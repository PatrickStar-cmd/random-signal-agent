"""Cross-check the frame maps against complete desktop receiver observations."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_graph_v0411 as graph
from src.communication_depth import run


def measured(program, **params):
    value = run(dict(document=program, **params))
    json.dumps(value, allow_nan=False)
    return value


def qpsk():
    return c.preset(['random_bits','hamming_encode','mod_qpsk','awgn','demod_qpsk','hamming_decode','sink'],
                    {3:{'esn0_db':2}})


class DepthTests(unittest.TestCase):
    def test_hamming_frame_and_question(self):
        record = measured(qpsk(), question='哪些码字有误纠？为什么第 18 位出错？')
        self.assertEqual(record['bit'], 18)
        self.assertEqual(record['metrics']['coded_bit_errors'], 87)
        change = record['change']
        self.assertEqual([change[k] for k in ('before','after','saved','added','remaining','gain')], [53,29,32,8,21,24])
        self.assertEqual(record['layers'][-1]['status'][17], '3')
        words = record['hamming']
        self.assertEqual([words[k] for k in ('words','single','multiple','miscorrected','missed','failed')],
                         [128,52,16,16,0,16])
        self.assertEqual(words['selected']['wrong'], [3,6])
        self.assertEqual(words['selected']['left'], [3,5,6])
        self.assertEqual(words['selected']['syndrome'], 5)
        self.assertIn('第 5 码字',record['answer'])
        self.assertEqual(record['bursts']['sink']['longest'],3)
        self.assertEqual(record['layers'][1]['affected'],[29,32,33])

    def test_mapping_and_interleaver_scan(self):
        p = c.preset(['bit_pattern','hamming_encode','interleave','mod_qpsk','ideal','demod_qpsk',
                      'deinterleave','hamming_decode','sink'],{0:{'pattern':'00111001101'},2:{'columns':5},6:{'columns':5}})
        r = measured(p,bit=11,experiment=True)
        self.assertEqual([layer['index'] for layer in r['layers']], [11,20,24,12,24,20,11,11])
        self.assertEqual((r['matrix']['rows'],r['matrix']['columns']), (5,5))
        self.assertEqual(r['layers'][2]['status'].count('5'),5)
        self.assertEqual([trial['columns'] for trial in r['experiment']], [1,2,4,8,16,32,64])
        self.assertTrue(all(trial['errors']==0 for trial in r['experiment']))

    def test_constellation_and_llr(self):
        r = measured(qpsk(),bit=18)
        cf = r['confidence']
        self.assertEqual((cf['number'],cf['lane'],cf['wrong']), (17,1,82))
        self.assertAlmostEqual(cf['margin'][16], min(abs(cf['i'][16]), abs(cf['q'][16])),places=6)
        self.assertEqual(sum(b['errors'] for b in cf['bins']),87)
        for name in ('bpsk','qam16','psk8','qam64','qam256'):
            with self.subTest(scheme=name):
                p = c.preset(['random_bits','mod_'+name,'ideal','demod_'+name,'sink'])
                cf = measured(p)['confidence']
                self.assertEqual(cf['wrong'],0)
                self.assertGreater(min(cf['margin']),0)

    def test_decoder_replay_beyond_previews(self):
        for name in ('conv_decode','conv_soft_decode'):
            with self.subTest(decoder=name):
                p = c.preset(['random_bits','conv_encode','mod_qpsk','awgn',
                              'demod_qpsk' if name=='conv_decode' else 'soft_qpsk',name,'sink'],{3:{'esn0_db':1}})
                r = measured(p,bit=410)
                self.assertEqual(r['layers'][1]['affected'],[819,820,821,823,824])
                path = r['lessons'][0]['viterbi']['survivor']
                self.assertEqual(path[5]['step'],410)
                self.assertEqual(str(path[5]['bit']),r['layers'][-1]['bits'][409])
        ldpc = measured(c.PRESETS['ldpc']['program'], bit=128)
        self.assertEqual(str(int(ldpc['lessons'][0]['ldpc'][-1]['llr']<0)),ldpc['layers'][-1]['bits'][127])
        p = c.preset(['random_bits','polar_encode','mod_bpsk','awgn','soft_bpsk','polar_decode','sink'],
                     {0:{'count':96}})
        r = measured(p,bit=96)
        self.assertEqual(r['lessons'][0]['polar'][-1]['step'],128)
        self.assertGreater(r['lessons'][0]['polar'][0]['step'],64)
        repeat = measured(c.PRESETS['board_bpsk']['program'],bit=2)
        self.assertEqual(len(repeat['lessons'][0]['steps']),4)
        crc = measured(c.PRESETS['crc_scramble']['program'])
        self.assertTrue(crc['lessons'][0]['crc']['passed'])

    def test_real_receiver_pairs(self):
        g = graph.demo()
        next(b for b in g['prefix'] if b['kind']=='awgn')['params']['esn0_db']=5
        r = measured(dict(document_schema=2, graph=g), bit=155)
        src = np.array(list(r['layers'][0]['bits']))
        a,b,merged = r['branches']
        x,y = [np.array(list(v['bits']))!=src for v in (a,b)]
        self.assertEqual((int((~x&y).sum()),int((x&~y).sum()),int((x&y).sum())),(5,3,9))
        self.assertEqual(merged['bits'],r['layers'][-1]['bits'])
        p = qpsk()
        self.assertEqual(len(measured(qpsk(),other=p)['branches']),2)
        p['seed']+=1
        with self.assertRaisesRegex(ValueError,'相同信源'):
            measured(qpsk(),other=p)

    def test_clean_and_injected_faults(self):
        p = c.PRESETS['board_hamming_fault']['program']
        self.assertEqual(measured(p)['change']['saved'],1)
        p = c.preset(['bit_pattern','hamming_encode','uart_loopback','bit_flip','bit_flip','bit_flip',
                      'hamming_decode','sink'],{0:{'pattern':'1011'},3:{'position':1},4:{'position':2},5:{'position':3}})
        self.assertEqual(measured(p)['hamming']['missed'],1)
        for args in [dict(bit=0),dict(bit=513),dict(window=0)]:
            with self.assertRaises(ValueError):
                measured(qpsk(),**args)


if __name__=='__main__':
    unittest.main()
