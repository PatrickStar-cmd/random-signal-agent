"""Instrument measurements use identical windows for recorded and simulated data."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.communication_instruments import measure


def samples(values,rate=None):
    x=np.asarray(values,complex)
    return dict(source='data',i=x.real.tolist(),q=x.imag.tolist(),sample_rate=rate)


class InstrumentTests(unittest.TestCase):
    def test_generator_constellation_and_eye(self):
        for scheme in ('bpsk','qpsk','psk8','qam16','qam64'):
            with self.subTest(scheme=scheme):
                capture=measure(dict(scheme=scheme,channels=[dict(source='generator'),dict(source='generator',reference=True)],
                    generator=dict(kind=scheme,sps=8,snr=120),count=2048,sps=8,phase=4))
                self.assertEqual(capture['errors']['ber'],0)
                self.assertEqual(capture['errors']['fer'],0)
                self.assertEqual(capture['constellation']['evm'],0)
                self.assertEqual(sum(g['count'] for g in capture['constellation']['groups']),256)
                self.assertGreater(capture['eye']['height'],0)
                if scheme=='bpsk':
                    self.assertAlmostEqual(capture['eye']['width_ui'],1)
                    self.assertAlmostEqual(capture['eye']['jitter_ui'],0)
                json.dumps(capture,allow_nan=False)

    def test_spectrum_and_time_frequency(self):
        for method in ('stft','morlet','waterfall'):
            capture=measure(dict(channels=[dict(source='generator')],transform=method,
                                 generator=dict(kind='sine',frequency=120,sample_rate=1024,snr=120)))
            spec=capture['spectrum']
            self.assertEqual(spec['peak_hz'],120)
            self.assertAlmostEqual(max(spec['fft']),1)
            self.assertLessEqual(spec['bandwidth'],8)
            tf=capture['timefreq']
            self.assertEqual(len(tf['samples']),len(tf['db'][0]))
            peak=tf['hz'][np.argmax(np.mean(tf['db'],axis=1))]
            self.assertAlmostEqual(peak,120,delta=10)

    def test_synchronized_signals(self):
        reference=np.random.default_rng(43).normal(size=512)
        observed=np.roll(reference,6)
        capture=measure(dict(channels=[samples(observed,1024),samples(reference,1024)],trigger='rising'))
        result=capture['correlation']
        self.assertEqual(result['lag'],6)
        self.assertGreater(result['peak'],.95)
        self.assertGreater(np.mean(result['coherence']),.9)
        self.assertEqual(len(result['hz']),len(result['csd_db']))
        index=capture['trigger']
        self.assertLess(observed[index-1],0)
        self.assertGreaterEqual(observed[index],0)
        shifted=dict(channels=[samples([0,1,2],2),samples([0,.5,1,1.5,2],4)])
        a,b=measure(shifted)['channels']
        np.testing.assert_allclose(a['i'],b['i'],atol=1e-12)

    def test_decimation_rejects_alias_and_preserves_input_metadata(self):
        t = np.arange(1024)/2000
        for f in (100,700):
            result=measure(dict(channels=[samples(t*0,1000),samples(np.sin(2*np.pi*f*t),2000)],scheme='analog'))
            v=np.array(result['channels'][1]['i'])[16:-16]
            ratio=np.sqrt(2*np.mean(v**2))
            self.assertEqual(result['alignment']['common_band_hz'],500)
            self.assertAlmostEqual(result['alignment']['channels'][1]['peak_hz'],f,delta=1)
            if f==100:
                self.assertAlmostEqual(ratio,1,delta=.001)
            else:
                self.assertLess(ratio,10**(-50/20))

    def test_bit_meter(self):
        rx=np.zeros(64)
        rx[[1,5,47]]=1
        capture=measure(dict(channels=[samples(rx),samples(np.zeros(64))],scheme='bits',frame_size=16))
        errors=capture['errors']
        self.assertEqual(errors['ber'],3/64)
        self.assertEqual(errors['fer'],.5)
        self.assertEqual(errors['frame_counts'],[2,0,1,0])
        for key in ('ber','fer'):
            self.assertLess(errors[key+'_ci'][0],errors[key])
            self.assertGreater(errors[key+'_ci'][1],errors[key])

    def test_session_and_job_windows(self):
        x=np.arange(2048)
        state=SimpleNamespace(bundle=SimpleNamespace(config=SimpleNamespace(sample_rate=1024),
            observed=x,clean=x,has_clean_reference=True),processed=SimpleNamespace(signal=x))
        inputs=measure(dict(mode='sources'),state)['sources']
        self.assertEqual(len(inputs),3)
        offsets=[]
        def window(session,key,block,start,size,branch):
            self.assertEqual((session,key,block,branch),('user','job','rx1/test',1))
            offsets.append(start)
            return dict(i=x[start:start+size].tolist(),q=[0.]*size,count=len(x),sample_rate=1024,label='接收')
        inputs.append(dict(source='job',id='job',block_id='rx1/test',branch=1,label='分支一 接收'))
        capture=measure(dict(channels=inputs,count=1400,offset=100),state,SimpleNamespace(window=window),'user')
        self.assertEqual(offsets,[100,1124])
        self.assertEqual(capture['channels'][-1]['label'],'分支一 接收')
        for channel in capture['channels']:
            self.assertEqual(channel['i'],x[100:1500].tolist())

    def test_probe_uses_all_symbols(self):
        # The error is outside both the initial 256 points and the 1024-point dial.
        tx = np.ones(2048,dtype=complex)
        rx = tx.copy()
        rx[1024:] += 1j
        def window(session,key,block,start,size,branch):
            x = (rx if block=='channel' else tx)[start:start+size]
            return dict(i=x.real.tolist(),q=x.imag.tolist(),count=len(tx),label=block)
        channels = [dict(source='job',id='run',block_id=key) for key in ('channel','mod')]
        data = measure(dict(mode='probe',count=len(tx),channels=channels),jobs=SimpleNamespace(window=window))
        self.assertAlmostEqual(data['evm'],100/np.sqrt(2))
        self.assertEqual(len(data['channels'][0]['i']),1024)

    def test_limits_and_short_records(self):
        for size in (1,2,4,8):
            capture=measure(dict(channels=[samples([0]*size)],trigger='falling'))
            self.assertIsNone(capture['trigger'])
            self.assertIsNone(capture['spectrum']['peak_hz'])
            json.dumps(capture,allow_nan=False)
        for params in (dict(channels=[]),dict(channels=[samples([1])]*5),
                       dict(count=8193),dict(phase=3),dict(trigger='auto'),
                       dict(channels=[samples([1,float('nan')])]),dict(channels=[samples([1],0)])):
            with self.assertRaises(ValueError):
                measure({'channels':[samples([1])],**params})


if __name__=='__main__':
    unittest.main()
