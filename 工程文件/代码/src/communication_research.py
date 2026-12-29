"""Editable multi-factor designs and paired follow-up runs on the Scratch simulator."""
from copy import deepcopy
from itertools import combinations, product
from math import log10, prod
import re
from time import perf_counter

import numpy as np
from scipy.optimize import brentq
from scipy.stats import qmc

from src import communication_study as st, communication_workbench_v0412 as wb, communications as c
from src.communication_analysis import _document
from src.communication_sweep import interval
from src.communication_rf import theory_ber


METHODS = {'grid':'全因子', 'orthogonal':'正交表', 'lhs':'拉丁超立方', 'random':'随机扰动',
           'surface':'响应面', 'ablation':'配对消融'}
TOPICS = {'current':'当前画布', 'range':'QPSK 频偏与多径', 'theory':'未编码 QPSK 理论基准',
          'equalizer':'多径均衡器', 'burst':'交织抗突发', 'phase':'载波相位噪声'}
NOISE = ('esn0_db','snr_db','snr')


def project(topic):
    preset = {'range':'complex_receiver','phase':'complex_receiver','burst':'burst_interleave',
              'equalizer':'complex_nlms'}.get(topic)
    if topic == 'theory':
        return st._canonical('qpsk', 0, 42)
    p = deepcopy(c.PRESETS[preset]['program'])
    if topic=='burst':
        next(b for b in p['blocks'] if b['kind']=='burst_noise')['params']['bad_snr']=-6
    if topic in ('range','phase'):
        block = c.preset(['complex_multipath' if topic=='range' else 'phase_noise'])['blocks'][0]
        block['id'] = 'research-channel'
        p['blocks'].insert(5,block)
    return dict(document_schema=2, name=TOPICS[topic], program=p)


