"""Generated receivers consume the same ADC stream over a desktop USB console."""
from contextlib import contextmanager
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.test_communication_board_batch import ProcessPort
from src import communication_board_codegen as gen, communications
from src import communication_board_wave as wave, communication_online_ports as ports
from src import communication_wave_capture as capture
from src import joint_calibration, joint_validation

# Substitute PWM registers, ADC reads and the hardware clock only.
CPP = """
static unsigned registers[2]={512,512};
static void init_outputs() {}
static void init_inputs() {}
static void duty(unsigned i,unsigned v){ registers[i]=v; }
static int sample(unsigned i){ return 4*registers[i]; }
"""
MPY = """
import types
class Axis:
    def __init__(self,pin,**kw): self.axis=pin%2
    def duty_u16(self,d): levels[self.axis]=d
    def read_u16(self): return levels[self.axis]
levels=[32768,32768]
timer=0
def advance(n=1):
    global timer
    timer+=n
    return timer
time.ticks_us=advance
time.sleep_us=advance
time.ticks_add=lambda a,b:a+b
sys.modules['machine']=types.SimpleNamespace(Pin=int,ADC=Axis,PWM=Axis)
"""


@contextmanager
def fixture(ep):
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        files=ep['files'].copy()
        if ep['language']=='cpp':
            (folder/'wave.hpp').write_text(files['wave.hpp'],encoding='utf8')
            io=files['wave_io.hpp']
            (folder/'wave_io.hpp').write_text(CPP+io[io.index('static IQ read_axes()'):],encoding='utf8')
            files['main.cpp']='#include <chrono>\n#include <thread>\n'+files['main.cpp'].replace(
                'return clock_ms() * 1000;', 'static uint32_t tick=0; return ++tick;')
        else:
            files['main.py']=files['main.py'].replace('def wave_open():',MPY+'\ndef wave_open():')
        port=ProcessPort(folder,{**ep,'files':files},folder/'unused',folder/'unused')
        try:
            yield {ep['role']:port}
        finally:
            port.close()


class CaptureTests(unittest.TestCase):
    languages = ['micropython']+(['cpp'] if shutil.which('g++') else [])

    def test_bridge_keeps_both_sides_and_attempts(self):
        from src.communication_online_run import merge_traces
        tx=dict(index=1,attempt=1,nodes={'link':[0]},timings_us={},viterbi={},syndromes={})
        rx={**tx,'nodes':{'link':[1]}}
        trace=merge_traces(tx,rx)
        self.assertEqual(trace['nodes']['link'],[1])
        self.assertEqual(trace['endpoints']['tx']['nodes']['link'],[0])
        trace=merge_traces(tx,{**rx,'attempt':2})
        self.assertEqual(trace['nodes']['link'],[0])
        self.assertEqual(trace['endpoints']['rx']['attempt'],2)

    def test_receive_only(self):
        program=communications.PRESETS['board_hw_receiver']['program']
        for lang in self.languages:
            target={'board':'pico','language':lang}
            project=gen.generate(program,lang,'pico',{'tx':target,'rx':target})
            samples=[list(pair) for pair in project['expected']['trace']['wave']['samples']]
            for p in samples[140:144]:
                p[0]*=-1
            with self.subTest(language=lang),fixture(project['endpoints']['rx']) as io:
                report=ports.run_ports(project,io,'01abcdef4567',replay=samples)
                self.assertEqual(report['source'],'board_replay')
                self.assertEqual(set(report['receipts']),{'rx'})
                self.assertEqual(report['receipts']['rx']['replay']['count'],308)
                self.assertEqual(report['metrics']['bit_errors'],0)
                self.assertEqual(next(iter(report['syndromes'].values()))[0],5)
                trace=report['trace']
                self.assertEqual(trace['endpoints']['tx']['origin'],'reference')
                expected=wave.replay(project,project['wire_config'],trace['wave']['samples'])[1]
                np.testing.assert_allclose(trace['wave']['injected'],expected['wave']['injected'],atol=1e-7)
                item=joint_validation.record(project,report,origin='replay')
                item['replay_samples']=samples
                self.assertIsNone(joint_validation.validate(item)['first'])
                with self.assertRaisesRegex(ValueError,'CRC32'):
                    capture.upload(project['endpoints']['rx'],samples,'n','t',lambda line:{'count':16,'crc32':0})

    def test_counts_and_continuous_clock(self):
        for lang in self.languages:
            project=gen.generate(communications.PRESETS['board_hw_wave']['program'],lang,'pico',
                                 settings={'rate':75,'sps':8})
            with self.subTest(language=lang),fixture(project) as io:
                run=ports.run_ports(project,io,'320000500000')
                w=run['trace']['wave']
                r=w['acquisition']
                self.assertEqual(r['sample_rate'],600)
                np.testing.assert_allclose(capture.normalized(r),w['samples'],atol=1e-8)
                t=np.asarray(w['tx_acquisition']['timestamps_us'])
                error=t-np.arange(len(t))*1e6/600
                self.assertLessEqual(np.ptp(error[1:]),1)
                clock=ports.run_ports(project,io,'320000500001',calibrate=True)
                self.assertEqual(clock['edges'],capture.EDGES)
                self.assertEqual(len(clock['samples']),4096)
                self.assertEqual(clock['acquisition']['missed_deadlines'],0)
                shifts=np.subtract(clock['acquisition']['edge_us'],clock['tx_acquisition']['edge_us'])
                self.assertLess(np.max(np.abs(shifts)),30)
                self.assertEqual(np.flatnonzero(np.diff(np.sign(np.array(clock['sent'])[:,0]))).tolist(),
                                 [n-1 for n in capture.EDGES])
                result=joint_calibration.calibrate({'source':'board','record':clock})
                self.assertAlmostEqual(result['ppm'],0,delta=1)
                self.assertEqual(result['mode'],'edge')
