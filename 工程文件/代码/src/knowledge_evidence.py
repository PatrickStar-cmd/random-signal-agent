"""Evidence from observed metrics. Pair only independent, aligned trials, never row positions."""
from base64 import b64decode, b64encode
from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv
from functools import lru_cache
from hashlib import sha256
from io import BytesIO, StringIO
import json
from math import isfinite, sqrt
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.special import stdtr

from src.communication_conclusions import LABELS, render
from src.communication_notebook import _text
from src.communication_sweep import interval
from src.limits import LIMITS
from src.workbench import VERSION


LABEL = dict(LABELS, accuracy='识别准确率', ser='SER', mean_abs='均值绝对值', variance_error='方差误差',
             spectrum_error='频谱误差', snr_db='SNR (dB)', code_rate='码率', sample_rate='采样率 (Hz)',
             symbol_rate='码元率 (Bd)', domain='数据来源', source_kind='信源', scheme='调制', channel='信道',
             ebn0_db='Eb/N₀ (dB)', esn0_db='Es/N₀ (dB)', denominator='统计分母', version='版本')
NOISE = ('ebn0_db', 'esn0_db', 'snr_db')
DENSITY = {'ber': ('bit_errors', 'bit_count'), 'fer': ('frame_errors', 'frame_count'),
           'ser': ('symbol_errors', 'symbol_count'), 'coded_ber': ('coded_bit_errors', 'coded_bit_count')}
STAGES = {'design':'实验', 'verify':'独立复验'}
FORMATS = {'zip', 'pdf', 'docx', 'html', 'md'}
SCHEMA = 'diting-research-1'


def _num(v):
    return type(v) in (int, float) and isfinite(v)


def _fmt(v):
    return f'{v:.5g}' if _num(v) else '—'


def _metrics(m):
    out = {k:v for k,v in m.items() if _num(v)}
    for k,(errors,count) in DENSITY.items():
        if out.get(count,0) > 0 and errors in out:
            out.setdefault(k, out[errors]/out[count])
    return out


def _conditions(record):
    program = (record.get('document') or {}).get('program', {})
    meta = {k:program[k] for k in ('sample_rate','symbol_rate') if k in program}
    for b in program.get('blocks',[]):
        kind = b['kind']
        if kind in ('random_bits','pn_bits','bit_pattern','text'):
            meta['source_kind'] = kind
        if kind.startswith('mod_'):
            meta['scheme'] = kind[4:]
        for k in NOISE:
            if k in b.get('params',{}):
                meta['channel'] = kind
                meta[k] = b['params'][k]
    m = record.get('metrics',{})
    if m.get('coded_bit_count') and m.get('bit_count'):
        meta['code_rate'] = round(m['bit_count']/m['coded_bit_count'],8)
    if record.get('version'):
        meta['version'] = record['version']
    meta.update(record.get('conditions',{}))
    # A saved project is only a snapshot of one setting in a scan.
    for key in NOISE:
        values={p['metrics'][key] for p in record.get('points',[]) if key in p.get('metrics',{})}
        symbol=key.removesuffix('_db')
        values.update(p['level'] for p in record.get('points',[]) if _num(p.get('level')) and
                      symbol in p.get('axis','').lower().replace('/','').replace('₀','0'))
        if values:
            meta[key]=next(iter(values)) if len(values)==1 else '逐测点'
    if len({p.get('group') for p in record.get('points',[])})>1:
        for key in ('scheme','code_rate'):
            if key in meta:
                meta[key]='见各方案'
    return {k:v for k,v in meta.items() if k in LABEL and isinstance(v, (str,float,int))}


