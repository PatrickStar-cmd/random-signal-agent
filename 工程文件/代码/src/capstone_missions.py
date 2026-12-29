"""Five-stage design labs, executed by the same workbench as the Scratch canvas."""
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean

import numpy as np
from scipy.signal import butter, sosfiltfilt, welch

from src import communications as c, communication_workbench_v0412 as wb
from src import communication_study as study, capstone_network as network
from src.communication_analysis import _document

MISSIONS = json.loads((Path(__file__).resolve().parents[1] / 'config/capstone-missions.json').read_text('utf8'))
DESIGNS = ('baseline', 'alternative', 'challenge')
SCENARIOS = ('normal', 'stress', 'recovery')


def catalog():
    return deepcopy(MISSIONS)


def _preset(name):
    return deepcopy(c.PRESETS[name]['program'])


def _param(p, kind):
    for b in p['blocks']:
        if b['kind'] == kind:
            return b['params']
    raise ValueError('请在画布中加入' + c.BLOCKS[kind]['label'] + '积木。')


def _with_crc(p):
    p['blocks'].insert(1, dict(kind='crc_append', id='attach-crc', params={'width':16}))
    p['blocks'].insert(-1, dict(kind='crc_check', id='check-crc', params={'width':16}))
    return p


def _program(mid, option):
    if mid == '02':
        scheme = 'qpsk' if option == 0 else 'bpsk'
        p = c.preset(['random_bits','hamming_encode','mod_'+scheme,'awgn','demod_'+scheme,
                      'hamming_decode','sink'], {3:dict(esn0_db=2)})
        if option == 2:
            msg = '浮标 02  温度 16.3 C  水深 120 m  海况正常'
            text = msg + ' ' * (64-len(msg.encode('utf8')))
            p['blocks'][0] = dict(id='message',kind='text',params=dict(text=text))
            _with_crc(p)
        return p
    if mid == '01':
        p = _preset('source_dpcm' if option else 'source_compand')
        _param(p,'sine')['frequency'] = 8
        p['blocks'].insert(1,dict(kind='gaussian',id='sensor-noise',params=dict(std=.08)))
        if option == 2:
            for k in ('dpcm_encode','dpcm_decode'):
                _param(p,k)['bits'] = 4
        return p
    if mid == '03':
        p = _preset('complex_receiver')
        _param(p,'complex_awgn')['snr_db'] = 4
        if option == 0:
            p['blocks'] = [b for b in p['blocks'] if b['kind'] != 'rx_frequency']
        if option == 2:
            b = p['blocks']
            b.insert(1,dict(kind='conv_encode',id='conv-tx',params={}))
            b[-2] = dict(kind='soft_qpsk',id='soft',params=dict(noise_variance=.4))
            b.insert(-1,dict(kind='conv_soft_decode',id='conv-rx',params={}))
            _with_crc(p)
        return p
    if mid == '04':
        p = _preset('ofdm' if option == 2 else 'complex_nlms')
        _param(p,'complex_multipath')['taps'] = '1,0.62+0.2j'
        if option == 2:
            _param(p,'complex_awgn')['snr_db'] = 24
        else:
            _param(p,'rx_equalizer').update(algorithm=option,dfe=bool(option),step_size=.2 if option else .012)
            _param(p,'awgn')['esn0_db'] = 18
        return p
    if mid == '05':
        p = _with_crc(_preset(('mimo_ofdm_mmse','mimo_ofdm_zf','receiver_soft_viterbi')[option]))
        _param(p,'spatial_multipath')['snr_db'] = 24
        return p
    return network.program(option)


