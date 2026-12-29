"""Small, resumable batches of paired measurements and independent confirmation."""
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
from math import log10, sqrt
from statistics import mean, stdev
from time import perf_counter

import numpy as np
from scipy.special import stdtrit

from src import communication_capture as capture, communications as c, communication_study as study
from src.advanced_analysis import estimate_welch_psd
from src.communication_analysis import _document
from src.communication_sweep import NOISE_FIELDS, interval


EB = '信息位 Eb/N₀ (dB)'
SNR = '采样 SNR (dB)'
SIZE = '样本数'
METRICS = dict(ber='信息位 BER', mean_abs='均值绝对偏差', spectrum_error='一阶相关差',
               evm_percent='EVM (%)', accuracy='识别正确率', throughput='有效吞吐率 (bit/s)')
NAMES = dict(bpsk='BPSK', qpsk='QPSK', qam16='16QAM', qam64='64QAM')
STAGES = dict(initial='首轮', refine='补测', verify='复验')


def _topic(number, title, axis, levels, groups, metric, target, question, theory, control, hypothesis, keywords):
    precision = dict(evm_percent=1, accuracy=.1, mean_abs=.02, spectrum_error=.01).get(metric, .005)
    return dict(id=number, title=title, question=question, hypothesis=hypothesis, theory=theory,
                control=control, keywords=keywords.split(), axis=axis, levels=levels, groups=groups.split(),
                metric=metric, measure=METRICS[metric], target=target, precision=precision)