def _points(r):
    """Restore both historical A/B notebook records and multi-round topic runs."""
    d = r.get('details',{})
    result = d.get('result',{})
    subtype=r.get('subtype') or r.get('kind')
    if subtype=='analysis' and result.get('mode')=='paired':
        for f in result['frames']:
            for j,k in enumerate(('a','b')):
                yield dict(group='方案 '+k.upper(), metrics={result['metric']:f[k]}, seed=f['seed'],
                           input_hash=f['input_hashes'][j] if f['same_input'] else '')
        return
    if subtype=='analysis' and result.get('mode')=='adaptive':
        for i,grid in enumerate(result['grids']):
            data=grid['points']
            if i==result.get('selected') and result.get('verification'):
                data=[*data,dict(result['verification'],stage='verify')]
            for p in data:
                yield dict(p,group=grid['label'],axis='Eb/N₀ (dB)' if result['scale']=='eb' else 'Es/N₀ (dB)',level=p['db'])
        return
    if subtype=='research' and d.get('record',{}).get('frames'):
        record=d['record']
        for frame in record['frames']:
            axis=record['settings']['axes'][0]
            x,*others=frame['point']
            yield dict(frame, group=' '.join(map(str,others)) or r['title'],level=x,
                       axis=axis.get('label') or axis['path'])
        return
    if r.get('points'):
        yield from r['points']
        return
    yield dict(seed=r.get('seed'),input_hash=r.get('conditions',{}).get('input_hash') or d.get('input_hash'),
               metrics=r.get('metrics',{}))


