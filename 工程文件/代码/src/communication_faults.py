"""Framed PSK troubleshooting. Only the instructor sees the scenario and payload.

Both desktop and exported workbooks operate on identical recorded I/Q. The
receiver uses a public preamble and CRC, never the transmitter's payload.
"""
import math
import numpy as np

from src import communication_codecs as codecs, communication_dsp as dsp
from src import communications as comm


SPS, PILOT, BITS = 4, 48, 96
INSTRUMENTS = dict(scope='示波器', spectrum='频谱仪', constellation='星座图', eye='眼图',
                   phase='导频相位', sync='帧同步', quality='导频 EVM', syndrome='译码综合征')


def _number(label, low, high, value, step=.01):
    return dict(label=label, min=low, max=high, value=value, step=step)


def _fault(key, name, location, limits, unit, views, symptom, principle):
    return dict(id=key, name=name, location=location, **_number(name, *limits), unit=unit,
                instruments=views.split(), symptom=symptom, principle=principle)


FAULTS = {f['id']: f for f in [
    _fault('frequency', '载波频偏', 'channel', (-100, 100, 20, .1), 'Hz', 'phase spectrum',
           '星座持续旋转', '载波频率相差 Δf 时，相位每秒增加 360 Δf 度。根据导频相位斜率估频再反向旋转。'),
    _fault('phase', '固定相位偏移', 'channel', (-180, 180, 65, 1), '°', 'phase constellation',
           '星座整体偏转', '导频与接收信号的复相关相角给出固定偏差。全部码元旋转相反角度即可对齐。'),
    _fault('phase_noise', '相位噪声', 'channel', (.1, 10, 3.5, .1), '°/点', 'phase constellation',
           '星座沿弧线扩散', '独立相位增量不断累加形成随机游走。观察局部相位变化，评估跟踪带宽。'),
    _fault('timing', '采样时刻偏移', 'channel', (-.5, .5, .46), 'T', 'eye quality',
           '眼图开口偏离判决点', '采样偏离码元中心会混入相邻码元。扫描导频相关峰寻找合适的采样相位。'),
    _fault('drift', '时钟漂移', 'channel', (-1000, 1000, 680, 1), 'ppm', 'eye quality',
           '采样偏差随时间累积', '两端时钟速率的微小差异会累积为明显的定时误差。逐帧重估采样位置。'),
    _fault('frame', '同步门限异常', 'rx', (.999, 1, 1, .0001), '', 'sync quality',
           '高相关峰仍然丢帧', '接收机比较前导归一化相关峰与门限。过高的门限拒绝有效帧，应测量峰值并重设判据。'),
    _fault('awgn', '高斯噪声增强', 'channel', (-10, 60, 2, .1), 'dB', 'constellation spectrum',
           '星座各方向均匀扩散', 'Es/N₀ 越低，噪声相对信号的功率越大。比较带外底噪、导频误差和 CRC 通过率。'),
    _fault('multipath', '多径传播', 'channel', (0, .95, .79), '回波幅比', 'eye constellation',
           '星座分裂并伴随眼图闭合', '延迟一个码元的回波叠加到当前码元。用公开前导训练均衡器，判决反馈可以抵消已判码元。'),
    _fault('burst', '突发噪声', 'channel', (-20, 10, -6, .1), 'dB', 'scope syndrome',
           '错误集中在局部时间窗', '短时强干扰抬高局部噪声功率。对齐示波器与译码告警，定位异常区间并考虑交织。'),
    _fault('bandwidth', '带宽受限', 'channel', (.1, .7, .32), '倍码元率', 'spectrum eye',
           '高频分量衰减且脉冲展宽', '低通截止频率下降使脉冲展宽。对照占用带宽和眼图可判断高频损失。'),
    _fault('iq', 'I/Q 不平衡', 'rx', (-12, 12, 5, .1), 'dB', 'constellation scope',
           '星座拉伸并倾斜', '正交支路的增益和相位误差改变星座几何形状。用导频估计二维线性变换再校正。'),
    _fault('dc', '直流偏置', 'rx', (-4, 4, .85), '幅值', 'constellation spectrum',
           '星座整体平移', '固定偏置会在零频附近形成峰值。导频接收均值减去已知均值可估计偏置。'),
    _fault('clip', '发射端限幅', 'tx', (.15, 1.5, .56), '峰值', 'scope spectrum',
           '波形削顶并出现频谱再生', '功放限幅压缩包络峰值并引入非线性失真。测量峰均比，评估发射端功率回退。'),
    _fault('equalizer', '均衡参数异常', 'rx', (.1, 1.5, .9), '错误抽头幅值', 'quality eye',
           '均衡输出比天线端误差更大', '错误的延迟抽头把先前码元混回当前判决。比较均衡前后导频残差，重置抽头并重新训练。'),
    _fault('coding', '编译码配置失配', 'rx', (1, 6, 3, 1), '位', 'syndrome quality',
           '导频清晰但综合征和 CRC 异常', '接收端 Hamming 码字边界与发送端错开。扫描位偏移并用 CRC 确认正确分组。'),
]}


