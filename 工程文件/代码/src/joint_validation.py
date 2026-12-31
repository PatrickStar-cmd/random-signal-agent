"""Score a frozen board record, preserving the original receiver input coordinates."""
from binascii import crc32
from copy import deepcopy
from hashlib import sha256
import json
import math

import numpy as np

from src import communication_board_batch as batch_io
from src import communication_board_dsp as dsp
from src import communication_board_online as online
from src import communication_board_wave as board_wave
from src import communication_wave_dsp as wave
from src.communication_capture import grade


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def record(project, actual=None, *, origin='device', batch=None, document=None):
    """Mirror the existing board experiment export. Keep source and endpoint identities."""
    keys = ('artifact_id', 'board', 'language', 'experiment', 'steps', 'entry_file', 'source_map',
            'files', 'batch_config', 'online', 'controls', 'hardware', 'preflight', 'algorithms',
            'wire_config', 'autonomous')
    info = {k:project[k] for k in keys if k in project}
    if 'endpoints' in project:
        info['endpoints'] = {role:{k:ep[k] for k in ('artifact_id','board','language')}
                             for role,ep in project['endpoints'].items()}
    doc = {'document_schema':2, **(document or {})}
    if 'program' in project:
        doc['program'] = project['program']
    data = dict(format='randomsign-board-experiment',version=1,document=doc,project=info,
                settings=project.get('settings',{}),reference=project.get('batch_reference',project['expected']),
                source='reference' if actual is None else 'device',origin='simulation' if actual is None else origin)
    if actual is not None:
        data['result'] = actual
    if batch is not None:
        data['batch'] = batch
    return deepcopy(data)


def _observed(item):
    return item['result'] if item['source']=='device' else item['reference']


def unpack(record):
    """Rebuild using the captured parameters, never from the live canvas or installed firmware."""
    project = record['project']
    observed = _observed(record)
    trace = observed.get('trace') or observed
    program = record.get('document',{}).get('program')
    if observed.get('artifact_id',project['artifact_id']) != project['artifact_id']:
        raise ValueError('回读固件标识与本次工程有差异。')
    if not project.get('online'):
        return {'program':program}, [], trace
    if not program:
        raise ValueError('请导入保存有采集工程的在线实验记录。')
    compiled, selected = online.configure(program, record.get('settings',{}))
    fields = online.parameters(compiled, selected)
    if compiled['program'] != program or fields != project.get('wire_config',fields):
        raise ValueError('接收参数与采集时的工程有差异。')
    if [(s['id'],s['kind']) for s in project['steps']] != [(b['id'],b['kind']) for b in program['blocks']]:
        raise ValueError('采集记录的测点与工程有差异。')
    wire = fields.copy()
    if observed.get('source')=='board_replay':
        wire[26] = 2
    token = sha256(' '.join(map(str,wire)).encode()).hexdigest()[:8]
    receipts = observed.get('receipts',{})
    for role,receipt in receipts.items():
        ep = project.get('endpoints',{'single':project})[role]
        if (receipt['wire_config']!=wire or receipt['token']!=token or receipt['role']!=role or
                any(ep[k]!=receipt[k] for k in ('board','language','artifact_id'))):
            raise ValueError('运行回执与采集配置有差异 ' + role)
        if 'replay' in receipt:
            fmt = '<ff' if ep['language']=='micropython' else '<dd'
            x = np.asarray(record['replay_samples'],'<f4' if fmt=='<ff' else '<f8')
            if receipt['replay']!=dict(format=fmt,count=len(x),crc32=crc32(x.tobytes())):
                raise ValueError('回放输入与板端接收回执有差异。')
    if len({r['nonce'] for r in receipts.values()} | ({observed['nonce']} if 'nonce' in observed else set()))>1:
        raise ValueError('收发两端来自不同采集批次。')
    return compiled,fields,trace