def run(payload):
    action = payload.get('action')
    if action == 'catalog':
        return {'missions':catalog()}
    mid = payload.get('mission')
    mission = next((x for x in MISSIONS if x['id']==mid),None)
    if not mission:
        raise ValueError('请选择 01 至 06 的综合设计实验。')
    if action == 'start':
        design = payload.get('design','baseline')
        if design not in DESIGNS:
            raise ValueError('请选择此实验提供的设计方案。')
        option = DESIGNS.index(design)
        title = mission['title']+'  '+mission['designs'][option]['label']
        doc = _document(dict(document_schema=2,name=title,program=_program(mid,option)))
        return dict(mission=mid,design=design,document=doc)
    doc = _document(payload['document'])
    if doc.get('graph'):
        raise ValueError('请将参评的接收方案单独载入线性链路。')
    if action == 'measure':
        seed = payload.get('seed',doc['program']['seed'])
        scenario = payload.get('scenario','normal')
        if scenario not in SCENARIOS:
            raise ValueError('请选择当前实验的测量工况。')
        return _measure(mid,doc,scenario,seed)
    if action == 'verify':
        return _verify(mid,doc,payload.get('seeds',[1042,2042,4042]))
    raise ValueError('请选择实验设计、测量或复验。')


# Explicit bounds keep the same rubric in classroom replay and independent runs.
RUBRIC = {
    '01': [('frequency_error_hz','峰频偏差 Hz','≤',1),('filtered_rmse','低通后 RMSE','≤',.08),
           ('bits_per_sample','每样本位数','≤',6)],
    '02': [('ber','信息位 BER','≤',.01),('throughput','有效吞吐率 bit/s','≥',500),
           ('payload_bits','载荷位数','=',512),('symbol_rate','符号率 Baud','=',1000)],
    '03': [('sync_rate','帧同步成功率','=',1),('ber','信息位 BER','≤',.01),
           ('throughput','有效吞吐率 bit/s','≥',300)],
    '04': [('ber','信息位 BER','≤',.01),('evm_percent','EVM %','≤',25)],
    '05': [('crc_pass','CRC 通过率','=',1),('ber','信息位 BER','≤',.01),
           ('throughput','有效吞吐率 bit/s','≥',20000)],
    '06': [('delivery_rate','三业务交付率','=',1),('throughput','交付吞吐率 bit/s','≥',6500),
           ('latency_ms','端到端时延 ms','≤',180)]
}


def _grade(mid,m):
    checks = []
    for key,label,op,target in RUBRIC[mid]:
        v = m[key]
        ok = v <= target if op=='≤' else v >= target if op=='≥' else v == target
        checks.append(dict(label=label,passed=bool(ok),actual=v,target=f'{op} {target:g}',metric=key))
    failed = [item['label'] for item in checks if not item['passed']]
    summary = '各项目标均已达成' if not failed else '继续调整 ' + '、'.join(failed)
    return dict(mission=mid,metrics=m,checks=checks,passed=not failed,summary=summary)


def _conditions(mid,p,scenario,hidden):
    # Inject conditions on a copy. Verification fixes the physical channel independently
    # of the channel settings submitted by students.
    rng = np.random.default_rng(p['seed'])
    stress = scenario=='stress'
    def apply(kind, **params):
        _param(p,kind).update(params)
    if mid=='01':
        _param(p,'sine')
        _param(p,'gaussian')
        _param(p,'awgn')
        if hidden:
            apply('sine',frequency=8.,amplitude=.7)
            apply('gaussian',std=round(float(rng.uniform(.08,.13)),3))
            apply('awgn',esn0_db=30)
        elif scenario!='normal':
            apply('gaussian',std=.16 if stress else .04)
    elif mid=='02':
        _param(p,'awgn')
        if hidden or scenario!='normal':
            apply('awgn',esn0_db=2 if hidden else 1 if stress else 3)
    elif mid=='03':
        for kind in ('tx_frame','rx_frame','frequency_offset','sample_delay','complex_awgn'):
            _param(p,kind)
        if hidden or scenario!='normal':
            hz,delay,part,snr = (38,47,.4,2) if stress else (4,23,.2,6)
            if hidden:
                hz,delay,snr = map(int,rng.integers([8,23,3],[34,48,6]))
                part = round(float(rng.uniform(.1,.45)),2)
            apply('frequency_offset',hz=hz)
            apply('sample_delay',samples=delay,fraction=part)
            apply('complex_awgn',snr_db=snr)
    elif mid=='04':
        ofdm = any(b['kind']=='rx_ofdm' for b in p['blocks'])
        _param(p,'complex_multipath')
        _param(p,'complex_awgn' if ofdm else 'awgn')
        if not ofdm:
            _param(p,'rx_equalizer')
        if hidden:
            echo = f'{rng.uniform(.42,.68):.3f}+0.2j'
            apply('complex_multipath',taps='1,'+echo,spacing=int(rng.integers(1,3)))
            if ofdm:
                apply('complex_awgn',snr_db=24)
            else:
                apply('awgn',esn0_db=18)
        elif scenario!='normal':
            apply('complex_multipath',taps='1,0.75+0.18j' if stress else '1,0.3+0.08j',spacing=2 if stress else 1)
    elif mid=='05':
        for kind in ('tx_mimo_ofdm','spatial_multipath','crc_append','crc_check'):
            _param(p,kind)
        if hidden:
            channel = _param(_program('05',0),'spatial_multipath')
            channel.update(snr_db=int(rng.integers(21,27)),noise=True)
            apply('spatial_multipath',**channel)
        elif scenario!='normal':
            apply('spatial_multipath',snr_db=19 if stress else 30,noise=True)
    elif hidden:
        snrs = ','.join(map(str,rng.integers(25,29,size=3)))
        apply('ofdma_channel',snrs=snrs,gains='1,0.8+0.15j,0.62-0.1j',noise=True)