def _case(n, title, level, fault_ids, description, goal, views, question, hint, repair):
    return dict(id=f'{n:02d}', title=title, level=level, faults=fault_ids.split(), goal=goal,
                description=description, instruments=views.split(), question=question,
                hint=[question, hint, repair])


CASES = {c['id']: c for c in [
    _case(1, '消失的清晰星座', 1, 'awgn', '海面浮标传回的四组点云开始重叠。', '测量扩散程度并判断噪声来源。', 'constellation spectrum',
          '点云沿某个方向扩散吗？', '观察带外噪声底与导频误差。', '用随机扰动和固定偏移的差异解释误判。'),
    _case(2, '旋转的 QPSK 星座', 1, 'frequency', '两台独立时钟驱动的电台刚刚开机。', '估计旋转速率，恢复稳定判决。', 'phase constellation',
          '不同时间段的星座朝向如何变化？', '计算导频相位随时间的斜率。', '加入频偏估计和反向旋转。'),
    _case(3, '偏离中心的星座', 1, 'dc', '接收机更换前置放大器后开始误判。', '测量中心位置并重新对齐。', 'constellation spectrum',
          '四组点的相对距离有变化吗？', '检查零频附近能量与导频中心。', '减去导频平均偏差。'),
    _case(4, '倾斜的星座', 1, 'iq', '接收机两路模拟前端经过维护。', '校正星座形状并比较残差。', 'constellation scope',
          '两个坐标方向的跨度相等吗？', '比较同相、正交分量及其相关性。', '用公共前导估计 I/Q 校正矩阵。'),
    _case(5, '逐渐闭合的眼图', 2, 'multipath', '浮标进入近岸反射区，判决余量下降。', '恢复判决余量并比较均衡效果。', 'eye constellation',
          '同一个星座点附近有几个簇？', '对照相邻码元与展宽后的波形。', '用训练序列驱动 NLMS 或判决反馈均衡。'),
    _case(6, '找不到的帧头', 2, 'frame', '接收端提示丢帧，链路仍有能量。', '恢复前导捕获并检查 CRC。', 'sync quality',
          '丢帧时是否仍有明显的相关峰？', '比较相关峰、导频残差与锁定标志。', '在实测相关峰下方重新设置帧同步门限。'),
    _case(7, '越来越差的接收质量', 2, 'drift', '长时间接收后眼图采样位置发生改变。', '对照首尾帧并修复采样漂移。', 'eye quality',
          '第一帧和最后一帧的开口在哪里？', '记录每帧最优采样点的变化。', '试用逐帧定时同步。'),
    _case(8, '突然出现的大量误码', 2, 'burst', '部分时段反复出现校验告警。', '定位异常开始、结束及波形特征。', 'scope syndrome',
          '校验错误集中在哪几帧？', '放大告警帧的短时波形。', '结合噪声尖峰与综合征记录判定干扰持续时间。'),
    _case(9, '失去收敛的均衡器', 3, 'equalizer', '接收机沿用了上一次航行的处理配置。', '定位失真阶段并重新训练接收机。', 'quality eye',
          '天线端和处理后的导频误差有何差异？', '对比信号进入接收机前后的码间干扰。', '重置错误抽头，用前导重新训练。'),
    _case(10, '解调正确却译码异常', 3, 'coding', '两套基带模块更新后开始互联调试。', '定位错误层次并恢复正确译码。', 'syndrome quality',
          '导频质量与 CRC 结果一致吗？', '核查每七位分组后的综合征。', '扫描码字起点并用帧校验确认。'),
    _case(11, '这条链路真的有故障吗', 3, '', '值班员收到一条待核实的设备告警。', '综合多个指标判断是否需要维修。', 'quality sync',
          '告警与实际接收结果一致吗？', '检查相关峰、导频误差和校验。', '以实测结果决定是否保留原链路。'),
    _case(12, '失联的海底通信站', 4, 'frequency multipath', '潜标移动后，信号质量分阶段下降。', '定位两次变化并完成联合恢复。', 'phase eye quality',
          '前后两段异常具有相同特征吗？', '先消除旋转，再测量残余码间干扰。', '依次尝试频偏恢复和自适应均衡。'),
]}


