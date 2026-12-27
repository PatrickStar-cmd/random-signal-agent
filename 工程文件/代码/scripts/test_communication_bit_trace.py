"""Check 1-based signal provenance against the normal desktop receiver."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communications as c
from src.communication_bit_trace import trace


def follow(program, **params):
    record = trace({'document': {'document_schema': 2, 'program': program}, **params})
    json.dumps(record, allow_nan=False)
    return record


class TestBitTrace(unittest.TestCase):
    def test_bit_and_word_positions(self):
        for scheme, width in [('bpsk', 1), ('qpsk', 2), ('qam16', 4)]:
            program = c.preset(['bit_pattern', 'hamming_encode', 'interleave', 'mod_'+scheme,
                                'ideal', 'demod_'+scheme, 'deinterleave', 'hamming_decode', 'sink'],
                               {0: {'pattern': '00111001101'}, 2: {'columns': 5}, 6: {'columns': 5}})
            t = follow(program, bit=11)
            self.assertEqual(t['errors'], [])
            self.assertEqual([r['position'] for r in t['stages']],
                             [11, 20, 24, 24//width, 24//width, 24, 20, 11, 11])
            self.assertEqual(t['symbol']['lane'], width)
            self.assertEqual(t['symbol']['decided'][-1], '1')
            self.assertIsNone(t['first_error'])

    def test_corrected_and_miscorrected(self):
        t = follow(c.PRESETS['board_hamming_fault']['program'], bit=2)
        self.assertEqual((t['sent'], t['received'], t['symbol']), (0, 0, None))
        self.assertEqual(t['stages'][-2]['wrong'], [5])
        self.assertEqual(t['stages'][-2]['remaining'], [])
        p = c.preset(['bit_pattern', 'hamming_encode', 'uart_loopback', 'bit_flip',
                      'bit_flip', 'hamming_decode', 'sink'],
                     {0: {'pattern': '1011'}, 3: {'position': 1}, 4: {'position': 2}})
        t = follow(p)
        self.assertEqual(t['bit'], 1)
        self.assertEqual(t['errors'], [1])
        self.assertEqual(t['first_error'], t['stages'][3]['id'])
        self.assertEqual(t['first_bit_error'], t['stages'][5]['id'])
        self.assertEqual(t['stages'][-2]['syndrome'], 3)
        self.assertEqual(t['stages'][-2]['remaining'], [1, 2, 3])

    def test_noisy_compensated_decision_outside_preview(self):
        p = c.preset(['random_bits', 'mod_qpsk', 'phase_shift', 'awgn', 'demod_qpsk', 'sink'],
                     {0: {'count': 16381}, 2: {'degrees': 90}, 3: {'esn0_db': 0}})
        t = follow(p, bit=16381)
        direct = c.run(p, t['token'])
        s, sink = t['symbol'], direct['sink']
        self.assertEqual(t['errors'], [j+1 for j, (x, y) in enumerate(zip(sink['reference'], sink['values'])) if x != y])
        self.assertEqual(s['number'], 8191)
        self.assertEqual(s['window']['rx'][-1], s['rx'])
        self.assertEqual(int(s['decided'][0]), sink['values'][-1])
        np.testing.assert_allclose(s['decision'], [s['rx'][1], -s['rx'][0]])
        self.assertEqual(follow(p)['bit'], t['errors'][0])

    def test_concatenated_sources(self):
        p = c.preset(['bit_pattern', 'bit_pattern', 'mod_bpsk', 'ideal', 'demod_bpsk', 'sink'],
                     {0: {'pattern': '0110'}, 1: {'pattern': '1011'}})
        t = follow(p, bit=7)
        self.assertEqual(t['stages'][0]['id'], p['blocks'][1]['id'])
        self.assertEqual(t['stages'][0]['position'], 3)
        self.assertEqual(t['symbol']['number'], 7)
        self.assertEqual(t['symbol']['sent'], '1')

    def test_invalid_inputs(self):
        p = c.PRESETS['digital']['program']
        for args in [{'bit': -1}, {'bit': 1.5}, {'bit': 513}, {'token': 'changed'}]:
            with self.assertRaises(ValueError):
                follow(p, **args)
        with self.assertRaises(ValueError):
            follow(c.PRESETS['board_link_batch']['program'])


if __name__ == '__main__':
    unittest.main()
