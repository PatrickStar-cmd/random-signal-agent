"""Numerical acceptance for the linked analyzer views and event triggers."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.communication_instruments import measure


def captured(*signals, **options):
    channels = [dict(source='data', i=v.real.tolist(), q=v.imag.tolist(),sample_rate=1024) for v in signals]
    return measure(dict(channels=channels,count=len(signals[0]),**options))


class AnalyzerTests(unittest.TestCase):
    def test_modulation_from_samples(self):
        for kind in ('bpsk','qpsk','psk8','qam16','qam64'):
            for aided in [False,True]:
                with self.subTest(kind=kind,aided=aided):
                    pair = [dict(source='generator'),dict(source='generator',reference=True)]
                    # Keep the decision setting at QPSK; fitting uses received samples.
                    data = measure(dict(channels=pair[:1+aided],count=1024,
                        generator=dict(kind=kind,sps=8,phase=15,offset_hz=8,snr=120)))
                    m = data['modulation']
                    self.assertEqual((m['kind'],m['sps'],m['baud'],m['aided']),(kind,8,512,aided))
                    self.assertAlmostEqual(m['frequency'],8,places=5)
                    if aided:
                        self.assertAlmostEqual(m['phase_deg'],15,places=5)
                    json.dumps(data,allow_nan=False)

    def test_channel_and_filter(self):
        b = np.random.default_rng(54).normal(size=512)
        a = np.convolve(b,[0,.5,-.25j])[:len(b)]
        d = captured(a,b,analysis=dict(taps=3,num=[1],den=[1,-.5]))
        h,f = d['channel'],d['filter']
        np.testing.assert_allclose(np.array(h['i'])+1j*np.array(h['q']),[0,.5,-.25j],atol=1e-12)
        self.assertEqual(h['peak'],1)
        self.assertAlmostEqual(h['mean_delay'],1.2/1024)
        self.assertAlmostEqual(h['rms_delay'],.4/1024)
        self.assertAlmostEqual(f['gain_db'][0],20*np.log10(2))
        self.assertTrue(f['stable'])
        self.assertEqual(f['poles'],[[.5,0]])
        self.assertEqual(f['zeros'],[[0,0]])
        self.assertFalse(captured(b,analysis=dict(den=[1,-1.1]))['filter']['stable'])
        for den in ([0],[1,-1],[]):
            with self.assertRaisesRegex(ValueError,'分母|系数'):
                captured(b,analysis=dict(den=den))

    def test_sync_and_loss(self):
        b = np.random.default_rng(75).choice([-1,1],256)
        a = np.roll(b,3)*np.exp(2j*np.pi*np.arange(256)/1024)
        a[:3] = 0
        a[64:128] = 0
        d = captured(a,b,trigger='loss')
        x = d['sync']
        self.assertEqual(d['trigger'],80)
        self.assertEqual(x['losses'],[80])
        self.assertEqual(x['acquisition'],16)
        self.assertEqual(x['lock_ratio'],.75)
        self.assertEqual(x['timing'][1],3)
        self.assertAlmostEqual(x['frequency'][1],1)

    def test_noise_fit(self):
        rng = np.random.default_rng(41)
        b = np.ones(1024)
        for best,noise in [('gaussian',rng.normal(size=1024)),('laplace',rng.laplace(size=1024))]:
            d = captured(noise+b,b,scheme='analog')['noise']
            self.assertEqual(d['best'],best)
            self.assertAlmostEqual(d['acf'][0],1)
            self.assertAlmostEqual(d['power'],np.var(noise))
        self.assertIsNone(captured(.1*b)['noise'])

    def test_uart_frames(self):
        for parity in ('none','even','odd'):
            d = measure(dict(channels=[dict(source='generator')],sps=8,scheme='bits',
                generator=dict(kind='uart',sps=8,text='谛',snr=120,parity=parity),
                analysis=dict(parity=parity,baud=512)))
            frames=d['logic']['frames']
            self.assertEqual(frames[0]['start'],16)
            self.assertEqual(bytes(f['value'] for f in frames[:3]),'谛'.encode())
            self.assertTrue(all(f['stop'] and f['parity'] for f in frames))
        a = np.asarray(d['channels'][0]['i'])
        a[16+9*8:16+11*8]=1-a[16+9*8:16+11*8]
        frame = captured(a,sps=8,analysis=dict(parity='odd'))['logic']['frames'][0]
        self.assertFalse(frame['parity'] or frame['stop'])

    def test_triggers(self):
        b = np.repeat([0,1]*10,4)
        a = b.copy()
        a[13:16] = 0
        a[37] = 5
        for event,index in [('clip',37),('residual',13),('decision',14)]:
            d = captured(a,b,sps=4,scheme='bits',trigger=event,level=1.5 if event=='clip' else .5)
            self.assertEqual(d['trigger'],index)
        with self.assertRaisesRegex(ValueError,'B 路'):
            captured(a,trigger='residual')


if __name__=='__main__':
    unittest.main()