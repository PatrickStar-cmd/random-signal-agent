"""Adapt a generated v3 endpoint to a wireless transport without moving its step lines."""
import json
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
    if board not in ('pico_w','esp32s3') or language != 'micropython':
        raise ValueError('Wi-Fi UDP 与 BLE GATT 两端请选择 Pico W 或 ESP32-S3 和 MicroPython。')
    port, radio_id = cfg['radio_port'], cfg['radio_id']
    if not 1 <= port <= 65535 or not 1 <= radio_id <= 255:
        raise ValueError('UDP 端口应为 1 至 65535，无线组号应为 1 至 255。')
    if medium == 1:
        files['rs_wifi.example.json'] = json.dumps(
            {'ssid':'','password':'','peer':''},indent=2) + '\n'
        files['upload_wifi.py'] = _template('upload_wifi.py').replace('@BOARD@',board)
    name = 'udp' if medium == 1 else 'ble'
    settings = {'@PORT@':str(port), '@RADIO_ID@':str(radio_id)}
    driver = _template('stream.py') + '\n' + _template(name+'.py')
    guide = _template(name+'.md')
    for field, value in settings.items():
        driver, guide = driver.replace(field,value), guide.replace(field,value)
    files['RADIO.md'] = guide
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
    return files, entry