TOPICS = {t['id']: t for t in [
    _topic('01', '随机过程的统计规律', SIZE, [64, 256, 1024], '高斯白噪声 对称双极性', 'mean_abs', .05,
           '采样长度如何影响均值和方差估计？', '独立同分布样本均值的方差等于总体方差除以样本数。',
           '两组均取理论均值 0 和方差 1，用同一组标准正态样本和对应符号比较收敛。',
           '高斯白噪声长记录的均值绝对偏差平均更小。', '均值 方差 大数 随机过程'),
    _topic('02', '自相关与功率谱的关系', SIZE, [128, 512, 2048], 'AR(1) 白噪声', 'spectrum_error', .03,
           'Welch 谱能否恢复时域的一阶相关？', '归一化功率谱的余弦矩对应归一化自相关。分段和加窗会改变有限样本估计。',
           '1 kHz 采样率，AR 系数 0.8 或 0，共用驱动白噪声。Welch 用 128 点窗和 50% 重叠。',
           '增加观测长度后，AR(1) 的谱估计和直接相关估计之间的平均差距缩小。', '自相关 功率谱 psd welch'),
    _topic('03', '不同数字调制的抗噪声性能', EB, [0, 4, 8], 'BPSK QPSK 16QAM', 'ber', .01,
           '固定每信息位能量时，调制阶数怎样影响误码？', '归一化星座的点间距离和每符号信息量一起决定 BER。',
           '同一组 2048 位输入，未编码 AWGN 链路。按每符号承载的信息位数换算噪声。',
           '在选定能量点，BPSK 的 BER 低于 16QAM。', '调制比较 抗噪声 bpsk 16qam qpsk'),
    _topic('04', 'Hamming 编码增益研究', EB, [0, 3, 6], 'Hamming(7,4) 未编码', 'ber', .01,
           '加入 Hamming 码后，QPSK 达到目标 BER 所需的能量如何变化？', '每 4 位映射到 7 个码位。固定信息位能量时，冗余会改变单个码位的能量。',
           '2048 信息位，QPSK 硬判决。按实际发送符号数校准，记录译码后信息位错误和有效速率。',
           '在目标附近，Hamming(7,4) 的信息位 BER 低于未编码链路。', 'hamming 汉明 编码增益 纠错'),
    _topic('05', '不同信道编码算法比较', EB, [0, 2, 4], 'Turbo LDPC Polar 卷积码', 'ber', .01,
           '同一信息位能量下哪种软译码方案更可靠？', '软信息的置信度取决于噪声功率。尾比特、码块填充和 CRC 都占用符号。',
           '每次发送相同的 128 信息位，BPSK 软解调。按编译后的实际码率设噪声方差。分别使用 Log-MAP、LDPC、SC 和软 Viterbi。',
           '在选定能量点，Turbo 码的 BER 低于卷积码。', 'turbo ldpc polar 卷积码 编码算法'),
    _topic('06', '多径信道下的均衡研究', '发送端 Es/N₀ (dB)', [10, 16, 22], 'NLMS RLS DFE LMS', 'evm_percent', 30,
           '同一多径观测下，哪种均衡器能减小星座残差？', 'NLMS 按输入能量归一化步长，RLS 利用历史相关矩阵，判决反馈抵消后游标干扰。',
           'QPSK 两径抽头 1 和 0.62+0.2j，间距 1 码元。7 个前向抽头，DFE 采用 NLMS 和 4 个反馈抽头。',
           '相同信噪比下 NLMS 的 EVM 低于 LMS。', '均衡 多径 nlms rls dfe lms'),
    _topic('07', '载波同步性能研究', '载波频偏 (Hz)', [0, 10, 40], '粗频偏补偿加跟踪 仅载波跟踪', 'ber', .01,
           '存在相位噪声时，粗频偏补偿对载波跟踪有何帮助？', '频偏产生随时间增长的相位。先去除平均旋转可减小后级跟踪负担。',
           'QPSK 符号率 1000 Bd，每点相位增量标准差 0.25°。保持定时环与帧同步门限一致。',
           '在选定频偏下，先补偿再跟踪可降低 BER。', '载波 频偏 相位噪声 cfo'),
    _topic('08', '符号同步与时钟偏差研究', '时钟误差 (ppm)', [-400, 0, 400], '定时环 固定相位', 'evm_percent', 15,
           '固定采样相位和定时环在时钟漂移时如何表现？', '时钟速率偏差使抽样位置逐渐偏离最佳判决点，定时环通过反馈更新相位。',
           '8 点每码元，初始延迟 37.3 点，保持频偏与滤波一致。比较自动环与手动偏移 0 T。',
           '在选定时钟误差下，定时环的 EVM 低于固定相位。', '时钟 符号同步 定时 采样偏移 ppm'),
    _topic('09', 'OFDM 系统参数优化', '循环前缀 (点)', [2, 6, 12], 'FFT128 FFT64 FFT32', 'evm_percent', 10,
           '循环前缀和子载波数量怎样影响误差与有效速率？', '循环前缀覆盖信道记忆时可抑制块间干扰，前缀同时占用发送时间。',
           '16QAM，三径间隔 3 点，尾径延迟 6 点。采样信噪比 30 dB，导频间隔 4。',
           '在相同前缀点数下，128 点 FFT 的 EVM 低于 32 点 FFT。', 'ofdm 循环前缀 子载波'),
    _topic('10', 'MIMO 系统性能研究', '总发送 SNR (dB)', [6, 14, 22], 'Alamouti MMSE ZF', 'ber', .01,
           '双天线分集与空间复用怎样权衡可靠性和速率？', 'Alamouti 利用空间分集，空间复用并发发送两路符号。ZF 与 MMSE 检测对噪声的放大不同。',
           '统一 2×2 指定信道、QPSK、512 位输入和总发送功率。比较 Alamouti 与两种空间复用检测。',
           '同一总功率条件下，Alamouti 的 BER 低于 ZF 空间复用。', 'mimo 空间 分集 alamouti'),
    _topic('11', '自主接收与调制识别研究', SNR, [-3, 6, 16], 'QPSK BPSK 16QAM', 'accuracy', .9,
           '降低信噪比后，调制识别最先混淆哪些制式？', '载波恢复与符号聚类均依赖可分辨的星座结构。按排名首位和发送制式是否相同计分。',
           '每段 2048 采样，4 点每符号，固定 31.25 Hz 频偏。识别器仅接收带噪采样和采样率。',
           'QPSK 在最高信噪比下的首选识别正确率高于最低点。', '识别 自主接收 录波'),
    _topic('12', '通信系统综合性能优化', EB, [2, 6, 10], 'BPSK QPSK 16QAM 64QAM', 'ber', .01,
           '在 BER 约束下哪种调制能提供更高有效吞吐率？', '提高调制阶数增加单位时间携带的信息，也改变误码、传输时延和观测数据量。',
           '每次发送相同的 2048 位，固定码元率和信息位能量。按 BER 门限筛选，再按正确交付吞吐率排序。',
           '入选方案在独立样本上仍达到 BER 目标，且吞吐率高于同能量 BPSK。', '优化 吞吐率 时延 复杂度 资源'),
]}
ENDPOINTS = {'01', '02', '11', 'current'}
SIGNAL = {'01', '02', '11'}
FOLLOW_UP = {
    '01': '将两端样本数相除，比较均值绝对偏差的缩放与样本数平方根的关系。',
    '02': '分别核对 AR(1) 与白噪声的一阶相关，讨论 Welch 分段长度对波动的影响。',
    '03': '在相同信息位能量下，将每秒正确交付的比特数与星座点间距联系起来。',
    '04': '在两条曲线跨越目标 BER 的相邻能量点间加密取样，复算编码增益。',
    '05': '从复验中挑选两种码，将实际传输时延与信息位错误数并列比较。',
    '06': '选一个 EVM 差距最大的测点载入积木区，调整前向抽头并检查残差。',
    '07': '将转折点附近的频偏进一步细分，记录载波跟踪与帧同步的共同变化。',
    '08': '比较正负时钟误差下的残差，观察误差符号对固定相位接收的影响。',
    '09': '重点检查循环前缀 6 点两侧的 EVM 和有效速率，解释尾径与开销。',
    '10': '联合两种空间复用检测的误码和时延，比较分集可靠性与并行发送收益。',
    '11': '按发送制式统计各首选识别结果，找出正确率下降时最常混淆的制式。',
    '12': '检查吞吐率最高方案的复验 BER，将其与目标和区间上界分别对照。',
    'current': '把区间最宽的测点送回积木区，沿信道、解调、译码逐级核对失真来源。'
}


