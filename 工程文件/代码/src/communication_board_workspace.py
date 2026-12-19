"""Board planning, source navigation and sample-window metadata."""
from pathlib import Path
import math
import re

from src import communication_board_hardware as hw


def compatible(board, language, medium):
    if medium in ('wifi','ble'):
        return board in ('pico_w','esp32s3')
    if board in hw.PLATFORM_BOARDS:
        return language=='cpp' and medium not in ('wave','loopback')
    return True


def capabilities(boards, languages):
    return {board:{medium:[lang for lang in languages if compatible(board,lang,medium)]
                   for medium in (*hw.MEDIA,'wave','single','loopback')} for board in boards}


def validate_targets(blocks, choices, cfg):
    from src.communication_board_codegen import BoardCodeError
    wave = cfg.get('wave')
    link = next((b for b in blocks if b['kind'] in ('wave_link','uart_link','uart_loopback')),None)
    medium = 'wave' if wave else 'loopback' if link and link['kind']=='uart_loopback' else hw.MEDIA[cfg['medium']]
    for role,target in choices.items():
        if not isinstance(target,dict):
            continue
        board = target.get('board')
        if not compatible(board,target.get('language'),medium):
            advice = ('Wi-Fi 和 BLE 请使用 Pico W 或 ESP32-S3。' if medium in ('wifi','ble') else
                      'PWM 与 ADC 波形实验请选择 Pico、Pico W 或 ESP32-S3。' if wave else
                      '串口回环请选择 Pico、Pico W 或 ESP32-S3。' if medium=='loopback' else
                      'STM32 与 Arduino 请选择 C++。')
            raise BoardCodeError(role.upper()+'  '+advice,[link['id'] if link else blocks[0]['id']])
        pins = {}
        if link:
            if medium=='wave':
                out,adc = ((4,5),(1,2)) if board=='esp32s3' else ((14,15),(26,27))
                used = out if role=='tx' else adc if role=='rx' else out+adc
            elif medium in ('uart','loopback','module'):
                used = {'esp32s3':(17,18),'nucleo_f446re':(8,2),'arduino_nano_esp32':(8,9)}.get(board,(0,1))
            else:
                used = ()
            pins.update(dict.fromkeys(used,link['id']))
        for block in blocks:
            if (block['kind']=='board_led' and role!='tx') or (block['kind']=='board_button' and role!='rx'):
                pin=block['params']['pin']
                if pin in pins:
                    raise BoardCodeError(f'{role.upper()} 引脚 {pin} 重复使用，请更换 GPIO。',[pins[pin],block['id']])
                pins[pin]=block['id']


FUNCTIONS = {
    'pn_bits':'pn','crc_append':'crc_bits','crc_check':'crc_bits','conv_decode':'viterbi',
    'interleave':'interleave transpose_bits','deinterleave':'deinterleave transpose_bits',
    'scramble':'pn','descramble':'pn','board_errors':'channel_errors','awgn':'add_noise add_awgn',
    'phase_shift':'rotate','wave_link':'exchange sample_wave','board_sync':'synchronize',
    'board_carrier':'recover','board_equalizer':'equalize','board_match':'matched','board_rrc':'shape_rrc',
    'board_clock':'resample','board_frame':'frame_search','board_iq':'balance_iq',
    'board_dc':'remove_dc','board_agc':'apply_agc','board_fir':'lowpass',
    'board_button':'button_pressed pressed','board_led':'show_led indicator',
}


def navigation(ep, plan, definitions):
    # Locate definitions once per file, retaining the exact step range for inline operations.
    functions = {}
    for name,source in ep['files'].items():
        if Path(name).suffix not in ('.py','.cpp','.hpp') or name=='upload_wifi.py':
            continue
        for i,line in enumerate(source.splitlines(),1):
            function = re.match(r'^(?:def |static [\w:<>]+ )(\w+)\(',line)
            if function:
                functions[function[1]] = {'file':name,'start':i,'end':i}
    result = {}
    for step in ep['steps']:
        key,k = step['id'],step['kind']
        if k.startswith(('mod_','demod_')):
            candidates = ['modulate' if k.startswith('mod_') else 'demodulate']
        elif k=='uart_link':
            candidates = ['transmit','write_packet'] if ep.get('role')=='tx' else ['receive','read_packet']
        else:
            candidates = FUNCTIONS.get(k,k).split()
        span = next((functions[n] for n in candidates if n in functions),ep['source_map'][key])
        row = plan[key]
        result[key] = {**span,'input_count':row.get('input_count',0),'count':row['count'],
                       'description':definitions[k]['description']}
    return result