def _bootstrap(values):
    # The seed is fixed only for the bootstrap; all resampling units are whole trials.
    x = np.array(values,float)
    rng = np.random.default_rng(650)
    chunk = max(1, 250000 // len(values))
    means = [rng.choice(x,(min(chunk,2000-i),len(x))).mean(axis=1) for i in range(0,2000,chunk)]
    return np.percentile(np.concatenate(means),[2.5,97.5]).tolist()


def _pair_stats(a,b):
    def independent(data):
        counts=Counter(p['seed'] for p in data)
        return {p['seed']:p for p in data if p['input_hash'] and p['seed'] is not None and counts[p['seed']]==1}
    left,right=independent(a),independent(b)
    seeds=[s for s in left if s in right and left[s]['input_hash']==right[s]['input_hash']]
    if len(seeds)<2:
        return None
    diff=[right[s]['value']-left[s]['value'] for s in seeds]
    avg,sd=float(np.mean(diff)),float(np.std(diff,ddof=1))
    dz,prob=None,None
    if sd>1e-13*max(map(abs,diff)):
        dz=avg/sd
        prob=float(2*stdtr(len(diff)-1,-abs(dz)*sqrt(len(diff))))
    elif avg==0:
        prob=1.
    return dict(n=len(seeds),seeds=seeds,differences=diff,delta=avg,ci=_bootstrap(diff),dz=dz,p=prob)


def _stats(data,metric):
    values=[p['value'] for p in data]
    x=data[0]
    row={k:x[k] for k in ('id','ref','group','level','axis','stage')}
    keys=set.intersection(*(set(p['metrics']) for p in data))
    row.update(n=len(values),value=float(np.mean(values)),
               metrics={k:float(np.mean([p['metrics'][k] for p in data])) for k in sorted(keys)})
    ids=[p['seed'] for p in data]
    if len(ids)>1 and None not in ids and len(set(ids))==len(ids):
        row.update(ci=_bootstrap(values),method='Bootstrap')
    elif len(ids)==1 and metric in DENSITY:
        errors,count=DENSITY[metric]
        m=x['metrics']
        if m.get(count,0)>0 and 0<=m.get(errors,-1)<=m[count] and abs(m[errors]/m[count]-x['value'])<1e-8:
            row.update(ci=interval(m[errors],m[count]),method='Wilson')
    row['tag']=f"[{x['ref']}] {x['group']}"+(f"  {_fmt(x['level'])}" if x['level'] is not None else '')
    if x['stage']=='verify':
        row['tag']+=' 复验'
    return row


def _checks(records,metric):
    rows=[_conditions(r) for r in records]
    if metric in DENSITY:
        for row in rows:
            if 'denominator' not in row or row['denominator']=='信息位':
                row['denominator']=dict(ber='信息位',coded_ber='编码位',fer='帧',ser='符号')[metric]
    messages=[]
    for i,row in enumerate(rows[1:],2):
        diffs=[f"{LABEL[k]} {rows[0].get(k,'待核对')} / {row.get(k,'待核对')}"
               for k in LABEL if rows[0].get(k)!=row.get(k)]
        if diffs:
            messages.append(f'[1] 与 [{i}]  '+ '，'.join(diffs))
    return rows,messages


def _compatible(a,b):
    # Within the same research plan, the independent variable is encoded by the group.
    # Across sources reserve tests for matched measurement definitions and controls.
    keys=('domain','version','denominator','sample_rate','symbol_rate','source_kind','channel')
    if any(a.get(k)!=b.get(k) for k in keys):
        return False
    if 'ebn0_db' in a or 'ebn0_db' in b:
        return a.get('ebn0_db')==b.get('ebn0_db')
    return all(a.get(k)==b.get(k) for k in ('code_rate','esn0_db','snr_db'))


def _compare(groups,rows,conditions):
    pairs=[]
    baselines={}
    studies=defaultdict(dict)
    for i,r in enumerate(rows):
        key=(r['axis'],r['level'],r['stage'])
        baselines.setdefault(key,r['ref'])
        studies[r['ref'],key][r['group']]=i
    trends={}
    warned=set()
    conflicts=[]

    def compare(j,i):
        a,b=rows[j],rows[i]
        pair=_pair_stats(groups[j],groups[i])
        if pair is None:
            return
        pair.update(a=j,b=i)
        pairs.append(pair)
        if pair['delta']:
            key=(a['group'],b['group'],a['axis'])
            if a['id']!=b['id']:
                key+=a['id'],b['id']
            direction=pair['delta']>0
            if key not in warned and key in trends and trends[key][0]!=direction:
                prev=trends[key][1]
                reason=('核对独立复验与探索阶段的种子。' if prev['stage']!=b['stage'] else
                        f"检查 {b['axis'] or '测量条件'} 改变时两条曲线的交点。" if prev['level']!=b['level']
                        else '对照两份记录的工程参数和独立重复次数。')
                conflicts.append(f"{prev['tag']} 与 {b['tag']} 相对 {a['group']} 的均值差方向相反。"+reason)
                warned.add(key)
            trends[key]=(direction,b)

    for (ref,key),group in studies.items():
        # Compare each study against its own control. Across studies match named
        # schemes; two single-arm experiments may have different names.
        control=next(iter(group.values()))
        for i in list(group.values())[1:]:
            compare(control,i)
        first=baselines[key]
        if ref==first or not _compatible(conditions[first-1],conditions[ref-1]):
            continue
        base=studies[first,key]
        if len(base)==len(group)==1:
            compare(next(iter(base.values())),control)
        else:
            for name,i in group.items():
                if name in base:
                    compare(base[name],i)
    return pairs,conflicts


def analyze(records, settings=None):
    settings=settings or {}
    samples=[]
    refs=[]
    for ref,r in enumerate(records,1):
        refs.append({k:r.get(k,'') for k in ('id','title','created','kind','source','version','refs','seed')})
        for p in _points(r):
            metrics=_metrics(p.get('metrics',{}))
            if not metrics:
                continue
            samples.append(dict(id=r['id'],ref=ref,group=str(p.get('group') or p.get('label') or r['title']),
                    axis=str(p.get('axis','')),level=p.get('level') if _num(p.get('level')) else None,
                    stage='verify' if p.get('stage')=='verify' else 'design',input_hash=p.get('input_hash'),
                    seed=p.get('seed'),metrics=metrics))
    keys={k for p in samples for k in p['metrics']}
    names=list(dict.fromkeys(['ber','evm_percent','fer','accuracy','mean_abs','variance_error','spectrum_error',
                              'throughput','rmse',*sorted(keys)]))
    available={k:LABEL.get(k,k) for k in names if k in keys}
    preferred={r['details']['state']['metric'] for r in records if r.get('kind')=='research'
               and r.get('details',{}).get('state',{}).get('metric') in available}
    default=preferred.pop() if len(preferred)==1 else next(iter(available),'')
    metric=settings.get('metric') or default
    if metric and metric not in available:
        raise ValueError('请选择数据中已有的指标。')
    conditions,messages=_checks(records,metric)
    samples=[p for p in samples if metric in p['metrics']]
    groups=defaultdict(list)
    for p in samples:
        p['value']=p['metrics'][metric]
        key=tuple(p[k] for k in ('ref','group','axis','level','stage'))
        groups[key].append(p)
    groups=list(groups.values())
    rows=[_stats(data,metric) for data in groups]
    pairs,conflicts=_compare(groups,rows,conditions)
    matrix=[dict(ref=i+1,conditions=row) for i,row in enumerate(conditions)]
    summary=f"{len(records)} 份来源，{len(samples)} 次观测，{len(rows)} 组测量，{len(pairs)} 组配对比较。"
    # The short conclusion foregrounds the independent confirmation round.
    for pair in sorted(pairs,key=lambda p:rows[p['b']]['stage']!='verify')[:3]:
        a,b=rows[pair['a']],rows[pair['b']]
        lo,hi=pair['ci']
        test=f"，双侧 p={_fmt(pair['p'])}" if pair['p'] is not None else ''
        summary+=(f" {b['axis']}  {b['tag']} 减 {a['tag']} 的 {available[metric]} 均值差 {_fmt(pair['delta'])}，"
                  f"95% Bootstrap 区间 [{_fmt(lo)}, {_fmt(hi)}]，{pair['n']} 对{test}。")
    if not pairs and rows:
        summary+=f" {rows[0]['tag']} 的 {available[metric]} 为 {_fmt(rows[0]['value'])}。"
        summary+=' 配对分析需要相同测点、至少两组独立种子和一致的输入标识。'
    method=('按观测等权统计均值，初筛与复验分组。相同参数和阶段内以首个方案为基准，'
            '多方案实验之间按同名方案与首份记录对照。'
            '取共同种子且输入标识匹配的观测，以后者减前者。'
            '双侧配对 t 检验和 Cohen dz 使用差值样本标准差，恒定差值展示原始差。'
            'Bootstrap 以整组试验为单位重抽 2000 次，取 2.5% 和 97.5% 分位点。'
            '单次误码比例采用 Wilson 区间。多测点 p 值供逐点探索。')
    result=dict(summary=summary,refs=refs,conditions=matrix,checks=messages,conflicts=conflicts,
                available=available,metric=metric,rows=rows,pairs=pairs,method=method)
    if settings.get('charts',True):
        result['charts']=_charts(result,groups) if records else []
    return result

INK,STEEL,RULE = '#154057','#477181','#c6ddda'
PALETTE=('#087978','#2661aa','#b35538','#7654a4','#917017','#266344')


@lru_cache(maxsize=8)
def _font(size):
    return ImageFont.truetype(str(Path(__file__).resolve().parents[1]/'assets/fonts/NotoSansSC-Regular.ttf'),size)


class Figure:
    """Render one copy of every plot for browser, PDF, Word and ZIP."""
    def __init__(self,title,axis=''):
        self.image=Image.new('RGB',(1040,540),'#fffef7')
        self.d=ImageDraw.Draw(self.image)
        self.label(28,30,title,25)
        self.label(1014,30,axis,18,'rm',STEEL)

    def label(self,x,y,s,size=17,anchor='lm',color=INK,width=None):
        value=str(s)
        if width:
            # Retain both the reference number and the parameter value at the end.
            n=min(len(value),2*width//size+4)
            if len(value)>n:
                value=s[:n-n//2]+'…'+s[-(n//2):]
            while n>2 and self.d.textlength(value,font=_font(size))>width:
                n-=1
                value=s[:n-n//2]+'…'+s[-(n//2):]
        self.d.text((x,y),value,font=_font(size),anchor=anchor,fill=color)

    def dot(self,x,y,c):
        self.d.ellipse((x-5,y-5,x+5,y+5),fill=c)

    def axes(self,xs,ys,legend=''):
        def scale(values,first,last):
            lo,hi=min(values),max(values)
            if hi==lo:
                margin=max(1e-6,abs(lo)*.1)
                lo,hi=lo-margin,hi+margin
            return lambda v:first+(v-lo)*(last-first)/(hi-lo),np.linspace(lo,hi,5)
        x,xt=scale(xs,120,980)
        y,yt=scale(ys,454,112)
        for n in yt:
            self.d.line((110,y(n),991,y(n)),RULE,2)
            self.label(104,y(n),_fmt(float(n)),17,'rm')
        for n in xt:
            self.label(x(n),482,_fmt(float(n)),17,'mm')
        self.label(120,78,legend,16,'lm',STEEL)
        return x,y

    def as_url(self):
        out=BytesIO()
        self.image.save(out,format='PNG')
        return 'data:image/png;base64,'+b64encode(out.getvalue()).decode()


def _short(text,n):
    return text if len(text)<=n else text[:n-1]+'…'


def _charts(result,groups):
    rows,pairs=result['rows'],result['pairs']
    metric=result['metric']
    name=result['available'].get(metric,'')
    charts=[]
    def add(key,title,note,fig=None):
        charts.append(dict(id=key,title=title,note=note,image=fig.as_url() if fig else ''))

    # 1  Numeric matrix. Colour is local to a metric, never across units.
    if rows:
        fig=Figure('多算法性能矩阵','浅色到深色表示各列数值增大')
        cols=list(dict.fromkeys([metric,'ber','evm_percent','throughput','latency_ms','resources',*result['available']]))
        cols=[k for k in cols if any(k in r['metrics'] for r in rows)][:6]
        for j,col in enumerate(cols):
            x=300+714*j/len(cols)
            values=[r['metrics'][col] for r in rows if col in r['metrics']]
            lo,hi=min(values),max(values)
            fig.label(x,82,_short(LABEL.get(col,col),11),15)
            for i,r in enumerate(rows[:12]):
                y=116+34*i
                if j==0:
                    fig.label(18,y,r['tag'],16,width=268)
                value=r['metrics'].get(col)
                if value is not None:
                    f=(value-lo)/(hi-lo) if hi>lo else .5
                    fig.d.rectangle((x-5,y-15,x+714/len(cols)-8,y+15),fill=(234-int(123*f),247-int(38*f),245-int(42*f)))
                fig.label(x,y,_fmt(value),16)
        add('matrix','多算法性能矩阵','前 12 组均值，完整参数和测量见下表。',fig)
    else:
        add('matrix','多算法性能矩阵','选择含数值指标的实验记录。')

    buckets=defaultdict(list)
    for i,row in enumerate(rows):
        if row['level'] is not None:
            buckets[(row['axis'],row['stage'])].append(i)
    indices=max(buckets.values(),key=len,default=[])
    labels=defaultdict(list)
    for i in indices:
        row=rows[i]
        labels[f"[{row['ref']}] {row['group']}"].append(row)
    levels=sorted({rows[i]['level'] for i in indices})
    fig=None
    if len(levels)>1:
        # 2  Missing cells remain blank.
        axis=rows[indices[0]]['axis']+'  '+STAGES[rows[indices[0]]['stage']]
        fig=Figure('参数敏感度热力图',axis+'  '+name)
        vals=[rows[i]['value'] for i in indices]
        lo,hi=min(vals),max(vals)
        visible=levels[:10]
        width=770/len(visible)
        for j,x in enumerate(visible):
            fig.label(236+(j+.5)*width,92,_fmt(x),16,'mm')
        for i,(title,data) in enumerate(list(labels.items())[:8]):
            y=138+i*46
            fig.label(18,y,title,width=207)
            for r in data:
                if r['level'] not in visible:
                    continue
                x=236+visible.index(r['level'])*width
                f=(r['value']-lo)/(hi-lo) if hi>lo else .5
                fig.d.rectangle((x+1,y-19,x+width-1,y+19),fill=(166+int(f*86),233-int(f*71),234-int(f*100)))
                fig.label(x+width/2,y,f"{r['value']:.3g}",15,'mm')
        fig.label(236,507,'小值为青色，大值为珊瑚色。空格为待测条件。',16)
    add('heat','参数敏感度热力图','同一参数的前 10 档、前 8 种方案。' if fig else '需要同一变量至少两个测点。',fig)

    # 3  Curves with confidence bands.
    bands=[(k,sorted([r for r in data if 'ci' in r],key=lambda r:r['level'])) for k,data in labels.items()]
    bands=[(k,d) for k,d in bands if len(d)>=2][:6]
    fig=None
    if bands:
        fig=Figure('95% 置信区间带',axis+'  '+name)
        x,y=fig.axes([r['level'] for k,d in bands for r in d],
                     [n for k,d in bands for r in d for n in r['ci']+[r['value']]])
        for i,(title,data) in enumerate(bands):
            c=PALETTE[i]
            fig.label(110+i*150,77,title,15,'lm',c,width=146)
            poly=[(x(r['level']),y(r['ci'][0])) for r in data]+[(x(r['level']),y(r['ci'][1])) for r in reversed(data)]
            ImageDraw.Draw(fig.image,'RGBA').polygon(poly,c+'33')
            line=[(x(r['level']),y(r['value'])) for r in data]
            fig.d.line(line,c,3)
            for a,b in line:
                fig.dot(a,b,c)
    add('band','置信区间带状图','各测点的区间方法见表格。' if fig else '需要至少两个具有区间估计的参数测点。',fig)

    # 4 and 5  Paired differences, one effect per control setting.
    fig=hist=None
    if pairs:
        fig=Figure('配对差森林图',name+'  后者减前者')
        displayed=pairs[:10]
        lo=min(0,min(min(p['ci'][0],p['delta']) for p in displayed))
        hi=max(0,max(max(p['ci'][1],p['delta']) for p in displayed))
        if lo==hi:
            lo,hi=-1,1
        x=lambda v:420+535*(v-lo)/(hi-lo)
        fig.d.line((x(0),76,x(0),462),STEEL,2)
        for i,p in enumerate(displayed):
            y=96+37*i
            a,b=rows[p['a']],rows[p['b']]
            fig.label(18,y,f"{b['tag']} − {a['tag']}",15,width=388)
            c=PALETTE[i%6]
            fig.d.line((x(p['ci'][0]),y,x(p['ci'][1]),y),c,4)
            fig.dot(x(p['delta']),y,c)
        for j in range(5):
            v=lo+(hi-lo)*j/4
            fig.label(x(v),490,_fmt(v),16,'mm')
        p=pairs[0]
        hist=Figure('实验差异分布',name+'  后者减前者')
        counts,edges=np.histogram(p['differences'],bins=min(20,int(sqrt(p['n']))+1))
        x,y=hist.axes(list(edges),[0,int(max(counts))],_short(rows[p['b']]['tag']+' − '+rows[p['a']]['tag']+'  纵轴为频数',68))
        for i,n in enumerate(counts):
            hist.d.rectangle((x(edges[i])+1,y(n),x(edges[i+1])-1,y(0)),PALETTE[0])
    need='需要至少两组独立配对测量。'
    add('forest','森林图','前 10 组原始效应量和 95% Bootstrap 区间。' if fig else need,fig)
    add('histogram','实验差异分布图','首组配对的逐种子差值。' if hist else need,hist)

    paths=[]
    for r,g in zip(rows,groups):
        if len(g)>1 and _num(g[0].get('seed')):
            if paths and (r['axis'],r['level'],r['stage'])!=paths[0][0]:
                continue
            line=(np.cumsum([p['value'] for p in g])/np.arange(1,len(g)+1)).tolist()
            paths.append(((r['axis'],r['level'],r['stage']),r['tag'],line))
            if len(paths)==6:
                break
    fig=None
    if paths:
        fig=Figure('重复实验收敛轨迹',name+'  横轴为累计次数')
        x,y=fig.axes([1,max(len(s) for _,_,s in paths)],[v for _,_,s in paths for v in s])
        for i,(_,title,line) in enumerate(paths):
            fig.label(110+i*150,77,title,15,'lm',PALETTE[i],width=146)
            fig.d.line([(x(j+1),y(v)) for j,v in enumerate(line)],PALETTE[i],3)
    add('convergence','收敛轨迹叠加图','同一测点按记录顺序累积指标均值。' if fig else '需要同一条件下的重复测量。',fig)

    fig=None
    for col in ('resources','latency_ms','seconds'):
        points=[r for r in rows if col in r['metrics'] and col!=metric]
        if points:
            fig=Figure('性能与复杂度散点图',name+' 对 '+LABEL.get(col,'运行时长 (s)'))
            x,y=fig.axes([r['metrics'][col] for r in points],[r['value'] for r in points])
            seen=[]
            for r in points:
                if r['group'] not in seen:
                    seen.append(r['group'])
                i=seen.index(r['group'])
                fig.dot(x(r['metrics'][col]),y(r['value']),PALETTE[i%6])
            for j,s in enumerate(seen[:6]):
                fig.label(110+j*150,77,s,15,'lm',PALETTE[j],width=146)
            break
    add('cost','性能与复杂度散点图','输出数组大小、时延或运行时长作为开销指标。' if fig else '需要资源或时延测量。',fig)

    fig=Figure('研究演进时间线','按创建时间排列')
    for i,r in enumerate(sorted(enumerate(result['refs'],1),key=lambda pair:str(pair[1]['created']))[-10:]):
        ref,rec=r
        y=92+i*42
        fig.d.line((260,y-20,260,y+20),RULE,3)
        fig.label(24,y,str(rec['created'])[:19].replace('T',' '),17,'lm',STEEL)
        fig.dot(260,y,PALETTE[i%6])
        fig.label(284,y,f"[{ref}]  {rec['title']}",width=729)
    add('timeline','研究演进时间线','最近 10 条来源，编号对应引用清单。',fig)
    return charts

def _location(r):
    d=r.get('details',{})
    locations=d.get('locations',[])
    if len(locations)==1:
        return locations[0]['label']
    if locations:
        selected=[p['label'] for p in locations if p.get('note')]
        return '、'.join(selected[:20]) if selected else f"{locations[0]['label']} 至 {locations[-1]['label']}"
    return '，'.join(f"{label} {d[key]}" for key,label in (('bit','位'),('frame','帧'),('index','测点索引'))
                     if _num(d.get(key)))


def _report(records,project,settings,result):
    title=_text(settings.get('title',''),100) or (project.get('title') or '实验研究报告')[:100]
    observations=[]
    for row in result['rows']:
        ci=row.get('ci')
        line=f"{row['tag']} {row['axis']}  n={row['n']}  {result['available'][result['metric']]} {_fmt(row['value'])}"
        if ci:
            line+=f"  {row['method']} 95% [{_fmt(ci[0])}, {_fmt(ci[1])}]"
        observations.append(line)
    tests=[]
    for pair in result['pairs']:
        a,b=[result['rows'][pair[k]]['tag'] for k in ('a','b')]
        tests.append(f"{b} 减 {a}  n={pair['n']}  均值差 {_fmt(pair['delta'])}  95% 区间 "
                     f"[{_fmt(pair['ci'][0])}, {_fmt(pair['ci'][1])}]  p={_fmt(pair['p'])}  dz={_fmt(pair['dz'])}")
    refs=[]
    conditions=[]
    procedure=[]
    for i,r in enumerate(records,1):
        ref=f"[{i}] {r['title']}  {_location(r)}  {r.get('created','')[:19]}  {r.get('source','')}  编号 {r['id']}"
        refs.append(ref)
        fields=result['conditions'][i-1]['conditions']
        if fields:
            conditions.append(f"[{i}]  "+'，'.join(f"{LABEL[k]} {v}" for k,v in fields.items()))
        body='  '.join(filter(None,[r.get('summary'),r.get('note')]))
        if body:
            procedure.append(f"[{i}] {body}")
        for loc in r.get('details',{}).get('locations',[]):
            if loc.get('note'):
                procedure.append(f"[{i}] {loc['label']}  批注  {loc['note']}")
    conclusion='\n'.join(f"[{i}] {r.get('summary','')}" for i,r in enumerate(records,1) if r.get('kind')=='conclusion')
    chapters=[
        ('实验目的',settings.get('goal') or project.get('goal') or '对照所选实验，核实观测条件、数据来源与复验结果。'),
        ('实验原理',result['method']),
        ('实验系统','证据来源与引用编号\n'+'\n'.join(refs)),
        ('参数设置','\n'.join(conditions)),
        ('实验过程','\n'.join(procedure)),
        ('实验结果',result['summary']+'\n'+'\n'.join(observations)),
        ('误差分析','\n'.join(result['checks']+result['conflicts']+tests)),
        ('实验结论',settings.get('conclusion') or conclusion or result['summary'])]
    sections=[]
    for key,body in chapters:
        if body.strip():
            if len(body)>12000:
                body=body[:11960]+'\n完整记录见研究成果包中的数据表。'
            sections.append(dict(title=key,text=body))
    now=datetime.now(timezone.utc).isoformat()
    figures=[dict(title=g['title'],category='研究证据',created=now,version=VERSION,seed=None,
                  image=g['image'],marked='',note=g['note']) for g in result['charts'] if g['image']]
    return figures,dict(title=title,author=settings.get('author',''),sections=sections)


def _json(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()


def _csv(records):
    samples=[(i,p) for i,r in enumerate(records,1) for p in _points(r)]
    cols=sorted({k for _,p in samples for k in _metrics(p.get('metrics',{}))})
    fields=['group','axis','level','stage','round','seed','input_hash']
    out=StringIO()
    writer=csv.writer(out)
    def value(x):
        if isinstance(x,str) and x.lstrip().startswith(('=','-','+','@')):
            return "'"+x
        return x
    writer.writerow(['ref',*fields,*map(value,cols)])
    for i,p in samples:
        m=_metrics(p.get('metrics',{}))
        writer.writerow([i,*[value(p.get(k)) for k in fields],*[m.get(k) for k in cols]])
    return out.getvalue().encode('utf-8-sig')


def export(records,project,settings,fmt):
    if fmt not in FORMATS:
        raise ValueError('请选择研究报告或 ZIP 成果包。')
    project=project or {}
    result=analyze(records,dict(settings,charts=True))
    figures,report=_report(records,project,settings,result)
    if fmt!='zip':
        return render(figures,dict(report,format=fmt))
    archive=BytesIO()
    raw=_json(dict(project=project,records=records))
    manifest=dict(schema=SCHEMA,version=VERSION,metric=result['metric'],count=len(records),
                  records_sha256=sha256(raw).hexdigest(),settings=settings)
    references=[]
    seeds=[]
    with ZipFile(archive,'w',ZIP_DEFLATED) as z:
        z.writestr('README.md',f"# {report['title']}\n\n在谛听知识库导入此 ZIP，在课题内打开记录恢复工程或专题。"
                   "\n\ndata/measurements.csv 的 ref 对应报告中的来源编号。参数与种子见 reproduction 目录。"
                   "\n\n同一安装版本下按原测点、方案、阶段和种子复跑，对照信息位误码与校验结果。\n")
        z.writestr('data/records.json',raw)
        z.writestr('data/measurements.csv',_csv(records))
        z.writestr('data/statistics.json',_json({k:v for k,v in result.items() if k!='charts'}))
        for i,r in enumerate(records,1):
            if r.get('document'):
                z.writestr(f'projects/{i:03d}.json',_json(r['document']))
            seeds.append(dict(ref=i,seed=r.get('seed'),points=[p.get('seeds',p.get('seed')) for p in _points(r)]))
            title=re.sub(r'[{}\\\n]',' ',r['title'])
            references.append(f'@misc{{diting{i}, title={{{title}}}, note={{Diting [{i}]}}}}')
        z.writestr('references/references.bib','\n'.join(references))
        z.writestr('reproduction/parameters.json',_json(result['conditions']))
        z.writestr('reproduction/seeds.json',_json(seeds))
        z.writestr('reproduction/manifest.json',_json(manifest))
        for chart in result['charts']:
            if chart['image']:
                z.writestr('figures/'+chart['id']+'.png',b64decode(chart['image'].split(',',1)[1]))
        for ext in ('pdf','docx'):
            z.writestr('report.'+ext,render(figures,dict(report,format=ext))[0])
        if sum(f.file_size for f in z.infolist())>LIMITS['experiment_package_bytes']:
            raise ValueError('请分批导出，成果包展开后最多 64 MiB。')
    return archive.getvalue(),'application/zip'


def unpack(data):
    limit=LIMITS['experiment_package_bytes']
    if len(data)>limit:
        raise ValueError('请选择 64 MiB 以内的成果包。')
    try:
        with ZipFile(BytesIO(data)) as z:
            if sum(f.file_size for f in z.infolist())>limit or len(z.namelist())!=len(set(z.namelist())):
                raise ValueError('请检查成果包的空间占用与文件名。')
            manifest=json.loads(z.read('reproduction/manifest.json'))
            raw=z.read('data/records.json')
    except (BadZipFile,KeyError,RuntimeError) as e:
        raise ValueError('请选择谛听研究成果 ZIP。') from e
    if not isinstance(manifest,dict) or manifest.get('schema')!=SCHEMA or manifest.get('records_sha256')!=sha256(raw).hexdigest():
        raise ValueError('成果包版本或记录校验值有误。')
    bundle=json.loads(raw)
    if not isinstance(bundle,dict) or not isinstance(bundle.get('project'),dict):
        raise ValueError('成果包缺少课题信息。')
    records=bundle.get('records')
    if not isinstance(records,list) or len(records)!=manifest.get('count'):
        raise ValueError('请核对成果包中的记录数量。')
    ids=set()
    for r in records:
        if not isinstance(r,dict) or not isinstance(r.get('id'),str) or not r['id'] or r['id'] in ids:
            raise ValueError('请检查成果包的记录编号。')
        ids.add(r['id'])
    return bundle
