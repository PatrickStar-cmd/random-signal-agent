"""Frozen joint validation of the same bit, symbol, codeword and ADC window."""
from binascii import crc32
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communication_board_codegen as gen, communications as c
from src.joint_lab import analyze
from src.joint_validation import demo, record, validate


class JointValidationTests(unittest.TestCase):
    def test_same_repaired_bit_different_origin(self):
        clean = demo('clean')
        self.assertIsNone(validate(clean)['first'])
        for case,side,start,stop,replayed in [('front','front',140,143,'1110100'),('decision','rx',5,5,'1110000')]:
            result = validate(json.loads(json.dumps(demo(case))))
            first,trace,delivery = (result[k] for k in ('first','trace','delivery'))
            self.assertEqual((first['side'],first['first'],first['last']),(side,start,stop))
            self.assertEqual([trace[k] for k in ('sample_start','sample_end','symbol','bit','bit_end','word','syndrome')],
                             [140,143,3,5,6,1,5])
            self.assertEqual((trace['replayed'],trace['received'],trace['corrected']),(replayed,'1110100','1110000'))
            self.assertTrue(trace['repaired'] and delivery['crc'] and delivery['locked'])
            self.assertEqual((delivery['errors'],delivery['compared']),(0,32))
            json.dumps(result,allow_nan=False)

    def test_adc_replay_ignores_reference_labels(self):
        item = demo('front')
        before = validate(item)
        for key in item['reference']['trace']['nodes']:
            item['reference']['trace']['nodes'][key] = []
        after = validate(item)
        self.assertEqual(before,after)
        self.assertTrue(all(s['status']=='pass' for s in after['stages'] if s['side']=='rx'))

    def test_frozen_tolerance_and_missing_probe(self):
        item = demo('clean')
        nodes = item['result']['trace']['nodes']
        del nodes['block-6']
        nodes['block-7'][2] = [nodes['block-7'][2][0]+1.2e-6,nodes['block-7'][2][1]]
        self.assertIsNone(validate(item)['first'])
        result = validate(item,rtol=0)
        self.assertEqual(result['first']['first'],3)
        self.assertEqual(result['first']['missing'],['板端载波恢复'])
        self.assertEqual(result['thresholds'],dict(atol=1e-6,rtol=0))
        # Changing numerical tolerances cannot suppress a discrete decision mismatch.
        self.assertEqual(validate(demo('decision'),atol=10)['first']['first'],5)

    def test_firmware_pairing_checks_actual_input_and_parameters(self):
        x,y = demo('clean'),demo('language')
        paired = validate(x,peer=y)
        self.assertNotEqual(paired['artifact_id'],paired['peer']['artifact_id'])
        self.assertIsNone(paired['peer']['first'])
        self.assertEqual(validate(x,peer=demo('decision'))['peer']['first']['first'],5)
        with self.assertRaisesRegex(ValueError,'接收输入'):
            validate(x,peer=demo('front'))
        y['settings']['sps'] = 8
        with self.assertRaisesRegex(ValueError,'接收参数'):
            validate(y)
        x['result']['trace']['attempt'] = 2
        with self.assertRaisesRegex(ValueError,'尝试次数'):
            validate(x)

    def test_replay_receipts_bind_upload_and_runtime_fields(self):
        item = demo('clean')
        result,project = item['result'],item['project']
        result.update(source='board_replay',nonce='000000000001')
        samples = result['trace']['wave']['samples']
        item.update(origin='replay',replay_samples=samples.copy())
        wire = project['wire_config'].copy()
        wire[26] = 2
        receipt = dict(**project['endpoints']['rx'],role='rx',nonce=result['nonce'],wire_config=wire,
                       token=sha256(' '.join(map(str,wire)).encode()).hexdigest()[:8],
                       replay=dict(format='<dd',count=len(samples),crc32=crc32(np.asarray(samples,'<f8').tobytes())))
        result['receipts'] = {'rx':receipt}
        self.assertIsNone(validate(item)['first'])
        item['replay_samples'][1] = [0,1]
        with self.assertRaisesRegex(ValueError,'接收回执'):
            validate(item)
        receipt['token'] = '00000000'
        with self.assertRaisesRegex(ValueError,'运行回执'):
            validate(item)

    def test_trigger_padding_and_adc_counts(self):
        item = demo('loop')
        item['origin'] = 'device'
        acq = item['result']['trace']['wave']['acquisition']
        acq['valid_start'] = 4
        acq['counts'] = acq['counts'][4:]
        acq['counts'][2][0] += 1
        score = validate(item)
        front = next(s for s in score['stages'] if s['side']=='front')
        self.assertEqual((front['status'],front['count']),('measure',264))
        self.assertEqual((score['first']['side'],score['first']['first']),('rx',6))

    def test_uart_hole_and_retry_preserve_indices(self):
        item = demo('uart')
        d = validate(item)['delivery']
        self.assertEqual((d['compared'],d['received_frames'],d['coverage'],d['ber']),(288,9,.9,0))
        self.assertEqual([(r['index'],r['status']) for r in d['frames'] if r['attempt']==2],
                         [(4,'lost'),(8,'delivered')])
        del item['result']['frames'][5]
        d = validate(item)['delivery']
        self.assertEqual((d['missing_records'],d['missing'],d['errors']),(1,64,0))
        self.assertEqual(d['frames'][-1]['index'],10)

    def test_selecting_another_attempt_keeps_its_own_wire_and_sink(self):
        item = demo('uart')
        for index,attempt,delivered in [(4,2,False),(8,1,False),(8,2,True)]:
            item['selection'] = dict(index=index,attempt=attempt)
            score = validate(item)
            self.assertEqual((score['frame'],score['attempt']),(index,attempt))
            stages = {s['kind']:s for s in score['stages']}
            self.assertEqual(stages['mod_bpsk']['status'],'missing')
            self.assertEqual(stages['sink']['status'],'pass' if delivered else 'missing')
            self.assertEqual('received' in stages,delivered)
            self.assertEqual(score['delivery']['coverage'],.9)

    def test_legacy_digital_and_interleaved_packets(self):
        target = dict(board='pico',language='cpp')
        for name in ['board_hamming_fault','board_live_interleave','board_live_arq','board_scope_receiver']:
            doc = c.PRESETS[name]['program']
            project = gen.generate(doc,'cpp','pico',dict(tx=target,rx=target))
            score = validate(record(project,document=dict(program=doc)))
            self.assertIsNone(score['first'])
            if name in ('board_hamming_fault','board_live_interleave'):
                self.assertTrue(score['trace']['repaired'])

    def test_rerun_changes_only_receiver(self):
        item = demo('front')
        edited = deepcopy(item['document']['program'])
        edited['blocks'].pop(7)
        edited['blocks'].insert(5,dict(id='dc',kind='board_dc',params={}))
        request = dict(op='rerun',record=item,program=edited,atol=1e-5)
        comparison = analyze(request)['comparison']
        status = {s['kind']:s['status'] for s in comparison['stages']}
        self.assertEqual((status['board_dc'],status['board_equalizer']),('added','missing'))
        self.assertEqual((status['wave_link'],status['injected']),('pass','pass'))
        self.assertEqual(comparison['first']['block_id'],'block-5')
        self.assertEqual(comparison['thresholds']['atol'],1e-5)
        edited['blocks'][4]['params']['echo'] = .2
        with self.assertRaisesRegex(ValueError,'软件扰动'):
            analyze(request)

    def test_regression_runs_pc_model_again(self):
        item = demo('decision')
        item['thresholds'] = dict(atol=1e-7,rtol=0)
        request = dict(op='regression',record=item)
        self.assertFalse(analyze(request)['comparison']['changed'])
        item['reference']['trace']['nodes']['block-8'][2] ^= 1
        result = analyze(request)['comparison']
        self.assertEqual(result['thresholds'],item['thresholds'])
        self.assertEqual(result['first']['first'],3)
        self.assertEqual(result['delivery']['errors'],0)
        self.assertFalse(analyze(dict(op='regression',record=demo('uart')))['comparison']['changed'])


if __name__=='__main__':
    unittest.main()
