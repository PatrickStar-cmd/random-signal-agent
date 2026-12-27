"""Paired Scratch experiments and adaptive BER threshold searches."""
from math import log10, sqrt
from time import monotonic

import numpy as np
from scipy.special import stdtrit

from src import communication_study as study, communication_workbench_v0412 as wb, communications as c
from src.communication_sweep import interval


def _document(raw):
    # Only carry simulation inputs. Saved results, board settings and project ids
    # do not participate in the measurement or in a detached replay.
    doc = wb.build_document(raw)['document']
    return {k: doc[k] for k in ('document_schema', 'name', 'program', 'graph', 'graphActiveBranch', 'tools',
                                   'groups', 'annotations', 'probes', 'notes', 'library')
            if k in doc}


def _candidate(raw, params):
    base = _document(raw)
    choices = study._parameters(wb.build_document(base), 'optimize', '')
    if not isinstance(params, dict) or not 1 <= len(params) <= 2:
        raise ValueError('请选择一组优化参数。')
    checked = {}
    for key, value in params.items():
        axis = study._axis({'path': key, 'values': [value]}, choices)
        checked[key] = axis['values'][0]
    return study._candidate(base, {}, checked, None)


def _estimate(values):
    """A paired t interval is formed on the seed-wise differences, not two independent runs."""
    n = len(values)
    mean = float(np.mean(values))
    half = float(stdtrit(n - 1, .975) * np.std(values, ddof=1) / sqrt(n))
    return dict(mean=mean, ci=[mean-half, mean+half], quartiles=np.percentile(values, [0,25,50,75,100]).tolist())


def _passes(metrics, limits):
    ok = True
    for key, limit in limits.items():
        if key not in metrics:
            raise ValueError('所选约束需要测量' + study.GOALS[key][0] + '。')
        passes = metrics[key] >= limit if key == 'throughput' else metrics[key] <= limit
        ok = ok and passes
    return ok


def _paired(documents, seed, count, metric, target, deadline):
    frames = []
    for j in range(count):
        if monotonic() >= deadline:
            break
        pair_seed = (seed+j) % 4294967295
        a, b = [study._trial(d, pair_seed, None) for d in documents]
        pair = [study._aggregate([s]) for s in (a,b)]
        if any(metric not in m for m in pair):
            raise ValueError('两套工程均需输出' + study.GOALS[metric][0] + '。')
        x, y = [m[metric] for m in pair]
        frames.append(dict(seed=pair_seed, a=x, b=y, delta=x-y, same_input=a['input_hash']==b['input_hash'],
                           input_hashes=[a['input_hash'], b['input_hash']]))
    n = len(frames)
    if n < 2:
        raise ValueError('时间预算内完成的配对少于两组，请增加时长。')
    summaries = {}
    for key in ('a','b','delta'):
        values = [r[key] for r in frames]
        summary = _estimate(values)
        if key != 'delta':
            passes = sum(_passes({metric: v}, {metric: target}) for v in values)
            worst = min(values) if metric=='throughput' else max(values)
            summary.update(pass_rate=passes/n, pass_interval=interval(passes,n), worst=worst,
                           worst_index=values.index(worst))
        summaries[key] = summary
    return dict(mode='paired', documents=documents, frames=frames, summaries=summaries, metric=metric, target=target,
                max_index=max(range(n), key=lambda i:abs(frames[i]['delta'])), completed=n*2,
                stop='complete' if n==count else 'time', matched=sum(f['same_input'] for f in frames))


def _noise(doc, eb):
    blocks = doc['program']['blocks']
    noise = [b for b in blocks if b['kind']=='awgn']
    if doc.get('graph') or len(noise)!=1:
        raise ValueError('自适应扫描请选择一条含单个高斯白噪声积木的线性链路。')
    path = 'linear/'+noise[0]['id']+'/esn0_db'
    if not eb:
        return path, 0.
    # Derive the actual number of information bits per transmitted symbol.
    # The compiler accounts for padding, termination and framing.
    plan = wb.build_document(doc)['built']['plan']
    index = next(i for i,b in enumerate(blocks) if b is noise[0])
    symbols = plan[index]['input_count']
    sources = [p for p,b in zip(plan,blocks) if c.BLOCKS[b['kind']]['category']=='source']
    if not sources or any(p['output']!='比特' for p in sources) or plan[index-1]['output']!='复基带符号':
        raise ValueError('Eb/N₀ 需要比特信源和符号级信道，请选择发送端 Es/N₀。')
    return path, 10 * log10(sum(p['count'] for p in sources) / symbols)