def demo(case):
    """Controlled software observations. Physical loopbacks use the normal board export."""
    from src import communication_board_codegen as gen, communications as c
    if case not in ('clean','front','decision','loop','language','uart'):
        raise ValueError('请选择联合验证实验。')
    key = {'loop':'board_hw_wave','uart':'board_live_bpsk'}.get(case,'board_hw_receiver')
    preset = c.PRESETS[key]
    targets = {role:dict(board='pico',language='cpp') for role in ('tx','rx')}
    if case=='language':
        targets = preset['targets']
    settings = dict(arq=1,retries=1,loss_ppm=200000,seed=222) if case=='uart' else {}
    project = gen.generate(preset['program'],'cpp','pico',targets,settings=settings)
    if case=='uart':
        return record(project,deepcopy(project['batch_reference']),origin='simulation',batch=case)
    compiled,_ = online.configure(project['program'],project['settings'])
    fields = project['wire_config']
    samples = np.array(project['expected']['trace']['wave']['samples'])
    if case=='front':
        samples[140:144,0] *= -1
    report,trace,_ = board_wave.replay(compiled,fields,samples)
    if case=='decision':
        steps = online.steps(project['program'])
        pos = next(i for i,s in enumerate(steps) if s[1]=='demod_qpsk')
        bits = trace['nodes'][steps[pos][0]]
        bits[4] ^= 1
        _,rest,valid = dsp.run_steps(steps[pos+1:],fields,0,1,bits)
        trace['nodes'].update(rest['nodes'])
        trace['syndromes'].update(rest['syndromes'])
        trace['endpoints']['rx']['nodes'].update(rest['nodes'])
        report = board_wave.result(project['steps'],fields,trace,trace['wave'],valid)
    if case=='loop':
        w = trace['wave']
        swing = fields[4]/100
        for k,unit,scale,values in [('acquisition','adc12',2048,w['samples']),
                                    ('tx_acquisition','pwm10',512,w['sent'])]:
            w[k] = dict(baseline=[scale,scale],scale=scale,swing=swing,valid_start=0,valid_end=len(values),
                        counts=np.rint(scale*(1+swing*np.asarray(values))).astype(int).tolist(),
                        sample_rate=fields[1]*fields[5],unit=unit,full_scale=2*scale-1,order='IQ')
    return record(project,report,origin='simulation',batch=case)


def _measure(block, side, unit, expected, actual, limits, *, suffix='', label=None, window=None,
             exact=False, observe=False):
    key = block['id']
    row = dict(id=key+(':'+suffix if suffix else ''), block_id=key, kind=suffix or block['kind'],
               label=label or block['label'],side=side,unit=unit,expected=expected,actual=actual,
               status='missing',count=0,errors=None,first=None,last=None,max_error=None,rmse=None)
    if expected is None or actual is None:
        return row
    a,b = np.asarray(expected,float),np.asarray(actual,float)
    if a.ndim not in (1,2) or b.ndim!=a.ndim or a.shape[1:]!=b.shape[1:] or not (
            np.isfinite(a).all() and np.isfinite(b).all()):
        raise ValueError('测点维度或数值异常 ' + row['label'])
    n = min(len(a),len(b))
    lo,hi = window or (0,n)
    if not 0<=lo<=hi<=n:
        raise ValueError('有效采样范围越界。')
    if hi==lo:
        return row
    x,y = a[lo:hi],b[lo:hi]
    def mag(z):
        return np.linalg.norm(z,axis=1) if z.ndim==2 else np.abs(z)
    delta = mag(y-x)
    tol = 0 if exact or unit in ('bit','byte','word') else limits['atol']+limits['rtol']*mag(x)
    bad = np.flatnonzero(delta>tol)+lo
    skipped = abs(len(a)-len(b))
    off = 0 if unit=='sample' else 1
    if not observe:
        row.update(status='fail' if bad.size or skipped else 'pass',errors=int(bad.size)+skipped)
        if bad.size or skipped:
            row.update(first=int(bad[0] if bad.size else n)+off,
                       last=int(max(len(a),len(b))-1 if skipped else bad[-1])+off)
    else:
        row['status'] = 'measure'
    energy = float(np.linalg.norm(x))
    row.update(count=hi-lo,valid_start=lo,valid_end=hi,coverage=(hi-lo)/len(a),
               max_error=float(delta.max()),rmse=float(np.mean(delta**2)**.5),
               evm_percent=100*float(np.linalg.norm(delta))/energy if energy and unit=='symbol' else None)
    return row


