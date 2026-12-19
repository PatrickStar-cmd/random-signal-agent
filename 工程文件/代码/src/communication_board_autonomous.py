"""Generate autonomous firmware and collect the most recent runs over USB."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import secrets

KINDS = {'board_button', 'board_led'}
TEMPLATES = Path(__file__).with_name('board_templates')


def register(block, number, field, blocks):
    block('board_button', 'GPIO 按键触发', 'tx_converter',
          '放在比特信源之后，按下接地按键启动一批实验，松开后再次触发。',
          pin=field('按键引脚', 6, 'select', choices=[5, 6]),
          debounce_ms=number('消抖时间 / ms', 30, 10, 100, True))
    block('board_led', 'GPIO 结果指示灯', 'rx_converter',
          '放在信宿之前。独立运行时根据最近一批的交付结果点亮外接 LED。',
          pin=field('LED 引脚', 7, 'select', choices=[4, 7]),
          event=field('点亮条件', 0, 'select', choices=[0, 1], choice_labels={0:'全部交付', 1:'交付失败'}))


def presets(preset):
    def target(board, language='cpp'):
        return {'board':board, 'language':language}
    pico = target('pico')
    pair = {'frames':3, 'interval_ms':30, 'online':True, 'arq':1, 'retries':2, 'timeout_ms':300}
    return {
        'board_auto_boot': {
            'label':'上电自启与 LED 验证',
            'target':pico, 'autonomous':{'trigger':'boot','period_ms':1000},
            'program':preset(['pn_bits','mod_qpsk','ideal','demod_qpsk','board_led','sink'],
                             {0:{'count':32,'degree':9}})},
        'board_auto_periodic': {
            'label':'双板周期发送与离线记录',
            'targets':{'tx':target('pico_w','micropython'),'rx':target('nucleo_f446re')},
            'autonomous':{'trigger':'periodic','period_ms':2000},
            'program':preset(['text','crc_append','uart_link','crc_check','board_led','sink'],
                             {0:{'text':'Ocean'},2:pair})},
        'board_auto_button': {
            'label':'按键发包与 LED 确认',
            'targets':{'tx':pico,'rx':target('esp32s3','micropython')},
            'autonomous':{'trigger':'button','period_ms':1000},
            'program':preset(['pn_bits','board_button','crc_append','hamming_encode','uart_link',
                              'hamming_decode','crc_check','board_led','sink'],
                             {0:{'count':32,'degree':9},4:{**pair,'fault':3,'fault_first':1,'fault_every':0}})}
    }


def _render(name, params):
    text = (TEMPLATES / ('auto_'+name+'.in')).read_text('utf8')
    for key, value in params.items():
        text = text.replace('@'+key+'@', str(value))
    return text


def _digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _write_firmware(ep, options, button, led, baud):
    from src.communication_board_platforms import BOARDS
    files, entry = ep['files'], ep['entry_file']
    role, board = ep['role'], ep['board']
    fields = list(ep['wire_config'])
    fields[25] = -1  # Aggregate records only, no live USB traces.
    params = {'TRIGGER':options['trigger'], 'PERIOD':options['period_ms'], 'GROUP':options['group'],
              'BUTTON':button.get('pin',6) if role!='rx' and options['trigger']=='button' else 0,
              'DEBOUNCE':button.get('debounce_ms',30),
              'LED':led.get('pin',0) if role!='tx' else 0, 'ERROR_LED':led.get('event',0),
              'BOARD':board, 'BAUD':baud}
    text = files[entry].replace(ep['artifact_id'],'@ARTIFACT@')
    if ep['language']=='cpp':
        params.update(VALUES=','.join(map(str,fields[:29])),
                      TEXT=','.join(map(str,bytes.fromhex('' if fields[29]=='-' else fields[29]))),
                      LENGTHS=','.join(map(str,fields[30:])))
        # Retain the DSP, packet encoder and Scratch step table at their original lines.
        text = text[:text.index('// Integer-only printf')].replace(
            '// RandomSign online UART experiment. Commands arrive over the independent USB console.',
            '// RandomSign autonomous experiment. USB is for reading results.')
        text = text.replace('static Bytes read_packet(', 'static void console_poll();\nstatic Bytes read_packet(')
        text = text.replace('if (!link_read(v, 2)) continue;', 'if (!link_read(v, 2)) { console_poll(); continue; }')
        params['MAIN'] = ('int experiment() {' if board in BOARDS else
                          'extern "C" void app_main() {\n    start_console();' if board=='esp32s3' else
                          'int main() {\n    stdio_init_all();')
        code = _render('run.cpp',params)
        if board in BOARDS:
            # The Nano ESP32 defines ESP_PLATFORM too. PlatformIO owns all GPIO and USB here.
            code = code[:code.index('#if defined(ESP_PLATFORM)')] + code[code.index('struct Batch {'):]
        text += code
        if board in BOARDS:
            text = text.replace('std::printf(', 'console_printf(').replace('std::fflush(stdout)', 'console_flush()')
            files['src/arduino_port.hpp'] += '\nvoid init_gpio();\nint console_byte();\nbool pressed();\nvoid indicator(bool on);\n'
            files['src/arduino_port.cpp'] += _render('arduino.cpp',params)
    else:
        text = text[:text.index('def wait_for(')].replace(
            "('uart_link', 'ideal', 'sink')", "('uart_link', 'ideal', 'sink', 'board_button', 'board_led')")
        text = text.replace('# RandomSign online communication experiment', '# RandomSign autonomous experiment')
        text = text.replace('        if not sample:\n            continue',
                            '        if not sample:\n            console_poll()\n            continue')
        text += _render('run.py',{**params,'CONFIG':repr(fields)})
    files[entry] = text
    files['AUTONOMOUS.md'] = '\n'.join(['# 独立运行', '', *options['guide'], '',
        '本端接线  '+options['pins'][role], '',
        '使用工作台的独立记录功能读取结果，或在 USB 控制台发送 LOG 000000000001。', ''])
    ep['artifact_id'] = _digest(files)
    files[entry] = text.replace('@ARTIFACT@',ep['artifact_id'])
    ep['autonomous'] = options


def adapt(project, autonomous=None):
    from src import communication_board_online as online, communication_board_hardware as hw
    program = project['program']
    blocks = {b['kind']:b['params'] for b in program['blocks']}
    if not KINDS.intersection(blocks) and autonomous is None:
        return project
    if autonomous is None:
        autonomous = {}
    if not isinstance(autonomous,dict):
        raise ValueError('请选择独立运行的触发方式和周期。')
    cfg = online.link_config(program['blocks'])
    if cfg['medium'] or 'wave' in cfg or 'uart_loopback' in blocks:
        raise ValueError('独立运行请选择单板数字基带或双板 UART。')
    trigger = 'button' if 'board_button' in blocks else autonomous.get('trigger','boot')
    period = autonomous.get('period_ms',1000)
    if trigger not in ('boot','periodic','button') or type(period)!=int or not 100 <= period <= 60000:
        raise ValueError('请选择上电、按键或周期触发，周期取 100 至 60000 毫秒整数。')
    endpoints = project.get('endpoints',{'single':project})
    group = int(_digest([program,trigger,period])[:4],16)
    hardware = hw.describe(endpoints,cfg)
    pins = hardware['pins']
    guide = hardware['guide'] if 'tx' in endpoints else []
    button, led = blocks.get('board_button',{}), blocks.get('board_led',{})
    for role, ep in endpoints.items():
        prefix = 'GP' if ep['board'].startswith('pico') else 'GPIO' if ep['board']=='esp32s3' else 'D'
        parts = [pins[role]] if role!='single' else []
        if trigger=='button' and role!='rx':
            parts.append('按键 '+prefix+str(button.get('pin',6))+' 接 GND')
        if led and role!='tx':
            parts.append('LED '+prefix+str(led['pin'])+' 串联 1 kΩ 接 GND')
        pins[role] = '  '.join(parts) or '板内数字基带'
    guide.append({'button':'按下启动一批，松开后可再次触发。','boot':'上电后运行一批。',
                  'periodic':f'每 {period} ms 启动一批，上一批结束后继续。'}[trigger])
    if 'tx' in endpoints:
        guide.append(f'双端组号 {group}，发送端等待匹配的接收端就绪。')
    guide.append('独立固件上电运行，USB 可读取最近 8 批记录。断电后记录清空。')
    hardware['guide'] = guide
    options = dict(trigger=trigger,period_ms=period,group=group,pins=pins,guide=guide)
    for ep in endpoints.values():
        ep['hardware'] = hardware
        _write_firmware(ep,options,button,led,cfg['baudrate'])
    if 'endpoints' in project:
        project['files'] = {role+'/'+name:contents for role,ep in endpoints.items() for name,contents in ep['files'].items()}
        project['artifact_id'] = hashlib.sha256(''.join(ep['artifact_id'] for ep in endpoints.values()).encode()).hexdigest()
    project.update(autonomous=options,hardware=hardware)
    return project


def read_ports(project, ports):
    from src import communication_board_device as device
    result = {}
    for role,ep in project.get('endpoints',{'single':project}).items():
        port = ports[role]
        nonce = secrets.token_hex(6)
        port.reset_input_buffer()
        port.write(('LOG '+nonce+'\n').encode('ascii'))
        port.flush()
        row = next(device._records(port,nonce,10))
        if row.get('type')!='records' or any(row.get(k)!=ep[k] for k in ('board','role','artifact_id')):
            raise ValueError('请核对独立固件、板型和收发端口。')
        records = row['records']
        if (row['total']<0 or len(records)!=min(row['total'],8) or
                any(r['frames']+r['errors']!=ep['wire_config'][0] or not 0<=r['seq']<=65535 or
                    r['ok']!=(r['errors']==0) or len(bytes.fromhex(r['last_hex']))>256 for r in records)):
            raise ValueError('独立实验回读数据与工程不符。')
        result[role] = {key:row[key] for key in ('board','role','artifact_id','total','state','records')}
    return {'status':'ok','artifact_id':project['artifact_id'],'endpoints':result}


def read_records(project, ids):
    from src import communication_board_device as device
    endpoints = project.get('endpoints',{'single':project})
    if not project.get('autonomous') or not isinstance(ids,dict) or not all(ids.get(r) for r in endpoints):
        raise ValueError('请选择独立运行工程及对应的 USB 串口。')
    with device._device_lock, ExitStack() as stack:
        selected = {r:device._serial_for(ids[r],ep['board']) for r,ep in endpoints.items()}
        if len({d['path'] for d in selected.values()}) != len(endpoints):
            raise ValueError('收发端应分别选择独立的 USB 串口。')
        ports = {r:stack.enter_context(device._usb_port(d,endpoints[r]['board'])) for r,d in selected.items()}
        return read_ports(project,ports)
