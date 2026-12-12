"""Execute generated TX and RX programs across two independent, bidirectional byte streams."""
from contextlib import ExitStack
import copy
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communications, communication_board_codegen as gen, communication_board_pair as pair
from src.communication_board_api import source_zip
from io import BytesIO
from zipfile import ZipFile


def generate(name='board_link_arq', tx=('pico','cpp'), rx=('esp32s3','micropython'), **settings):
    document = copy.deepcopy(communications.PRESETS[name]['program'])
    next(b for b in document['blocks'] if b['kind']=='uart_link')['params'].update(settings)
    targets = {role:dict(board=b, language=lang) for role,(b,lang) in [('tx',tx),('rx',rx)]}
    return gen.generate(document,tx[1],tx[0],targets)


DRIVER = r'''
#pragma once
#include <cstdlib>
#include <chrono>
#include <thread>
static FILE *incoming, *outgoing;
static void link_open(unsigned) {
    incoming=std::fopen(std::getenv("UART_IN"),"rb");
    outgoing=std::fopen(std::getenv("UART_OUT"),"ab");
    if (!incoming || !outgoing) std::abort();
}
static void link_write(const uint8_t *p,size_t n) {
    std::fwrite(p,1,n,outgoing); std::fflush(outgoing);
}
static bool link_read(uint8_t &v,unsigned timeout) {
    auto end=std::chrono::steady_clock::now()+std::chrono::milliseconds(timeout);
    do {
        std::clearerr(incoming);
        if(std::fread(&v,1,1,incoming)==1) return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    } while(std::chrono::steady_clock::now()<end);
    return false;
}
'''
CLOCK = r'''
#pragma once
static uint32_t clock_ms() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
static void pause_ms(unsigned ms){std::this_thread::sleep_for(std::chrono::milliseconds(ms));}
static void drain_uart(){}
'''
MACHINE = '''
import os
from time import sleep
class Pin:
    IN=PULL_UP=1
    def __init__(self,*args): pass
class UART:
    def __init__(self,*args,**kwargs):
        self.input=open(os.environ['UART_IN'],'rb',buffering=0)
        self.output=open(os.environ['UART_OUT'],'ab',buffering=0)
    def any(self): return 0
    def write(self,data): return self.output.write(data)
    def read(self,n):
        data=self.input.read(n)
        if not data:sleep(.001)
        return data
    def flush(self):self.output.flush()
'''


class ProcessPort:
    """The program's stdin/stdout are its USB console. Files transport only pin bytes."""
    def __init__(self, folder, ep, incoming, outgoing):
        folder.mkdir(exist_ok=True)
        entry = ep['files'][ep['entry_file']]
        if ep['language']=='micropython':
            (folder/'main.py').write_text(entry,encoding='utf8')
            (folder/'machine.py').write_text(MACHINE,encoding='utf8')
            runner = ('import time,runpy; time.ticks_ms=lambda:int(time.monotonic()*1000); '
                      'time.ticks_diff=lambda a,b:a-b; time.sleep_ms=lambda ms:time.sleep(ms/1000); '
                      'runpy.run_path("main.py",run_name="__main__")')
            cmd=[sys.executable,'-u','-c',runner]
        else:
            exe=folder/('runner.exe' if os.name=='nt' else 'runner')
            if not exe.exists():
                (folder/'main.cpp').write_text(entry,encoding='utf8')
                (folder/'board_uart.hpp').write_text(DRIVER)
                (folder/'batch_clock.hpp').write_text(CLOCK)
                sources=['main.cpp']
                if ep['board']=='esp32s3':
                    (folder/'esp_console.hpp').write_text('inline void start_console(){}')
                    (folder/'entry.cpp').write_text('extern "C" void app_main(); int main(){app_main();}')
                    sources.append('entry.cpp')
                else:
                    for name,src in [('pico/stdlib.h','inline void stdio_init_all(){}'),('hardware/uart.h','')]:
                        (folder/name).parent.mkdir(exist_ok=True)
                        (folder/name).write_text(src)
                subprocess.run(['g++','-std=c++17','-I.',*sources,'-o',exe.name],cwd=folder,check=True,timeout=60)
            cmd=[str(exe)]
        self.process=subprocess.Popen(cmd,cwd=folder,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                      env={**os.environ,'UART_IN':str(incoming),'UART_OUT':str(outgoing)})
        self.buffer=bytearray()
        self.queue=queue.Queue()
        def collect():
            while chunk:=os.read(self.process.stdout.fileno(),8192):
                self.queue.put(chunk)
            self.queue.put(None)
        self.reader=Thread(target=collect,daemon=True)
        self.reader.start()

    def write(self,b): return self.process.stdin.write(b)
    def flush(self): self.process.stdin.flush()
    def reset_input_buffer(self): self.buffer.clear()
    @property
    def in_waiting(self): return len(self.buffer)
    def read(self,n):
        if not self.buffer:
            try: chunk=self.queue.get(timeout=.05)
            except queue.Empty: return b''
            if chunk is None: raise RuntimeError('generated endpoint stopped before DONE')
            self.buffer.extend(chunk)
        piece=bytes(self.buffer[:n])
        del self.buffer[:n]
        return piece
    def close(self):
        self.process.stdin.close()
        try: self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait()
        self.reader.join(timeout=2)
        self.process.stdout.close()


