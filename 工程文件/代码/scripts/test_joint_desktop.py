"""Exercise desktop receiver generation and the local-only board actions."""
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communication_board_api as api


def request(client='127.0.0.1', host=b'localhost', origin=b'http://localhost'):
    return Request(dict(type='http', method='POST', path='/',
                        client=(client, 5555), headers=[(b'host',host),(b'origin',origin)]))


class DesktopTests(unittest.IsolatedAsyncioTestCase):
    async def check_receiver(self, language):
        control = await api.dispatch('joint', request(), dict(op='demo', case='front'))
        original = control['record']
        samples = [list(pair) for pair in original['result']['trace']['wave']['samples']]
        result = await api.dispatch('desktop', request(), dict(
            language=language, program=original['document']['program'], samples=samples))
        self.assertEqual(result['origin'], 'desktop')
        self.assertEqual(result['project']['endpoints']['rx']['language'], language)
        self.assertEqual(result['replay_samples'], samples)
        review = await api.dispatch('joint', request(), dict(op='check', record=result, peer=original))
        score = review['score']
        self.assertIsNone(score['peer']['first'])
        self.assertEqual((score['first']['side'], score['first']['first']), ('front',140))
        self.assertEqual(score['trace']['received'], '1110100')
        self.assertEqual(score['trace']['syndrome'], 5)
        self.assertEqual(score['trace']['corrected'], '1110000')
        self.assertTrue(score['delivery']['crc'])
        self.assertEqual((score['delivery']['errors'],score['delivery']['compared']), (0,32))

    @unittest.skipUnless(shutil.which('g++'), 'C++17 compiler required')
    async def test_cpp_receiver(self):
        await self.check_receiver('cpp')

    async def test_micropython_receiver(self):
        await self.check_receiver('micropython')

    async def test_local_device_actions(self):
        case = await api.dispatch('joint', request(), dict(op='demo', case='loop'))
        record = case['record']
        samples = [list(pair) for pair in record['result']['trace']['wave']['samples']]
        args = dict(document=record['document'], device_id='test', samples=samples)
        with patch.object(api.ports, 'measure', return_value=record['result']) as measure:
            result = await api.dispatch('adc-replay', request(), args)
            self.assertEqual(result['origin'], 'replay')
            self.assertEqual(result['replay_samples'], samples)
            self.assertEqual(measure.call_args.args[1], {'single':'test'})
            self.assertEqual(measure.call_args.kwargs, {'replay':samples})
            measure.return_value = {'source':'board_calibration'}
            result = await api.dispatch('calibration', request(), args)
            self.assertEqual(result, measure.return_value)
            self.assertEqual(measure.call_args.kwargs, {'calibrate':True})
            with self.assertRaisesRegex(ValueError,'长度'):
                await api.dispatch('adc-replay', request(), {**args,'samples':samples[:-1]})
            self.assertEqual(measure.call_count, 2)
        with self.assertRaisesRegex(ValueError,'长度'):
            await api.dispatch('desktop', request(), dict(program=record['document']['program'],
                                                          language='micropython', samples=samples[:-1]))

    async def test_local_execution_boundary(self):
        remote = request(client='192.0.2.1')
        with patch.object(api, 'run_in_threadpool') as worker:
            for req in (remote, request(host=b'lab.test',origin=b'http://lab.test'), request(origin=b'http://lab.test')):
                for action in ('desktop', 'adc-replay', 'calibration'):
                    response = await api.dispatch(action, req, {})
                    self.assertEqual(response.status_code, 403)
            worker.assert_not_called()
        analysis = await api.dispatch('joint', remote, dict(op='timing', source='demo', count=236))
        self.assertEqual(analysis['mode'], 'frame')


if __name__ == '__main__':
    unittest.main()
