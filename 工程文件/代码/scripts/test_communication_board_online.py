"""Cross-check online configurations, protocol errors, fidelity and delivery accounting."""
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communications as comm, communication_board_codegen as gen
from src import communication_board_api as api, communication_online_ports as ports


TARGETS = {'tx':{'board':'pico','language':'cpp'},'rx':{'board':'esp32s3','language':'micropython'}}


def project(name, **settings):
    return gen.generate(comm.PRESETS['board_live_'+name]['program'],'cpp','pico',TARGETS,settings=settings)


class OnlineExperiment(unittest.TestCase):
    def test_complete_iq_receiver(self):
        from src import communication_studio
        for k,preset in comm.PRESETS.items():
            if k.startswith('board_live_'):
                original = preset['program']
                partial = {**original,'blocks':[b for b in original['blocks']
                          if not b['kind'].startswith('demod_') and b['kind'] not in comm.PAIRS]}
                restored = communication_studio.complete_receiver(partial)
                self.assertEqual([b['kind'] for b in comm.build(restored)['plan']],
                                 [b['kind'] for b in original['blocks']],k)

    def test_fec_delivery_and_business_crc(self):
        for arq, delivered, repeats in [(0,95,0),(1,100,5)]:
            run = project('arq',arq=arq,trace_frame=20)['batch_reference']
            m = run['metrics']
            self.assertEqual((delivered,repeats,5,0,0),(m['received_frames'],m['retransmissions'],
                             m['business_crc_errors'],m['crc_errors'],m['bit_errors']))
            self.assertEqual(m['fer'],(100-delivered)/100)
            self.assertEqual(run['trace']['injected_errors'],list(range(1,18)))
            self.assertEqual([e['event'] for e in run['frames'][19]['events'] if e['attempt']==1],
                             ['send','received','biz_error']+(['timeout'] if arq else []))
        corrected = project('arq',trace_frame=0)['batch_reference']['trace']
        self.assertEqual((corrected['index'],corrected['errors']),(10,[]))
        self.assertTrue(any(next(iter(corrected['syndromes'].values()))))

    def test_run_uses_first_delivered_iq_frame(self):
        program = project('qpsk',fault=2,fault_first=1)['program']
        result = comm.run(program,comm.build(program)['token'])
        self.assertEqual(result['uart']['display_frame'],2)
        self.assertEqual(result['constellation']['scheme'],'qpsk')
        self.assertEqual(result['constellation']['q'],result['channel']['q'])
        self.assertEqual(result['sink']['reference'],result['sink']['values'])
        losses = project('sweep',loss_ppm=100000)['batch_reference']['frames']
        self.assertEqual(sum(not row['delivered'] for row in losses),15)

    def test_link_crc_loss_and_trace(self):
        damaged = project('bpsk',fault=1,fault_first=2,trace_frame=0)['batch_reference']
        self.assertEqual(damaged['trace']['index'],2)
        self.assertEqual(damaged['metrics']['crc_errors'],1)
        self.assertIsNone(damaged['metrics']['evm_percent'])
        empty = project('awgn',trace_frame=-1,loss_ppm=1000000)['batch_reference']
        self.assertEqual(empty['metrics']['fer'],1)
        self.assertIsNone(empty['metrics']['ber'])
        self.assertIsNone(empty['trace'])
        self.assertFalse(empty['nodes'])

    def test_hot_configuration_and_reproducibility(self):
        p = project('qpsk')
        q = project('qpsk',text='测试 A',precision=12,frames=2,trace_frame=2)
        self.assertEqual(p['artifact_id'],q['artifact_id'])
        self.assertEqual(q['wire_config'][29],'测试 A'.encode().hex())
        self.assertEqual(q['batch_reference']['metrics']['compared_bits'],128)
        self.assertEqual(q['batch_reference']['trace']['index'],2)
        self.assertEqual(project('awgn',seed=15),project('awgn',seed=15))
        for setting in ({'trace_frame':11},{'text':'海'*16},{'precision':9},{'baudrate':9600}):
            with self.assertRaises(gen.BoardCodeError):
                project('qpsk',**setting)

    def test_quantization_and_noise_sweeps(self):
        errors = [project('sweep',snr=x)['batch_reference']['metrics']['ber'] for x in range(0,21,2)]
        self.assertGreater(errors[0],0.1)
        self.assertEqual(errors,sorted(errors,reverse=True))
        self.assertEqual(errors[-1],0)
        evm = [project('quantize',precision=n)['batch_reference']['metrics']['evm_percent'] for n in (8,12,16)]
        self.assertGreater(evm[0],evm[1])
        self.assertGreater(evm[1],evm[2])

    def test_export_and_source_spans(self):
        p = project('conv')
        with ZipFile(BytesIO(api.source_zip(p).body)) as archive:
            meta = json.loads(archive.read('experiment.json'))
            self.assertEqual(meta['wire_config'],p['wire_config'])
            for role,ep in p['endpoints'].items():
                guide = archive.read(role+'/README.txt').decode()
                for line in ports.commands(ep,'000000000001'):
                    self.assertIn(line,guide)
            for key,span in p['source_map'].items():
                line = archive.read(span['file']).decode().splitlines()[span['start']-1]
                self.assertIn(key,line)
        self.assertTrue(p['batch_reference']['trace']['viterbi'])

    def test_connection_checks_and_wrong_firmware(self):
        p = project('qpsk')
        with patch.object(ports.device,'devices',return_value={'tools':{}}):
            result = ports.measure(p,{},probe=True)
            self.assertFalse(result['ok'])
            self.assertIn('USB',result['checks'][-1]['detail'])
        from unittest.mock import Mock
        port = Mock()
        with patch.object(ports.device,'_records',return_value=iter([{'type':'hello','protocol':3}])):
            with self.assertRaisesRegex(ValueError,'固件'):
                ports.run_ports(p,{'tx':port,'rx':port},'000000000001')
        port.write.assert_called_once_with(b'HELLO 000000000001\n')
