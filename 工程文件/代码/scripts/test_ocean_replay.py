"""Public preamble, independent payloads, frozen NLMS and real Black channel replay."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import ocean_replay as ocean


class OceanTest(unittest.TestCase):
    def test_frozen_training_and_identical_repeat(self):
        first = ocean.run({})
        self.assertEqual(first, ocean.run(first['config']))
        train, test = first['training'], first['holdout']
        self.assertNotEqual(train['seed'], test['seed'])
        self.assertNotEqual(train['noise_seed'], test['noise_seed'])
        self.assertLess(train['start_s'] + train['duration_s'], test['start_s'])
        self.assertEqual(train, ocean.run({'test_source':'coast', 'snr_db':-4})['training'])
        self.assertEqual(test, ocean.run({'taps':11, 'step':.3})['holdout'])
        self.assertAlmostEqual(10*np.log10(test['signal_power']/test['noise_power']), test['snr_db'])
        direct, nlms = first['receivers']
        self.assertGreater(direct['bit_errors'], nlms['bit_errors'])
        self.assertGreater(nlms['throughput'], direct['throughput'])
        self.assertEqual(first['frames'][direct['first_failure']-1]['direct']['first'],
                         first['frames'][direct['first_failure']-1]['direct']['indices'][0])
        for r in first['receivers']:
            self.assertAlmostEqual(r['throughput']*test['duration_s'], (1-r['per'])*test['count']*first['payload'])
        json.dumps(first, allow_nan=False)

    def test_lost_frames_and_boundaries(self):
        test = ocean.run({'snr_db':-30})
        for r in test['receivers']:
            self.assertEqual(r['lost'], test['holdout']['count'])
            self.assertEqual(r['per'], 1)
            self.assertEqual(r['throughput'], 0)
            self.assertIsNone(r['ber'])
        for bad in [{'taps':6}, {'test_start':2.1}, {'test_source':'other'}, {'element':8}]:
            with self.assertRaises(ValueError):
                ocean.run(bad)

    @unittest.skipUnless(ocean.run({'action':'catalog'})['available'], '需本地 UWA Channels Black 数据')
    def test_black_replay(self):
        import uwa_channels as uwa

        with self.subTest('deterministic channel and noise'):
            args = dict(train_source='black', test_source='black', element=3, snr_db=6)
            previous = np.random.get_state()
            result = ocean.run(args)
            self.assertEqual(result, ocean.run(args))
            for old, new in zip(previous, np.random.get_state()):
                np.testing.assert_array_equal(old, new)
        self.assertEqual(result['holdout']['start_index'], 20*25000)
        self.assertGreater(result['receivers'][0]['capture_rate'], .5)
        # Black's strongest recorded tap, corrected for the output lead used by replay().
        with uwa.load_channel(str(ocean._cache()/'black.mat')) as channel:
            h = channel['h_hat'][20*125, args['element']]
            drift = channel['phi_hat'][20*25000] * 25000/(2*np.pi*ocean.FC)
            expected = np.argmax(h['real']**2+h['imag']**2)+np.ceil(drift.max())-drift[args['element']]
        first = result['frames'][0]
        self.assertTrue(first['captured'])
        arrival = (first['sample']-ocean.GUARD*ocean.SPS)*25000/ocean.FS
        self.assertLess(abs(arrival-expected), 2)
        self.assertNotEqual(result['holdout']['rx_hash'], ocean.run({**args,'element':7})['holdout']['rx_hash'])
        json.dumps(result, allow_nan=False)


if __name__ == '__main__':
    unittest.main()
