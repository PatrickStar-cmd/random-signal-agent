"""Exercise both generated wireless roles through USB commands and radio callbacks."""
import builtins
from contextlib import contextmanager
import io
import json
from pathlib import Path
from queue import Empty, Queue
import sys
import tempfile
from threading import Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communications as c, communication_board_codegen as gen
from src.communication_online_ports import run_ports


def project(name, **settings):
    item = c.PRESETS['board_hw_' + name]
    return gen.generate(item['program'], 'micropython', 'pico_w', item['targets'], settings=settings)


class BLE:
    """Paired GATT server and client using MicroPython's IRQ argument shapes."""
    def __init__(self):
        self.fragments = []

    def active(self, state): pass
    def config(self, **settings): pass
    def irq(self, callback): self.callback = callback
    def gatts_set_buffer(self, *args): pass

    def gatts_register_services(self, services):
        self.uuid = services[0][1][0][0]
        return ((33,),)

    def gap_advertise(self, interval, adv_data): self.ad = adv_data

    def gap_scan(self, *args):
        self.callback(5, (0, b'123456', 0, -65, memoryview(self.other.ad)))
        self.callback(6, ())

    def gap_connect(self, kind, addr, ms):
        self.other.callback(1, (0, kind, addr))
        self.callback(7, (0, kind, addr))

    def gattc_discover_characteristics(self, handle, start, end):
        self.callback(11, (handle, 32, 33, 40, self.other.uuid))
        self.callback(12, (handle, 0))

    def gattc_write(self, conn, handle, data, mode):
        assert mode == 1 and handle == 33
        self.fragments.append(data)
        self.other.last = data
        self.other.callback(3, (conn, handle))
        self.callback(17, (conn, handle, 0))

    def gatts_read(self, handle): return self.last

    def gatts_indicate(self, conn, handle, data):
        self.fragments.append(data)
        self.other.callback(19, (conn, handle, memoryview(data)))
        self.callback(20, (conn, handle, 0))


class UDP:
    def __init__(self, host):
        self.host = host
        self.inbox = Queue()
        self.sent = []

    def bind(self, address): self.address = (self.host, address[1])
    def close(self): pass
    def register(self, *_): pass
    def recvfrom(self, n): return self.inbox.get_nowait()

    def sendto(self, data, address):
        assert address == self.other.address
        self.sent.append(bytes(data))
        self.other.inbox.put((bytes(data), self.address))
        return len(data)

    def poll(self, ms):
        if self.inbox.empty():
            time.sleep(ms / 1000)
        return not self.inbox.empty()


class Console:
    """Run a complete generated main.py in a thread with its own mock device modules."""
    def __init__(self, ep, radio):
        self.inputs, self.outputs = Queue(), Queue()
        self.buffer = bytearray()
        if isinstance(radio, BLE):
            modules = {'bluetooth':SimpleNamespace(BLE=lambda:radio, UUID=str, FLAG_WRITE=8, FLAG_INDICATE=32)}
        else:
            def station(interface):
                return SimpleNamespace(active=lambda enabled:None, isconnected=lambda:True, status=lambda what:-51)
            station.IF_STA = 0
            modules = {
                'network':SimpleNamespace(WLAN=station),
                'socket':SimpleNamespace(AF_INET=2, SOCK_DGRAM=2, socket=lambda *args:radio,
                                         getaddrinfo=lambda ip,port,*_: [((ip,port),)]),
                'select':SimpleNamespace(poll=lambda:radio,POLLIN=1),
            }

        def imports(name, *args):
            return modules[name] if name in modules else builtins.__import__(name,*args)

        self.fw = {'__builtins__':dict(vars(builtins), __import__=imports), '__name__':'endpoint'}
        exec(ep['files']['main.py'],self.fw)
        self.fw.update(sys=SimpleNamespace(stdin=SimpleNamespace(readline=self.inputs.get)),
                       time=SimpleNamespace(perf_counter_ns=time.perf_counter_ns,ticks_ms=lambda:int(time.monotonic()*1000),
                                            ticks_diff=lambda a,b:a-b,sleep_ms=lambda ms:time.sleep(ms/1000)),
                       print=lambda line:self.outputs.put((line+'\n').encode()),
                       open=lambda path:io.StringIO(json.dumps({'ssid':'test','password':'','peer':radio.other.host})))
        self.thread = Thread(target=self.fw['serve'],daemon=True)
        self.thread.start()

    def write(self,data): self.inputs.put(data.decode())
    def flush(self): pass
    def reset_input_buffer(self): self.buffer.clear()

    @property
    def in_waiting(self): return len(self.buffer)

    def read(self,n):
        if not self.buffer:
            try:
                self.buffer.extend(self.outputs.get(timeout=.05))
            except Empty:
                if not self.thread.is_alive():
                    raise RuntimeError('firmware stopped')
        chunk = self.buffer[:n]
        del self.buffer[:n]
        return chunk