def _design(axes, method, size, seed):
    """A sampled axis uses all listed discrete levels. OA selects low/high or low/middle/high."""
    levels=[a['values'] for a in axes]
    d=len(axes)
    if method in ('grid','ablation'):
        if prod(map(len,levels))>256:
            raise ValueError('全组合超过 256 个测点，请减少水平或选择抽样设计。')
        return list(product(*levels))
    if method=='orthogonal':
        if d<=4 and all(len(v)>=3 for v in levels):
            # L9 over GF(3), pairwise orthogonal columns.
            codes=[(a,b,(a+b)%3,(a+2*b)%3) for a,b in product(range(3),repeat=2)]
            levels=[[v[0],v[len(v)//2],v[-1]] for v in levels]
        else:
            n=1<<d.bit_length()
            codes=[[(i&j).bit_count()%2 for j in range(1,d+1)] for i in range(n)]
            levels=[[v[0],v[-1]] for v in levels]
        return list(dict.fromkeys(tuple(v[i] for v,i in zip(levels,row)) for row in codes))
    if method=='surface':
        if any(len(v)<3 for v in levels):
            raise ValueError('响应面每个参数请提供至少三个水平。')
        center=tuple(v[len(v)//2] for v in levels)
        points=[center,*product(*[(v[0],v[-1]) for v in levels])]
        for j,v in enumerate(levels):
            for x in (v[0],v[-1]):
                points.append(center[:j]+(x,)+center[j+1:])
        return list(dict.fromkeys(points))
    samples=(qmc.LatinHypercube(d,seed=seed).random(size) if method=='lhs'
             else np.random.default_rng(seed).random((size,d)))
    return [tuple(v[int(u*len(v))] for v,u in zip(levels,row)) for row in samples]


def _catalog(doc, method, prompt):
    rows=st._parameters(wb.build_document(doc),'factorial',prompt)
    if method=='ablation':
        return st._parameters(wb.build_document(doc),'ablation',prompt)
    # Paired fields are written together by the study candidate builder.
    coupled={f"linear/{b['id']}/{key}" for b in doc['program']['blocks']
             if b['kind'] in ('crc_check','deinterleave','repeat_decode')
             for key in ('width','columns','factor')}
    return [r for r in rows if r['path'] not in coupled]


def _suggest(rows, topic, method, prompt):
    by_key={}
    for row in rows:
        by_key.setdefault(row['path'].split('/')[-1],row)
    keys={'range':['snr_db','hz','spacing'],'theory':['esn0_db'],'phase':['std','hz'],
          'burst':['columns','good_to_bad'],'equalizer':['algorithm','dfe','esn0_db']}.get(topic,[])
    if not keys:
        keys=[k for term,k in [('交织','columns'),('调制','modulation'),('编码','coding'),
               ('频偏','hz'),('多径','spacing'),('相位','degrees'),('均衡','algorithm'),
               ('衰减','db'),('符号率','symbol_rate')] if term in prompt and k in by_key]
        keys.extend(k for k in (*NOISE,'degrees','hz','db','columns','modulation','symbol_rate') if k in by_key and k not in keys)
        keys=keys[:2]
    if method=='ablation':
        keys=['ablation']
    if method=='surface':
        keys=[k for k in keys if len(by_key[k]['values'])>=3 and by_key[k]['type'] in ('number','integer')]
    axes=[]
    for k in keys or [next(iter(by_key))]:
        row=by_key[k]
        vals=row['values']
        if topic!='current':
            vals={'esn0_db':[2,4,6,8,10,12] if topic!='equalizer' else [10,18,26],
                  'snr_db':[-6,-3,0,6],'hz':[-60,-30,0,30,60],'std':[0,.4,1,3],
                  'columns':[4,8,16,32],'good_to_bad':[.002,.01,.04]}.get(k,vals)
        if k in NOISE:
            levels=st._intent('单因素 '+prompt).get('db_values')
            if levels:
                vals=levels
        axes.append(dict(path=row['path'],values=vals))
    return axes


def _check_axes(raw, rows):
    if not isinstance(raw,list) or not 1<=len(raw)<=6:
        raise ValueError('请选择 1 至 6 个研究因素。')
    axes=[st._axis(a,rows) for a in raw]
    if len({a['path'] for a in axes})!=len(axes) or any(len(a['values'])<2 for a in axes):
        raise ValueError('每个因素只选一次，至少填写两个水平。')
    for a in axes:
        a['values'].sort()
        a['type']=next(r['type'] for r in rows if r['path']==a['path'])
    return axes


def _candidate(doc, prompt, axes, point):
    if len(point)!=len(axes) or any(v not in a['values'] for a,v in zip(axes,point)):
        raise ValueError('测点需要来自当前设计的参数水平。')
    params={a['path']:v for a,v in zip(axes,point)}
    return st._candidate(doc,{'ablate_prompt':prompt},params,None)


def _plan(payload):
    prompt=payload.get('prompt','')
    if not isinstance(prompt,str) or len(prompt)>2000:
        raise ValueError('研究目标限 2000 字。')
    intent=st._intent(prompt)
    topic=payload.get('topic') or next((v for k,v in [('多径均衡','equalizer'),('均衡器','equalizer'),
        ('相位噪声','phase'),('频偏和多径','range'),('多径衰落','range'),('可靠工作','range'),
        ('突发','burst'),('理论基准','theory')] if k in prompt),'current')
    if topic not in TOPICS:
        raise ValueError('请选择当前工程或一个预设课题。')
    method=payload.get('method') or next((v for k,v in [('正交','orthogonal'),('拉丁','lhs'),
        ('随机扰动','random'),('鲁棒','random'),('响应面','surface'),('消融','ablation')] if k in prompt),'grid')
    if method not in METHODS:
        raise ValueError('请选择实验方法。')
    if topic=='current' and len((payload.get('document') or {}).get('program',{}).get('blocks',[]))<=1:
        topic='range'
    doc=_document(payload['document'] if topic=='current' else project(topic))
    options=payload.get('settings',{})
    def integer(key,default,maximum,minimum=1):
        return c.numeric(options.get(key,default),key,minimum,maximum,True)
    cfg=dict(method=method,topic=topic,prompt=prompt,seed=integer('seed',doc['program']['seed'],4294967294,0),
             size=integer('size',24,256),repeats=integer('repeats',intent.get('trials',2),100),
             budget=integer('budget',120,2000),seconds=integer('seconds',60,600),
             verify=integer('verify',6,100,0),extra=integer('extra',12,100,0),
             target=c.numeric(options.get('target',intent.get('limit_ber',.01)),'目标 BER',1e-12,1),
             objective=options.get('objective',intent.get('objective','ber')),
             precision=c.numeric(options.get('precision',.005),'区间半宽',1e-10,1))
    if cfg['objective'] not in st.GOALS:
        raise ValueError('请选择可测量的评价指标。')
    rows=_catalog(doc,method,prompt)
    axes=_check_axes(payload.get('axes') or _suggest(rows,topic,method,prompt),rows)
    if method=='ablation' and axes[0]['path']!='ablation':
        raise ValueError('消融设计的首个因素请选择待移除环节。')
    points=[list(point) for point in _design(axes,method,cfg['size'],cfg['seed'])]
    count=len(points)*cfg['repeats']
    if 'budget' not in options:
        cfg['budget']=min(2000,max(cfg['budget'],count+cfg['verify']+cfg['extra']))
    if count+cfg['verify']>cfg['budget']:
        raise ValueError(f"首轮 {count} 次和复验 {cfg['verify']} 次超出预算，请调整水平、重复次数或运行预算。")
    cfg['extra']=min(cfg['extra'],cfg['budget']-count-cfg['verify'])
    pilot=_candidate(doc,prompt,axes,points[0])
    for point in set(map(tuple,points[1:])):
        _candidate(doc,prompt,axes,point)
    start=perf_counter()
    test=st._aggregate([st._trial(pilot,cfg['seed'],None)])
    if 'ber' not in test or cfg['objective'] not in test:
        raise ValueError('请选有信息位参考的数字收发实验，并使用该链路输出的指标。')
    cfg['axes']=axes
    return dict(document=doc,catalog=rows,settings=cfg,points=points,initial=count,
                forecast=(perf_counter()-start)*(count+cfg['verify']+cfg['extra']),pilot=test)


def _reference(doc, metrics):
    """The analytic comparator is an uncoded AWGN link at the same energy per information bit."""
    kinds=[b['kind'] for b in doc['program']['blocks']]
    mod=next((k[4:] for k in kinds if k.startswith('mod_') and k[4:] in st.NAMES),None)
    allowed={'random_bits','awgn','sink','repeat_encode','repeat_decode','hamming_encode','hamming_decode',
             'conv_encode','conv_decode','conv_soft_decode'}
    if not mod or kinds.count('awgn')!=1 or set(kinds)-allowed-{'mod_'+mod,'demod_'+mod,'soft_'+mod}:
        return {}
    es=doc['program']['blocks'][kinds.index('awgn')]['params']['esn0_db']
    width=next(w for w,k in st.MOD.items() if k==mod)
    if not metrics.get('symbol_count'):
        return {}
    eb=es-10*log10(metrics['bit_count']/metrics['symbol_count'])
    return dict(eb=eb,scheme=mod,coded=any(k.endswith('_encode') for k in kinds),
                theory=theory_ber(mod,eb+10*log10(width)))


def _measure(payload):
    settings=payload['settings']
    doc=_document(payload['document'])
    tasks=payload['tasks']
    if not isinstance(tasks,list) or not 1<=len(tasks)<=10:
        raise ValueError('每批运行 1 至 10 帧。')
    axes=_check_axes(settings['axes'],_catalog(doc,settings['method'],settings['prompt']))
    frames=[]
    for t in tasks:
        seed=c.numeric(t['seed'],'种子',0,4294967294,True)
        cur=_candidate(doc,settings['prompt'],axes,t['point'])
        if payload['op']=='point':
            return st._seeded(cur,seed)
        sample=st._trial(cur,seed,None)
        m=sample['metrics']
        if not m.get('bit_count'):
            raise ValueError('该测点需要已知参考信息位。')
        frames.append(dict(point=t['point'],stage=t['stage'],seed=seed,input_hash=sample['input_hash'],
                           metrics=m,**_reference(cur,m)))
    return frames


def _effects(rows, axes, metric, target):
    # Unbalanced designs use observed marginal means. The response model reports its rank.
    effects=[]
    xy=np.asarray([r['point'] for r in rows],float)
    y=np.asarray([r['metrics'][metric] for r in rows])
    for j,a in enumerate(axes):
        levels=sorted(set(xy[:,j]))
        averages=[float(y[xy[:,j]==x].mean()) for x in levels]
        local=[]
        if a['type'] in ('number','integer'):
            local=[float((v-u)/(b-a0)) for u,v,a0,b in zip(averages,averages[1:],levels,levels[1:])]
        effects.append(dict(index=j,label=a['label'],levels=levels,values=averages,slopes=local,
                            span=max(averages)-min(averages),best=levels[int(np.argmax(averages) if metric=='throughput' else np.argmin(averages))]))
    total=sum(e['span'] for e in effects)
    for effect in effects:
        effect['share']=effect['span']/total if total else 0
    pairs=list(combinations(range(len(axes)),2))
    interactions=[]
    for x,z in pairs:
        means={}
        for i in set(xy[:,x]):
            for j in set(xy[:,z]):
                mask=(xy[:,x]==i)&(xy[:,z]==j)
                if mask.any():
                    means[i,j]=float(y[mask].mean())
        # Difference of slopes between two levels, only on fully observed rectangles.
        contrasts=[]
        for a,b in combinations(sorted(set(xy[:,x])),2):
            common=[v for v in set(xy[:,z]) if (a,v) in means and (b,v) in means]
            if len(common)>1:
                diffs=[means[b,v]-means[a,v] for v in common]
                contrasts.append(max(diffs)-min(diffs))
        interactions.append(dict(x=x,y=z,contrast=max(contrasts,default=None),
                                 cells=[[i,j,v] for (i,j),v in sorted(means.items())]))
    center=(xy.max(axis=0)+xy.min(axis=0))/2
    scale=np.ptp(xy,axis=0)/2
    z=(xy-center)/np.where(scale>0,scale,1)
    features=np.column_stack([np.ones(len(rows)),z,z*z,*[z[:,i]*z[:,j] for i,j in pairs]])
    coef,_,rank,_=np.linalg.lstsq(features,y,rcond=None)
    model=dict(rank=int(rank),terms=len(coef),center=center.tolist(),scale=scale.tolist(),
               coefficients=coef.tolist(),rmse=float(np.sqrt(np.mean((features@coef-y)**2))))
    return sorted(effects,key=lambda e:-e['span']),interactions,model


def _curves(rows, axes, target):
    noise=next((i for i,a in enumerate(axes) if a['path'].split('/')[-1]=='esn0_db'),None)
    if noise is None:
        return []
    groups={}
    for i,r in enumerate(rows):
        if 'eb' in r:
            groups.setdefault(tuple(x for j,x in enumerate(r['point']) if j!=noise),[]).append(i)
    curves=[]
    for label,ids in groups.items():
        ids.sort(key=lambda i:rows[i]['eb'])
        pts=[rows[i] for i in ids]
        scheme=pts[0]['scheme']
        width=next(w for w,k in st.MOD.items() if k==scheme)
        threshold=None
        for p,q in zip(pts,pts[1:]):
            a,b=p['metrics']['ber'],q['metrics']['ber']
            if a>=target>=b and a>b:
                threshold=p['eb']+(q['eb']-p['eb'])*(a-target)/(a-b)
                break
        theory=None
        if theory_ber(scheme,-50)>target:
            theory=brentq(lambda x:theory_ber(scheme,x)-target,-50,60)-10*log10(width)
        tail=[r['metrics']['ber'] for r in pts[-3:]]
        plateau=len(tail)==3 and min(tail)>0 and max(tail)<=1.2*min(tail)
        curves.append(dict(label=label,scheme=scheme,coded=pts[0]['coded'],ids=ids,threshold=threshold,
                           theoretical=theory,plateau=plateau,
                           shift=threshold-theory if threshold is not None and theory is not None else None))
    return curves


def _review(payload):
    frames=payload['frames']
    cfg=payload['settings']
    if not isinstance(frames,list) or not 1<=len(frames)<=2000:
        raise ValueError('请选择一批已完成的测量。')
    target=cfg['target']
    objective=cfg['objective']
    axes=cfg['axes']
    if not 1<=len(axes)<=6:
        raise ValueError('请选择 1 至 6 个研究因素。')
    def combine(group):
        m=st._aggregate(group)
        rate=m['ber']
        lo,hi=m['ber_interval']
        passed=sum(s['metrics']['bit_errors']/s['metrics']['bit_count']<=target for s in group)
        row=dict(point=group[0]['point'],metrics=m,seed=group[0]['seed'],count=len(group),margin=target-hi,
                 status='safe' if hi<=target else 'over' if lo>target else 'edge',
                 probability=passed/len(group),interval=interval(passed,len(group)))
        f=group[0]
        if 'theory' in f:
            ref=f['theory']
            row.update(eb=f['eb'],theory=ref,scheme=f['scheme'],coded=f['coded'],
                       absolute=abs(rate-ref),relative=abs(rate-ref)/ref if ref>1e-300 else None)
        return row
    groups={}
    holdout=[]
    for f in frames:
        if f['stage']=='verify':
            holdout.append(f)
        else:
            groups.setdefault(tuple(f['point']),[]).append(f)
    if not groups or len(groups)>356:
        raise ValueError('请选择一份有效的研究记录。')
    rows=[combine(group) for group in groups.values()]
    index=range(len(rows))
    if objective not in rows[0]['metrics']:
        raise ValueError('该链路没有输出所选评价量。')
    order=sorted(index,key=lambda i:(
        {'safe':0,'edge':1,'over':2}[rows[i]['status']],
        max(0,-rows[i]['margin']),
        rows[i]['metrics'][objective]*(-1 if objective=='throughput' else 1),rows[i]['metrics']['ber'],rows[i]['metrics'].get('evm_percent',0)))
    worst=max(index,key=lambda i:rows[i]['metrics']['ber'])
    effects,interactions,model=_effects(rows,axes,objective,target)
    curves=_curves(rows,axes,target)
    extra=[]
    # Additional trials use fresh seeds for each existing point. Insert missing levels first at steep borders.
    reasons=[]
    for i,r in enumerate(rows):
        lo,hi=r['metrics']['ber_interval']
        if r['status']=='edge' or hi-lo>2*cfg['precision']:
            reasons.append((0 if r['status']=='edge' else 2,-(hi-lo),i,
                            '零误码上界复验' if r['metrics']['ber']==0 else '临界区间复验' if r['status']=='edge' else '缩小区间'))
    candidate_axes=deepcopy(axes)
    # Split a measured crossing while holding every other coordinate fixed.
    if cfg['method']!='ablation':
        borders=[]
        for j,a in enumerate(axes):
            if a['type']!='number' or len(a['values'])>=21:
                continue
            lines={}
            for r in rows:
                p=r['point']
                key=tuple(p[:j]+p[j+1:])
                lines.setdefault(key,[]).append((p[j],r['metrics']['ber'],p))
            for line in lines.values():
                line.sort()
                for (x,u,p),(z,v,_) in zip(line,line[1:]):
                    if min(u,v)<=target<max(u,v):
                        middle=round((x+z)/2,8)
                        if x<middle<z:
                            borders.append((-abs(u-v)/(z-x),j,middle,p))
        for _,j,middle,p in sorted(borders):
            levels=candidate_axes[j]['values']
            if middle not in levels:
                if len(levels)>=21:
                    continue
                levels.append(middle)
                levels.sort()
            extra.append(dict(point=p[:j]+[middle]+p[j+1:],reason='加密达标边界'))
    if cfg['method'] not in ('grid','ablation'):
        for j,a in enumerate(axes):
            for value in a['values']:
                if not any(r['point'][j]==value for r in rows):
                    p=list(rows[order[0]]['point'])
                    p[j]=value
                    extra.append(dict(point=p,reason='补测空白水平'))
    # Evaluate a pair with common seeds when their confidence intervals overlap.
    if len(order)>=2:
        a,b=(rows[k]['metrics']['ber_interval'] for k in order[:2])
        if max(a[0],b[0])<=min(a[1],b[1]):
            for i in order[:2]:
                reasons.append((1,0,i,'相近方案配对'))
    for _,_,i,why in sorted(reasons):
        extra.append(dict(point=rows[i]['point'],reason=why))
    safe=sum(r['status']=='safe' for r in rows)
    best=rows[order[0]]
    rate=best['metrics']['ber']
    summary=(f"完成 {len(frames)} 次测量，共 {len(rows)} 个测点。{safe} 个测点的 BER 95% 区间上界达到目标 {target:g}。"
             f"初筛优选参数 {' / '.join(map(str,best['point']))}，BER {rate:.5g}，最差测点 BER {rows[worst]['metrics']['ber']:.5g}。")
    if effects[0]['span']:
        summary+=f"按实测均值极差，{effects[0]['label']} 对{st.GOALS[objective][0]}的影响最大。"
    if any(c['plateau'] for c in curves):
        summary+='高信噪比段出现误码平台迹象，建议验证相位与同步。'
    verification=combine(holdout) if holdout else None
    if verification:
        summary+=f"独立复验 {len(holdout)} 次，BER {verification['metrics']['ber']:.5g}，95% 上界 {verification['metrics']['ber_interval'][1]:.5g}。"
        summary+=('复验达标。' if verification['status']=='safe' else '复验区间跨越目标，建议追加帧数。' if verification['status']=='edge' else '复验超限，建议提高信噪比并复查失锁记录。')
    return dict(rows=rows,order=order,worst=worst,effects=effects,interactions=interactions,model=model,
                curves=curves,axes=candidate_axes,extra=extra,verification=verification,summary=summary,safe=safe)


def run(payload):
    op=payload.get('op','plan')
    if op=='lessons':
        return [dict(number=i,title=r[0],aim=r[3],steps=r[4],expected=r[5],question=r[6]) for i,r in enumerate(LESSONS,1)]
    if op=='lesson':
        return lesson(c.numeric(payload.get('number'),'实验编号',1,len(LESSONS),True))
    if op=='plan':
        return _plan(payload)
    if op in ('point','measure'):
        return _measure(payload)
    if op=='review':
        return _review(payload)
    raise ValueError('请选择研究计划、测量、测点或分析。')

# The same course cards drive both the application and the downloadable projects.
LESSONS = [
    ('一个误码的完整旅程','depth','map','沿第 5 位观察编码、映射与判决。','点第 5 位并查看判决采样，再逐级回放。','第 2 码字第 3 位，第 5 个 QPSK 符号。','同一符号上的另一位是否也出错？'),
    ('Hamming 纠错与误纠正','depth','coding','定位综合征导致的误纠正。','定位第 18 位，对照原码字、判决和纠正结果。','恢复 32 位，新增 8 个错误，剩余 29 位。','两个码位同时错误时，综合征怎样改变？'),
    ('交织抗突发误码','depth','burst','跟随突发错误经过交织矩阵。','选择误码密集区，执行交织对照，再改变列数。','种子 42 时解调有 5 个错位，最终恢复整帧。','相邻信道错误在解交织后相距多远？'),
    ('硬判决与软判决','depth','decode','观察 Viterbi 路径竞争。','选择错误位，逐步观察 LLR、路径度量与幸存路径。','软译码样例 512 位中出现 14 个错误。','哪些低置信度符号影响最终路径？'),
    ('LDPC 迭代译码观察','depth','decode','从置信度理解译码收敛。','定位第 4 位，比较各轮置信度和校验结果。','解调错 51 个编码位，译码后 3 个信息位出错。','增加迭代次数如何影响收敛？'),
    ('QPSK 可靠工作区域','research','range','在频偏和双径环境下寻找性能边界。','预览全因子计划，测量并切换固定的抽头间隔。','首轮 40 组参数，按 95% 区间标记达标区。','哪一个因素决定了临界区域？'),
    ('多径环境下的均衡器比较','research','equalizer','比较 LMS、NLMS、RLS 与 DFE。','执行同种子对照，比较排名和算法与反馈交互。','三种算法与两种反馈状态在三个信噪比下交叉测量。','最差工况下哪套接收机表现稳定？'),
    ('载波同步与相位噪声','research','phase','研究振荡器扰动对接收的影响。','测量后载入最差工况，接入相位噪声与同步分析仪。','相位增量标准差设为 0、0.4、1、3 度。','失锁前相位曲线如何变化？'),
    ('信道探测与多径测量','instrument','sounder','用已知激励测量传输响应。','A 接多径输出，B 接发送参考，查看信道探测仪和网络分析仪。','两径间隔 1 点，复抽头为 1 和 0.35+0.1j。','如何从功率时延谱估计路径间隔？'),
    ('未知数字信号识别','capture','qam16','用采样数据验证调制候选。','比较星座拟合与候选排名，切换多种制式后复测。','参考为 16QAM，符号速率 2000 Baud。','噪声增强时两个候选的分差怎样变化？'),
    ('未知 I/Q 信号自主接收','capture','qpsk','估计频偏并比较多套接收机。','完成同步和判决，应用推荐方案到 Scratch 再运行。','参考为 QPSK，载波频偏 31.25 Hz。','增加均衡器后残余频偏和 EVM 怎样变化？'),
    ('智能通信系统综合设计','research','theory','研究理论偏差并选择接收参数。','完成测量后查看理论偏差，独立复验并保存研究图，选多份观测编排报告。','六个 Es/N₀ 水平，QPSK 的 Eb/N₀ 比 Es/N₀ 低约 3.01 dB。','增加信息位数将怎样影响零误码上界？')
]


def lesson(number):
    title,module,mode,aim,steps,expected,question=LESSONS[number-1]
    card=dict(number=number,title=title,module=module,mode=mode,aim=aim,steps=steps,
              expected=expected,question=question)
    if module=='capture':
        from src.communication_capture import run as receive
        doc=dict(document_schema=2,program=receive({'demo':mode})['program'])
    elif number in (1,2):
        p=c.preset(['random_bits','hamming_encode','mod_qpsk','awgn','demod_qpsk','hamming_decode','sink'],
                   {0:{'count':512},3:{'esn0_db':2}})
        doc=dict(document_schema=2,program=p)
    elif number in (4,5):
        p=deepcopy(c.PRESETS['ldpc' if number==5 else 'soft_viterbi']['program'])
        next(b for b in p['blocks'] if b['kind']=='awgn')['params']['esn0_db']=1
        doc=dict(document_schema=2,program=p)
    else:
        doc=project({3:'burst',9:'equalizer'}.get(number,mode))
    doc['program']['seed']=42
    doc['name']=title
    return dict(**card,document=_document(doc))