def _first(stages):
    previous = None
    gap = []
    for s in stages:
        if s['status']=='fail':
            return dict(previous=previous,missing=gap,**{k:s[k] for k in
                        ('id','block_id','label','side','unit','first','last')})
        if s['status']=='pass':
            previous,gap = s['label'],[]
        else:
            gap.append(s['label'])
    return None


def _front(block, planned, trace, cfg, limits, origin):
    observed = trace['wave']
    tx = observed.get('tx_acquisition')
    rx = observed.get('acquisition',{})
    samples = observed['samples']
    sent = planned['sent']
    actual = trace.get('endpoints',{}).get('tx',{}).get('nodes',{}).get(block['id'])
    rows = []
    if actual is not None:
        rows.append(_measure(block,'tx','sample',sent,actual,limits,suffix='pwm',label='发送波形'))
    values = np.asarray(observed.get('sent',sent) if actual is None else actual)
    if tx and tx.get('counts'):
        raw = np.asarray(tx['counts'])
        commands = tx['baseline'] + np.asarray(sent)*tx['scale']*tx['swing']
        commands = np.floor(commands+.5) if tx['unit']=='pwm10' else np.rint(commands)
        rows.append(_measure(block,'tx','sample',commands.astype(int).tolist(),tx['counts'],limits,
                             suffix='duty',label='PWM 指令',exact=True))
        values = (raw-tx['baseline'])/(tx['scale']*tx['swing'])
    pred = board_wave.nominal_frontend(values[:,0]+1j*values[:,1],cfg,quantized=bool(tx and tx.get('counts')))
    window = rx.get('valid_start',0),rx.get('valid_end',len(samples))
    front = limits.get('front_atol')
    rows.append(_measure(block,'front','sample',wave.pairs(pred),samples,
                         dict(atol=front,rtol=0) if front is not None else limits,window=window,
                         observe=origin in ('device','replay') and front is None))
    if rx.get('counts'):
        norm = (np.asarray(rx['counts'])-rx['baseline'])/(rx['scale']*rx['swing'])
        rebuilt = list(samples)
        rebuilt[window[0]:window[1]] = norm.tolist()
        rows.append(_measure(block,'rx','sample',rebuilt,samples,limits,window=window,
                             suffix='adc',label='ADC 归一化'))
    return rows


def _bits(steps,trace):
    nodes = trace.get('nodes',{})
    return [v for s in steps if s['kind'] in online.SOURCES for v in nodes.get(s['id'],[])]


