"""Exercise training acquisition, PWM/ADC processing, and USB traces on a virtual wire."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_board_codegen as gen, communication_studio as studio
from src import communication_online_ports as ports, communication_wave_dsp as dsp
from src.communication_board_api import source_zip


def project(name, **settings):
    entry = c.PRESETS['board_hw_'+name]
    return gen.generate(entry['program'],'cpp','pico',entry.get('targets'),settings=settings)


class HardwareTests(unittest.TestCase):
    def test_all_hardware_examples(self):
        for key,item in c.PRESETS.items():
            if key.startswith('board_hw_'):
                with self.subTest(key=key):
                    built = c.build(item['program'])
                    self.assertTrue(studio.describe(item['program'])['ready'])
                    self.assertEqual(c.run(item['program'],built['token'])['metrics']['ber'],0)
                    p = gen.generate(item['program'],'cpp','pico',item.get('targets'))
                    self.assertEqual(len(p['source_map']),len(built['plan']))
                    self.assertEqual(p['expected']['metrics']['ber'],0)
                    with ZipFile(BytesIO(source_zip(p).body)) as archive:
                        self.assertIsNone(archive.testzip())
                        self.assertEqual(json.loads(archive.read('experiment.json'))['hardware'],p['hardware'])
                        for k,span in p['source_map'].items():
                            self.assertIn(k,archive.read(span['file']).decode().splitlines()[span['start']-1])

    def test_receiver_estimates_from_samples(self):
        for displacement in (0,1,4,7):
            symbols = dsp.TRAINING+[1+0j,-1+0j]
            phase = .7
            x = [z*dsp.phasor(phase+i*.05)*.63 for i,z in enumerate(symbols)]
            samples = [0j]*displacement+[z for z in x for _ in range(4)]+[0j]*(12-displacement)
            y,offset,score = dsp.synchronize(samples,4)
            self.assertEqual(offset,displacement)
            self.assertGreater(score,.99)
            out,hz,angle,gain = dsp.recover(y,50)
            self.assertAlmostEqual(hz,50*.05/(2*np.pi))
            self.assertAlmostEqual(angle,np.degrees(phase))
            self.assertAlmostEqual(gain,.63)
            np.testing.assert_allclose(out,symbols,atol=1e-7)
        self.assertLess(dsp.synchronize([0j]*256,4)[2],.01)

    def test_waveform_settings(self):
        p = project('receiver')
        trace = p['expected']['trace']['wave']
        self.assertEqual((trace['sps'],trace['offset'],len(trace['samples'])),(4,4,308))
        self.assertTrue(trace['locked'])
        self.assertLess(trace['evm_after'],.2*trace['evm_before'])
        q = project('receiver',sps=8,rate=75,mu=.7,frequency_hz=-1.2,phase=-35)
        self.assertEqual(q['artifact_id'],p['artifact_id'])
        self.assertEqual(q['expected']['metrics']['sample_rate'],600)
        self.assertAlmostEqual(q['expected']['trace']['wave']['frequency_hz'],-1.2,delta=.05)
        with self.assertRaisesRegex(ValueError,'频偏'):
            project('carrier',rate=20,frequency_hz=1)
        partial = c.preset(['pn_bits','mod_bpsk','wave_link','sink'],{0:{'count':32}})
        with self.assertRaisesRegex(ValueError,'配对'):
            c.build(partial)
        self.assertEqual(c.build(studio.complete_receiver(partial))['transport'],'board')

    @unittest.skipUnless(shutil.which('g++'),'g++ required for desktop firmware execution')
    def test_generated_duplex_receiver(self):
        t = {'board':'pico','language':'cpp'}
        p = gen.generate(c.PRESETS['board_hw_receiver']['program'],'cpp','pico',{'tx':t,'rx':t})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            consoles = {role:replay(root,ep) for role,ep in p['endpoints'].items()}
            result = ports.run_ports(p,consoles,NONCE)
        self.assertTrue(result['matches_reference'])
        self.assertTrue(result['trace']['wave']['locked'])
        self.assertEqual(result['metrics']['bit_errors'],0)
        ref = p['expected']['trace']['wave']
        for name in ('frequency_hz','gain','evm_after','phase_deg'):
            self.assertAlmostEqual(result['trace']['wave'][name],ref[name],delta=.02)
        self.assertEqual(result['syndromes'],p['expected']['syndromes'])


NONCE = 'abc123456789'
WIRE = r"""
static void wave_open() {}
static bool exchange(Symbols &data,unsigned,unsigned,double swing,unsigned &) {
    if (!std::strcmp(role,"tx")) {
        FILE *out = std::fopen("channel.bin","wb");
        for (IQ z:data) {
            IQ duty(std::round(z.real()*512*swing),std::round(z.imag()*512*swing));
            duty /= 512*swing;
            std::fwrite(&duty,sizeof(duty),1,out);
        }
        std::fclose(out);
    } else {
        FILE *in = std::fopen("channel.bin","rb");
        if (!in) return false;
        size_t n = std::fread(data.data(),sizeof(IQ),data.size(),in);
        std::fclose(in);
        if (n!=data.size()) return false;
    }
    return true;
}
"""


def replay(root,ep):
    # Each program sees only its local configuration and the two PWM axes.
    for name,body in {**ep['files'],'wave_io.hpp':WIRE,'pico/stdlib.h':'void stdio_init_all(){}',
                     'hardware/uart.h':'','batch_clock.hpp':'static uint32_t clock_ms(){return 10;}'}.items():
        path = root/name
        path.parent.mkdir(exist_ok=True)
        path.write_text(body,encoding='utf8')
    exe = root/'target.exe'
    subprocess.run(['g++','-std=c++17','-I.','main.cpp','-o',str(exe)],cwd=root,check=True,timeout=60)
    lines = ports.commands(ep,NONCE)
    response = subprocess.check_output([str(exe)],input=('\n'.join(lines)+'\n').encode(),cwd=root,timeout=10)
    messages = response.splitlines(keepends=True)

    class Console:
        def reset_input_buffer(self):
            self.buffer = b''

        def write(self,cmd):
            i = lines.index(cmd.decode().strip())
            self.buffer = messages[i] if i<2 else b''.join(messages[i:])

        def flush(self):
            pass

        @property
        def in_waiting(self):
            return len(self.buffer)

        def read(self,n):
            chunk,self.buffer = self.buffer[:n],self.buffer[n:]
            return chunk

    return Console()
