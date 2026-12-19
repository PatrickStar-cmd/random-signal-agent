"""Run generated online firmware with separate USB consoles and two UART byte streams."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from numpy.testing import assert_allclose

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.test_communication_board_batch import ProcessPort
from src import communication_board_codegen as codegen, communications
from src.communication_online_ports import run_ports


def project_for(name, tx, rx, **settings):
    targets = {'tx': {'board': 'pico', 'language': tx},
               'rx': {'board': 'esp32s3', 'language': rx}}
    program = communications.PRESETS['board_live_' + name]['program']
    return codegen.generate(program, tx, 'pico', targets, settings=settings)


@contextmanager
def connected(project, root):
    forward, reverse = root / 'forward.uart', root / 'reverse.uart'
    forward.write_bytes(b'')
    reverse.write_bytes(b'')
    with ExitStack() as stack:
        ports = {}
        for role, endpoint in project['endpoints'].items():
            streams = (reverse, forward) if role == 'tx' else (forward, reverse)
            port = ProcessPort(root / endpoint['artifact_id'], endpoint, *streams)
            stack.callback(port.close)
            ports[role] = port
        yield ports


class OnlineMatrixTests(unittest.TestCase):
    def test_preset_matrix(self):
        names = ('bpsk', 'qpsk', 'qam16', 'awgn', 'phase', 'dbpsk', 'conv', 'interleave',
                 'scramble', 'arq', 'sweep', 'quantize')
        languages = [('cpp', 'micropython'), ('micropython', 'cpp')] if shutil.which('g++') else [
            ('micropython', 'micropython')]
        with tempfile.TemporaryDirectory() as tmp:
            for name in names:
                settings = dict(frames=3, interval_ms=0, trace_frame=1)
                if name == 'arq':
                    settings.update(burst_first=1, burst_every=1, trace_frame=2)
                for tx, rx in languages:
                    with self.subTest(preset=name, tx=tx, rx=rx):
                        project = project_for(name, tx, rx, **settings)
                        with connected(project, Path(tmp)) as ports:
                            actual = run_ports(project, ports, '12345678fffe')
                        self.assertTrue(actual['matches_reference'])
                        self.assertEqual([f['sequence'] for f in actual['frames']], [65534, 65535, 0])
                        self.assertEqual(actual['trace']['index'], settings['trace_frame'])
                        reference = project['batch_reference']['trace']
                        for key, values in reference['nodes'].items():
                            assert_allclose(actual['nodes'][key], values, atol=1e-7, err_msg=key)
                        for key in ('syndromes', 'viterbi'):
                            self.assertEqual(actual['trace'][key], reference[key])
                        expected = project['batch_reference']['metrics']
                        for key in ('compared_bits', 'bit_errors', 'business_crc_errors', 'retransmissions'):
                            self.assertEqual(actual['metrics'][key], expected[key], key)
                        if name == 'arq':
                            self.assertEqual(actual['metrics']['business_crc_errors'], 1)
                            self.assertEqual(actual['metrics']['received_frames'], 3)

    def test_probe_then_reconfigure_the_same_programs(self):
        rx = 'cpp' if shutil.which('g++') else 'micropython'
        first = project_for('qpsk', 'micropython', rx, frames=2, interval_ms=0)
        changed = project_for('qpsk', 'micropython', rx, frames=3, interval_ms=0, text='在线调参',
                              precision=12, arq=1, fault=3, fault_first=1, trace_frame=0)
        self.assertEqual(first['artifact_id'], changed['artifact_id'])
        with tempfile.TemporaryDirectory() as tmp, connected(first, Path(tmp)) as ports:
            probe = run_ports(first, ports, 'ab1200000001', probe=True)
            self.assertTrue(probe['ok'])
            self.assertTrue(all(check['ok'] for check in probe['checks']))
            self.assertTrue(run_ports(first, ports, 'ab1200000002')['matches_reference'])
            result = run_ports(changed, ports, 'ab1200000003')
        self.assertTrue(result['matches_reference'])
        self.assertEqual(result['metrics']['duplicates'], 1)
        self.assertEqual(result['metrics']['received_frames'], 3)
        self.assertEqual(result['trace']['index'], 1)
        for row in result['frames']:
            self.assertEqual(bytes.fromhex(row['sink_hex']).decode('utf8'), '在线调参')


if __name__ == '__main__':
    unittest.main()