def _execute(doc, capture=wb.run_document):
    contexts = []
    result = capture(doc,contexts=contexts)
    shot = study.observation_sample(doc,result,contexts,doc['program']['seed'])
    m = study._aggregate([shot])
    m.pop('ber_interval',None)
    raw = result['result']['metrics']
    if raw.get('crc_pass') is not None:
        m['crc_pass'] = int(raw['crc_pass'])
    if raw.get('tx_energy') is not None:
        m['tx_energy'] = raw['tx_energy']
    if not m.get('bit_count'):
        raise ValueError('请选择含完整编码传输和接收判决的设计。')
    return m,contexts[-1].values,result


def _sensor(p,m,values):
    fs = p['sample_rate']
    if fs<=32:
        raise ValueError('16 Hz 低通测量需要高于 32 Hz 的采样率。')
    clean = values[next(b['id'] for b in p['blocks'] if b['kind']=='sine')]
    rx = values[p['blocks'][-1]['id']]
    if len(clean)!=len(rx) or len(rx)<16:
        raise ValueError('请完整恢复传感器的每个采样点，至少采集 16 点。')
    filtered = sosfiltfilt(butter(4,16,fs=fs,output='sos'),rx)
    freq,power = welch(filtered,fs=fs,nperseg=min(256,len(rx)))
    peak = float(freq[np.argmax(power)])
    m.update(peak_hz=peak,frequency_error_hz=abs(peak-8),sensor_std=_param(p,'gaussian')['std'],
             raw_rmse=float(np.sqrt(np.mean((rx-clean)**2))),
             filtered_rmse=float(np.sqrt(np.mean((filtered-clean)**2))),
             bits_per_sample=m['bit_count']/len(clean),mean=float(filtered.mean()),variance=float(filtered.var()))
    return dict(filter='四阶巴特沃斯低通 16 Hz 零相位',points=len(rx),sample_rate=fs,
                peaks=[dict(hz=float(freq[i]),density=float(power[i])) for i in np.argsort(power)[-3:][::-1]])


