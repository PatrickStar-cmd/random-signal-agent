"""Compile bounded Scratch chains to the shared online device protocol."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from src import communication_board_hardware as hw
from src import communication_board_autonomous as aut

SOURCES = {'bit_pattern', 'text', 'pn_bits', 'random_bits'}
ENCODERS = {'crc_append', 'scramble', 'conv_encode', 'hamming_encode', 'repeat_encode', 'interleave'}
DECODERS = {'crc_check', 'descramble', 'conv_decode', 'hamming_decode', 'repeat_decode', 'deinterleave'}
WIDTHS = {'bpsk':1, 'qpsk':2, 'qam16':4, 'dbpsk':1, 'dqpsk':2}
CHANNELS = {'ideal', 'awgn', 'attenuation', 'phase_shift'}
KINDS = (aut.KINDS | hw.WAVE_KINDS | SOURCES | ENCODERS | DECODERS | CHANNELS | {'bit_flip', 'uart_link', 'board_errors', 'sink'} |
         {prefix + scheme for scheme in WIDTHS for prefix in ('mod_', 'demod_')})
LINK_KEYS = ('frames', 'interval_ms', 'arq', 'retries', 'timeout_ms', 'fault', 'fault_first',
             'fault_every', 'fault_attempt', 'fault_bit')
ERROR_KEYS = ('bit_error_ppm', 'burst_start', 'burst_len', 'burst_first', 'burst_every', 'burst_alt')
ONLINE_ONLY = ('mode', 'precision', 'loss_ppm', 'delay_ms', 'jitter_ms', 'online', *hw.RADIO_PARAMS)
TEMPLATES = Path(__file__).parent / 'board_templates'


def register(block, number, field, blocks):
    hw.register(block,number,field,blocks)
    aut.register(block,number,field,blocks)
    blocks['uart_link']['params'].update(
        online=field('在线调参固件', False, 'boolean'),
        mode=field('载荷类型', 0, 'select', choices=[0,1,2], choice_labels={
            0:'比特', 1:'复基带浮点 I/Q', 2:'定点 I/Q'}),
        precision=field('定点精度 / 位', 16, 'select', choices=[8,12,16]),
        loss_ppm=number('随机丢帧概率 / ppm', 0, 0, 1000000, True),
        delay_ms=number('基础延迟 / ms', 0, 0, 1000, True),
        jitter_ms=number('随机抖动上限 / ms', 0, 0, 1000, True))
    block('board_errors', '随机与突发误码', 'rx_converter',
          '在硬判决或板间比特传输后注入误码，可对照交织、纠错和重传。',
          bit_error_ppm=number('随机误码概率 / ppm', 0, 0, 1000000, True),
          burst_start=number('突发起始位', 1, 1, 2048, True),
          burst_len=number('突发长度 / 位', 4, 0, 2048, True),
          burst_first=number('首次突发帧', 1, 1, 100, True),
          burst_every=number('突发周期 / 帧（0 为一次）', 0, 0, 100, True),
          burst_alt=number('交替突发长度（0 为固定）', 0, 0, 2048, True))


def presets(preset):
    def example(label, scheme='qpsk', *, source='pn_bits', count=48, encode=(), channel=(),
                errors=None, link=None, params=None):
        decode = dict(zip(('crc_append','scramble','interleave','conv_encode','hamming_encode'),
                          ('crc_check','descramble','deinterleave','conv_decode','hamming_decode')))
        chain = [source, *encode, 'mod_'+scheme, 'uart_link', *channel, 'demod_'+scheme]
        if errors is not None:
            chain.append('board_errors')
        chain.extend([*(decode[k] for k in reversed(encode)), 'sink'])
        changes = {source: {'count': count, **({'degree':9} if source=='pn_bits' else {})},
                   'uart_link': {'online':True,'mode':2,'frames':10,'interval_ms':20,'timeout_ms':300, **(link or {})},
                   'interleave':{'columns':7}, 'deinterleave':{'columns':7},
                   'board_errors':errors or {}, **(params or {})}
        program = preset(chain, {i:changes.get(k,{}) for i,k in enumerate(chain)})
        return {'label':label,'program':program}

    burst = dict(burst_first=10, burst_every=10, burst_len=4, burst_alt=17)
    return {'board_live_'+key: value for key,value in {
        'bpsk':example('双板 BPSK 数字基带', 'bpsk', count=32, link={'mode':1}),
        'qpsk':example('双板 QPSK 星座传输', source='text', params={'text':{'text':'海洋 QPSK'}}),
        'qam16':example('16-QAM 调制解调','qam16', count=96, channel=['attenuation'],
                        params={'attenuation':{'db':3}}),
        'awgn':example('QPSK 高斯白噪声', source='random_bits', channel=['awgn'], params={'awgn':{'esn0_db':6}}),
        'phase':example('相位偏移与星座旋转',channel=['phase_shift'], params={'phase_shift':{'degrees':55},
                        'demod_qpsk':{'compensate':False}}),
        'dbpsk':example('DBPSK 差分解调','dbpsk',count=32,channel=['phase_shift'],
                        params={'phase_shift':{'degrees':100},'demod_dbpsk':{'compensate':False}}),
        'conv':example('卷积码与 Viterbi 译码',encode=['conv_encode'],errors={'burst_len':1}),
        'interleave':example('交织抗突发误码',encode=['hamming_encode','interleave'], errors={'burst_len':4}),
        'scramble':example('扰码与解扰','dqpsk',encode=['crc_append','scramble'],
                           params={'crc_append':{'width':32},'crc_check':{'width':32}}),
        'arq':example('FEC 与 ARQ 联合传输',encode=['crc_append','hamming_encode','interleave'],
                      errors=burst,link={'frames':100,'arq':1}),
        'sweep':example('信噪比与 BER 自动扫描',source='random_bits',channel=['awgn'],
                        link={'frames':100,'interval_ms':5}, params={'awgn':{'esn0_db':0}}),
        'quantize':example('定点量化精度与 EVM','qam16',count=128,link={'precision':8}),
    }.items()}


def link_config(blocks):
    from src.communications import BLOCKS
    params = {n:spec['default'] for n,spec in BLOCKS['uart_link']['params'].items()}
    for b in blocks:
        if b['kind']=='uart_link':
            params.update(b['params'])
        if b['kind']=='wave_link':
            params['wave'] = b['params']
    return params


def needs_online(items):
    from src.communications import BLOCKS
    kinds = {b['kind'] for b in items}
    if kinds & aut.KINDS:
        return True
    if 'uart_link' not in kinds:
        return bool(kinds & (hw.WAVE_KINDS | {'board_errors'}))
    cfg = link_config(items)
    return (any(cfg[n] != BLOCKS['uart_link']['params'][n]['default'] for n in ONLINE_ONLY) or
            bool(kinds & {'board_errors','random_bits','conv_encode','interleave','scramble','crc_append'}) or
            any(k.startswith('mod_') for k in kinds))


def wire_bits(mode, precision, count):
    if mode == 0:
        return count
    if mode == 1:
        return 64 * count
    return (16 if precision == 8 else 32) * count


def build(program):
    from src import communications as c
    items = program['blocks']
    cfg = link_config(items)
    kinds = [b['kind'] for b in items]
    paired = 'uart_link' in kinds
    wave = cfg.get('wave')
    wave_stage = ''
    extra = 8 if 'board_frame' in kinds else 0
    if wave and paired:
        raise ValueError('请选择一种物理传输介质。')
    plan, stack = [], []
    count = 0
    phase = 'source'
    scheme = None
    bridge = None
    for i,b in enumerate(items):
        kind, p = b['kind'], b['params']
        def require(ok, message):
            if not ok:
                raise ValueError(f"第 {i+1} 块「{c.BLOCKS[kind]['label']}」：{message}")
        require(kind in KINDS or wave and kind=='tx_identified_model', '请选择支持在线实验的板端积木。')
        before = count
        if kind in SOURCES:
            require(phase=='source','信源须放在链路开头。')
            if kind=='pn_bits':
                c.communication_codecs.pn(1,p['degree'],p['initial'])
            size = c.advanced_communications.source_count(b,program)
            count += size
            require(sum(k in ('text','bit_pattern') for k in kinds)<=1,'每条在线链路支持一个文本或自定义比特信源。')
        else:
            require(count>0,'请先添加数字信源。')
        if kind=='board_button':
            require(phase=='source' and i>0 and items[i-1]['kind'] in SOURCES and kinds.count(kind)==1,
                    '按键应位于最后一个比特信源之后。')
            phase='tx'
        elif kind=='board_led':
            require(phase=='rx' and kinds[i+1:i+2]==['sink'],'请将 LED 放在信宿之前。')
        elif kind in ENCODERS:
            require(phase in ('source','tx'),'编码积木须在调制或比特传输之前。')
            phase = 'tx'
            if kind=='crc_append':
                require(not stack,'业务 CRC 须放在其他编码器之前。')
                count += p['width']
            elif kind=='scramble':
                c.communication_codecs.pn(1,p['degree'],p['initial'])
            elif kind=='conv_encode':
                count = (count+2)*2
            elif kind=='hamming_encode':
                count = math.ceil(count/4)*7
            elif kind=='repeat_encode':
                count *= p['factor']
            elif kind=='interleave':
                count = math.ceil(count/p['columns'])*p['columns']
            stack.append((kind,p,before))
        elif kind.startswith('mod_'):
            require(phase in ('source','tx'),'调制器须放在发送端。')
            scheme = kind[4:]
            padded_count = count
            count = math.ceil(count/WIDTHS[scheme]) + int(scheme.startswith('d'))
            phase = 'symbols'
        elif kind=='board_rrc':
            require(phase=='symbols' and kinds[i+1:i+2] in (['wave_link'],['tx_identified_model']),'请在调制与 PWM 输出之间放置成形积木。')
            symbol_count = count
            count = (count+35+extra)*wave['sps']
        elif kind=='tx_identified_model':
            from src.identification import coefficients
            require(phase=='symbols' and kinds[i+1:i+2]==['wave_link'], '请将前端模型放在 PWM 与 ADC 前一位。')
            require(math.isclose(p['rate_hz'], wave['rate']*wave['sps']), '模型采样率须与发送采样率一致。')
            coefficients(p)
            if kinds[i-1]!='board_rrc':
                symbol_count = count
                count = (count+35+extra)*wave['sps']
        elif kind=='wave_link':
            require(phase=='symbols' and not wave_stage,'PWM 输出前请接入调制器。')
            require(abs(p['frequency_hz']) < p['rate']/32,'频偏绝对值须小于符号速率的 1/32。')
            wave_stage = 'samples'
            if kinds[i-1] not in ('board_rrc','tx_identified_model'):
                symbol_count = count
                count = (count+35+extra)*p['sps']
            require(count<=800,'波形采样上限为 800 点，请缩短信源或减少每符号采样点数。')
            phase = 'capture'
        elif kind in hw.SAMPLE_KINDS:
            require(wave_stage=='samples' and kinds.count(kind)==1,'请在 ADC 采集与符号同步之间放置一次该处理。')
            if kind=='board_frame':
                require(kinds[i-1]=='wave_link','请在 ADC 采集后先定位帧，再处理采样。')
                count -= extra*wave['sps']
        elif kind=='board_sync':
            require(wave_stage=='samples','请将符号同步接在 PWM 与 ADC 之后。')
            require('board_rrc' not in kinds or 'board_match' in kinds[:i],'请在符号同步前加入接收匹配滤波。')
            wave_stage, phase, count = 'sync','channel',symbol_count
        elif kind=='board_carrier':
            require(phase=='channel' and wave_stage=='sync','请在符号同步之后恢复载波。')
            wave_stage = 'carrier'
        elif kind=='board_equalizer':
            require(phase=='channel' and wave_stage in ('sync','carrier'),'均衡器接在同步或载波恢复之后。')
            wave_stage = 'equalizer'
        elif kind=='uart_link':
            require(bridge is None and phase in ('source','tx','symbols'),'一条链路只使用一个板间 UART。')
            require(bool(cfg['mode']) == (phase=='symbols'),'调制后选择浮点或定点 I/Q，传输比特请选择比特模式。')
            bridge = i
            n = wire_bits(cfg['mode'],cfg['precision'],count)
            require(n<=2048,f'载荷 {n} 位超过 2048 位，请缩短信源或降低定点精度。')
            require(cfg['fault']!=1 or cfg['fault_bit']<=n,'翻转位置超过有效载荷。')
            require(cfg['fault']!=3 or cfg['arq'],'丢弃 ACK 需要开启停等确认。')
            require(not cfg['fault'] or cfg['fault_first']<=cfg['frames'],'首次注错帧超过总帧数。')
            require(not cfg['fault'] or cfg['fault_attempt']<=1+cfg['arq']*cfg['retries'],'注错尝试序号超过可用次数。')
            phase = 'channel' if cfg['mode'] else 'rx'
        elif kind in CHANNELS:
            require(not wave,'请在 PWM 与 ADC 积木中设置波形信道参数。')
            require(phase=='channel' or (not paired and phase=='symbols'),'请将信道放在 I/Q 接收后、解调前。')
            require(kinds.count(kind)==1,'同一种在线信道积木只放置一次。')
            phase = 'channel'
        elif kind.startswith('demod_'):
            require((not wave or wave_stage in ('sync','carrier','equalizer')) and phase=='channel' and kind[6:]==scheme,'解调器应与发送端配对，且位于信道之后。')
            count = padded_count
            phase = 'rx'
        elif kind=='board_errors':
            require(phase=='rx' and kinds.count(kind)==1,'在解调或 UART 比特接收后放置一次。')
            require(not p['burst_len'] or p['burst_start']<=count,'突发起始位超过比特长度。')
        elif kind=='bit_flip':
            c.validate_bit_flip(p,phase,'比特',stack,count,lambda msg:require(False,msg))
        elif kind in DECODERS:
            require(phase=='rx' and stack,'请先接收并配对编码器。')
            encoder, params, count = stack.pop()
            require(c.PAIRS[kind]==encoder and params==p,'请按发送端编码的相反顺序配对，并保持编码参数一致。')
        elif kind=='sink':
            require(i==len(items)-1 and phase=='rx' and not stack,'请完成收发和配对译码后连接信宿。')
        require(count<=2048, '每块积木最多处理 2048 个数据，请缩短信源。')
        plan.append({'id':b['id'],'kind':kind,'label':c.BLOCKS[kind]['label'],'input_count':before,
                     'count':size if kind in SOURCES else count,
                     'output':'复基带符号' if phase in ('symbols','channel','capture') else '比特'})
    if kinds[-1]!='sink':
        raise ValueError('链路末端需要信宿。')
    model = 'PWM 与 ADC 基带波形' if wave else hw.LABELS[cfg['medium']] if paired else '单板'
    if 'tx_identified_model' in kinds:
        model = '前端模型预测'
    token = hashlib.sha256(json.dumps(program, sort_keys=True, ensure_ascii=False, separators=(',',':')).encode()).hexdigest()
    return {'program':program,'plan':plan,'token':token,'source_kind':'digital','transport':'uart' if paired else 'board','online':True,
            'summary':f'{len(items)} 个积木   每帧 {count} 位   {cfg["frames"]} 帧',
            'model':'在线数字基带   '+model}


def _fixed(b):
    p = b['params']
    keys = ('degree','initial') if 'degree' in p else ('codeword','position') if 'codeword' in p else (
        'width','columns','factor','compensate')
    if b['kind']=='board_clock':
        return [p['ppm'],int(p['emulate'])]
    if b['kind'] in ('board_equalizer','board_fir'):
        return [p['taps'],0]
    return ([int(p[k]) for k in keys if k in p]+[0,0])[:2]


def steps(program):
    return [(b['id'], b['kind'], *_fixed(b), i) for i,b in enumerate(program['blocks'])]


def controls(program, trace_frame=1):
    from src.communications import BLOCKS
    fields = []
    for block in program['blocks']:
        k = block['kind']
        keys = {'text':['text'], 'uart_link':[*LINK_KEYS,'loss_ppm','delay_ms','jitter_ms'],
                'wave_link':['rate','sps','amplitude','phase','frequency_hz','echo','snr'],
                'board_sync':['threshold'],'board_equalizer':['mu'],'board_errors':ERROR_KEYS, 'awgn':['esn0_db'], 'phase_shift':['degrees'], 'attenuation':['db']}.get(k,[])
        if k=='uart_link' and block['params'].get('mode')==2:
            keys.append('precision')
        for name in keys:
            spec = BLOCKS[k]['params'][name]
            key = {'esn0_db':'snr','degrees':'phase','db':'attenuation'}.get(name,name)
            item = {'key':key,'block_id':block['id'],'label':spec['label'],'value':block['params'].get(name,spec['default']),
                    'type':spec['type'],'param':name}
            if spec['type']=='select':
                labels = spec.get('choice_labels',{})
                item['choices'] = [{'value':n,'label':labels.get(n,str(n))} for n in spec['choices']]
            elif spec['type'] in ('integer','number'):
                item.update(type='number',min=spec['min'],max=spec['max'],step=1 if spec['type']=='integer' else .01)
            fields.append(item)
    fields.append({'key':'seed','type':'number','min':1,'max':2147483646,'step':1,'label':'实验随机种子',
                   'value':program['seed'] % 2147483647 or 1,'block_id':program['blocks'][0]['id']})
    if any(b['kind']=='uart_link' for b in program['blocks']):
        fields.append({'key':'trace_frame','type':'number','min':-1,'max':100,'step':1,'value':trace_frame,
                       'label':'捕获帧（0 首次异常，-1 性能）','block_id':None})
    return fields


def configure(program, settings):
    from src import communications as c
    if not isinstance(settings,dict):
        raise ValueError('运行参数应为对象。')
    program = deepcopy(program)
    fields = {x['key']:x for x in controls(program)}
    blocks = {b['id']:b for b in program['blocks']}
    trace = 1
    for key,value in settings.items():
        if key not in fields:
            raise ValueError('当前链路无法在线设置该参数 ' + key)
        item = fields[key]
        if key in ('trace_frame','seed'):
            value = c.numeric(value,item['label'],item['min'],item['max'],True)
            if key=='trace_frame':
                trace = value
            else:
                program['seed'] = value
        else:
            blocks[item['block_id']]['params'][item['param']] = value
    program = c.normalize(program)
    if trace > link_config(program['blocks'])['frames']:
        raise ValueError('指定捕获帧超过本批帧数。')
    return build(program), trace


def parameters(compiled, trace=1):
    program, plan = compiled['program'], compiled['plan']
    blocks = program['blocks']
    by_kind = {b['kind']:b['params'] for b in blocks}
    cfg = link_config(blocks)
    length = next((r['count'] for r in plan if r['kind']=='uart_link'),plan[-1]['count'])
    payload = wire_bits(cfg['mode'], cfg['precision'], length)
    text = '-'
    if 'text' in by_kind:
        text = by_kind['text']['text'].encode('utf8').hex()
    elif 'bit_pattern' in by_kind:
        text = np.packbits([int(v) for v in by_kind['bit_pattern']['pattern']]).tobytes().hex()
    errors = by_kind.get('board_errors', dict(zip(ERROR_KEYS,(0,1,0,1,0,0))))
    fields = [cfg[k] for k in LINK_KEYS] + [cfg['mode'],cfg['precision'],program['seed'] % 2147483647 or 1]
    for kind,name in [('awgn','esn0_db'),('attenuation','db'),('phase_shift','degrees')]:
        fields.append(round(by_kind.get(kind,{}).get(name,0)*100))
    fields += [errors[k] for k in ERROR_KEYS]
    fields += [cfg[k] for k in ('loss_ppm','delay_ms','jitter_ms')]
    fields += [trace,0,plan[-1]['count'],payload,text]
    if 'wave' in cfg:
        # Waveform runs use the packet scheduler slots for sample clock and receiver settings.
        w = cfg['wave']
        fields[1] = w['rate']
        fields[4:10] = [w['amplitude'],w['sps'],round(1000*w['frequency_hz']),round(1000*w['echo']),
                        by_kind['board_sync']['threshold'],round(1000*by_kind.get('board_equalizer',{}).get('mu',.55))]
        fields[13], fields[15] = round(100*w['snr']),round(100*w['phase'])
        fields[14] = by_kind.get('board_rrc',{}).get('rolloff',0)
        fields[22] = 8 if 'board_frame' in by_kind else 0
    return fields + [r['count'] for r in plan]


def _endpoint(role, target, rows, program_steps, cfg, fields):
    from src import communication_board_codegen as gen
    if not isinstance(target,dict) or target.get('board') not in gen.BOARDS or target.get('language') not in gen.LANGUAGES:
        raise ValueError('请分别选择两端的板型和语言。')
    board, language = target['board'], target['language']
    esp, cpp = board==gen.ESP32, language=='cpp'
    if board in hw.PLATFORM_BOARDS and not cpp:
        raise ValueError('STM32 与 Arduino 请选择 C++。')
    if 'wave' in cfg and board in hw.PLATFORM_BOARDS:
        raise ValueError('PWM 与 ADC 波形实验请选择 Pico、Pico W 或 ESP32-S3。')
    if cfg['medium'] in (1,2) and board not in ('pico_w','esp32s3'):
        raise ValueError('Wi-Fi 和 BLE 请在两端选择 Pico W 或 ESP32-S3。')
    entry = ('main/main.cpp' if esp else 'main.cpp') if cpp else 'main.py'
    files = {}
    template = (TEMPLATES / ('online.cpp.in' if cpp else 'online.py.in')).read_text('utf8')
    if cpp:
        gen._cmake(files,board,True)
        for name,src in [('board_uart','esp_uart' if esp else 'pico_uart'),('batch_clock','batch_clock')]:
            files[Path(entry).with_name(name+'.hpp').as_posix()] = (TEMPLATES / (src+'.hpp.in')).read_text('utf8')
        if esp:
            files['main/esp_console.hpp'] = (TEMPLATES / 'esp_console.hpp.in').read_text('utf8')
    else:
        template = template.replace('@DSP@',Path(__file__).with_name('communication_board_dsp.py').read_text('utf8'))
    substitutions = {'ROLE':role,'BOARD':board,'BAUDRATE':str(cfg['baudrate']),
        'PLATFORM_INCLUDES':'#include "esp_console.hpp"' if esp else '#include "pico/stdlib.h"\n#include "hardware/uart.h"',
        'MAIN':'extern "C" void app_main()' if esp else 'int main()',
        'MAIN_RETURN':'return' if esp else 'return 0','CONSOLE_INIT':'start_console()' if esp else 'stdio_init_all()',
        'UART':'1' if esp else '0','TX':'17' if esp else '0','RX':'18' if esp else '1'}
    for k,v in substitutions.items():
        template = template.replace('@'+k+'@',v)
    prefix,suffix = template.split('@PROGRAM@')
    line = prefix.count('\n')+1
    body, spans = [], {}
    for i,row in enumerate(program_steps):
        values = ', '.join(json.dumps(field) for field in row)
        body.append('    '+(('{'+values+'}') if cpp else ('('+values+')'))+',')
        spans[row[0]] = {'file':entry,'start':line+i,'end':line+i}
    files[entry] = prefix+'\n'.join(body)+suffix
    if board in hw.PLATFORM_BOARDS:
        from src import communication_board_platforms as platforms
        files,entry = platforms.adapt(files,entry,board,role,cfg['baudrate'])
    if cfg['medium']:
        from src import communication_board_radio as radio
        files,entry = radio.adapt(files,entry,board,language,role,cfg)
    if 'wave' in cfg:
        from src import communication_board_wave as wave
        wave.adapt(files,entry,board,cpp)
    if 'wave' in cfg or cfg['medium'] or board in hw.PLATFORM_BOARDS:
        lines = files[entry].splitlines()
        for span,statement in zip(spans.values(),body):
            number = lines.index(statement)+1
            span.update(file=entry,start=number,end=number)
    artifact = hashlib.sha256(json.dumps(files,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    files[entry] = files[entry].replace('@ARTIFACT@',artifact)
    if 'upload_wifi.py' in files:
        files['upload_wifi.py'] = files['upload_wifi.py'].replace('@ARTIFACT@',artifact)
    return {'files':files,'source_map':spans,'entry_file':entry,'artifact_id':artifact,'role':role,'board':board,
            'language':language,'online':True,'wire_config':fields,'steps':rows,
            'experiment':'link' if role!='single' else 'baseband'}


def generate(built, language, board, targets, settings):
    from src import communications as c, communication_online_run as run, communication_board_batch as batch
    compiled, trace = configure(built['built']['program'],settings)
    program,plan = compiled['program'], compiled['plan']
    blocks = program['blocks']
    cfg = link_config(blocks)
    fields = parameters(compiled,trace)
    rows = [{'id':b['id'],'kind':b['kind'],'label':c.BLOCKS[b['kind']]['label'],
             'format':'iq' if r['output']=='复基带符号' else 'bits',
             **(b['params'] if b['kind']=='bit_flip' else {})} for b,r in zip(blocks,plan)]
    program_steps = steps(program)
    bridge_kind = 'wave_link' if cfg.get('wave',{}).get('dual') else 'uart_link'
    split = next((i for i,b in enumerate(blocks) if b['kind']==bridge_kind),None)
    if split is None:
        targets = {'single':{'board':board,'language':language}}
        sections = {'single':slice(None)}
    else:
        if not isinstance(targets,dict):
            raise ValueError('请分别选择发送端和接收端的板型与语言。')
        sections = {'tx':slice(None, split+1),'rx':slice(split,None)}
    if cfg['medium'] in (1,2) and any(isinstance(t,dict) and t.get('language')=='cpp' for t in targets.values()):
        cfg['radio_live'] = True
    endpoints, memory = {}, {}
    for role,section in sections.items():
        ep = _endpoint(role,targets.get(role),rows[section],program_steps[section],cfg,fields)
        endpoints[role] = ep
        if trace!=-1 and sum(r['count'] for r in plan[section])>4096:
            raise ValueError('详细捕获每端最多 4096 个数据，请缩短信源或选择性能模式。')
        sizes = [r['count']*(16 if step['format']=='iq' else 1) for r,step in zip(plan[section],rows[section])]
        memory[role] = 2*max(sizes)+3*((fields[28]+7)//8+16)+(sum(sizes) if trace!=-1 else 0)
    report, first, _ = run.reference(compiled,fields)
    expected = {'nodes':first['nodes'],'syndromes':first['syndromes'],'metrics':report['metrics']}
    options = controls(program,trace)
    common = {'steps':rows,'plan':plan,'expected':expected,'memory_bytes':memory,'controls':options,'program':program,
              'settings':{f['key']:f['value'] for f in options},'online':True,'wire_config':fields,
              'host_tools':[t['id'] for t in built['document']['tools']]}
    if 'wave' in cfg or cfg['medium'] or any(ep['board'] in hw.PLATFORM_BOARDS for ep in endpoints.values()):
        common['hardware'] = hw.describe(endpoints,cfg)
        for ep in endpoints.values():
            ep['hardware'] = common['hardware']
    if split is None:
        return {**endpoints['single'],**common,'expected':report}
    files, ranges = {}, {}
    for role,ep in endpoints.items():
        if 'wave' not in cfg:
            ep['batch_config'] = cfg
        ep['expected'] = {k:{key:v for key,v in expected[k].items() if key in ep['source_map']}
                          for k in ('nodes','syndromes')}
        if role=='tx' and cfg['mode']:
            ep['expected']['nodes'][blocks[split]['id']] = first['nodes'][blocks[split-1]['id']]
        files.update({role+'/'+name:content for name,content in ep['files'].items()})
        ranges.update({k:{**s,'file':role+'/'+s['file']} for k,s in ep['source_map'].items()})
    key = hashlib.sha256(''.join(ep['artifact_id'] for ep in endpoints.values()).encode()).hexdigest()
    dual = {'expected':report} if 'wave' in cfg else {
        'batch_config':cfg,'batch_reference':report,'frame':batch.sample_frame(report['frames'][0],fields[28])}
    return {**common,**dual,'experiment':'link','endpoints':endpoints,'files':files,'source_map':ranges,
            'entry_file':'tx/'+endpoints['tx']['entry_file'],'artifact_id':key,'bridge':blocks[split]['id']}