def _block(kind, label, **params):
    return dict(kind=kind, label=label, params=params)


BLOCKS = {b['kind']: b for b in [
    _block('rx_dc', '直流校正', scale=_number('消除比例', 0, 1.5, 1)),
    _block('rx_iq', 'I/Q 训练校正'),
    _block('rx_timing', '逐帧定时同步', offset=_number('附加相位 / T', -.5, .5, 0)),
    _block('rx_frequency', '导频频偏补偿', hz=_number('附加补偿 / Hz', -100, 100, 0, .1)),
    _block('rx_phase', '相位对齐', degrees=_number('附加补偿 / °', -180, 180, 0, 1)),
    _block('rx_carrier', '载波跟踪环', bandwidth=_number('环路带宽', .001, .1, .05, .001)),
    _block('rx_frame', '前导相关帧同步', threshold=_number('门限', .05, 1, .45)),
    _block('rx_linear', '线性最小二乘均衡', half_taps=_number('单侧抽头', 1, 8, 3, 1)),
    _block('rx_equalizer', '自适应均衡', algorithm=_number('0 LMS 1 NLMS 2 RLS', 0, 2, 1, 1),
           dfe=_number('判决反馈 0 关 1 开', 0, 1, 1, 1), half_taps=_number('单侧抽头', 1, 8, 3, 1),
           step_size=_number('相对步长', .00001, .5, .25, .00001), forgetting=_number('遗忘因子', .95, 1, .995, .001)),
    _block('rx_decode', 'Hamming 码字对齐', shift=_number('位偏移 0 自动', 0, 6, 0, 1)),
]}


def catalog():
    return dict(faults=list(FAULTS.values()), cases=list(CASES.values()), blocks=list(BLOCKS.values()),
                instruments=[dict(id=k, name=v) for k, v in INSTRUMENTS.items()])


def normalize_blocks(blocks):
    if not isinstance(blocks, list) or len(blocks) > len(BLOCKS):
        raise ValueError('请检查维修积木数量。')
    result, seen = [], set()
    for block in blocks:
        kind = block.get('kind') if isinstance(block, dict) else None
        if not isinstance(kind, str) or kind not in BLOCKS or kind in seen:
            raise ValueError('请选择有效维修积木，每种最多使用一次。')
        seen.add(kind)
        params, fields = block.get('params', {}), BLOCKS[kind]['params']
        if not isinstance(params, dict) or set(params) - set(fields):
            raise ValueError('维修积木参数名称有误。')
        values = {k: comm.numeric(params.get(k, f['value']), f['label'], f['min'], f['max'], f['step'] == 1)
                  for k, f in fields.items()}
        result.append(dict(kind=kind, params=values))
    return result


# The private source is regenerated with the trial seed for each held-out run.
SOURCES = {'random_bits', 'pn_bits', 'text', 'bit_pattern'}
PROJECT_CHANNELS = {
    'frequency_offset': ('frequency', 'hz'), 'phase_shift': ('phase', 'degrees'),
    'phase_noise': ('phase_noise', 'std'), 'timing_offset': ('timing', 'offset'),
    'clock_drift': ('drift', 'ppm'), 'awgn': ('awgn', 'esn0_db'),
    'complex_awgn': ('awgn', 'snr_db'), 'burst_noise': ('burst', 'bad_snr'),
    'iq_imbalance': ('iq', 'gain_db'), 'dc_offset': ('dc', 'i'),
}


