"""Coordinate USB control, bidirectional probes and digital baseband captures."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import secrets
from threading import Event

from src import communication_board_batch as batch
from src import communication_board_device as device
from src import communication_board_online as online
from src import communication_online_run as reference
from src import communication_board_radio as radio
from src import communication_wave_capture as capture


def commands(ep, nonce, probe=False):
    fields = list(ep['wire_config'])
    fields[26] = int(probe)
    settings = ' '.join(map(str, fields))
    token = hashlib.sha256(settings.encode()).hexdigest()[:8]
    return (f'HELLO {nonce}', f"CFG {nonce} {ep['artifact_id']} {token} {settings}", f'RUN {nonce} {token}')


def _record(stream, kind):
    reply = next(stream)
    if reply.get('reason') in ('radio_config','radio_link'):
        raise ValueError('请核对 RADIO.md 中的网络配置、对端地址或蓝牙组号，再重新连接。')
    if reply.get('type') != kind:
        raise ValueError('开发板未按预期响应 ' + kind)
    return reply


def _collect(stream, ep, calibrate=False):
    fields = ep['wire_config']
    events, trace = [], None
    indices = {step['id']:step for step in ep['steps']}
    acquisition = capture.Acquisition(ep,calibrate) if ep.get('hardware',{}).get('medium')=='wave' else None
    for row in stream:
        kind = row.get('type')
        if kind=='error' and row.get('reason') in ('radio_config','radio_link'):
            raise ValueError('请核对无线网络配置、对端地址或蓝牙组号后重新配对。')
        if kind == 'done':
            if type(row.get('ms')) is not int or row['ms'] < 0 or type(row.get('ok')) is not bool:
                raise ValueError('开发板回读的结束状态异常。')
            if acquisition:
                if any(acquisition.parts.values()):
                    raise ValueError('硬件采集缺少结束回执。')
                row['captures'] = acquisition.data
            return events, trace, row
        if kind in ('samples','acquisition') and acquisition:
            acquisition.add(row)
            continue
        if kind=='wave' and trace and ep.get('hardware',{}).get('medium')=='wave':
            if not device._valid_samples(row.get('injected'),range(acquisition.count),'iq'):
                raise ValueError('注入后的 I/Q 波形长度或采样值异常。')
            trace['wave'] = {k:row[k] for k in ('offset','score','locked','clipped','gain','phase_deg','frequency_hz','taps')}
            trace['wave'].update(base=row.get('base',0),injected=row['injected'])
            rate = row.get('measured_sample_rate')
            if rate:
                trace['wave'].update(measured_sample_rate=rate,measured_symbol_rate=rate/fields[5])
        elif kind == 'batch':
            if (len(events) >= fields[0]*(fields[3]+2)*5 or type(row.get('ms')) is not int or row['ms']<0
                    or 'rtt_ms' in row and (type(row['rtt_ms']) is not int or row['rtt_ms']<0)):
                raise ValueError('在线实验回读的事件或时间异常。')
            events.append(row)
        elif kind == 'trace' and trace is None:
            if (not 1 <= row['index'] <= fields[0] or not 1 <= row['attempt'] <= fields[3]+1
                    or fields[25] not in (0,row['index']) or not row['nodes'].keys() <= indices.keys()):
                raise ValueError('捕获帧或节点与当前工程不一致。')
            start = len(fields)-30-len(indices) if ep['role']=='rx' else 0
            for i,step in enumerate(ep['steps'],start):
                key = step['id']
                if key in row['nodes'] and not device._valid_samples(row['nodes'][key],range(fields[30+i]),step['format']):
                    raise ValueError('节点回读的数据量或类型异常 ' + key)
            trace = {k:row[k] for k in ('index','attempt','nodes','syndromes','timings_us','viterbi')}
        else:
            raise ValueError('在线实验收到了异常回读。')
    raise ValueError('请检查设备是否完整运行。')


def _single(project, stream):
    _, trace, done = _collect(stream, project)
    if not done['ok'] or not trace or len(trace['nodes']) != len(project['steps']):
        raise ValueError('单板回读缺少节点。')
    steps, nodes = project['steps'], trace['nodes']
    source = [b for s in steps if s['kind'] in online.SOURCES for b in nodes[s['id']]]
    sink = nodes[steps[-1]['id']]
    errors = [i for i,(a,b) in enumerate(zip(source,sink,strict=True),1) if a!=b]
    trace['errors'] = errors
    matches = all(device._match_samples(nodes[s['id']],project['expected']['nodes'][s['id']],s) for s in steps)
    metrics = {'bit_errors':len(errors),'compared_bits':len(sink),'ber':len(errors)/len(sink),
               'expected_frames':1,'received_frames':1,'lost_frames':0,'fer':int(bool(errors)),
               'elapsed_ms':done['ms'],'evm_percent':reference.evm(steps,nodes)}
    return {'metrics':metrics,'status':'ok','nodes':nodes,'syndromes':trace['syndromes'],'trace':trace,
            'artifact_id':project['artifact_id'],'matches_reference':matches}


def _item(label, ok, detail):
    return {'label':label,'ok':bool(ok),'detail':detail}


def _wave(project,request,probe,checks,cancel,replay,calibrate):
    from src.communication_board_wave import result
    seconds = 60 if calibrate else 30
    if replay is not None and 'endpoints' in project:
        _,trace,done = _collect(request('rx',2,30),project['endpoints']['rx'])
        info = trace.pop('wave') if trace else None
        if trace:
            reference_tx = project['expected']['trace']['endpoints']['tx']
            trace = reference.merge_traces(dict(reference_tx,timings_us={},syndromes={},viterbi={}),trace)
    elif 'endpoints' in project:
        endpoints = project['endpoints']
        stream = request('rx',2,seconds)
        _record(stream,'ready')
        with ThreadPoolExecutor(max_workers=1) as pool:
            rx = pool.submit(_collect,stream,endpoints['rx'],calibrate)
            try:
                _,sent,tx_done = _collect(request('tx',2,seconds),endpoints['tx'],calibrate)
                _,trace,done = rx.result()
            finally:
                cancel.set()
        if not tx_done['ok'] or (not calibrate and not sent):
            raise ValueError('发送端 PWM 输出失败。')
        done['captures'].update(tx_done['captures'])
        if trace:
            info = trace.pop('wave')
            trace = reference.merge_traces(sent,trace)
    else:
        _,trace,done = _collect(request('single',2,seconds),project,calibrate)
        info = trace.pop('wave',None) if trace else None
    if not done['ok'] or (not calibrate and not trace):
        raise ValueError('ADC 等待训练序列超时，请核对 PWM、滤波电路、ADC 引脚与共地。')
    if calibrate:
        return capture.calibration(done['captures'])
    if not info or set(trace['nodes'])!=set(project['source_map']):
        raise ValueError('波形捕获或接收机节点回读不完整。')
    if probe:
        checks.append(_item('PWM 与 ADC 训练序列',info['locked'],f"同步相关度 {info['score']:.3f}  削顶 {info['clipped']} 点"))
        return {'ok':info['locked'],'checks':checks}
    if done['captures']:
        if set(done['captures'])!={'tx','rx'}:
            raise ValueError('请重新采集 PWM 与 ADC 两侧的完整记录。')
        info.update(acquisition=done['captures']['rx'],tx_acquisition=done['captures']['tx'])
    report = result(project['steps'],project['wire_config'],trace,info,done['valid'])
    report['metrics']['elapsed_ms'] = done['ms']
    sink = project['steps'][-1]['id']
    matches = info['locked'] and report['nodes'][sink]==project['expected']['nodes'][sink]
    return {**report,'status':'ok' if info['locked'] else 'unlocked','matches_reference':matches,
            'source':'board_replay' if replay is not None else 'device',
            'artifact_id':project['artifact_id']}


def _targets(project,probe,replay,calibrate):
    endpoints = project.get('endpoints',{'single':project})
    if replay is not None or calibrate:
        if project.get('hardware',{}).get('medium')!='wave' or probe or (calibrate and replay is not None):
            raise ValueError('请选择波形工程，分别运行 ADC 回放或时钟校准。')
        if replay is not None and 'rx' in endpoints:
            return {'rx':endpoints['rx']}
    return endpoints


def run_ports(project, ports, nonce, probe=False, *, replay=None, calibrate=False):
    endpoints = _targets(project,probe,replay,calibrate)
    action = 2 if replay is not None else 3 if calibrate else int(probe)
    sequence = {r:commands(ep,nonce,action) for r,ep in endpoints.items()}
    receipts = {}
    cancel = Event()
    checks = []

    def request(role, step, seconds=8):
        port = ports[role]
        line = step if isinstance(step,str) else sequence[role][step]
        port.write((line+'\n').encode('ascii'))
        port.flush()
        return device._records(port,nonce,seconds,cancel)

    for role,ep in endpoints.items():
        ports[role].reset_input_buffer()
        hello = _record(request(role,0),'hello')
        if hello.get('protocol')!=3 or any(hello.get(k)!=ep[k] for k in ('board','language','role','artifact_id')):
            raise ValueError(role.upper()+' 固件、角色或工程与当前选择不一致，请核对端口并部署当前源码。')
        checks.append(_item(role.upper()+' 固件握手',True,f"{ep['board']} {ep['language']} {ep['artifact_id'][:10]}"))
    medium = project.get('hardware',{}).get('medium')
    wireless = medium in ('wifi','ble')
    for role in (('rx','tx') if wireless else endpoints):
        configured = _record(request(role,1,25 if wireless else 8),'configured')
        if configured.get('token')!=sequence[role][2].split()[-1]:
            raise ValueError(role.upper()+' 运行参数回读不一致。')
        ep = endpoints[role]
        fields = list(ep['wire_config'])
        fields[26] = action
        receipts[role] = dict(role=role,board=ep['board'],language=ep['language'],nonce=nonce,protocol=3,
                              artifact_id=ep['artifact_id'],token=configured['token'],wire_config=fields)
        if replay is not None:
            receipts[role]['replay'] = capture.upload(ep,replay,nonce,configured['token'],
                                                      lambda line:_record(request(role,line),'part'))
    checks.append(_item('运行参数',True,'配置已确认'))
    if medium=='wave':
        result = _wave(project,request,probe,checks,cancel,replay,calibrate)
        return {**result,'receipts':receipts,'nonce':nonce}
    if 'single' in endpoints:
        return {'ok':True,'checks':checks} if probe else {
            **_single(project,request('single',2,30)),'receipts':receipts,'nonce':nonce}
    cfg = project['batch_config']
    fields = project['wire_config']
    per_try = cfg['delay_ms']+cfg['jitter_ms']+cfg['timeout_ms']+batch.read_ms(cfg,fields[28])+500
    if wireless:
        per_try += 2000
    seconds = 8 if probe else 30+fields[0]*(cfg['interval_ms']+(1+fields[2]*fields[3])*per_try)/1000
    rx_stream = request('rx',2,seconds)
    _record(rx_stream,'ready')
    with ThreadPoolExecutor(max_workers=1) as pool:
        received = pool.submit(_collect,rx_stream,endpoints['rx'])
        try:
            tx, sent, tx_done = _collect(request('tx',2,seconds),endpoints['tx'])
            rx, observed, rx_done = received.result()
        finally:
            cancel.set()
    success = tx_done['ok'] and rx_done['ok']
    if probe:
        checks += [_item('DATA 正向探测',rx_done['ok'],'TX 到 RX  0x55'),
                   _item('ACK 反向探测',tx_done['ok'],'RX 到 TX  确认帧')]
        return {'ok':success,'checks':checks,**(radio.telemetry(cfg,tx_done,rx_done) if wireless and cfg['radio_live'] else {})}
    report = batch.summarize(cfg,nonce,tx,rx,tx_done['ms'],fields[27],fields[28],version=3,compact=fields[25]==-1)
    trace = reference.merge_traces(sent,observed)
    reference.annotate(report,project['steps'],trace,fields[27])
    if wireless and cfg['radio_live']:
        report.update(radio.telemetry(cfg,tx_done,rx_done,report))

    def outcomes(frames):
        return [(f['source_hex'],f.get('sink_hex'),f['attempts'],f['confirmed'],
                 [e['event'] for e in f['events']]) for f in frames]

    return {**report,'status':'ok' if success else 'idle','nonce':nonce,'artifact_id':project['artifact_id'],'receipts':receipts,
            'matches_reference':success and outcomes(report['frames'])==outcomes(project['batch_reference']['frames']),
            'endpoints':{r:{k:ep[k] for k in ('board','language','artifact_id')} for r,ep in endpoints.items()}}


def measure(project, ids, probe=False, *, replay=None, calibrate=False):
    import serial
    endpoints = _targets(project,probe,replay,calibrate)
    checks = []
    if probe:
        tools = device.devices()['tools']
        for role,ep in endpoints.items():
            required = (['platformio'] if ep['board'] in online.hw.PLATFORM_BOARDS else ['mpremote'] if ep['language']=='micropython' else ['esp_idf'] if ep['board']=='esp32s3'
                        else ['sdk','compiler','cmake','ninja'])
            missing = [name for name in ['serial',*required] if not tools.get(name)]
            checks.append(_item(role.upper()+' 工具链',not missing,'缺少 '+'、'.join(missing) if missing else '可用'))
            checks.append(_item(role.upper()+' 数据缓冲估算',True,str(project['memory_bytes'][role])+' B'))
    try:
        if not isinstance(ids,dict) or not all(isinstance(ids.get(r),str) and ids[r] for r in endpoints):
            raise ValueError('请选择各端的 USB 串口。')
        with device._device_lock, ExitStack() as stack:
            selected = {r:device._serial_for(ids[r],ep['board']) for r,ep in endpoints.items()}
            if len({d['path'] for d in selected.values()}) != len(endpoints):
                raise ValueError('收发两端需要独立的 USB 串口。')
            ports = {r:stack.enter_context(device._usb_port(d,endpoints[r]['board'])) for r,d in selected.items()}
            checks.append(_item('USB 串口',True,'已连接'))
            result = run_ports(project,ports,secrets.token_hex(6),probe,replay=replay,calibrate=calibrate)
    except (serial.SerialException,ValueError) as exc:
        if probe:
            return {'ok':False,'checks':checks+[_item('连接检查',False,str(exc))]}
        raise ValueError(str(exc)) from exc
    if probe:
        return {**result,'ok':result['ok'] and all(c['ok'] for c in checks),'checks':checks+result['checks']}
    return {**result,'device_ids':{r:ids[r] for r in endpoints}}
