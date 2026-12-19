"""Exercise generated firmware with a GPIO fixture and independent USB/UART byte streams."""
from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.test_communication_board_batch import ProcessPort
from src import communication_board_autonomous as auto, communication_board_codegen as gen, communications as c
from src.communication_board_api import source_zip


def project(name, tx='micropython', rx='micropython', **options):
    item = c.PRESETS['board_auto_'+name]
    return gen.generate(item['program'],tx,'pico',{'tx':dict(board='pico',language=tx),
        'rx':dict(board='esp32s3',language=rx)},autonomous={**item['autonomous'],**options})


# File-backed GPIO and nonblocking console. Firmware runs in its own process.
PY_IO = '''
import sys,os,time,machine,select
time.ticks_us = lambda: int(time.monotonic()*1000000)
sys.stdin = open('usb','r')
class TestPoll:
    def register(self,*args): pass
    def poll(self,timeout): return os.stat('usb').st_size>sys.stdin.tell()
select.poll = TestPoll
select.POLLIN = 1
class TestPin:
    IN=OUT=PULL_UP=1
    def __init__(self,*args,**kwargs):pass
    def value(self,v=None):
        if v is None:return not os.path.exists('press')
        with open('led','w') as f:f.write(str(int(v)))
machine.Pin = TestPin
'''
CPP_IO = '''
static int console_byte() {
    static FILE *f=std::fopen("usb","rb");
    std::clearerr(f);
    return std::fgetc(f);
}
static void init_gpio(){}
static bool pressed(){
    FILE *f=std::fopen("press","rb");
    if (f) std::fclose(f);
    return f!=nullptr;
}
static void indicator(bool on){
    FILE *f=std::fopen("led","w");
    std::fputc(on?'1':'0',f);
    std::fclose(f);
}
'''


@contextmanager
def endpoint(root, ep):
    ep=deepcopy(ep)
    folder=root/ep['role']
    folder.mkdir()
    cable=folder/'usb'
    cable.touch()
    entry=ep['entry_file']
    if ep['language']=='micropython':
        ep['files'][entry]=PY_IO+ep['files'][entry]
    else:
        ep['files'][entry]=ep['files'][entry].replace('static void console_poll();',CPP_IO+'static void console_poll();')
    uart=[root/'data',root/'control']
    for path in uart:
        path.touch()
    port=ProcessPort(folder,ep,*(uart if ep['role']=='rx' else reversed(uart)))
    def write(data):
        with cable.open('ab') as f:
            return f.write(data)
    port.write=write
    try:
        yield port
    finally:
        port.process.terminate()
        port.close()


def until(check):
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        value=check()
        if value:
            return value
        time.sleep(.04)
    raise AssertionError('firmware timeout')


class AutonomousTests(unittest.TestCase):
    def test_projects_and_exports(self):
        for name in ('boot','button','periodic'):
            item=c.PRESETS['board_auto_'+name]
            p=gen.generate(item['program'],'cpp','pico',item.get('targets'),autonomous=item['autonomous'])
            self.assertEqual(p['autonomous']['trigger'],name)
            with ZipFile(BytesIO(source_zip(p).body)) as z:
                for role,ep in p.get('endpoints',{'single':p}).items():
                    prefix='' if role=='single' else role+'/'
                    self.assertIn(b'LOG 000000000001',z.read(prefix+'README.txt'))
                    self.assertIn(ep['artifact_id'],z.read(prefix+ep['entry_file']).decode())
                for key,span in p['source_map'].items():
                    self.assertIn(key,z.read(span['file']).decode().splitlines()[span['start']-1])
        self.assertNotEqual(project('boot')['artifact_id'],project('boot',trigger='periodic')['artifact_id'])
        with self.assertRaisesRegex(ValueError,'100'):
            project('boot',period_ms=0)
        wave=c.PRESETS['board_hw_wave']['program']
        with self.assertRaisesRegex(ValueError,'独立运行'):
            gen.generate(wave,'cpp','pico',autonomous={'trigger':'boot'})

    def test_power_on_and_periodic_record_window(self):
        for trigger in ('boot','periodic'):
            p=project('boot',trigger=trigger,period_ms=100)
            with TemporaryDirectory() as tmp, endpoint(Path(tmp),p) as port:
                def get():
                    row=auto.read_ports(p,{'single':port})['endpoints']['single']
                    return row if row['total']>=(1 if trigger=='boot' else 10) else None
                records=until(get)
                total=records['total']
                self.assertEqual([r['seq'] for r in records['records']],list(range(max(1,total-7),total+1)))
                self.assertTrue(all(r['ok'] and r['last_hex'] for r in records['records']))
                self.assertEqual((Path(tmp)/'single/led').read_text(),'1')
                if trigger=='boot':
                    self.assertEqual((total,records['state']),(1,'done'))

    def test_button_late_receiver_and_duplicate_ack(self):
        for tx,rx in ([('cpp','micropython'),('micropython','cpp')] if shutil.which('g++') else [('micropython','micropython')]):
            p=project('button',tx,rx)
            ends=p['endpoints']
            with TemporaryDirectory() as tmp, endpoint(Path(tmp),ends['tx']) as sender:
                root=Path(tmp)
                button=root/'tx/press'
                button.touch()
                # Keep RX off through the initial HELLO. Then connect the data wires.
                until(lambda:(root/'data').stat().st_size>0)
                (root/'data').write_bytes(b'')
                with endpoint(root,ends['rx']) as receiver:
                    def logs():
                        return auto.read_ports(p,{'tx':sender,'rx':receiver})['endpoints']
                    def delivered():
                        result=logs()
                        return result if min(result[r]['total'] for r in ends)>0 else None
                    result=until(delivered)
                    for row in result.values():
                        b=row['records'][0]
                        self.assertEqual((b['frames'],b['errors'],b['duplicates'],b['retries']),(3,0,1,1))
                    self.assertEqual(result['tx']['records'][0]['last_hex'],result['rx']['records'][0]['last_hex'])
                    self.assertEqual((root/'rx/led').read_text(),'1')
                    time.sleep(.1)
                    self.assertEqual(logs()['tx']['total'],1)
                    button.unlink()
                    time.sleep(.1)
                    button.touch()
                    until(lambda:logs()['tx']['total']==2)
                    self.assertEqual([r['seq'] for r in logs()['rx']['records']],[1,2])


if __name__=='__main__':
    unittest.main()
