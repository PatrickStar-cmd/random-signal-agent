"""SigMF keeps the original ADC inputs, never the display trace or aligned predictions."""
import base64
import io
import json
from pathlib import Path
import sys
import tarfile
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communication_iq as iq, joint_calibration as lab, joint_recording as recording
from src.joint_validation import demo


def unpack(item):
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(item['data']))) as stream:
        raw = stream.extractfile('recording.sigmf-data').read()
        meta = json.load(stream.extractfile('recording.sigmf-meta'))
    return np.frombuffer(raw,'<f8').reshape(-1,2),meta


class RecordingTests(unittest.TestCase):
    def test_adc_precedes_software_distortions(self):
        item = demo('front')
        item.update(offset=200,global_index=3072)
        w = item['result']['trace']['wave']
        w['acquisition'] = dict(valid_start=4,valid_end=308,measured_sample_rate=199.9)
        archive = recording.export(dict(record=item))
        data,meta = unpack(archive)
        np.testing.assert_array_equal(data,w['samples'])
        self.assertEqual(meta,archive['metadata'])
        self.assertEqual(meta['global']['randomsign:valid'],[4,308])
        self.assertEqual(meta['global']['core:sample_rate'],200)
        self.assertEqual(meta['captures'][0]['core:global_index'],3072)
        self.assertEqual(meta['annotations'][-1]['core:sample_start'],332)
        restored = iq.import_recording(archive['data'],name=archive['filename'])
        self.assertEqual(restored['window'],[200,508])
        self.assertEqual(restored['metadata'],meta)

    def test_pilot_uses_all_samples_and_records_held_out_anchors(self):
        p = dict(source='demo',count=4096,ppm=-100)
        result = lab.calibrate(p)
        data,meta = unpack(recording.export(dict(input=p,result=result)))
        np.testing.assert_array_equal(data,lab._clock_demo(p)['y'])
        marks = {m['core:label']:m['core:sample_start'] for m in meta['annotations']}
        self.assertEqual(marks['独立复验'],result['held_start'])
        self.assertEqual(marks['锚点 1'],round(result['anchors'][0]['n']))

    def test_time_gaps_and_continuous_capture_marks(self):
        stamps = np.arange(4096)*1250
        stamps[2500:] += 7500
        p = dict(source='pairs',**lab._clock_demo({}),timestamps_us=stamps.tolist(),offset=700,
                 annotations=[{'core:sample_start':701,'core:label':'原始标注'}])
        archive = recording.export(dict(input=p,result=lab.calibrate(p)))
        meta = archive['metadata']
        self.assertEqual(meta['global']['randomsign:valid'],[0,2500])
        self.assertEqual(meta['captures'][1]['core:global_index'],3206)
        self.assertIn(p['annotations'][0],meta['annotations'])
        p['captures'] = [meta['captures'][0],{'core:sample_start':1000},meta['captures'][1]]
        archive = recording.export(dict(input=p,result=lab.calibrate(p)))
        for segment,window,n in [(0,[700,3200],0),(1,[3200,4796],2500)]:
            restored = iq.import_recording(archive['data'],name=archive['filename'],segment=segment)
            self.assertEqual(restored['window'],window)
            self.assertEqual(len(restored['segments']),2)
            self.assertEqual(restored['total_count'],4096)
            x = iq.samples(restored['program']['blocks'][0]['params'])
            np.testing.assert_allclose(x[0],complex(*p['y'][n]),rtol=1e-6)
        with self.assertRaisesRegex(ValueError,'采集段'):
            iq.import_recording(archive['data'],name=archive['filename'],segment=2)


if __name__=='__main__':
    unittest.main()
