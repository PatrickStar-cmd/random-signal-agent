"""Exercise receiver identification without exposing modulation or source bits."""
from pathlib import Path
import base64
import binascii
import io
import json
import sys
import unittest

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communication_capture as capture, communication_capture_dsp as rx
from src import communication_studio as studio, communication_iq as iq
from src.communication_dsp import frequency_modulate
from src.communication_instruments import _generator
from src.communication_workbench_v0412 import run_document


def samples(z,fs=8000):
    return dict(name='外部采样',sample_rate=fs,i=z.real.tolist(),q=z.imag.tolist())


def upload(name,raw,**options):
    result=capture.run(dict(preview=True,file=dict(name=name,data=base64.b64encode(raw).decode(),**options)))
    return result['recording']


class Capture(unittest.TestCase):
    def test_all_modes_scratch_replay(self):
        for scheme in rx.LABELS:
            with self.subTest(scheme=scheme):
                record=capture.run(dict(demo=scheme))
                json.dumps(record,allow_nan=False)
                self.assertEqual(record['identified'],scheme)
                doc=studio.validate_document(dict(document_schema=2,program=record['program']))
                self.assertTrue(studio.describe(doc['program'])['ready'])
                result=run_document(doc)['result']
                self.assertEqual(result['transport'],'iq')
                if scheme in rx.ANALOG:
                    self.assertEqual(result['sink']['kind'],'analog')
                    np.testing.assert_allclose(record['demodulated'][:256],result['sink']['values'])
                else:
                    self.assertEqual(result['sink']['count'],len(record['bits']))
                    self.assertEqual(record['bits'][:256],''.join(map(str,result['sink']['values'])))
                    self.assertAlmostEqual(record['metrics']['evm_percent'],result['metrics']['evm_percent'])
                if scheme=='ofdm':
                    self.assertEqual((record['settings']['nfft'],record['settings']['cp']),(64,16))

    def test_independent_bench(self):
        # Different sampler, timing, phase, CFO and noise from the examples.
        for snr in (24,16,10):
            for kind in rx.LINEAR:
                with self.subTest(kind=kind,snr=snr):
                    z,_,fs=_generator(dict(kind=kind,sample_rate=12000,offset_hz=15.5,snr=snr,sps=8,
                                           phase=14,seed=9093),0,4096)
                    out=capture.run(dict(recording=samples(z,fs)))
                    self.assertEqual(out['identified'],kind)
                    self.assertEqual(out['metrics']['baud'],1500)
                    self.assertAlmostEqual(out['metrics']['cfo_hz'],15.5,delta=.15)
        bits=np.random.default_rng(1124).integers(0,2,size=1024)
        for name in ('fsk2','msk'):
            x=frequency_modulate(bits,name,dict(sps=8))
            out=capture.run(dict(recording=samples(x),reference=''.join(map(str,bits))))
            self.assertEqual(out['identified'],name)
            self.assertEqual(out['metrics']['ber'],0)
        noise=np.random.default_rng(146).normal(size=(2,2048))
        out=capture.run(dict(recording=samples(noise[0]+1j*noise[1])))
        self.assertEqual(out['identified'],'unknown')

    def test_branches_and_settings(self):
        record=capture.run(dict(demo='qpsk',settings=dict(timing=2,eq=5,pll=True,baud=2000)))
        self.assertEqual(record['decision']['eq'],5)
        self.assertEqual(record['details']['method'],'RLS')
        self.assertTrue(record['details']['timing_errors'])
        p=record['program']
        programs=[dict(p,blocks=[p['blocks'][0]]+r['steps']) for r in record['receivers'][:4]]
        compared=studio.compare_branches(programs)
        self.assertEqual(compared['shared_prefix'],[p['blocks'][0]['id']])
        for branch,row in zip(compared['branches'],record['receivers']):
            self.assertAlmostEqual(branch['result']['metrics']['evm_percent'],row['evm_percent'])
        with self.assertRaises(ValueError):
            capture.run(dict(demo='msk',settings=dict(sps=-5)))

    def test_frames(self):
        frames=[]
        for n in range(12):
            body=bytes([0xa5,0xfe,8,n])+b'TEST'
            frames.append(body+binascii.crc_hqx(body,65535).to_bytes(2,'big'))
        bits=np.unpackbits(np.frombuffer(b''.join(frames),dtype=np.uint8))
        result=capture.frames(bits,{})
        self.assertEqual(result['period'],80)
        self.assertTrue(result['preamble'].startswith('10100101'))
        self.assertEqual(result['formats'][0]['crc']['CRC16 CCITT BE'],12)
        self.assertEqual(result['crc_rate'],1.)
        self.assertTrue(result['variable'])

    def test_formats_and_extraction(self):
        x=np.arange(64,dtype=np.int16)
        csv=b't,I,Q\n'+b''.join(f'{k},{k},{-k}\n'.encode() for k in x)
        rec=upload('samples.csv',csv,i_column=2,q_column=3)
        np.testing.assert_equal(rec['q'],-x)
        rec=upload('signal.txt',b'\n'.join(str(k).encode() for k in x),q_column=0)
        np.testing.assert_equal(rec['i'],x)
        iq_rows=np.column_stack([x,-x])
        wav=io.BytesIO()
        wavfile.write(wav,16000,iq_rows)
        rec=upload('stereo.wav',wav.getvalue())
        self.assertEqual(rec['sample_rate'],16000)
        np.testing.assert_allclose(rec['q'],-x/32768)
        rec=upload('raw.iq',iq_rows.astype('>i2').tobytes(),datatype='ci16_be')
        np.testing.assert_allclose(rec['i'],x/32768)
        a,fs,_=capture.demo('qpsk')
        p=capture.run({'demo':'qpsk'})['program']
        sig=iq.export_recording(a,fs,p,p['blocks'][0]['id'],'复符号')
        rec=upload('example.sigmf',base64.b64decode(sig['data']))
        np.testing.assert_allclose(rec['q'],a.imag,rtol=1e-6)
        t=np.arange(4096)/fs
        burst=np.r_[np.zeros(1024),np.exp(2j*np.pi*1024*t[:2048]),np.zeros(1024)]
        report=capture.run(dict(recording=samples(burst),preview=True))['spectrum']
        self.assertEqual(report['bursts'],[[1024,3072]])
        self.assertAlmostEqual(report['bands'][0]['center_hz'],1024,delta=10)
        out=capture.run(dict(recording=samples(burst),offset=1024,count=2048,settings=dict(center=1024,bandwidth=500)))
        self.assertEqual(out['recording']['count'],2048)
        self.assertEqual(out['settings']['center'],1024)