def _delivery(steps, trace, data, count, planned):
    """Count each sequence once. Missing and retried frames keep their own positions."""
    metrics = data.get('metrics',{})
    locked = trace.get('wave',{}).get('locked')
    crc = not metrics['business_crc_errors'] if any(s['kind']=='crc_check' for s in steps) else None
    frames = {row['index']:row for row in data.get('frames',[])}
    if len(frames)!=len(data.get('frames',[])) or any(not 1<=i<=planned for i in frames):
        raise ValueError('帧序号越界或重复。')
    rows = []
    compared = errors = received = wrong = extra = retries = missed = 0
    for i in range(1,planned+1):
        item = frames.get(i,{})
        if 'frames' in data:
            a = dsp.unpack_bits(bytes.fromhex(item['source_hex']),count) if item else []
            b = dsp.unpack_bits(bytes.fromhex(item['sink_hex']),count) if item.get('delivered') else []
            n = item.get('attempts',1)
            sequence = item.get('sequence')
            delivered = item.get('delivery_attempt',1 if b else None)
            absent = not item
        else:
            a = _bits(steps,trace)
            b = trace.get('nodes',{}).get(steps[-1]['id'],[])
            absent = not a or not b
            n,sequence = 1,None
            delivered = 1 if not absent and locked is not False and crc is not False else None
            if not delivered:
                b = []
        scores = grade(np.asarray(b),np.asarray(a),{})
        compared += scores['compared']
        extra += scores['extra'] or 0
        errors += scores['errors']
        received += int(bool(delivered))
        wrong += int(bool(delivered) and (scores['errors']>0 or scores['compared']!=count))
        missed += int(absent)
        retries += n-1
        for j in range(1,n+1):
            ok = j==delivered
            status = ('missing' if absent else 'delivered' if ok else 'duplicate' if delivered and j>delivered
                      else 'retry' if j<n else 'lost')
            rows.append(dict(index=i,sequence=sequence,attempt=j,status=status,delivered=ok,
                             errors=scores['errors'] if ok else None,compared=scores['compared'] if ok else 0,
                             events=[e['event'] for e in item.get('events',[]) if e['attempt']==j]))
    total = planned*count
    elapsed = metrics.get('elapsed_ms')
    return dict(expected=total,compared=compared,errors=errors,ber=errors/compared if compared else None,
                missing=total-compared,extra=extra,coverage=compared/total,expected_frames=planned,
                received_frames=received,lost_frames=planned-received,error_frames=wrong,
                missing_records=missed,frame_error_rate=(planned-received+wrong)/planned,
                goodput_bps=(received-wrong)*count*1000/elapsed if elapsed else None,
                retries=retries,frames=rows,crc=crc,locked=locked)


def _replay_uart(compiled,fields,trace,frame,steps,limits):
    """Reconstruct the selected TX and run RX on *received* bytes for this attempt."""
    index,attempt = trace['index']-1,trace['attempt']
    instructions = [(key,'ideal' if kind in online.aut.KINDS else kind,a,b,pos)
                    for key,kind,a,b,pos in online.steps(compiled['program'])]
    pos = next(i for i,s in enumerate(instructions) if s[1]=='uart_link')
    block = steps[pos]
    cfg = fields.copy()
    cfg[25] = index+1
    values,tx,_ = dsp.run_steps(instructions[:pos+1],cfg,index,1,[])
    payload = dsp.pack_wire(values,cfg)
    events = {e['event']:bytes.fromhex(e['data']) for e in frame.get('events',[])
              if e['attempt']==attempt and e.get('data')}
    sent = events.get('send',events.get('flip'))
    received = events.get('received',events.get('crc_error'))
    rows = []
    if sent or received:
        packet = sent or received
        _,_,_,tag,sequence,number,_ = batch_io.HEADER.unpack_from(packet)
        if sequence!=frame['sequence'] or number!=attempt:
            raise ValueError('UART 数据包与捕获帧或尝试次数有差异。')
        ideal = batch_io.packet('D',tag,sequence,attempt,cfg[28],payload,version=3)
        rows.append(_measure(block,'tx','byte',list(ideal),list(sent) if sent else None,limits,
                             suffix='send',label='UART 发送帧'))
        rows.append(_measure(block,'front','byte',list(sent) if sent else None,list(received) if received else None,
                             limits,suffix='received',label='UART 接收帧'))
    if received:
        payload = received[batch_io.HEADER.size:-2]
    incoming = dsp.unpack_wire(payload,cfg)
    _,rx,valid = dsp.run_steps(instructions[pos:],cfg,index,attempt,incoming)
    expected = dict(nodes={**tx['nodes'],**rx['nodes']},syndromes=rx['syndromes'])
    return expected,rows,valid


