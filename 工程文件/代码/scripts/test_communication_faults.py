"""Reproducible blind captures, signal-level defects and independent receiver tests."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communication_faults as lab, communications as comm


def metrics(signal, chain, truth):
    return lab.receive(signal, chain, truth, plots=False)['metrics']


class FaultExperiments(unittest.TestCase):
    def test_twelve_cases_and_hidden_samples(self):
        cases = lab.catalog()['cases']
        self.assertEqual(len(cases), 12)
        self.assertEqual({case['level'] for case in cases}, {1, 2, 3, 4})
        for case in cases:
            spec = lab.make_spec(dict(case_id=case['id']), 42)
            for seed in (42, 106, 170):
                with self.subTest(case=case['id'], seed=seed):
                    signal, truth = lab.capture(dict(spec, seed=seed))
                    base = metrics(signal, spec['initial'], truth)
                    final = metrics(signal, spec['solution'], truth)
                    self.assertTrue(lab.passed(spec, base, final))
                    if not lab.diagnosis_only(spec):
                        self.assertFalse(lab.passed(spec, base, base))
                        self.assertEqual(final['bit_errors'], 0)
                        self.assertEqual(final['bit_count'], spec['frames'] * 96)

    def test_timed_injection_and_reproducibility(self):
        faults = lab.catalog()['faults']
        self.assertEqual(len(faults), 15)
        clean, original = lab.capture(lab.make_spec(dict(faults=[], frames=4), 36))
        for item in faults:
            with self.subTest(fault=item['id']):
                event = dict(id=item['id'], value=item['value'], start=2, end=3)
                spec = lab.make_spec(dict(faults=[event], frames=4), 36)
                signal, truth = lab.capture(spec)
                self.assertEqual(signal, lab.capture(json.loads(json.dumps(spec)))[0])
                self.assertEqual(truth, original)
                changed = [i+1 for i, (a, b) in enumerate(zip(signal['frames'], clean['frames'])) if a != b]
                self.assertEqual(changed, [2, 3])
                self.assertTrue(lab.passed(spec, metrics(signal, [], truth),
                                           metrics(signal, spec['solution'], truth)))

    def test_receiver_has_only_public_observations(self):
        spec = lab.make_spec(dict(case_id='12'), 42)
        signal, truth = lab.capture(spec)
        data = lab.receive(signal, spec['solution'], frame=2)
        serialized = json.dumps([signal, data], allow_nan=False)
        for key in ('faults', 'payload', 'seed', 'bit_errors', 'ber', 'solution'):
            self.assertNotIn(f'"{key}"', serialized)
        self.assertEqual({p['id'] for p in data['plots']}, set(lab.INSTRUMENTS))
        for p in data['plots']:
            self.assertEqual(len(p['x']), len(p['y']))
        self.assertEqual(data['plots'], lab.receive(signal, spec['solution'], truth, frame=2)['plots'])
        for k, value in data['metrics'].items():
            self.assertEqual(value, metrics(signal, spec['solution'], truth)[k])

    def test_alternative_repairs_and_import(self):
        spec = lab.make_spec(dict(case_id='05'), 42)
        signal, truth = lab.capture(spec)
        base = metrics(signal, [], truth)
        choices = [dict(kind='rx_equalizer', params=dict(algorithm=i)) for i in range(3)]
        for block in choices + [dict(kind='rx_linear')]:
            result = metrics(signal, [block], truth)
            self.assertTrue(lab.passed(spec, base, result))
        spec = lab.make_spec(dict(program=comm.PRESETS['text']['program']), 42)
        self.assertEqual(spec['scheme'], 'bpsk')
        self.assertEqual(spec['source'][0]['kind'], 'text')
        self.assertEqual(spec['faults'][0]['id'], 'awgn')
        self.assertEqual(lab.receive(lab.capture(spec)[0], [])['metrics']['crc_rate'], 1)

    def test_random_and_parameter_limits(self):
        choices = [lab.make_spec(dict(case_id='random', level=4), i) for i in range(8)]
        self.assertEqual(choices[2], lab.make_spec(dict(case_id='random', level=4), 2))
        self.assertGreater(len({s['faults'][0]['id'] for s in choices}), 1)
        self.assertTrue(all(len(s['faults']) == 2 for s in choices))
        for fault in [dict(id='frame', end=9), dict(id='coding', value=2.5), dict(id='other')]:
            with self.assertRaises(ValueError):
                lab.make_spec(dict(faults=[fault]), 1)
        with self.assertRaises(ValueError):
            lab.normalize_blocks([dict(kind='rx_frame', params=dict(threshold=2))])


if __name__ == '__main__':
    unittest.main()