def describe(project,compiled):
    from src import communications as c
    cfg = c.online.link_config(project.get('program',compiled['program'])['blocks'])
    w = cfg.get('wave')
    plan = {r['id']:r for r in project.get('plan',compiled['plan'])}
    endpoints = project.get('endpoints',{'single':project})
    info = project.get('hardware') or hw.describe(endpoints,cfg)
    medium = info['medium']
    if len(endpoints)==1 and not w:
        medium = 'loopback' if project['experiment']=='uart' else 'single'
    summary, navigation_all = {},{}
    for role,ep in endpoints.items():
        ep['algorithms'] = navigation(ep,plan,c.BLOCKS)
        if role!='single':
            for key,span in ep['algorithms'].items():
                navigation_all[key] = {**span,'file':role+'/'+span['file']}
        sizes = [plan[s['id']]['count'] for s in ep['steps']]
        pins = info['pins'][role] if medium!='single' else 'USB'
        if project.get('autonomous'):
            extra = project['autonomous']['pins'].get(role)
            if extra:
                pins = extra
        allocation=project.get('memory_bytes',{}).get(role)
        if allocation is None:
            parts = [n*(16 if s['format']=='iq' else 1) for n,s in zip(sizes,ep['steps'])]
            allocation = 2*max(parts)+sum(parts)
        summary[role] = dict(buffer_bytes=allocation,trace_count=sum(sizes),trace_limit=4096,
                             board=ep['board'],language=ep['language'],pins=pins)
    if navigation_all:
        project['algorithms'] = navigation_all
    samples = next((plan[s['id']]['count'] for s in project['steps'] if s['kind']=='wave_link'),0)
    payload = (project['wire_config'][28] if project.get('online') and medium not in ('wave','single')
               else next((plan[s['id']]['count'] for s in project['steps'] if s['kind'] in ('uart_link','uart_loopback')),0))
    project['preflight'] = dict(endpoints=summary,samples=samples,sample_limit=800,
        sample_rate=w['sps']*w['rate'] if w else 0,payload_bits=payload,payload_limit=2048,medium=medium,
        guide=project.get('autonomous',{}).get('guide',info['guide']))
    return project


def annotated(project):
    """Keep the original line numbers, including for TX/RX project archives."""
    files = dict(project['files'])
    lines = files[project['entry_file']].splitlines(True)
    token = ' // ' if project['language']=='cpp' else ' # '
    for step in project['steps']:
        key = step['id']
        span = project['algorithms'][key]
        i = project['source_map'][key]['start']-1
        note = f"{step['label']}  输入 {span['input_count']}  输出 {span['count']}  {span['description']}  {span['file']} L{span['start']}"
        lines[i] = lines[i].rstrip()+token+note+'\n'
    files[project['entry_file']]=''.join(lines)
    return files


def capture_window(wave,options):
    if not isinstance(options,dict):
        raise ValueError('波形捕获参数应为对象。')
    data = wave['samples']
    trigger = options.get('trigger','free')
    level = options.get('level',.2)
    index,pre,length = (options.get(k,default) for k,default in [('index',1),('pre',0),('length',len(data))])
    if (trigger not in ('free','sync','level') or type(level) not in (int,float) or not 0<=level<=2 or
            any(type(v)!=int for v in (index,pre,length)) or not 1<=index<=10000 or not 0<=pre<length<=800):
        raise ValueError('请核对触发方式、电平、帧序号和采样窗口。')
    point = 0
    if trigger=='sync':
        point = wave['offset'] if wave['locked'] else None
    if trigger=='level':
        point = next((i for i,v in enumerate(data) if math.hypot(*v)>=level
                      and (not i or math.hypot(*data[i-1])<level)),None)
    start = max(0,(point or 0)-pre)
    wave['window'] = dict(index=index,triggered=point is not None,trigger_index=point,
                          start=start,end=min(len(data),start+length))
