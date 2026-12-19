"""Wireless discovery, reconnect, telemetry and private C++ provisioning."""
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.test_communication_board_radio import BLE, UDP, connected, run_ports
from src import communications as c, communication_board_codegen as gen, communication_board_radio as radio


def live(medium, language='micropython', **settings):
    item = c.PRESETS['board_'+medium+'_live']
    targets = {r:dict(board=b,language=language) for r,b in [('tx','pico_w'),('rx','esp32s3')]}
    return gen.generate(item['program'],language,'pico_w',targets,settings=settings)


class DiscoveryUDP(UDP):
    def sendto(self,data,address):
        if address[0]=='255.255.255.255':
            # A stale advertisement from another group arrives before the expected peer.
            self.inbox.put((b'RS!100:'+data[7:],('192.168.1.29',address[1])))
            address = self.other.address
        return super().sendto(data,address)


class ReconnectingBLE(BLE):
    subscriptions = 0
    interrupted = False

    def gattc_write(self,conn,handle,data,mode):
        if handle==34:
            assert data == b'\x02\x00' and mode == 1
            self.subscriptions += 1
            self.callback(17,(conn,handle,0))
        elif not self.interrupted:
            self.interrupted = True
            self.other.callback(2,(conn,0,b'123456'))
            self.callback(8,(conn,0,b'123456'))
            raise OSError('interrupted')
        else:
            super().gattc_write(conn,handle,data,mode)


class WirelessTests(unittest.TestCase):
    def test_udp_discovery_and_retry(self):
        p = live('wifi',fault=3,fault_first=1,timeout_ms=100)
        tx,rx = DiscoveryUDP('192.168.1.20'),DiscoveryUDP('192.168.1.21')
        with connected(p,tx,rx) as ports:
            for port in ports.values():
                port.fw['open'] = lambda _:io.StringIO('{"ssid":"demo","password":"","peer":"auto"}')
            probe = run_ports(p,ports,'0123456789ab',True)
            self.assertTrue(probe['ok'])
            report = run_ports(p,ports,'0123456789ac')
        self.assertEqual(tx.sent[0],b'RS?001:0123456789ab')
        self.assertEqual(rx.sent[0],b'RS!001:0123456789ab')
        self.assertTrue(report['matches_reference'])
        self.assertEqual(report['metrics']['duplicates'],1)
        status = report['radio']
        self.assertEqual(status['tx']['peer'],rx.host)
        self.assertEqual(status['rx']['rssi_dbm'],-51)
        self.assertEqual(status['loss_rate'],0)
        self.assertGreaterEqual(status['p95_ms'],status['ack_ms'])

    def test_ble_reconnect_and_reassemble(self):
        p = live('ble',timeout_ms=100)
        tx,rx = ReconnectingBLE(),ReconnectingBLE()
        with connected(p,tx,rx) as ports:
            result = run_ports(p,ports,'000123456789')
        self.assertTrue(result['matches_reference'])
        self.assertEqual(tx.subscriptions,2)
        self.assertTrue(rx.ad.endswith(b'RS-001-000123456789'))
        status = result['radio']
        self.assertEqual(status['tx']['rssi_dbm'],-65)
        self.assertEqual(status['rx']['reconnects'],1)
        self.assertEqual(status['tx']['reconnects'],1)
        self.assertTrue(all(status[role]['connected'] for role in ('tx','rx')))

    def test_udp_reconnect_with_fixed_peer(self):
        p = live('wifi')
        tx,rx = UDP('192.168.1.20'),UDP('192.168.1.21')
        with connected(p,tx,rx) as ports:
            port = ports['tx'].fw['RadioPort']
            pair = port.pair
            def interrupt(link):
                pair(link)
                if not link.reconnects:
                    link.wlan.isconnected = lambda:False
                    def connect(ssid,key):
                        link.wlan.isconnected = lambda:True
                    link.wlan.connect = connect
            port.pair = interrupt
            report = run_ports(p,ports,'000000000009')
        self.assertTrue(report['matches_reference'])
        self.assertEqual(report['radio']['tx']['reconnects'],1)
        self.assertEqual(tx.sent[0],tx.sent[1])

    def test_mixed_legacy_preset_selects_compatible_protocol(self):
        for medium in ('wifi','ble'):
            item = c.PRESETS['board_hw_'+medium]
            targets = {**item['targets'],'tx':dict(board='pico_w',language='cpp')}
            p = gen.generate(item['program'],'cpp','pico_w',targets)
            self.assertTrue(p['batch_config']['radio_live'])
            self.assertIn('radio=port.summary()',p['files']['rx/main.py'])
        item = c.PRESETS['board_hw_ble']
        p = gen.generate(item['program'],'micropython','pico_w',item['targets'])
        self.assertFalse(p['batch_config']['radio_live'])
        self.assertNotIn('radio=port.summary()',p['files']['rx/main.py'])

    def test_telemetry_tracks_loss_and_ack_percentile(self):
        ep = {'radio':{'connected':True}}
        report = dict(metrics=dict(lost_frames=1,expected_frames=21),
                      frames=[dict(events=[dict(event='acked',rtt_ms=i)]) for i in range(1,21)])
        status = radio.telemetry(dict(medium=2,radio_id=23),ep,ep,report)['radio']
        self.assertEqual(status['group'],23)
        self.assertEqual(status['loss_rate'],1/21)
        self.assertEqual(status['ack_ms'],10.5)
        self.assertEqual(status['p95_ms'],19)

    def test_cpp_drivers_and_provisioning(self):
        for medium in ('ble','wifi'):
            p = live(medium,'cpp')
            for ep in p['endpoints'].values():
                files = ep['files']
                code = files[ep['entry_file']]
                self.assertIn('#include "wireless.hpp"',code)
                self.assertIn('radio_summary()',code)
                self.assertTrue(any(k.endswith('driver.hpp') for k in files))
                self.assertNotIn('rs_wifi.json',files)
        ep = p['endpoints']['tx']
        helper = {'__name__':'helper'}
        exec(ep['files']['upload_wifi.py'],helper)
        with TemporaryDirectory() as folder, patch('serial.Serial') as serial, patch('builtins.print'):
            path = Path(folder)/'private.json'
            path.write_text(json.dumps(dict(ssid='lab',password='test-private',peer='auto')),encoding='utf8')
            port = serial.return_value
            def reply():
                cmd,nonce,*args = port.write.call_args.args[0].decode().split()
                data = dict(type='wifi',ok=True) if cmd=='WIFI' else dict(
                    type='hello',nonce=nonce,board=ep['board'],role=ep['role'],language='cpp',artifact_id=ep['artifact_id'])
                return b'RS050 '+json.dumps(data).encode()
            port.readline.side_effect = reply
            helper['upload']('COM4',path)
            self.assertEqual(port.write.call_count,2)
            self.assertEqual(port.write.call_args.args[0].split()[2:],[b'6c6162',b'test-private'.hex().encode(),b'auto'])
            self.assertNotIn('test-private',str(ep['files']))
            ep['role'] = 'rx'
            with self.assertRaises(SystemExit):
                helper['upload']('COM4',path)
            self.assertEqual(port.write.call_count,3)


if __name__ == '__main__':
    unittest.main()
