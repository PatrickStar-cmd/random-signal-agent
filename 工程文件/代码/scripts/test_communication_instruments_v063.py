"""Bench checks against calibrated clocks, carriers, channels and wire packets."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.communication_instruments import measure
from src.communication_board_link import encode_frame
from src.communication_protocols import packetize


def capture(*channels, **options):
    specs = [dict(source='data', i=x.real.tolist(), q=x.imag.tolist(), sample_rate=4096) for x in channels]
    data = measure(dict(channels=specs, count=len(channels[0]), **options))
    json.dumps(data, allow_nan=False)
    return data


class BenchTests(unittest.TestCase):
    def test_vector_and_phase(self):
        x = np.exp(2j*np.pi*(np.arange(1024)%4)/4)
        d = capture(x*1.1*np.exp(1j*np.pi/6), x)['vector']
        evm = abs(1.1*np.exp(1j*np.pi/6)-1)
        self.assertAlmostEqual(d['mer_db'], -20*np.log10(evm))
        self.assertAlmostEqual(d['evm'], 100*evm)
        self.assertAlmostEqual(d['phase_rms'], 30)
        self.assertAlmostEqual(d['amplitude_rms'], 10)
        t = np.arange(4096)/4096
        x = np.exp(2j*np.pi*128*t+.1j*np.sin(2*np.pi*72*t))
        phase = capture(x, scheme='analog')['phase_noise']
        self.assertAlmostEqual(phase['frequency'], 128, delta=.01)
        self.assertEqual(phase['hz'][np.argmax(phase['ssb_db'])], 72)
        self.assertAlmostEqual(phase['integrated_deg'][-1], np.degrees(.1/np.sqrt(2)), delta=.02)

    def test_clock_distortion(self):
        t = np.arange(4096)/4096
        x = np.cos(2*np.pi*128*t)
        d = capture(x, scheme='analog')
        self.assertAlmostEqual(d['counter']['frequency'], 128)
        self.assertAlmostEqual(d['counter']['duty'], .5)
        pulse = np.tile(np.arange(32)==0, 8).astype(float)
        self.assertAlmostEqual(capture(pulse, scheme='analog')['counter']['duty'], 1/32)
        self.assertLess(d['jitter']['period_rms'], 1e-12)
        distorted = x+.01*np.cos(2*np.pi*256*t)
        d = capture(distorted, scheme='analog')
        self.assertAlmostEqual(d['distortion']['thd'], 1)
        self.assertAlmostEqual(d['distortion']['sfdr'], 40)
        self.assertAlmostEqual(d['distortion']['sinad'], 40)
        self.assertAlmostEqual(d['statistics'][0]['power'], .50005)
        shift = np.repeat([0., .6, 0., -.6], 32)
        y = np.cos(2*np.pi*128*(t+np.tile(shift,32)/4096))
        self.assertGreater(capture(y, scheme='analog')['jitter']['period_rms'], 1e-5)

    def test_network_sounder(self):
        b = np.random.default_rng(71).standard_normal(4096)
        a = np.roll(b, 4)*.5
        d = capture(a,b,scheme='analog',analysis={'taps':5})
        h = d['network']
        self.assertAlmostEqual(np.median(h['gain_db']), -6.0206, delta=.05)
        self.assertAlmostEqual(np.median(h['delay']), 4/4096, delta=2e-5)
        a = b+np.roll(b,4)
        d = capture(a,b,scheme='analog',analysis={'taps':5})
        self.assertAlmostEqual(d['sounder']['rms'], 2/4096)
        self.assertAlmostEqual(d['sounder']['bw50'], 4096/12, delta=4)
        a = b*np.exp(2j*np.pi*7*np.arange(len(b))/4096)
        d = capture(a,b,scheme='analog',analysis={'taps':1})
        self.assertEqual(d['sounder']['doppler']['peak'],7)

    def test_protocol_modes(self):
        g = dict(kind='uart', text='ABC', snr=120)
        options = dict(channels=[dict(source='generator')], generator=g, sps=8, scheme='bits')
        d = measure(options)['protocol']
        self.assertEqual(d['mode'],'uart')
        self.assertEqual(d['hex'][:8],'41 42 43')
        g['kind']='rs1'
        options['count']=(4*(9+3)*10+3)*8
        d = measure(options)['protocol']
        self.assertEqual(d['mode'],'rs1')
        self.assertEqual((d['accepted'], d['retries'], d['missing'], d['crc_errors']), (3,1,1,1))
        packets=packetize(np.arange(192)%2, 8)
        stream=np.concatenate([packets[i]['wire'] for i in (0,0,2)])
        d = capture(stream, scheme='bits', analysis={'protocol':'packet'})['protocol']
        self.assertEqual((d['accepted'], d['retries'], d['missing'], d['crc_errors']), (2,1,1,0))
        wire = b''.join(encode_frame(np.array([1,0,1]), i) for i in (65535,0))
        data = [1,1]
        for byte in wire:
            data.extend([0,*[(byte>>i)&1 for i in range(8)],1])
        wrapped = capture(np.repeat(data,4), scheme='bits', sps=4)['protocol']
        self.assertEqual((wrapped['accepted'],wrapped['missing']), (2,0))

    def test_sparse_and_partial(self):
        for n in (1,8,20,64,256):
            d=capture(np.zeros(n), np.zeros(n), scheme='analog')
            self.assertIsNone(d['vector'])
            self.assertIsNone(d['jitter'])
        with self.assertRaises(ValueError):
            capture(np.ones(32), analysis={'protocol':'raw'})


if __name__=='__main__':
    unittest.main()
