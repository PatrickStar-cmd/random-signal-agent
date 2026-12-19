"""Board preflight, source export, firmware identity and waveform acquisition."""
from io import BytesIO
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_board_codegen as gen
from src import communication_board_device as device, communication_wave_dsp as dsp
from src import communication_online_ports as ports
from src.communication_board_api import source_zip


class WorkspaceTests(unittest.TestCase):
    def test_preflight_settings_and_capture(self):
        program = c.PRESETS['board_scope_receiver']['program']
        with self.assertRaises(gen.BoardCodeError) as error:
            gen.generate(program,'cpp','nucleo_f446re')
        self.assertEqual(error.exception.block_ids,['block-3'])
        p = gen.generate(program,'cpp','pico',settings={'rate':60,'sps':6})
        w = p['expected']['trace']['wave']
        self.assertEqual((p['preflight']['sample_rate'],p['preflight']['samples']),(360,len(w['samples'])))
        self.assertEqual(p['algorithms']['block-3']['count'],len(w['samples']))
        self.assertEqual(p['algorithms']['block-2']['file'],'wave.hpp')
        gen.workspace.capture_window(w,dict(index=3,trigger='sync',pre=6,length=24))
        self.assertEqual(w['window'],dict(index=3,triggered=True,trigger_index=w['offset'],
                         start=w['offset']-6,end=w['offset']+18))
        gen.workspace.capture_window(w,dict(trigger='level',level=2))
        self.assertFalse(w['window']['triggered'])
        with self.assertRaises(ValueError):
            gen.workspace.capture_window(w,dict(pre=15,length=12))

    def test_teaching_export(self):
        for name in ('board_scope_rrc','board_auto_periodic','board_wifi_live','board_ble_live'):
            item=c.PRESETS[name]
            p=gen.generate(item['program'],'cpp','pico',item['targets'],autonomous=item.get('autonomous'))
            with ZipFile(BytesIO(source_zip(p,True).body)) as archive:
                for role,ep in p['endpoints'].items():
                    entry=role+'/'+ep['entry_file']
                    text=archive.read(entry).decode()
                    if entry.endswith('.py'):
                        compile(text,entry,'exec')
                    for step in ep['steps']:
                        span=ep['source_map'][step['id']]
                        self.assertIn(step['label'],text.splitlines()[span['start']-1])

    def test_build_cache(self):
        p=gen.generate(c.PRESETS['board_scope_rrc']['program'],'cpp','pico',
                       {role:dict(language='cpp',board='pico') for role in ('tx','rx')})
        def build(ep):
            return device._store_firmware(ep,'randomsign_board.uf2',ep['artifact_id'].encode())
        with tempfile.TemporaryDirectory() as tmp, patch.object(device,'CACHE',Path(tmp)), \
                patch.object(device,'_toolchain',return_value={}),patch.object(device,'_compile',side_effect=build) as compiler:
            tx,rx=p['endpoints'].values()
            first=device.build_firmware(tx)
            self.assertFalse(first['cached'])
            self.assertTrue(device.build_firmware(tx)['cached'])
            self.assertFalse(device.build_firmware(rx)['cached'])
            self.assertEqual(compiler.call_count,2)
            shutil.rmtree(Path(tmp)/first['build_id'])
            self.assertFalse(device.build_firmware(tx)['cached'])
            device.firmware_path(first['build_id']).write_bytes(b'bad')
            with self.assertRaises(ValueError):
                device.build_firmware(tx)

    def test_calibration_and_frame_search(self):
        z=dsp.TRAINING
        x=[complex(.7*v.real+.03,1.2*v.imag+.2*v.real-.1) for v in z]
        for fn in (dsp.remove_dc,dsp.balance_iq,dsp.apply_agc):
            x=fn(x,x)
        self.assertLess(max(abs(i-j) for i,j in zip(z,x)),1e-6)
        late=[0j]*17+[v for v in z for _ in range(4)]+[0j]*35
        self.assertEqual(dsp.frame_search(late,4,8,False)[0],17)

    @unittest.skipUnless(shutil.which('g++'),'g++ required for desktop firmware execution')
    def test_full_receiver_cpp(self):
        from test_communication_board_wave import replay, NONCE
        program = c.PRESETS['board_scope_receiver']['program']
        from copy import deepcopy
        program = deepcopy(program)
        program['blocks'][3]['params']['dual']=True
        p = gen.generate(program,'cpp','pico',{r:dict(language='cpp',board='pico') for r in ('tx','rx')})
        with tempfile.TemporaryDirectory() as tmp:
            consoles = {role:replay(Path(tmp),ep) for role,ep in p['endpoints'].items()}
            result = ports.run_ports(p,consoles,NONCE)
        self.assertTrue(result['matches_reference'])
        self.assertEqual(result['metrics']['bit_errors'],0)
        for key in ('offset','score','evm_before','evm_after'):
            self.assertAlmostEqual(result['trace']['wave'][key],p['expected']['trace']['wave'][key],delta=.02)