def _param(p, kind):
    return next(b['params'] for b in p['blocks'] if b['kind'] == kind)


def _energy(p, eb):
    # Include actual padding, puncturing and tails, even for short packets.
    plan = c.build(p)['plan']
    count = next(b['input_count'] for b in plan if b.get('kind') == 'awgn')
    es = eb + 10 * log10(plan[0]['count'] / count)
    _param(p, 'awgn')['esn0_db'] = es
    for b in p['blocks']:
        if b['kind'].startswith('soft_'):
            b['params']['noise_variance'] = 10 ** (-es/10)


def _receiver(topic, group, level, doc):
    if topic == 'current':
        p = deepcopy(doc['program'])
        for b in p['blocks']:
            if b['kind'] in NOISE_FIELDS:
                b['params'][NOISE_FIELDS[b['kind']]] = level
                return p
        raise ValueError('请选择带白噪声信道的数字积木链路。')
    if topic in ('03', '04', '12'):
        scheme = next((k for k, name in NAMES.items() if name == group), 'qpsk')
        p = c.preset(['random_bits','mod_'+scheme,'awgn','demod_'+scheme,'sink'], {0:{'count':2048}})
        if group == 'Hamming(7,4)':
            p = c.preset(['random_bits','hamming_encode','mod_qpsk','awgn','demod_qpsk','hamming_decode','sink'],
                         {0:{'count':2048}})
        _energy(p, level)
        return p
    if topic == '05':
        name = dict(Turbo='turbo_logmap', LDPC='ldpc', Polar='polar_sc', 卷积码='soft_viterbi')[group]
        p = deepcopy(c.PRESETS[name]['program'])
        p['blocks'][0]['params']['count'] = 128
        for b in p['blocks']:
            b['kind'] = {'mod_qpsk':'mod_bpsk', 'soft_qpsk':'soft_bpsk'}.get(b['kind'], b['kind'])
        _energy(p, level)
        return p
    if topic == '06':
        p = deepcopy(c.PRESETS['complex_nlms']['program'])
        _param(p, 'complex_multipath')['taps'] = '1,0.62+0.2j'
        _param(p, 'awgn')['esn0_db'] = level
        _param(p, 'rx_equalizer').update(algorithm={'LMS':0, 'RLS':2}.get(group, 1),
                                        dfe=group=='DFE', step_size=.012 if group=='LMS' else .25)
        return p
    if topic in ('07', '08'):
        p = deepcopy(c.PRESETS['complex_receiver']['program'])
        kind = 'phase_noise' if topic=='07' else 'clock_drift'
        params = {'std':.25} if topic=='07' else {'ppm':level}
        p['blocks'].insert(5, dict(id='study-impairment', kind=kind, params=params))
        if topic == '07':
            _param(p, 'frequency_offset')['hz'] = level
            if group == '仅载波跟踪':
                p['blocks'] = [b for b in p['blocks'] if b['kind'] != 'rx_frequency']
        else:
            _param(p, 'rx_timing')['manual'] = group == '固定相位'
        return p
    if topic == '09':
        p = deepcopy(c.PRESETS['ofdm']['program'])
        _param(p, 'tx_ofdm').update(nfft=int(group[3:]), cp=level)
        _param(p, 'complex_multipath')['spacing'] = 3
        return p
    name = dict(Alamouti='diversity_alamouti', MMSE='mimo_mmse', ZF='mimo_zf')[group]
    p = deepcopy(c.PRESETS[name]['program'])
    for b in p['blocks']:
        b['kind'] = {'mod_qam16':'mod_qpsk', 'demod_qam16':'demod_qpsk'}.get(b['kind'], b['kind'])
    _param(p, 'spatial_channel')['snr_db'] = level
    return p