def _measure(mid,doc,scenario,seed,hidden=False,capture=wb.run_document):
    seed = c.numeric(seed,'实验种子',0,4294967294,True)
    sample = study._seeded(doc,seed)
    p = sample['program']
    _conditions(mid,p,scenario,hidden)
    if mid=='06':
        m,extra,r = network.relay(sample,scenario,capture)
    else:
        m,values,r = _execute(sample,capture)
        raw = r['result']['metrics']
        a = r['result'].get('advanced',{})
        extra = {}
        if mid=='01':
            extra = _sensor(p,m,values)
        elif mid=='02':
            m.update(esn0_db=_param(p,'awgn')['esn0_db'],symbol_rate=p['symbol_rate'],payload_bits=m['bit_count'])
            extra.update(coded_bits=raw['coded_bit_count'],symbols=m['symbol_count'])
        elif mid=='03':
            frame = a['recovery']['frame']
            delay = _param(p,'sample_delay')
            offset = _param(p,'frequency_offset')['hz']
            m.update(sync_rate=int(frame['detected']),correlation_peak=frame['peak'],offset_hz=offset,
                     sample_delay=delay['samples']+delay['fraction'],snr_db=_param(p,'complex_awgn')['snr_db'])
            if 'frequency' in a['recovery']:
                m['estimated_hz'] = a['recovery']['frequency']['estimated_hz']
                m['residual_hz'] = offset - m['estimated_hz']
            extra.update(start_symbol=frame['start_symbol'],threshold=_param(p,'rx_frame')['threshold'])
        elif mid=='04':
            echo = _param(p,'complex_multipath')
            m.update(echo_spacing=echo['spacing'],echo_ms=1000*echo['spacing']/a['sample_rate'],
                     samples_per_symbol=raw['tx_sample_count']/m['symbol_count'])
            extra.update(taps=echo['taps'],tx_samples=raw['tx_sample_count'],sample_rate=a['sample_rate'])
        else:
            extra = _retransmit(sample,m,values)
    return dict(**_grade(mid,m),seed=seed,scenario=scenario,extra=extra,
                input_hash=r['input_hash'],token=r['document_token'])


def _verify(mid,doc,seeds):
    if not isinstance(seeds,list) or not 1<=len(seeds)<=32:
        raise ValueError('复验需要 1 至 32 个实验种子。')
    seeds = [c.numeric(s,'实验种子',0,4294967294,True) for s in seeds]
    if len(set(seeds))!=len(seeds):
        raise ValueError('每次复验请选择独立的种子。')
    trials = []
    for i,seed in enumerate(seeds):
        scenario = 'recovery' if mid=='06' and i%2==0 else 'normal'
        row = _measure(mid,doc,scenario,seed,hidden=True)
        row.pop('extra')
        trials.append(row)
    rows = [r['metrics'] for r in trials]
    keys = sorted(set.intersection(*(set(row) for row in rows)))
    m = {k:mean(r[k] for r in rows) for k in keys}
    for k in ('bit_count','bit_errors','seconds','delivered_bits','frame_count','frame_errors','symbol_count','symbol_errors','retries'):
        if k in m:
            m[k] = sum(r[k] for r in rows)
    m['ber'] = m['bit_errors']/m['bit_count']
    m['throughput'] = m.get('delivered_bits',m['bit_count']-m['bit_errors'])/m['seconds']
    return dict(**_grade(mid,m),trials=trials)


def _retransmit(doc,m,values):
    """CRC-gated single retry at a robust MCS. Charge both transmissions."""
    p = doc['program']
    channel = _param(p,'spatial_multipath')
    attempts = []
    def record(program,metrics):
        attempts.append(dict(seed=program['seed'],crc_pass=metrics['crc_pass'],ber=metrics['ber'],
                             modulation=next(b['kind'] for b in program['blocks'] if b['kind'].startswith('mod_')),
                             seconds=metrics['seconds'],energy=metrics['tx_energy']))
    record(p,m)
    if not m['crc_pass']:
        bits = values[p['blocks'][0]['id']]
        if len(bits)!=m['bit_count']:
            raise ValueError('请使用单一的比特或报文信源发送数据帧。')
        retry = _program('05',2)
        retry.update(seed=(p['seed']+1000003)%4294967295,symbol_rate=p['symbol_rate'],sample_rate=p['sample_rate'])
        retry['blocks'][0] = dict(kind='bit_pattern',id='retry-bits',params=dict(pattern=''.join(map(str,bits.astype(int)))))
        _param(retry,'spatial_multipath').update(channel)
        _param(retry,'tx_mimo_ofdm').update(_param(p,'tx_mimo_ofdm'))
        result,_,_ = _execute(_document(dict(document_schema=2,name='自适应重传',program=retry)))
        record(retry,result)
        for key in ('seconds','tx_energy','resources'):
            result[key] += m[key]
        m.update(result)
    delivered = m['crc_pass']*m['bit_count']
    m.update(throughput=delivered/m['seconds'],latency_ms=1000*m['seconds'],delivered_bits=delivered,
             first_ber=attempts[0]['ber'],retries=len(attempts)-1,snr_db=channel['snr_db'])
    return dict(attempts=attempts)