def _map_samples(info,steps,fields,trace,symbol):
    w = trace['wave']
    sps = fields[5]
    offset = w['offset']
    kinds = {kind:(a,b) for _,kind,a,b,_ in steps}
    base = w.get('base',0)
    start = offset + (len(wave.TRAINING)+symbol)*sps
    stop = start+sps-1
    lo,hi = start,stop
    if 'board_match' in kinds:
        taps = 6*sps+1 if fields[14] else sps
        hi = start+sps//2+taps//2
        lo = hi-taps+1
    if 'board_fir' in kinds:
        radius = kinds['board_fir'][0]//2
        lo,hi = lo-radius,hi+radius
    if 'board_equalizer' in kinds:
        lo -= (kinds['board_equalizer'][0]-1)*sps
    if 'board_clock' in kinds:
        ppm,emulate = kinds['board_clock']
        rate = 1+ppm/1e6
        def undo(a,b):
            for ratio in ([1/rate,rate] if emulate else [1/rate]):
                a,b = math.floor((a-base)*ratio)+base,math.ceil((b-base)*ratio)+base
            return a,b
        start,stop = undo(start,stop)
        lo,hi = undo(lo,hi)
    if fields[7]:
        lo -= sps
    info.update(sample_start=start,sample_end=stop,training_start=offset,training_end=offset+32*sps-1,
                influence_start=max(0,lo),influence_end=min(len(w['samples'])-1,hi))