def from_program(program):
    """Map project source, modulation, disturbances and controls to the lab frame format."""
    p = comm.normalize(program)
    blocks = p['blocks']
    mods = [b['kind'][4:] for b in blocks if b['kind'] in ('mod_bpsk', 'mod_qpsk')]
    source = [b for b in blocks if b['kind'] in SOURCES]
    if len(mods) != 1 or not source or any(b['kind'] in comm.SOURCES - SOURCES for b in blocks):
        raise ValueError('请选择随机比特、PN、文字或固定位串信源的 BPSK / QPSK 工程。')
    faults, initial = [], []
    for b in blocks:
        k, q = b['kind'], b['params']
        if k in PROJECT_CHANNELS:
            name, field = PROJECT_CHANNELS[k]
            value = q[field]
        elif k == 'complex_multipath':
            taps = dsp.complex_taps(q)
            if len(taps) == 1:
                continue
            name, value = 'multipath', float(np.linalg.norm(taps[1:]) / max(abs(taps[0]), 1e-8))
        elif k == 'sample_delay':
            sps = next((v['params']['sps'] for v in blocks if v['kind'] == 'tx_rrc'), SPS)
            name, value = 'timing', ((q['samples'] + q['fraction']) / sps + .5) % 1 - .5
        elif k in BLOCKS:
            params = {n: int(q[n]) if isinstance(q[n], bool) else q[n] for n in BLOCKS[k]['params'] if n in q}
            initial.append(dict(kind=k, params=params))
            continue
        else:
            continue
        item = FAULTS[name]
        comm.numeric(value, item['name'], item['min'], item['max'])
        faults.append(dict(id=name, value=value, start=1, end=8))
    return dict(scheme=mods[0], symbol_rate=p['symbol_rate'], frames=8, source=source,
                faults=faults, initial=normalize_blocks(initial))


