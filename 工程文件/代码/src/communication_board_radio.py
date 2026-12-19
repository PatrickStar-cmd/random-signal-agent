"""Adapt a generated v3 endpoint to a wireless transport without moving its step lines."""
import json
import math
from pathlib import Path

TEMPLATES = Path(__file__).with_name('board_templates')


def _template(name):
    return (TEMPLATES / ('radio_' + name + '.in')).read_text(encoding='utf8')


def adapt(files, entry, board, language, role, cfg):
    medium = cfg.get('medium', 0)
    if not medium:
        return files, entry
    if role not in ('tx','rx'):
        raise ValueError('无线传输需要双板收发工程。')
    files = dict(files)
    if medium == 3:
        files['RADIO.md'] = _template('serial.md').replace('@BAUDRATE@',str(cfg['baudrate']))
        return files, entry
    if medium not in (1,2):
        raise ValueError('请选择有效的板间传输方式。')
    if board not in ('pico_w','esp32s3'):
        raise ValueError('Wi-Fi UDP 与 BLE GATT 请选择 Pico W 或 ESP32-S3，支持 C++ 与 MicroPython。')
    port, radio_id = cfg['radio_port'], cfg['radio_id']
    if not 1 <= port <= 65535 or not 1 <= radio_id <= 255:
        raise ValueError('UDP 端口应为 1 至 65535，无线组号应为 1 至 255。')
    if medium == 1:
        files['rs_wifi.example.json'] = json.dumps(
            {'ssid':'','password':'','peer':''},indent=2) + '\n'
        files['upload_wifi.py'] = _template('upload_wifi.py').replace('@BOARD@',board)
    name = 'udp' if medium == 1 else 'ble'
    settings = {'@PORT@':str(port), '@RADIO_ID@':str(radio_id)}
    live = cfg.get('radio_live') or language=='cpp'
    if live:
        settings.update({'@BOARD@':board,'@ROLE@':role})
        files['RADIO.md'] = _fill(_template(name+'_live.md'),settings)
        if medium==1:
            files['rs_wifi.example.json'] = json.dumps({'ssid':'','password':'','peer':'auto'},indent=2)+'\n'
            if language=='micropython':
                helper=files['upload_wifi.py']
                start,end=helper.index('        peer = ipaddress'),helper.index('    except (OSError')
                files['upload_wifi.py']=helper[:start]+"        if settings['peer']!='auto':\n"+''.join(
                    '    '+line for line in helper[start:end].splitlines(True))+helper[end:]
            else:
                files['upload_wifi.py'] = _fill(_template('provision.py'),settings)
        if language=='cpp':
            return _cpp(files,entry,name,board,settings),entry
    driver = _template('stream.py') + '\n'
    if live and name=='ble':
        driver+=_template('ble.py').replace('class RadioPort(', 'class BLEPort(')+'\n'
    driver += _template(name+('_live.py' if live else '.py'))
    if not live:
        files['RADIO.md'] = _fill(_template(name+'.md'),settings)
    driver = _fill(driver,settings)
    source = files[entry]
    # Everything above open_uart, including Scratch line mappings, stays byte-identical.
    source = source[:source.index('def open_uart():')] + driver + '\n\n' + source[source.index('def crc16('):]
    config = '''            try:
                if port is None:
                    port = RadioPort()
                port.configure()
            except (ImportError, OSError, ValueError):
                cfg = None
                send(nonce, 'error', reason='radio_config')
                continue
'''
    run = '''            try:
                run_experiment(port, nonce, cfg)
            except OSError:
                cfg = None
                send(nonce, 'error', reason='radio_link')
'''
    start = source.index('            session = nonce')
    source = source[:start] + config + source[start:]
    start = source.index("            if ROLE != 'single' and port is None:")
    end = source.index("if __name__ == '__main__':",start)
    files[entry] = source[:start] + run + '\n\n' + source[end:]
    if live:
        files[entry] = files[entry].replace('port.configure()', 'port.configure(nonce)').replace(
            "send(nonce, 'done', ms=duration, ok=ok)", "send(nonce, 'done', ms=duration, ok=ok, radio=port.summary())").replace(
            '                run_experiment(port, nonce, cfg)', '                port.pair()\n                run_experiment(port, nonce, cfg)')
        # Include GATT fragmentation in measured RTT, keeping the ACK timeout independent.
        files[entry] = files[entry].replace(
            '                write_packet(port, raw)', '                sent = time.ticks_ms()\n                write_packet(port, raw)').replace(
            'rtt = time.ticks_diff(finished, wait)', 'rtt = time.ticks_diff(finished, wait if dropped else sent)')
    return files, entry


def _fill(text,settings):
    for key,value in settings.items():
        text = text.replace(key,value)
    return text