def _locate(steps,actual,replay,compiled,fields):
    """Relate the actual hard decision to its transmitted symbol and decoder input."""
    kinds = [s['kind'] for s in steps]
    def value(pos,trace=actual):
        return trace.get('nodes',{}).get(steps[pos]['id'],[])
    mod = next((i for i,k in enumerate(kinds) if k.startswith('mod_')),None)
    dec = kinds.index('hamming_decode') if 'hamming_decode' in kinds else None
    if mod is None and dec is None:
        return None
    if mod is None:
        encoded = value(kinds.index('hamming_encode'))
        decision = dec-1
        width = 1
    else:
        scheme = kinds[mod][4:]
        width = online.WIDTHS[scheme]
        decision = kinds.index('demod_'+scheme)
        encoded = _bits(steps,actual) if kinds[mod-1] in online.SOURCES else value(mod-1)
    bits = value(decision)
    if not bits or not encoded:
        return None
    mismatch = [i for i,(x,y) in enumerate(zip(encoded,bits)) if x!=y]
    index = mismatch[0] if mismatch else next((i for i,(x,y) in enumerate(zip(bits,value(decision,replay))) if x!=y),0)
    j = index
    if dec is not None:
        received = value(dec-1)
        sent = value(kinds.index('hamming_encode'))
        if 'deinterleave' in kinds and mod is not None:
            cols = compiled['program']['blocks'][kinds.index('deinterleave')]['params']['columns']
            rows = len(bits)//cols
            j = (j%rows)*cols+j//rows
        differences = [i for i,(x,y) in enumerate(zip(sent,received)) if x!=y]
        if differences and not mismatch:
            j = differences[0]
            index = j%cols*rows+j//cols if 'deinterleave' in kinds and mod is not None else j
    symbol = index//width
    position = symbol+int(mod is not None and scheme in ('dbpsk','dqpsk'))
    out = dict(symbol=position+1,bit=index+1,bit_start=symbol*width+1,bit_end=min(len(bits),(symbol+1)*width),
               changed=bool(mismatch),repaired=False,word=None,syndrome=None,corrected=None,
               sample_start=None,sample_end=None,training_start=None,training_end=None)
    if actual.get('wave'):
        _map_samples(out,online.steps(compiled['program']),fields,actual,position)
    if dec is None:
        start,length = symbol*width,width
        sent,received,decoded = encoded,bits,value(decision,replay)
    else:
        start,length = (j//7)*7,7
        decoded = value(dec-1,replay)
        syndromes = actual.get('syndromes',{}).get(steps[dec]['id'],[])
        out.update(word=j//7+1,word_position=j%7+1)
        if len(syndromes)>j//7 and len(received)>=start+7:
            syndrome = syndromes[j//7]
            corrected = received[start:start+7].copy()
            if syndrome:
                corrected[syndrome-1] ^= 1
            payload = value(dec)[4*(j//7):4*(j//7+1)]
            restored = [corrected[i] for i in (2,4,5,6)][:len(payload)]
            out.update(syndrome=syndrome,corrected=''.join(map(str,corrected)),changed=bool(differences or mismatch),
                       repaired=bool(syndrome and payload and restored==payload and corrected==sent[start:start+7]))
    for key,data in [('expected',sent),('received',received),('replayed',decoded)]:
        out[key] = ''.join(map(str,data[start:start+length]))
    return out


def _unit(step):
    if step['kind'] in online.hw.SAMPLE_KINDS or step['kind'] in ('board_rrc','wave_link','tx_identified_model'):
        return 'sample'
    return 'symbol' if step['format'] in ('iq','bpsk') else 'bit'


def _probes(steps,data,rx_only):
    """Keep identity stable when a modified receiver inserts or removes blocks."""
    t = data.get('trace') or data
    w = t.get('wave',{})
    side = 'tx'
    for s in steps:
        k,key = s['kind'],s['id']
        if data.get('frames') and not t.get('nodes'):
            continue
        if k in ('wave_link','uart_link','uart_loopback'):
            side = 'front'
        elif side=='front' or k in online.CHANNELS or k in online.DECODERS or k.startswith('demod_'):
            side = 'rx'
        if rx_only and side=='tx':
            continue
        yield (key,k,''),(s,side,_unit(s),s['label'],t.get('nodes',{}).get(key))
        if k=='wave_link':
            yield (key,k,'injected'),(s,'rx','sample','软件扰动后',w.get('injected'))
        if k=='board_sync':
            for field,label in [('offset','同步位置'),('locked','同步锁定')]:
                yield (key,k,field),(s,side,'word',label,[w[field]] if field in w else None)
        if k=='hamming_decode':
            yield (key,k,'syndrome'),(s,side,'word','综合征',t.get('syndromes',{}).get(key))
        if k=='crc_check':
            errors = data['metrics'].get('business_crc_errors')
            yield (key,k,'crc'),(s,side,'word','CRC 差错帧数',[errors] if errors is not None else None)
    if 'frames' in data:
        for field,label in [('attempts','各帧尝试次数'),('delivered','各帧交付')]:
            yield (key,k,field),(s,'rx','word',label,[r[field] for r in data['frames']])
        # Preserve byte offsets after a lost frame. -1 denotes an empty slot.
        for side,field,label in [('tx','source_hex','逐帧发送字节'),('rx','sink_hex','逐帧交付字节')]:
            values = []
            for row in data['frames']:
                values.extend(bytes.fromhex(row[field]) if field in row else [-1]*(len(row['source_hex'])//2))
            yield (key,k,field),(s,side,'byte',label,values)


def compare_outputs(item,steps,result,limits,count,*,regression):
    """Compare a fresh run to a frozen observation or the archived PC reference."""
    baseline = item['reference'] if regression else _observed(item)
    old = dict(_probes(item['project']['steps'],baseline,not regression))
    new = dict(_probes(steps,result,not regression))
    stages = []
    for key in dict.fromkeys([*new,*old]):
        s,side,unit,label,values = new.get(key) or old[key]
        a = old[key][-1] if key in old else None
        row = _measure(s,side,unit,a,values if key in new else None,limits,suffix=key[-1],label=label)
        if key not in old:
            row['status'] = 'added'
        row['timings_us'] = (result.get('trace') or result).get('timings_us',{}).get(s['id'])
        stages.append(row)
    t = result.get('trace') or result
    m = result['metrics']
    n = m['expected_frames']
    return dict(stages=stages,first=_first(stages),delivery=_delivery(steps,t,result,count,n),
                thresholds=limits,changed=any(s['status']!='pass' for s in stages))


def _peer_stage(s,other,limits):
    a,b = other.get('actual'),s['actual']
    name = s['label']
    if s['kind'] in ('send','received') and a and b:
        # Nonces change the session tag, sequence and CRC. Compare the paired payloads.
        a,b = a[batch_io.HEADER.size:-2],b[batch_io.HEADER.size:-2]
        name += '载荷'
    return dict(_measure(s,s['side'],s['unit'],a,b,limits,label=name),block_id=s['block_id'])


def validate(record, *, atol=1e-6, rtol=1e-6, peer=None):
    """Freeze one comparison. Neither truth labels nor score thresholds affect the receiver."""
    limits = dict(atol=atol,rtol=rtol,**({'front_atol':record['front_atol']} if 'front_atol' in record else {}))
    if any(type(x) not in (int,float) or not math.isfinite(x) or x<0 for x in limits.values()):
        raise ValueError('误差阈值应为非负有限值。')
    compiled,fields,trace = unpack(record)
    project = record['project']
    steps = project['steps']
    program = compiled['program']
    data,ref = _observed(record),record['reference']
    origin = record.get('origin','device' if record['source']=='device' else 'simulation')
    receipts = data.get('receipts',{})
    nonce = next((r['nonce'] for r in receipts.values()),data.get('nonce'))
    w = trace.get('wave',{})
    idx,attempt = trace.get('index',1),trace.get('attempt',1)
    selected = record.get('selection')
    if selected and fields and data.get('frames'):
        idx,attempt = selected['index'],selected['attempt']
    planned = fields[0] if fields else ref.get('metrics',{}).get('expected_frames',1)
    count = fields[27] if fields else (len(_bits(steps,ref)) or ref['metrics']['compared_bits']//ref['metrics']['received_frames'])
    if not 1<=idx<=planned or attempt<1 or (w and attempt!=1):
        raise ValueError('请检查采集帧号与尝试次数。')
    frame = next((r for r in data.get('frames',[]) if r['index']==idx),{})
    if frame and attempt>frame['attempts']:
        raise ValueError('捕获帧的尝试次数超出发送记录。')
    expected = ref.get('trace') or ref
    if not frame and expected.get('index') is not None and (expected['index'],expected['attempt'])!=(idx,attempt):
        raise ValueError('参考与回读需要相同帧号和尝试次数。')
    input_bits = _bits(steps,trace)
    if frame:
        payload = dsp.unpack_bits(bytes.fromhex(frame['source_hex']),count)
        if selected and (idx,attempt)!=(trace.get('index'),trace.get('attempt')):
            # Other attempts have wire events and delivery bytes, not the probe's internal values.
            trace = dict(index=idx,attempt=attempt,nodes={})
            sources = [s['id'] for s in steps if s['kind'] in online.SOURCES]
            if len(sources)==1:
                trace['nodes'][sources[0]] = payload
            if frame.get('delivery_attempt')==attempt:
                trace['nodes'][steps[-1]['id']] = dsp.unpack_bits(bytes.fromhex(frame['sink_hex']),count)
            input_bits = payload
        if input_bits and payload!=input_bits:
            raise ValueError('本帧发送位与源数据记录有差异。')
        input_bits = payload
    if w and any((ep['index'],ep['attempt'])!=(idx,attempt) for ep in trace.get('endpoints',{}).values()):
        raise ValueError('波形测点需要同一帧和同一次尝试。')
    samples = record.get('replay_samples',w.get('samples'))
    wire_rows = []
    valid = None
    if w:
        # Re-run from ADC, never from a filtered, calibrated or already impaired waveform.
        # A hardware replay can quantize the uploaded vector at the receiver input.
        observed = w['samples'] if origin=='replay' else samples
        report,expected,_ = board_wave.replay(compiled,fields,observed)
        valid = not report['metrics']['business_crc_errors']
    elif fields and frame and 'index' in trace:
        expected,wire_rows,valid = _replay_uart(compiled,fields,trace,frame,steps,limits)
    stages = []
    side = 'tx'
    for step in steps:
        key,kind = step['id'],step['kind']
        if kind=='wave_link' and w:
            stages.extend(_front(step,expected['wave'],trace,fields,limits,origin))
            if 'replay_samples' in record:
                stages.append(_measure(step,'rx','sample',samples,w['samples'],limits,suffix='input',label='接收输入'))
            stages.append(_measure(step,'rx','sample',expected['wave'].get('injected'),w.get('injected'),limits,
                                   suffix='injected',label='软件扰动后'))
            side = 'rx'
            continue
        if kind in ('uart_link','uart_loopback'):
            stages.extend(wire_rows)
            side = 'rx'
        if kind in online.CHANNELS or kind.startswith('demod_') or kind in online.DECODERS or kind=='sink':
            side = 'rx'
        a,b = expected.get('nodes',{}).get(key),trace.get('nodes',{}).get(key)
        unit = _unit(step)
        if kind=='board_sync' and w:
            for field,label in [('offset','同步位置'),('locked','同步锁定')]:
                stages.append(_measure(step,side,'word',[expected['wave'][field]],
                                       [w[field]] if field in w else None,limits,suffix=field,label=label))
        stages.append(_measure(step,side,unit,a,b,limits,exact=step['format']=='bpsk'))
        if kind=='hamming_decode':
            stages.append(_measure(step,side,'word',expected.get('syndromes',{}).get(key),
                                   trace.get('syndromes',{}).get(key),limits,suffix='syndrome',label='综合征'))
        if kind=='crc_check' and valid is not None:
            passed = not data['metrics']['business_crc_errors']
            if frame:
                events = {e['event'] for e in frame['events'] if e['attempt']==attempt}
                passed = 'biz_error' not in events if 'received' in events else None
            stages.append(_measure(step,side,'word',[valid],None if passed is None else [passed],
                                   limits,suffix='crc',label='CRC 校验'))
    for s in stages:
        s['timings_us'] = trace.get('timings_us',{}).get(s['id'])
        if origin=='replay' and s['side']=='tx' and trace.get('endpoints',{}).get('tx',{}).get('origin')=='reference':
            s.update(status='missing',actual=None,count=0,coverage=0,errors=None,rmse=None,max_error=None)
    identity = dict(frame=w.get('window',{}).get('index',idx),attempt=attempt,
                    config_digest=_digest([program,fields] if program else steps),
                    input_digest=_digest(input_bits) if input_bits else None,
                    adc_digest=sha256(np.asarray(samples,'<f8').tobytes()).hexdigest() if w else None)
    match = None
    if peer is not None:
        other = validate(peer,atol=atol,rtol=rtol)
        if not input_bits or any(v!=other[k] for k,v in identity.items()):
            raise ValueError('跨版本对照需要相同的配置、帧号、尝试次数、发送位和接收输入。')
        peers = {s['id']:s for s in other['stages']}
        comparisons = [_peer_stage(s,peers.get(s['id'],{}),limits) for s in stages]
        match = dict(origin=other['origin'],artifact_id=other['artifact_id'],stages=comparisons,first=_first(comparisons))
    return dict(origin=origin,batch=record.get('batch',nonce),artifact_id=project['artifact_id'],**identity,
                thresholds=limits,stages=stages,first=_first(stages),trace=_locate(steps,trace,expected,compiled,fields),
                delivery=_delivery(steps,trace,data,count,planned),peer=match)