def _scenario(case, level, frames, rng):
    if case:
        ids = case['faults']
    elif level == 4:
        ids = rng.choice([['frequency', 'multipath'], ['phase', 'coding'], ['dc', 'frame'], ['iq', 'coding']])
    else:
        pool = {1: ['frequency', 'phase', 'dc', 'iq', 'awgn'],
                2: ['timing', 'drift', 'frame', 'multipath', 'burst'],
                3: ['coding', 'bandwidth', 'phase_noise', 'equalizer', 'clip', '']}[level]
        ids = [str(rng.choice(pool))]
    items = []
    for index, name in enumerate(ids):
        if not name:
            continue
        start, end = 1, frames
        if name == 'burst':
            start, end = max(1, frames // 2), min(frames, frames // 2 + 1)
        if len(ids) > 1:
            start = 1 + index * (frames // 2)
        items.append(dict(id=str(name), start=start, end=end))
    return items


def _intensity(item, field, rng):
    name, lo, hi, step = field['id'], field['min'], field['max'], field['step']
    if 'value' in item:
        return comm.numeric(item['value'], field['name'], lo, hi, name == 'coding')
    if 'min' in item or 'max' in item:
        low = comm.numeric(item.get('min', lo), '强度下限', lo, hi, name == 'coding')
        high = comm.numeric(item.get('max', hi), '强度上限', low, hi, name == 'coding')
        return int(rng.integers(low, high + 1)) if name == 'coding' else float(rng.uniform(low, high))
    if name == 'coding':
        return int(rng.integers(1, 7))
    if name == 'frame':
        return 1.
    value = field['value'] * rng.uniform(.9, 1.07)
    if lo == -hi:
        value *= rng.choice([-1, 1])
    return float(np.clip(round(round(value / step) * step, 6), lo, hi))


REPAIR = dict(timing='rx_timing', drift='rx_timing', dc='rx_dc', iq='rx_iq', frequency='rx_frequency',
              phase='rx_phase', multipath='rx_equalizer', equalizer='rx_equalizer', frame='rx_frame', coding='rx_decode')


def diagnosis_only(spec):
    return spec.get('observe_only', False) or all(f['id'] not in REPAIR for f in spec['faults'])


def make_spec(config, seed):
    seed = comm.numeric(seed, '题目种子', 0, 2**32 - 1, True)
    rng = np.random.default_rng(seed)
    if config.get('program'):
        config = {**from_program(config['program']), **config}
    case_id = config.get('case_id', 'random')
    if case_id != 'random' and case_id not in CASES:
        raise ValueError('请选择实训案例。')
    case = CASES.get(case_id, {})
    level = comm.numeric(config.get('level', case.get('level', 1)), '难度', 1, 4, True)
    frames = comm.numeric(config.get('frames', 8), '帧数', 2, 16, True)
    rate = comm.numeric(config.get('symbol_rate', 1000), '码元速率', 1, 100000)
    scheme = config.get('scheme', 'qpsk')
    if scheme not in ('qpsk', 'bpsk'):
        raise ValueError('请选择 BPSK 或 QPSK。')
    raw = config['faults'] if 'faults' in config else _scenario(case, level, frames, rng)
    if not isinstance(raw, list) or len(raw) > len(FAULTS):
        raise ValueError('请检查故障数量。')
    faults, names = [], set()
    for item in raw:
        name = item.get('id') if isinstance(item, dict) else None
        if not isinstance(name, str) or name not in FAULTS or name in names:
            raise ValueError('请选择有效故障，每种最多注入一次。')
        names.add(name)
        value = _intensity(item, FAULTS[name], rng)
        if name == 'frequency' and abs(value) >= rate / 2:
            raise ValueError('载波频偏应小于一半码元速率。')
        start = comm.numeric(item.get('start', 1), '起始帧', 1, frames, True)
        end = comm.numeric(item.get('end', frames), '结束帧', start, frames, True)
        faults.append(dict(id=name, value=value, start=start, end=end))
    source = config.get('source', [])
    if source:
        source = comm.normalize(dict(schema=1, blocks=source))['blocks']
        if any(b['kind'] not in SOURCES for b in source):
            raise ValueError('请提供有效数字信源。')
    stages = list(dict.fromkeys(v for k, v in REPAIR.items() if k in names))
    return dict(case_id=case_id, level=level, frames=frames, seed=seed, scheme=scheme,
                symbol_rate=rate, faults=faults, source=source,
                initial=normalize_blocks(config.get('initial', [])),
                solution=normalize_blocks([dict(kind=kind) for kind in stages]))


RRC = dsp.rrc(dict(sps=SPS, span=8, rolloff=.35))
GUARD = 6 * SPS


def _count(scheme):
    return PILOT + (BITS + 16) // 4 * 7 // (2 if scheme == 'qpsk' else 1)


def _score(symbols, pilot):
    z = symbols[:PILOT]
    return float(abs(np.vdot(pilot, z)) / max(1e-12, np.linalg.norm(z) * np.linalg.norm(pilot)))


def _evm(symbols, pilot):
    return float(100 * np.linalg.norm(symbols[:PILOT] - pilot) / np.linalg.norm(pilot))


def _sample(wave):
    return wave[GUARD:-GUARD:SPS]


def _transmit(bits, scheme, pilot, rate, index, active, rng):
    # CRC is checked after Hamming decoding. A framing convention mismatch
    # rotates the on-wire stream relative to the receiver's 7-bit boundaries.
    encoded = comm.hamming_encode(np.r_[bits, codecs.crc(bits, 16)])
    data, _ = dsp.map_bits(np.roll(encoded, active.get('coding', 0)), scheme)
    symbols = np.r_[pilot, data]
    impulses = np.zeros(len(symbols) * SPS + 2 * GUARD, dtype=complex)
    _sample(impulses)[:] = symbols
    tx = np.convolve(impulses, RRC, 'same')
    if 'clip' in active:
        limit = active['clip'] / math.sqrt(SPS)
        tx *= limit / np.maximum(abs(tx), limit)
    if 'multipath' in active:
        tx[SPS:] += tx[:-SPS] * active['multipath'] * np.exp(.38j)
    if 'bandwidth' in active:
        keep = np.abs(np.fft.fftfreq(len(tx))) * SPS <= active['bandwidth']
        tx = np.fft.ifft(np.fft.fft(tx) * keep)
    n = np.arange(len(tx)) - GUARD
    delay = active.get('timing', 0) * SPS + (n + index * len(tx)) * active.get('drift', 0) * 1e-6
    tx = dsp.interp(tx, n + GUARD - delay)
    angle = 2 * np.pi * (n + index * len(tx)) * active.get('frequency', 0) / (rate * SPS)
    angle += np.deg2rad(active.get('phase', 0))
    if 'phase_noise' in active:
        angle += np.deg2rad(active['phase_noise'] * rng.normal(size=len(tx)).cumsum())
    noise = (rng.normal(size=len(tx)) + 1j * rng.normal(size=len(tx))) / np.sqrt(2)
    sigma = np.full(len(tx), 10 ** (-active.get('awgn', 24) / 20))
    if 'burst' in active:
        start = GUARD + (PILOT + 8) * SPS
        sigma[start:start + 26 * SPS] = 10 ** (-active['burst'] / 20)
    wave = np.convolve(tx * np.exp(1j * angle) + sigma * noise, RRC, 'same')
    antenna = _evm(_sample(wave), pilot)
    if 'iq' in active:
        gain = 10 ** (active['iq'] / 20)
        wave = wave.real + 1j * (gain * wave.imag + .5 * (gain - 1) * wave.real)
    if 'dc' in active:
        wave += active['dc'] * (1 - .5j)
    if 'equalizer' in active:
        # A stale two-tap receiver is probed before and after its FIR.
        wave[SPS:] -= active['equalizer'] * wave[:-SPS]
    gate = _score(_sample(wave), pilot) >= active.get('frame', .45)
    return dict(i=wave.real.round(6).tolist(), q=wave.imag.round(6).tolist(), antenna_evm=antenna, locked=gate)


def capture(spec):
    frames, scheme, rate, seed = spec['frames'], spec['scheme'], spec['symbol_rate'], spec['seed']
    comm.numeric(frames, '帧数', 2, 16, True)
    streams = np.random.SeedSequence(seed).spawn(frames + 1)
    if spec.get('source'):
        p = comm.normalize(dict(schema=1, seed=seed, blocks=spec['source']))
        if any(b['kind'] not in SOURCES for b in p['blocks']):
            raise ValueError('请选择数字信源。')
        bits, _, _ = comm.source_data(p)
        payload = np.resize(bits, (frames, BITS))
    else:
        payload = np.random.default_rng(streams[0]).integers(0, 2, (frames, BITS), dtype=np.uint8)
    pilot = dsp.public_preamble(PILOT, scheme)
    rows = []
    for i, bits in enumerate(payload):
        active = {f['id']: f['value'] for f in spec['faults'] if f['start'] <= i + 1 <= f['end']}
        rows.append(_transmit(bits, scheme, pilot, rate, i, active, np.random.default_rng(streams[i + 1])))
    return dict(scheme=scheme, symbol_rate=rate, sps=SPS, frames=rows), dict(payload=payload.tolist())


def _frequency(z, pilot):
    # Maximize pilot correlation over frequency, then interpolate the FFT peak.
    nfft = 2048
    power = abs(np.fft.fft(z[:PILOT] * pilot.conj(), nfft))
    peak = int(power.argmax())
    a, b, c = power[[peak - 1, peak, (peak + 1) % nfft]]
    delta = .5 * (a - c) / (a - 2*b + c) if a + c < 2*b else 0
    return ((peak + delta) / nfft + .5) % 1 - .5


def _timing(wave, pilot):
    # Correlate an oversampled pilot impulse train with each trial delay.
    template = np.zeros((len(pilot) - 1) * SPS + 1, dtype=complex)
    template[::SPS] = pilot
    score = abs(np.correlate(wave[:len(template) + 2*GUARD], template, 'valid'))
    k = int(score.argmax())
    offset = float(k - GUARD)
    if 0 < k < len(score) - 1:
        a, b, c = score[k - 1:k + 2]
        if a + c < 2*b:
            offset += .5 * (a - c) / (a - 2*b + c)
    return offset


def _process(wave, blocks, pilot, rate, scheme):
    n = (np.arange(len(wave)) - GUARD) / SPS
    for b in blocks:
        k, q = b['kind'], b['params']
        z = _sample(wave)
        known = z[:PILOT]
        if k == 'rx_dc':
            wave -= q['scale'] * np.mean(known - pilot)
        elif k == 'rx_iq':
            # Widely linear inverse. Least squares also handles a real BPSK pilot.
            a, b_conj = np.linalg.lstsq(np.c_[known, known.conj()], pilot, rcond=None)[0]
            wave = a * wave + b_conj * wave.conj()
        elif k == 'rx_timing':
            shift = _timing(wave, pilot) + q['offset'] * SPS
            wave = dsp.interp(wave, np.arange(len(wave)) + shift)
        elif k == 'rx_frequency':
            f = _frequency(z, pilot) + q['hz'] / rate
            wave *= np.exp(-2j * np.pi * f * n)
            wave *= np.exp(-1j * np.angle(np.vdot(pilot, _sample(wave)[:PILOT])))
        elif k == 'rx_phase':
            wave *= np.exp(-1j * (np.angle(np.vdot(pilot, known)) + np.deg2rad(q['degrees'])))
        elif k in ('rx_linear', 'rx_equalizer', 'rx_carrier'):
            if k == 'rx_carrier':
                output, _ = dsp.carrier_recover(z, scheme, q['bandwidth'])
            elif k == 'rx_linear':
                h = q['half_taps']
                matrix = np.lib.stride_tricks.sliding_window_view(np.pad(z, h), 2*h + 1)
                output = matrix @ np.linalg.lstsq(matrix[:PILOT], pilot, rcond=None)[0]
            else:
                training = np.tile(pilot, 2)
                samples = np.r_[known, z]
                params = dict(q, feedback_taps=4)
                if q['algorithm'] == 0:
                    # LMS uses one fixed step scaled by the training power.
                    # NLMS uses instantaneous tap energy in dsp.equalize.
                    energy = (2*q['half_taps']+1) * np.mean(abs(known)**2) + 4*q['dfe']
                    params['step_size'] /= max(energy, .01)
                output, _ = dsp.equalize(samples, dsp.constellation(scheme)[1], params, training=training)
                output = output[PILOT:]
            # Symbol-rate stages feed an interpolator for the receiver display.
            impulses = np.zeros_like(wave)
            _sample(impulses)[:] = output
            wave = np.convolve(impulses, np.sinc(np.arange(-16, 17)/SPS) * np.hamming(33), 'same')
    return wave


def _decode(z, scheme, shifts):
    coded = dsp.decisions(z[PILOT:], scheme)[0]
    candidates = []
    for shift in shifts:
        decoded, count = comm.hamming_decode(np.roll(coded, -shift))
        data = decoded[:BITS]
        if np.array_equal(codecs.crc(data, 16), decoded[BITS:]):
            return data, count, True
        candidates.append((count, data))
    count, data = min(candidates, key=lambda x: x[0])
    return data, count, False


def _charts(waves, rows, pilot, rate, frame):
    selected = [waves[frame - 1]] if frame else waves
    stats = [rows[frame - 1]] if frame else rows
    wave = np.concatenate([w[GUARD:-GUARD] for w in selected])
    symbols = wave[::SPS]
    fs = rate * SPS
    plots = []

    def series(key, x, y, xlabel, ylabel, kind='line', stride=None):
        chart = dict(id=key, name=INSTRUMENTS[key], type=kind, xlabel=xlabel, ylabel=ylabel,
                     x=np.asarray(x).round(6).tolist(), y=np.asarray(y).round(6).tolist(), unit=ylabel)
        if stride:
            chart['stride'] = stride
        plots.append(chart)

    step = math.ceil(len(wave)/2048)
    series('scope', np.arange(0, len(wave), step)*1000/fs, wave.real[::step], '时间 / ms', 'I 幅值')
    size = 1024
    spectra = np.fft.fft(np.array(selected) * np.hanning(len(selected[0])), size)
    psd = np.fft.fftshift(np.mean(abs(spectra)**2, axis=0))
    series('spectrum', np.fft.fftshift(np.fft.fftfreq(size, 1/fs)),
           10*np.log10(np.maximum(psd / max(float(max(psd)), 1e-12), 1e-10)), '频率 / Hz', '相对功率 / dB')
    series('constellation', symbols.real, symbols.imag, 'I 幅值', 'Q 幅值', 'scatter')
    stride = 2*SPS + 1
    traces = np.lib.stride_tricks.sliding_window_view(wave.real, stride)[::SPS]
    traces = traces[::max(1, math.ceil(len(traces)/96))]
    series('eye', np.tile(np.linspace(-1, 1, stride), len(traces)), traces.ravel(), '相对采样时刻 / T', 'I 幅值', stride=stride)
    angle = np.array([np.unwrap(np.angle(_sample(w)[:PILOT] * pilot.conj())) for w in selected])
    series('phase', np.tile(np.arange(PILOT)*1000/rate, len(angle)), np.rad2deg(angle.ravel()),
           '帧内时间 / ms', '相位 / °', stride=PILOT)
    for name, metric, label in [('sync', 'peak', '相关峰'), ('quality', 'evm_percent', 'EVM / %'),
                                ('syndrome', 'syndromes', '非零综合征数')]:
        series(name, [r['frame'] for r in stats], [r[metric] for r in stats], '帧号', label,
               'scatter' if frame else 'line')
    return plots


def receive(public_capture, blocks, truth=None, *, frame=0, plots=True):
    samples = public_capture.get('frames')
    scheme = public_capture.get('scheme')
    rate = comm.numeric(public_capture.get('symbol_rate'), '码元速率', 1, 100000)
    if scheme not in ('bpsk', 'qpsk') or public_capture.get('sps') != SPS or not isinstance(samples, list) or not 2 <= len(samples) <= 16:
        raise ValueError('请提供完整的 BPSK 或 QPSK 实训录波。')
    frame = comm.numeric(frame, '观测帧', 0, len(samples), True)
    blocks = normalize_blocks(blocks)
    options = {b['kind']: b['params'] for b in blocks}
    pilot = dsp.public_preamble(PILOT, scheme)
    width = _count(scheme) * SPS + 2 * GUARD
    rows, waves = [], []
    for i, sample in enumerate(samples):
        if not isinstance(sample, dict) or any(not isinstance(sample.get(k), list) or len(sample[k]) != width for k in ('i', 'q')):
            raise ValueError('请检查录波各帧的 I/Q 采样数量。')
        wave = np.asarray(sample['i'], dtype=float) + 1j*np.asarray(sample['q'], dtype=float)
        if wave.shape != (width,) or not (abs(wave) < 1e4).all() or type(sample.get('locked')) != bool:
            raise ValueError('请检查实训录波的幅度与锁定记录。')
        original_peak = _score(_sample(wave), pilot)
        wave = _process(wave, blocks, pilot, rate, scheme)
        waves.append(wave)
        symbols = _sample(wave)
        peak = _score(symbols, pilot)
        # Replay the measured detector decision. A new frame synchronizer
        # takes over the comparator; upstream repairs may restore a weak peak.
        if 'rx_frame' in options:
            locked = peak >= options['rx_frame']['threshold']
        else:
            locked = (sample['locked'] or original_peak < .45) and peak >= .45
        shift = options.get('rx_decode', {}).get('shift')
        shifts = range(7) if shift == 0 else [shift or 0]
        data, count, crc = _decode(symbols, scheme, shifts)
        row = dict(frame=i+1, peak=peak, lock_rate=int(locked), crc_rate=int(locked and crc),
                   antenna_evm=comm.numeric(sample.get('antenna_evm'), '天线端 EVM', 0, 1e6),
                   evm_percent=_evm(symbols, pilot), syndromes=count,
                   frequency_hz=float(_frequency(symbols, pilot)*rate),
                   phase_deg=float(np.angle(np.vdot(pilot, symbols[:PILOT]), deg=True)))
        if truth is not None:
            # Raw hard-decision BER and frame acquisition are independent observations.
            errors = int(np.count_nonzero(data != truth['payload'][i]))
            row.update(bit_errors=errors, bit_count=BITS, ber=errors/BITS)
        rows.append(row)
    metrics = {k: sum(r[k] for r in rows) for k in rows[0] if k != 'frame'}
    for key in metrics.keys() - {'bit_errors', 'bit_count', 'syndromes'}:
        metrics[key] /= len(rows)
    metrics['worst_evm_percent'] = max(row['evm_percent'] for row in rows)
    return dict(metrics=metrics, frames=rows, plots=_charts(waves, rows, pilot, rate, frame) if plots else [])


def passed(spec, baseline_metrics, repaired_metrics):
    """Use observed performance, independent of the repair algorithm."""
    old, new = baseline_metrics, repaired_metrics
    if diagnosis_only(spec):
        return (new['crc_rate'] >= old['crc_rate'] and new['lock_rate'] >= old['lock_rate']
                and new['ber'] <= old['ber'] and new['evm_percent'] <= old['evm_percent'] * 1.05)
    return (new['lock_rate'] == 1 and new['crc_rate'] >= .875 and new['ber'] <= .01
            and new['evm_percent'] <= 30 and new['worst_evm_percent'] <= 35
            and new['ber'] <= old['ber'] + .002)