def confusion():
    """Reproducible held-out measurement. The analyzer receives the I/Q pair and sample rate."""
    options=dict(sample_rate=12000,offset_hz=15.5,sps=8,phase=14)
    seeds=[9017,9051,9139]
    levels=[-3,6,10,16,24]
    rows=[]
    def measure(z,expected,seed,snr=None):
        r=capture.run(dict(recording=samples(z,options['sample_rate'])))
        rows.append(dict(expected=expected,snr_db=snr,seed=seed,predicted=r['identified'],
                         best=r['selected'],match=r['metrics']['match']))
    for seed in seeds:
        for snr in levels:
            for kind in rx.LINEAR:
                z,_,_=_generator(dict(options,kind=kind,snr=snr,seed=seed),0,4096)
                measure(z,kind,seed,snr)
        u,v=np.random.default_rng(seed).normal(size=(2,4096))
        measure(u+1j*v,'unknown',seed)
    labels=list(rx.LINEAR)+['unknown']
    outputs=labels+sorted({r['predicted'] for r in rows}-set(labels))
    matrix=[[sum(r['expected']==label and r['predicted']==pred for r in rows) for pred in outputs] for label in labels]
    correct=sum(r['expected']==r['predicted'] for r in rows)
    return dict(generator=options,samples=4096,snr_db=levels,seeds=seeds,expected=labels,predicted=outputs,
                matrix=matrix,correct=correct,total=len(rows),accuracy=correct/len(rows),rows=rows)


if __name__=='__main__':
    if sys.argv[1:]==['--confusion']:
        print(json.dumps(confusion(),indent=2))
    else:
        unittest.main()