def _designs(a, b, strategy):
    if strategy=='pair':
        return [('方案 A',a),('方案 B',b)]
    key = {'coding':'design/coding','modulation':'design/modulation'}.get(strategy)
    axis = next((r for r in study._design_axes(a) if r['path']==key),None)
    if not axis:
        raise ValueError('当前工程适合直接对照 A 和 B。自动替换请使用标准 PSK 或 QAM 收发链路。')
    variants = [(k,axis['spec']['choice_labels'][k]) for k in axis['values'][:3]]
    return [(label,study._candidate(a,{}, {key:v},None)) for v,label in variants]


def _crossing(points, target):
    """Interpolate only within a measured target bracket. Keep bounds visible."""
    for x, y in zip(points,points[1:]):
        a,b = x['metrics']['ber'], y['metrics']['ber']
        if a>target>=b:
            lo,hi = x['db'],y['db']
            return dict(db=lo+(hi-lo)*(a-target)/(a-b), bracket=[lo,hi])
    return None


def _adaptive(a, b, payload, seed, deadline):
    strategy = payload.get('strategy','pair')
    if strategy not in ('pair','coding','modulation') or payload.get('scale','eb') not in ('eb','es'):
        raise ValueError('请选择实验策略及信噪比口径。')
    if payload.get('criterion','upper') not in ('upper','estimate'):
        raise ValueError('请选择达标依据。')
    eb = payload.get('scale','eb')=='eb'
    if strategy=='coding' and not eb:
        raise ValueError('计算编码增益请选择相同信息位能量 Eb/N₀。')
    designs = _designs(a,b,strategy)
    grids = [dict(label=label,document=doc,points=[]) for label,doc in designs]
    for grid in grids:
        grid['path'],grid['offset'] = _noise(grid['document'],eb)
    lower = c.numeric(payload.get('low',0),'扫描起点',-10,59)
    upper = c.numeric(payload.get('high',10),'扫描终点',lower+.1,60)
    if any(lower+g['offset'] < -10 or upper+g['offset'] > 60 for g in grids):
        raise ValueError('请将能量换算后的发送端 Es/N₀ 限定在 −10 到 60 dB。')
    step = c.numeric(payload.get('step',.25),'分辨率',.01,10)
    limit = c.numeric(payload.get('limit_ber',.01),'BER 上限',1e-9,1)
    limits = {'ber':limit}
    for key in ('throughput','latency_ms','resources','evm_percent'):
        if payload.get(key) is not None:
            limits[key]=c.numeric(payload[key],study.GOALS[key][0],0,1e12)
    objective = payload.get('objective','throughput')
    if objective not in ('throughput','ber','latency_ms','resources','evm_percent','db'):
        raise ValueError('请选择可用的优化指标。')
    budget = c.numeric(payload.get('budget',120),'运行总预算',20,c.CONFIG['max_sweep_runs'],True)
    repeats = c.numeric(payload.get('trials',2),'初筛重复次数',1,10,True)
    reserve = c.numeric(payload.get('verify',10),'独立复验次数',2,100,True)
    if budget < len(grids)*5*repeats + reserve:
        raise ValueError(f'五点初筛与独立复验合计至少需要 {len(grids)*5*repeats+reserve} 次运行。')
    conservative = payload.get('criterion','upper')=='upper'
    completed = 0
    stop = 'resolved'

    def feasible(metrics):
        return _passes(metrics,limits) and (not conservative or metrics['ber_interval'][1] <= limit)

    def measure(grid, db, stage, n, point=None):
        nonlocal completed
        doc = study._candidate(grid['document'], {}, {grid['path']:db+grid['offset']}, None)
        if point is None:
            point=dict(db=db, samples=[], stage=stage)
        samples=point['samples']
        for _ in range(n):
            if monotonic()>=deadline:
                break
            # Different designs use the same sequence. Verification has its own disjoint block.
            index=len(samples)+(budget if stage=='verify' else 0)
            samples.append(study._trial(doc,(seed+index)%4294967295,None))
            completed+=1
        if not samples:
            return None
        metrics = study._aggregate(samples)
        if 'ber' not in metrics or (objective!='db' and objective not in metrics):
            raise ValueError('请用输出 BER 和所选目标的数字链路运行自适应实验。')
        point.update(metrics=metrics,feasible=feasible(metrics) and all(s['checks'] for s in samples),
                     trials=len(samples))
        return point

    def insert(g,db,stage):
        p=measure(g,db,stage,repeats)
        if p:
            g['points'].append(p)
            g['points'].sort(key=lambda point:point['db'])

    for db in np.linspace(lower,upper,5).tolist():
        for g in grids:
            insert(g,db,'coarse')

    def pairs():
        for g in grids:
            for p,q in zip(g['points'],g['points'][1:]):
                yield g,p,q

    # Refine the widest bracket first. Revisit uncertain near-target points
    # with common extra seeds until the interval separates or the budget ends.
    while completed < budget-reserve and monotonic()<deadline:
        brackets=[(g,p,q) for g,p,q in pairs()
                  if (p['metrics']['ber']>limit)!=(q['metrics']['ber']>limit)
                  and q['db']-p['db']>step]
        if brackets and completed+repeats <= budget-reserve:
            g,p,q=max(brackets,key=lambda r:r[2]['db']-r[1]['db'])
            insert(g,(p['db']+q['db'])/2,'refine')
            continue
        uncertain=[(g,p) for g in grids for p in g['points']
                   if p['metrics']['ber_interval'][0] <= limit < p['metrics']['ber_interval'][1]
                   and p['trials'] < max(12,3*repeats)]
        if not uncertain:
            break
        g,p=min(uncertain,key=lambda r:(r[1]['trials'],abs(r[1]['metrics']['ber']-limit)))
        measure(g,p['db'],'extra',1,p)
    if monotonic()>=deadline:
        stop='time'
    elif completed>=budget-reserve:
        stop='budget'

    for g in grids:
        g['threshold']=_crossing(g['points'],limit)
        slopes=[dict(lo=p['db'],hi=q['db'],slope=(q['metrics']['ber']-p['metrics']['ber'])/(q['db']-p['db']))
                for gr,p,q in pairs() if gr is g]
        g['sensitivity']=max(slopes,key=lambda r:abs(r['slope']),default=None)
    if strategy=='coding' and grids[0]['threshold']:
        for g in grids[1:]:
            if g['threshold']:
                g['gain_db']=grids[0]['threshold']['db']-g['threshold']['db']

    candidates=[(i,p) for i,g in enumerate(grids) for p in g['points']]
    if not candidates:
        raise ValueError('请增加时间预算，再运行初筛。')
    def rank(row):
        p=row[1]
        m=p['metrics']
        value=p['db'] if objective=='db' else m[objective]
        return (not p['feasible'], -value if objective=='throughput' else value, p['db'])
    index,point=min(candidates,key=rank)
    winner=grids[index]
    test=measure(winner,point['db'],'verify',reserve)
    if not test or test['trials']<reserve:
        stop='time'
    passed=bool(point['feasible'] and test and test['trials']==reserve and test['feasible'])
    for p in [p for _,p in candidates]+([test] if test else []):
        samples=p.pop('samples')
        p['seeds']=[s['seed'] for s in samples]
    return dict(mode='adaptive',grids=grids,completed=completed,budget=budget,stop=stop,scale='eb' if eb else 'es',
                limits=limits,objective=objective,criterion='upper' if conservative else 'estimate',
                selected=index,db=point['db'],verification=test,verified=passed,
                document=study._candidate(winner['document'],{}, {winner['path']:point['db']+winner['offset']}, None))


def analyze(payload):
    start=monotonic()
    mode=payload.get('mode')
    if mode=='candidate':
        return dict(document=_candidate(payload.get('a'),payload.get('params')))
    seed=c.numeric(payload.get('seed',42),'起始种子',0,4294967294,True)
    seconds=c.numeric(payload.get('seconds',20),'时间预算',1,35)
    a=_document(payload.get('a'))
    b=_document(payload.get('b')) if mode=='paired' or payload.get('strategy','pair')=='pair' else None
    if mode=='paired':
        n=c.numeric(payload.get('trials',20),'配对次数',2,100,True)
        metric=payload.get('metric','ber')
        if not isinstance(metric,str) or metric not in study.GOALS:
            raise ValueError('请选择统计指标。')
        target=c.numeric(payload.get('target',.01),'验收阈值',0,1e12)
        result=_paired([a,b],seed,n,metric,target,start+seconds)
    elif mode=='adaptive':
        result=_adaptive(a,b,payload,seed,start+seconds)
    else:
        raise ValueError('请选择配对统计或自适应实验。')
    result.update(seed=seed,elapsed=monotonic()-start)
    return result