@contextmanager
def connected(p, tx, rx):
    tx.other, rx.other = rx, tx
    ports = {role:Console(p['endpoints'][role],radio) for role,radio in [('rx',rx),('tx',tx)]}
    try:
        yield ports
    finally:
        for port in ports.values():
            port.inputs.put('')
            port.thread.join(1)


class RadioTests(unittest.TestCase):
    def test_udp_bidirectional_probe_and_crc_retry(self):
        p = project('wifi', fault=1, fault_first=2, timeout_ms=100)
        for field in ('ack_ms', 'elapsed_ms', 'goodput_bps'):
            self.assertIsNone(p['batch_reference']['metrics'][field])
        tx, rx = UDP('192.168.1.20'), UDP('192.168.1.21')
        with connected(p,tx,rx) as ports:
            self.assertTrue(run_ports(p,ports,'000100000000',True)['ok'])
            result = run_ports(p,ports,'00020000ffff')
        self.assertTrue(result['matches_reference'])
        self.assertEqual(result['metrics']['crc_errors'],1)
        self.assertEqual(result['metrics']['retransmissions'],1)
        self.assertEqual(len(rx.sent),4)
        self.assertTrue(all(b[0]==b[-1]==126 for b in tx.sent+rx.sent))

    def test_ble_fragmentation_and_lost_ack(self):
        tx, rx = BLE(), BLE()
        p = project('ble',fault=3,fault_first=1,timeout_ms=100)
        with connected(p,tx,rx) as ports:
            self.assertTrue(run_ports(p,ports,'000300000000',True)['ok'])
            result = run_ports(p,ports,'00040000fffe')
            decoder = ports['rx'].fw['RadioPort']()
            decoder.configure()
            frame = bytes(range(255))*2
            chunks = [frame[i:i+17] for i in range(0,len(frame),17)]
            packets = [bytes([5,n+(128 if n==len(chunks)-1 else 0),len(v)])+v for n,v in enumerate(chunks)]
            decoder.feed(packets[0]+b''.join(packets[2:]))
            self.assertEqual(decoder.frames,[])
            decoder.feed(b''.join(packets))
            self.assertEqual(decoder.frames,[frame])
        self.assertTrue(result['matches_reference'])
        self.assertEqual(result['metrics']['duplicates'],1)
        self.assertEqual(result['metrics']['received_frames'],3)
        self.assertTrue(rx.fragments and all(len(x)<=20 for x in tx.fragments+rx.fragments))
        self.assertTrue(any(x[1]&127 for x in tx.fragments))

    def test_private_config_and_upload(self):
        files = project('wifi')['endpoints']['tx']['files']
        config = json.loads(files['rs_wifi.example.json'])
        self.assertEqual(config,dict(ssid='',password='',peer=''))
        self.assertNotIn('rs_wifi.json',files)
        helper = {'__name__':'helper'}
        exec(files['upload_wifi.py'],helper)
        with tempfile.TemporaryDirectory() as d, patch('subprocess.run') as run:
            local = Path(d)/'tx.json'
            local.write_text(json.dumps(config),encoding='utf8')
            with self.assertRaises(SystemExit): helper['upload']('COM5',local)
            run.assert_not_called()
            config.update(ssid='test',password='private-example',peer='192.168.1.20')
            local.write_text(json.dumps(config), encoding='utf8')
            with patch('builtins.print'):
                helper['upload']('COM5',local)
            command = run.call_args.args[0]
            self.assertIn(str(local.resolve()),command)
            self.assertNotIn(config['password'],str(command)+str(files))

    def test_uart_bridge_and_board_selection(self):
        for endpoint in project('module')['endpoints'].values():
            self.assertIn('board_uart.hpp',endpoint['files'][endpoint['entry_file']])
            self.assertIn('115200',endpoint['files']['RADIO.md'])
        for board,language in [('pico','micropython'),('pico','cpp')]:
            t = dict(board=board,language=language)
            with self.assertRaisesRegex(gen.BoardCodeError, 'Pico W'):
                gen.generate(c.PRESETS['board_hw_ble']['program'],language,board,{'tx':t,'rx':t})


if __name__ == '__main__':
    unittest.main()