def execute(project,root,nonce='a12bfffe'):
    forward,reverse=root/'forward.uart',root/'reverse.uart'
    forward.write_bytes(b'')
    reverse.write_bytes(b'')
    with ExitStack() as stack:
        ports={}
        for role,ep in project['endpoints'].items():
            streams=(reverse,forward) if role=='tx' else (forward,reverse)
            port=ProcessPort(root/ep['artifact_id'],ep,*streams)
            stack.callback(port.close)
            ports[role]=port
        return pair.run_ports(project,ports['tx'],ports['rx'],nonce)


class BatchTests(unittest.TestCase):
    def test_hundred_frame_contract_and_exports(self):
        for name,expected in [('board_link_batch',(100,90,11430)),('board_link_arq',(110,100,12700))]:
            p=generate(name)
            m=p['batch_reference']['metrics']
            self.assertEqual((m['data_transmissions'],m['received_frames'],m['compared_bits']),expected)
            self.assertEqual((m['crc_errors'],m['ber'],m['first_success_rate']),(10,0,.9))
            with ZipFile(BytesIO(source_zip(p).body)) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(json.loads(z.read('experiment.json'))['batch_reference'],p['batch_reference'])
                for role,ep in p['endpoints'].items():
                    entry=z.read(role+'/'+ep['entry_file']).decode().splitlines()
                    for key,span in ep['source_map'].items():self.assertIn(key,entry[span['start']-1])

    def test_generated_wire_interoperability(self):
        cpp=shutil.which('g++')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name,tx,rx in [
                ('board_link_batch',('pico','cpp' if cpp else 'micropython'),('esp32s3','micropython')),
                ('board_link_arq',('pico_w','micropython'),('esp32s3','cpp' if cpp else 'micropython'))
            ]:
                with self.subTest(name=name):
                    p=generate(name,tx,rx)
                    r=execute(p,root)
                    self.assertEqual(r['status'],'ok')
                    self.assertTrue(r['matches_reference'])
                    self.assertEqual([f['sequence'] for f in r['frames'][:3]],[65534,65535,0])
                    self.assertNotEqual(r['frames'][0]['source_hex'],r['frames'][1]['source_hex'])
                    self.assertGreater(r['metrics']['goodput_bps'],0)
                    for key,val in p['batch_reference']['metrics'].items():
                        if key not in ('goodput_bps','elapsed_ms'):self.assertEqual(r['metrics'][key],val,key)

    def test_encoded_batch_and_missing_ack_record(self):
        from src import communication_board_batch as batch
        from numpy import unpackbits, frombuffer, uint8
        p = generate('board_link_hamming', tx=('pico','micropython'), rx=('pico_w','micropython'),
                     frames=3, interval_ms=0, arq=1, fault=3, fault_first=1, fault_attempt=1, timeout_ms=80)
        with tempfile.TemporaryDirectory() as tmp:
            report = execute(p, Path(tmp), nonce='0000')
        self.assertTrue(report['matches_reference'])
        self.assertEqual((report['metrics']['duplicates'], report['metrics']['compared_bits']), (1,12))
        first = report['frames'][0]
        self.assertEqual(first['source_hex'], first['sink_hex'])
        frame = p['frame']
        self.assertEqual(frame['wire_bytes'][0], 126)
        self.assertEqual(frame['wire_bytes'][-1], 126)
        self.assertEqual(frame['frame_bytes'][2], 2)
        self.assertEqual(unpackbits(frombuffer(bytes(frame['frame_bytes'][11:-2]), dtype=uint8))[:7].tolist(),
                         p['expected']['nodes'][p['bridge']])
        events = [e for row in report['frames'] for e in row['events']]
        tx = [e for e in events if e['role']=='tx' and e['event']!='timeout']
        rx = [e for e in events if e['role']=='rx']
        with self.assertRaisesRegex(ValueError, '停等'):
            batch.summarize(p['batch_config'], '0000', tx, rx, 1, 4, 7)
        empty = generate(frames=1, arq=0, fault=2, fault_first=1)
        self.assertEqual((empty['frame']['wire_bytes'], empty['frame']['crc16']), ([],None))

    def test_ack_loss_exhaustion_and_no_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            for fault,attempt,expected in [(3,1,(2,3,1,0)),(3,0,(2,4,2,1)),
                                           (2,0,(1,4,0,1)),(1,0,(1,4,0,1))]:
                with self.subTest(fault=fault,attempt=attempt):
                    p=generate(tx=('esp32s3','micropython'),rx=('pico','micropython'),
                               frames=2,interval_ms=0,timeout_ms=50,fault=fault,fault_first=1,
                               fault_every=0,fault_attempt=attempt,retries=2)
                    r=execute(p,Path(tmp))
                    self.assertTrue(r['matches_reference'])
                    m=r['metrics']
                    self.assertEqual((m['received_frames'],m['attempts'],m['duplicates'],m['exhausted_frames']),expected)
        empty=generate(frames=1,arq=0,fault=2,fault_first=1)['batch_reference']['metrics']
        self.assertEqual((empty['lost_frames'],empty['compared_bits'],empty['ber']),(1,0,None))


if __name__=='__main__':
    unittest.main()