def _signal(topic, group, level, seed):
    rng = np.random.default_rng(seed)
    if topic == '11':
        kind = next(k for k, v in NAMES.items() if v == group)
        n = np.arange(2048)
        x = np.repeat(rng.choice(c.constellation(kind)[1], len(n)//4), 4)
        x *= np.exp(1j*(2*np.pi*31.25*n/8000+.23))
        noise = (rng.standard_normal(len(x))+1j*rng.standard_normal(len(x))) * np.sqrt(np.mean(abs(x)**2) / 2)
        ranking, _ = capture.identify(x+noise*10**(-level/20), 8000, {})
        best = ranking[0]
        return x, dict(accuracy=int(best['scheme']==kind), confidence=best['score']), best['label']
    source = rng.standard_normal(level)
    x = source.copy()
    if topic == '01':
        if group == '对称双极性':
            x = np.sign(source)
        m = dict(mean=float(x.mean()), variance=float(x.var()))
        m.update(mean_abs=abs(m['mean']), variance_error=abs(m['variance']-1))
    else:
        if group == 'AR(1)':
            for i in range(1, level):
                x[i] = .8*x[i-1] + .6*source[i]
        x -= x.mean()
        direct = float(np.dot(x[1:], x[:-1])/np.dot(x,x))
        psd = estimate_welch_psd(x, 1000, 128, .5)
        cosine = np.cos(2*np.pi*np.asarray(psd['frequencies'])/1000)
        spectral = float(np.average(cosine, weights=psd['power']))
        m = dict(lag1=direct, spectral_lag1=spectral, spectrum_error=abs(direct-spectral))
    return x, m, ''


def _measure(state, task):
    group, level, seed = task['group'], task['level'], task['seed']
    topic = state['topic']
    point = dict(task, label=f"{group}  {state['axis']} {level:g}", axis=state['axis'])
    if topic in SIGNAL:
        x, metrics, identified = _signal(topic, group, level, seed)
        point['input_hash'] = sha256(x.tobytes()).hexdigest()
        if identified:
            point['identified'] = identified
    else:
        program = _receiver(topic, group, level, state['document'])
        trial = study._trial(dict(document_schema=2, program=program), seed, None)
        point['input_hash'] = trial['input_hash']
        metrics = study._aggregate([trial])
        if 'ber' not in metrics:
            raise ValueError('请选择可测量信息位误码率的通信工程。')
        metrics.pop('ber_interval')
        if state['axis'] == EB:
            metrics.update(ebn0_db=level, esn0_db=_param(program,'awgn')['esn0_db'])
    return dict(point, metrics=metrics)


def _topic_for(payload):
    topic = payload.get('topic')
    question = payload.get('question', '').strip()
    if not topic:
        hits = [(max((len(w) for w in t['keywords'] if w in question.lower()), default=0), k)
                for k, t in TOPICS.items()]
        length, match = max(hits)
        topic = match if length else ('current' if payload.get('document') else '04')
    if topic == 'current':
        d = _document(payload['document'])
        noise = [b for b in d['program']['blocks'] if b['kind'] in NOISE_FIELDS]
        if d.get('graph') or len(noise)!=1:
            raise ValueError('当前工程扫描需要单条带一个白噪声信道的数字链路。')
        kind = noise[0]['kind']
        field = NOISE_FIELDS[kind]
        v = noise[0]['params'][field]
        spec = c.BLOCKS[kind]['params'][field]
        levels = sorted({max(spec['min'], min(spec['max'], v+i)) for i in (-4, 0, 4)})
        t = _topic('current', '当前工程信噪比扫描', spec['label'], levels, '当前工程', 'ber', .01,
                   '工作区间内提高信噪比能改善多少误码？', '保持信源和收发机结构，成对比较同种子下的误码。',
                   '只调整所选工程的白噪声信道。', '高信噪比端的 BER 低于低信噪比端。', '')
        return t, d
    if topic not in TOPICS:
        raise ValueError('请选择内置研究专题。')
    return TOPICS[topic], None


def _level(topic, v):
    if topic in ('01', '02'):
        return c.numeric(v, SIZE, 128 if topic=='02' else 16, 65536, True)
    if topic=='09':
        return c.numeric(v, '循环前缀', 1, 16, True)
    lo, hi = {'07':(-1000,1000), '08':(-500,500), '03':(-10,53), '04':(-10,55),
              '05':(-5,50), '12':(-10,52)}.get(topic, (-10,60))
    return c.numeric(v, '研究水平', lo, hi)


def _schedule(s, stage, levels, repeats):
    cfg = s['settings']
    if not isinstance(repeats,int) or not 1<=repeats<=100 or not 1<=len(levels)<=21:
        raise ValueError('请检查测点数和重复次数。')
    if len(s['points'])+len(levels)*len(s['groups'])*repeats>cfg['budget']:
        raise ValueError('本轮超出实验预算。')
    # Every group shares the same random seed at a given replicate. Held-out
    # seeds start beyond the maximum 2000 observations in the design.
    start = cfg['seed'] + (2048 if stage=='verify' else len(s['points']))
    s['queue'] = [dict(stage=stage, round=s['round'], level=x, group=g, seed=start+i)
                  for i in range(repeats) for x in levels for g in s['groups']]
    s['stage'] = stage
    where = '、'.join(f'{v:g}' for v in levels)
    s['steps'].append(f"{STAGES[stage]}  {s['axis']} {where}，每组 {repeats} 次，种子从 {start} 开始。")


def _plan(payload):
    t, src = _topic_for(payload)
    question = payload.get('question', '').strip() or t['question']
    intent = study._intent(question)
    options = payload.get('settings', {})
    topic, metric = t['id'], t['metric']
    levels = options.get('levels') or (intent.get('db_values') if 'dB' in t['axis'] else None) or t['levels']
    if not isinstance(levels,list) or not 2<=len(levels)<=21:
        raise ValueError('请填写 2 到 21 个测量水平。')
    levels = sorted({_level(topic,v) for v in levels})
    if len(levels)<2:
        raise ValueError('请至少选择两个不同的测量水平。')
    checked = lambda key, default, upper, low=1: c.numeric(options.get(key,default),key,low,upper,True)
    repeats = checked('repeats', intent.get('trials',2), 100)
    verify = checked('verify', 3, 100, 2)
    minimum = len(t['groups'])*(len(levels)*repeats+verify*(2 if topic in ENDPOINTS else 1))
    if minimum>2000:
        raise ValueError('总预算最多 2000 次，请减少测点或重复次数。')
    target = intent.get('limit_ber',t['target']) if metric=='ber' else t['target']
    cfg = dict(levels=levels, repeats=repeats, verify=verify, rounds=checked('rounds',2,8),
               seed=checked('seed',42,4294960000,0), seconds=checked('seconds',90,1800),
               budget=checked('budget', min(2000,max(120, minimum+2*len(t['groups'])*repeats)), 2000),
               target=c.numeric(options.get('target',target),'目标',0,1000 if metric=='evm_percent' else 1),
               precision=c.numeric(options.get('precision',t['precision']),'区间半宽',1e-10,1000))
    if cfg['budget']<minimum:
        raise ValueError(f'首轮探索与独立复验共需 {minimum} 次，请增大总预算。')
    test = '≥' if metric=='accuracy' else '≤'
    design = [f"比较{'、'.join(t['groups'])}，扫描 {t['axis']} 的 {len(levels)} 个水平。",
              f"按 {t['measure']} {test} {cfg['target']:g} 寻找交界，优先补测跨越目标的中点或区间最宽处。",
              f"独立复验每个入选条件 {verify} 次，用配对差值的 95% 区间判断改善方向。"]
    s = dict(topic=topic, title=t['title'], question=question, hypothesis=t['hypothesis'], settings=cfg,
             design=design, follow_up=FOLLOW_UP[topic],
             theory=t['theory'], control=t['control'], axis=t['axis'], metric=metric, measure=t['measure'],
             groups=t['groups'], steps=[], round=1, points=[], rows=[], metrics={}, elapsed=0., document=src,
             verdict='待验证', strategy='同种子重复测量，保留独立种子复验。'+
             ('使用 Wilson 95% 区间。' if metric in ('ber','accuracy') else '按独立重复给出均值的 95% t 区间。'))
    _schedule(s,'initial',levels,repeats)
    if topic not in SIGNAL:
        if src:
            for x in levels:
                c.build(_receiver(topic, '当前工程', x, src))
        s['document'] = _project(s, s['queue'][0])
    _describe(s)
    return s


def _project(s, point):
    group, level = point['group'], _level(s['topic'], point['level'])
    if group not in s['groups'] or s['topic'] in SIGNAL:
        raise ValueError('请选择积木测点。')
    program = _receiver(s['topic'], group, level, s['document'])
    program['seed'] = point['seed']
    doc = deepcopy(s['document']) if s['topic']=='current' else dict(document_schema=2)
    return dict(doc, name=f"{s['title']}  {group}  {level:g}", program=program)


def _range(values):
    v = mean(values)
    if len(values)<2:
        return None
    half = float(stdtrit(len(values)-1, .975))*stdev(values)/sqrt(len(values))
    return [v-half, v+half]


def _summary(points, key):
    # Distinguish the independent confirmation sample from the exploration set.
    groups = defaultdict(list)
    for p in points:
        groups[p['stage']=='verify', p['level'], p['group']].append(p)
    rows = []
    for (verify,level,group), series in sorted(groups.items()):
        ms = [p['metrics'] for p in series]
        stats = {k:mean(m[k] for m in ms) for k in ms[0]}
        if 'ber' in stats:
            for k in ('bit_count','bit_errors','frame_count','frame_errors'):
                stats[k] = sum(m[k] for m in ms)
            stats['ber'] = stats['bit_errors']/stats['bit_count']
        if key=='ber':
            ci = interval(stats['bit_errors'],stats['bit_count'])
        elif key=='accuracy':
            ci = interval(sum(m[key] for m in ms),len(ms))
        else:
            ci = _range([m[key] for m in ms])
        labels = sorted({p['identified'] for p in series if p.get('identified')})
        rows.append(dict(level=level, group=group, verify=verify, repeats=len(series), metrics=stats, ci=ci,
                         value=stats[key], identified='、'.join(labels)))
    return rows


def _focus(s):
    cfg, key = s['settings'], s['metric']
    rows = [r for r in s['rows'] if not r['verify']]
    if s['topic']=='12':
        passed = [r for r in rows if r['value']<=cfg['target']]
        if passed:
            return max(passed, key=lambda r:(r['metrics']['throughput'], -r['level']))
    # Give priority to boundaries with uncertain estimates.
    return min(rows,key=lambda r:(abs(r['value']-cfg['target']), -r['level']))


def _refine(s, focus):
    cfg = s['settings']
    width = lambda row: (row['ci'][1]-row['ci'][0])/2 if row['ci'] else float('inf')
    rows = [r for r in s['rows'] if r['group']==focus['group'] and not r['verify']]
    for a,b in zip(rows,rows[1:]):
        if (a['value']-cfg['target'])*(b['value']-cfg['target'])<0:
            x = (a['level']+b['level'])/2
            x = round(x) if s['topic'] in ('01','02','09') else round(x, 6)
            if a['level'] < x < b['level']:
                return x
    widest = max(s['rows'],key=width)
    if width(widest)>cfg['precision']:
        return widest['level']


def _decide(s, selected):
    # Sign is oriented so a positive effect supports the stated hypothesis.
    x, groups, code = selected['level'], s['groups'], s['topic']
    key = s['metric']
    if code in ENDPOINTS:
        low,high = s['settings']['levels'][0],s['settings']['levels'][-1]
        a,b = (groups[0], high), (groups[0],low)
    elif code=='12':
        a,b = (selected['group'],x), (groups[0],x)
        key = 'throughput'
    else:
        a,b = (groups[0],x), (groups[-1],x)
    def scores(pair):
        return {p['seed']:p['metrics'][key] for p in s['points']
                if p['stage']=='verify' and (p['group'],p['level'])==pair}
    va,vb = scores(a),scores(b)
    sign = 1 if key in ('accuracy','throughput') else -1
    deltas = [sign*(va[k]-vb[k]) for k in va]
    ci = _range(deltas)
    result = '获得支持' if ci[0]>0 else '相反趋势' if ci[1]<0 else '区间触及零，建议增加独立重复'
    measured = next(r for r in s['rows'] if r['verify'] and (r['group'],r['level'])==a)
    if code=='12' and measured['value']>s['settings']['target']:
        result = '复验 BER 高于目标'
    s['effect'] = dict(candidate=list(a),reference=list(b),delta=mean(deltas),ci=ci,metric=key)
    s['metrics'] = measured['metrics'].copy()
    s['verdict'] = result
    s['summary'] = (f"独立复验 {a[0]} ({a[1]:g}) 与 {b[0]} ({b[1]:g})，{METRICS[key]} "
                    f"平均改善 {mean(deltas):.4g}，配对 95% 区间 [{ci[0]:.4g}, {ci[1]:.4g}]。{result}。")
    if code=='12':
        s['summary'] += f" 复验 BER {measured['value']:.4g}，有效吞吐率 {measured['metrics']['throughput']:.5g} bit/s。"
    if code=='04':
        crossings = []
        for group in groups:
            curve = [r for r in s['rows'] if r['group']==group and not r['verify']]
            for left,right in zip(curve,curve[1:]):
                if left['value']>=s['settings']['target']>=right['value'] and left['value']>right['value']:
                    crossings.append(float(np.interp(s['settings']['target'],[right['value'],left['value']],
                                                     [right['level'],left['level']])))
                    break
        if len(crossings)==2:
            s['metrics']['gain_db'] = crossings[1]-crossings[0]
            s['summary'] += f" 探索曲线在目标 BER 附近线性插值的编码增益为 {crossings[1]-crossings[0]:.4g} dB。"
    if code not in SIGNAL:
        point = next(p for p in s['points'] if p['stage']=='verify' and (p['group'],p['level'])==a)
        s['document'] = _project(s, point)


def _advance(s):
    cfg = s['settings']
    focus = _focus(s)
    if s['stage']=='verify':
        _decide(s,focus)
        s['stage'] = 'done'
        return
    levels = cfg['levels']
    verify = [levels[0],levels[-1]] if s['topic'] in ENDPOINTS else [focus['level']]
    spare = (cfg['budget']-len(s['points']))//len(s['groups'])-len(verify)*cfg['verify']
    if s['round']<cfg['rounds'] and spare>0:
        x = _refine(s,focus)
        if x is not None:
            s['round']+=1
            _schedule(s,'refine',[x],min(cfg['repeats'],spare))
            return
    _schedule(s,'verify',verify,cfg['verify'])


def _describe(s):
    cfg = s['settings']
    if s['stage']!='done':
        s['summary'] = f"已测量 {len(s['points'])} 次，预算 {cfg['budget']} 次。"+(
            '已到时间预算，保留中间结果。' if s['stage']=='timeout' else s['steps'][-1])
    body = [f"# {s['title']}", '## 研究问题', s['question'], '## 原理与假设', s['theory'], s['hypothesis'],
            '## 实验设计', s['control'], s['strategy'], f"{s['measure']} 目标 {cfg['target']:g}，区间半宽 {cfg['precision']:g}。",
            *s['design'], *s['steps'], '## 测量与独立复验', s['summary']]
    lines = [f"|阶段|方案|{s['axis']}|次数|{s['measure']}|95% 区间|", '|---|---|---|---|---|---|']
    for r in s['rows']:
        ci = ' 至 '.join(f'{v:.5g}' for v in r['ci']) if r['ci'] else '待复测'
        phase = '复验' if r['verify'] else '探索'
        lines.append(f"|{phase}|{r['group']}|{r['level']:g}|{r['repeats']}|{r['value']:.5g}|{ci}|")
    body.extend(['\n'.join(lines), '## 结论与下一步', s['follow_up']])
    s['report'] = '\n\n'.join(body)


def _step(state):
    start = perf_counter()
    s = deepcopy(state)
    if s['stage'] in ('done','timeout'):
        return s
    cfg = s['settings']
    groups = ['当前工程'] if s['topic']=='current' else TOPICS[s['topic']]['groups']
    budget = c.numeric(cfg['budget'],'实验次数',1,2000,True)
    seconds = c.numeric(cfg['seconds'],'时间预算',1,1800)
    if s['groups']!=groups or len(s['queue'])+len(s['points'])>budget:
        raise ValueError('请按原计划继续运行。')
    while s['queue'] and perf_counter()-start<.65:
        if s['elapsed']+perf_counter()-start>=seconds:
            s['stage']='timeout'
            break
        task = s['queue'].pop(0)
        if task['group'] not in groups:
            raise ValueError('请选定专题中的实验组。')
        task['level'] = _level(s['topic'],task['level'])
        task['seed'] = c.numeric(task['seed'],'实验种子',0,4294967294,True)
        s['points'].append(_measure(s,task))
        if len(s['points'])%12==0:
            break
    s['rows'] = _summary(s['points'],s['metric'])
    if not s['queue']:
        _advance(s)
    s['elapsed'] += perf_counter()-start
    _describe(s)
    return s


def run(payload):
    action = payload.get('action')
    if action=='catalog':
        return dict(topics=list(TOPICS.values()))
    if action=='plan':
        return _plan(payload)
    if action=='step':
        return _step(payload['state'])
    if action in ('project','replay'):
        state = payload['state']
        index = c.numeric(payload.get('index'),'测点',0,len(state['points'])-1,True)
        point = state['points'][index]
        if action=='project':
            return dict(document=_project(state,point))
        topic = state['topic']
        task = dict(group=point['group'], level=_level(topic,point['level']),
                    seed=c.numeric(point['seed'],'种子',0,4294967294,True))
        if task['group'] not in (['当前工程'] if topic=='current' else TOPICS[topic]['groups']):
            raise ValueError('请选择当前专题的测点。')
        return dict(point=_measure(state,task))
    raise ValueError('请选择研究操作。')