def telemetry(cfg, tx_done, rx_done, report=None):
    """Summarize successful round trips and final undelivered frames independently."""
    if cfg.get('medium') not in (1,2) or not tx_done.get('radio') or not rx_done.get('radio'):
        return {}
    metrics = report['metrics'] if report else {}
    rtt = sorted(e['rtt_ms'] for f in (report or {}).get('frames',[]) for e in f['events']
                 if e['event']=='acked' and e.get('rtt_ms') is not None)
    return {'radio':dict(medium='wifi' if cfg['medium']==1 else 'ble',group=cfg['radio_id'],
                         tx=tx_done['radio'],rx=rx_done['radio'],goodput_bps=metrics.get('goodput_bps'),
                         loss_rate=metrics['lost_frames']/metrics['expected_frames'] if metrics else None,
                         ack_ms=sum(rtt)/len(rtt) if rtt else None,p95_ms=rtt[math.ceil(.95*len(rtt))-1] if rtt else None)}


def _cpp(files,entry,name,board,settings):
    esp=board=='esp32s3'
    wifi=name=='udp'
    base=Path(entry).parent
    def asset(key,template):
        files[(base/key).as_posix()] = _fill(_template(template),settings)
    del files[(base/'board_uart.hpp').as_posix()]
    clock=(base/'batch_clock.hpp').as_posix()
    files[clock]=''.join(s for s in files[clock].splitlines(True) if 'drain_uart' not in s)
    if esp:
        deps = 'esp_netif esp_wifi esp_event lwip' if wifi else 'bt'
        files['main/CMakeLists.txt']=files['main/CMakeLists.txt'].replace('esp_timer)',f'esp_timer nvs_flash {deps})')
        if not wifi:
            files['sdkconfig.defaults']+='CONFIG_BT_ENABLED=y\nCONFIG_BT_BLUEDROID_ENABLED=n\nCONFIG_BT_NIMBLE_ENABLED=y\n'
    else:
        libs = 'pico_cyw43_arch_lwip_poll' if wifi else 'pico_cyw43_arch_none pico_btstack_ble pico_btstack_cyw43'
        files['CMakeLists.txt']=files['CMakeLists.txt'].replace('hardware_uart)',libs+')')+'target_include_directories(randomsign_board PRIVATE .)\n'
        config='lwipopts.h' if wifi else 'btstack_config.h'
        asset(config,config)
    asset('wireless.hpp',name+'.hpp')
    asset('driver.hpp',name+('_esp.hpp' if esp else '_pico.hpp'))
    code=files[entry].replace('online UART','wireless').replace('#include "board_uart.hpp"\n','').replace('#include "hardware/uart.h"','#include "pico/cyw43_arch.h"')
    code=code.replace('static void write_packet(', '#include "wireless.hpp"\nstatic void write_packet(').replace('    drain_uart();\n','')
    code=code.replace('    bool port_open = false;\n','')
    code=code.replace('            if (!dropped) {','            uint32_t sent = 0;\n            if (!dropped) {').replace(
        '                write_packet(raw);', '                sent = clock_ms();\n                write_packet(raw);').replace(
        'int(clock_ms()-wait)', 'int(clock_ms()-(dropped ? wait : sent))')
    begin=code.index('                if (!port_open')
    end=code.index('                run(nonce, cfg);',begin)
    code=code[:begin]+'''                if (!radio_pair()) {
                    std::printf("RS050 {\\"type\\":\\"error\\",\\"nonce\\":\\"%s\\",\\"reason\\":\\"radio_link\\"}\\n", nonce);
                } else
    '''+code[end:]
    code=code.replace('                session = nonce;', '''                if (!radio_configure(nonce)) {
                    std::printf("RS050 {\\"type\\":\\"error\\",\\"nonce\\":\\"%s\\",\\"reason\\":\\"radio_config\\"}\\n", nonce);
                    std::fflush(stdout);
                    continue;
                }
                session = nonce;''')
    if wifi:
        code=code.replace('        } else if (!std::strcmp(command, "CFG")) {','''        } else if (!std::strcmp(command, "WIFI")) {
            const char *ssid=next_field(), *key=next_field(), *peer=next_field();
            bool ok=ssid && key && peer && !next_field() && provision(ssid,key,peer);
            std::memset(line,0,sizeof(line));
            std::printf("RS050 {\\"type\\":\\"wifi\\",\\"ok\\":%s}\\n", ok?"true":"false");
        } else if (!std::strcmp(command, "CFG")) {''')
    files[entry]=code.replace(r'\"ms\":%u,\"ok\":%s}\n',r'\"ms\":%u,\"ok\":%s,\"radio\":%s}\n').replace(
        'ok ? "true" : "false");','ok ? "true" : "false", radio_summary().c_str());')
    return files
