"""Reference isolation, coverage, full-stream grading and local I/Q window replay."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communication_capture as cap, communication_iq as iq
from src.communication_workbench_v0412 import run_document


class CaptureVerification(unittest.TestCase):
    def test_change_truth_without_changing_output(self):
        x,fs,_=cap.demo('qam64',42)
        rng=np.random.default_rng(123)
        x+=.2*(rng.normal(size=x.size)+1j*rng.normal(size=x.size))
        def receive(ref='',mode='independent',**settings):
            return cap.run(dict(recording=dict(data=iq.encoded(x),sample_rate=fs),
                                reference=ref,evaluation=mode,settings=dict(scheme='qam64',**settings)))
        first=receive()
        label=receive(timing=1,eq=3,pll=True)['bits']
        other=receive(label)
        self.assertEqual(first['settings'],other['settings'])
        self.assertEqual(first['bits'],other['bits'])
        self.assertEqual(first['bit_digest'],other['bit_digest'])
        self.assertTrue(all(r['ber'] is None for r in other['receivers']))
        self.assertIsNone(first['metrics']['ber'])
        self.assertGreater(other['grade']['errors'],0)
        assisted=receive(label,'guided')
        self.assertEqual(assisted['grade']['ber'],0)
        self.assertEqual(assisted['bits'],label)
        self.assertNotEqual(assisted['bit_digest'],first['bit_digest'])

    def test_dropped_bits_and_frames(self):
        bits=cap.run(dict(demo='bpsk'))['bits']
        self.assertEqual(len(bits),512)
        result=cap.run(dict(demo='bpsk',reference=bits*2,settings=dict(frame_bits=128)))
        g=result['grade']
        self.assertEqual((g['ber'],g['coverage'],g['missing']),(0,.5,512))
        self.assertEqual((g['received_frames'],g['lost_frames'],g['frame_error_rate']),(4,4,.5))
        short=cap.run(dict(demo='bpsk',reference=bits*2,settings=dict(frame_bits=1024)))
        self.assertEqual(short['grade']['lost_frames'],1)
        self.assertEqual(short['frame']['frames'],0)
        ref=cap._reference('10 11 0100')
        g=cap.grade(cap._reference('111 1011 0101'),ref,dict(bit_offset=3,frame_bits=4))
        self.assertEqual((g['first_error'],g['error_frames'],g['lost_frames']),(10,1,0))

    def test_complete_bitstream_after_preview_limit(self):
        x=np.random.default_rng(237).choice([-1.,1.],size=66000)
        p=dict(recording=dict(data=iq.encoded(x),sample_rate=48000),
               settings=dict(scheme='bpsk',timing=0,sps=1,cfo=0,phase=0,frame_bits=1000))
        expected=''.join(map(str,cap.dsp.decisions(x,'bpsk')[0]))
        r=cap.run(dict(p,reference=expected[:-1]+str(1-int(expected[-1]))))
        self.assertEqual(len(r['bits']),65536)
        self.assertEqual(r['frame']['frames'],66)
        self.assertEqual((r['grade']['compared'],r['grade']['errors'],r['grade']['first_error']),(66000,1,65999))
        self.assertEqual(r['grade']['error_frames'],1)

    def test_source_window_to_canvas(self):
        x,fs,_=cap.demo('qpsk',123)
        rate=2467000000
        record=dict(name='field [9000000, 9002048)',sample_rate=fs,center_hz=rate,data=iq.encoded(x))
        r=cap.run(dict(file=record))
        self.assertEqual(r['program']['blocks'][0]['params']['center_hz'],rate)
        self.assertEqual(r['program']['blocks'][0]['params']['name'],record['name'])
        y=run_document(dict(document_schema=2,program=r['program']))['result']
        self.assertEqual(r['bits'][:256],''.join(map(str,y['sink']['values'])))
        with self.assertRaisesRegex(ValueError,'SHA-512'):
            cap.run(dict(file=dict(record,sha512='bad')))


if __name__=='__main__':
    unittest.main()
