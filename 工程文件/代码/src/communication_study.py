"""Plan and run comparative communication experiments on the Scratch engine."""
from copy import deepcopy
from itertools import product
import math
import re

from src import communications as c
from src import communication_workbench_v0412 as wb
from src.communication_experiment_v0410 import pareto_indices
from src.communication_rf import theory_ber
from src.communication_runtime import Cancelled
from src.communication_study_search import search
from src.communication_sweep import interval

MODES = {'compare':'调制方式与理论对照','single':'单因素实验','factorial':'多因素实验',
         'ablation':'消融实验','monte_carlo':'蒙特卡洛实验','optimize':'智能选参'}
METHODS = {'bayes':'贝叶斯优化','genetic':'遗传算法','pso':'粒子群优化','pareto':'多目标 Pareto'}
# Fixed scales make scores comparable throughout a search, including held-out verification.
GOALS = {'ber':('误码率', .01), 'ser':('误符号率', .01), 'fer':('误帧率', .1),
         'evm_percent':('EVM / %', 10), 'throughput':('有效吞吐率 / bit/s', 1000),
         'latency_ms':('每帧传输时长 / ms', 100), 'resources':('输出数组总字节数', 16384),
         'rmse':('均方根误差', .1)}
MOD = {1:'bpsk', 2:'qpsk', 4:'qam16'}
NAMES = {'bpsk':'BPSK','qpsk':'QPSK','qam16':'16QAM'}
CODES = {0:'无编码',1:'Hamming (7,4)',2:'卷积码',3:'重复 3 次',5:'重复 5 次',7:'重复 7 次'}
NOISE = ('esn0_db','snr_db','snr')
VALUE = r'-?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?'


def _intent(prompt):
    s = re.sub(r'\s+', '', prompt.lower()).replace('16-qam','16qam').replace('≤','<=').replace('％','%')
    schemes = [k for k,v in NAMES.items() if v.lower() in s or k in s]
    method = ('pareto' if re.search('多目标|帕累托|pareto',s) else 'pso' if re.search('粒子群|pso',s)
              else 'genetic' if re.search('遗传|genetic',s) else 'bayes')
    if re.search('优化|最优|调优|选参|最大化|最小化|贝叶斯|bayes|最低|最高|尽可能|尽量',s) or method!='bayes':
        mode = 'optimize'
    elif re.search('消融|移除|去掉|关闭|去除|ablation',s):
        mode = 'ablation'
    elif re.search('蒙特|montecarlo|随机种子',s):
        mode = 'monte_carlo'
    elif re.search('多因素|双因素|双参数|二维|factorial',s):
        mode = 'factorial'
    elif len(schemes)>1 or re.search('理论|对照调制|调制方式(?:对比|比较)|eb/?n[0₀]',s) and '单因素' not in s:
        mode = 'compare'
    else:
        mode = 'single'
    parsed = dict(mode=mode,method=method,schemes=schemes or list(NAMES))
    for pattern,key in [('吞吐|传输速率|throughput','throughput'),('时延|延迟|latency','latency_ms'),
                        ('资源|内存|缓存','resources'),('evm|误差矢量','evm_percent'),
                        ('rmse|均方根','rmse'),('fer|误帧','fer'),('ser|误符号','ser')]:
        if re.search(pattern,s):
            parsed['objective'] = key
            break
    limit = re.search(r'(?:ber|误码率)(?:要求|保持|控制)?(?:<=?|低于|小于等于|小于|不超过|上限为?|在)('+VALUE+r')(%?)',s)
    if limit:
        parsed['limit_ber'] = float(limit[1])/(100 if limit[2] else 1)
    runs = re.search(r'(\d+)(?:次|轮|帧|个种子)',s)
    if runs:
        parsed['trials'] = int(runs[1])
    bounds = re.search(r'('+VALUE+r')(?:db)?(?:到|至|~|～|−|-|—)('+VALUE+r')db',s)
    if bounds and mode in ('compare','single','factorial'):
        lo,hi = float(bounds[1]),float(bounds[2])
        step = re.search(r'(?:步长(?:为|是)?|每)('+VALUE+r')',s)
        step = float(step[1]) if step else 2
        if not -1e6<=lo<=hi<=1e6 or not 1e-6<=step<=1e6 or (hi-lo)/step>=21:
            raise ValueError('请提供递增的 dB 范围和正步长，最多 21 个点。')
        parsed['db_values'] = [round(lo+i*step,8) for i in range(math.floor((hi-lo)/step+1e-9)+1)]
    return parsed


def _parameter(path,label,values,value,kind='number',choices=None):
    spec = dict(type=kind,label=label)
    if choices:
        spec.update(choices=list(choices),choice_labels=choices)
    return dict(path=path,label=label,values=values,type=kind,value=value,spec=spec)


def _design_axes(doc):
    if doc.get('graph'):
        return []
    b = doc['program']['blocks']
    kinds = [r['kind'] for r in b]
    scheme = next((k for k,v in MOD.items() if 'mod_'+v in kinds and 'demod_'+v in kinds),None)
    if not scheme:
        return []
    axes = [_parameter('design/modulation','调制与解调',list(MOD),scheme,'select',
                       {w:NAMES[v] for w,v in MOD.items()})]
    # Only substitute a codec on simple symbol links. Keep probe identities and annotations intact.
    if any(k not in ('random_bits','pn_bits','bit_pattern','text','sink','ideal','attenuation','phase_shift',
                     'awgn','mod_'+MOD[scheme],'demod_'+MOD[scheme],'hamming_encode','hamming_decode',
                     'conv_encode','conv_decode','repeat_encode','repeat_decode') for k in kinds):
        return []
    encoders = [r for r in b if r['kind'] in c.ENCODERS]
    if len(encoders)<=1 and not doc.get('tools') and not doc.get('groups') and not doc.get('annotations'):
        code = (0 if not encoders else 1 if encoders[0]['kind']=='hamming_encode' else
                2 if encoders[0]['kind']=='conv_encode' else encoders[0]['params']['factor'])
        axes.append(_parameter('design/coding','信道编译码',list(CODES),code,'select',CODES))
    return axes


def _recommended(row):
    key = row['path'].split('/')[-1]
    spec = row.get('spec',{})
    x = row['value']
    if row['type']=='select':
        return spec['choices'][:21]
    if row['type']=='boolean':
        return [False,True]
    if key in NOISE:
        values = [x+i for i in (-8,-6,-4,-2,0,2)]
    elif key in ('db','degrees','hz'):
        values = [x+i for i in (-4,-2,0,2,4)]
    elif x:
        values = [x*f for f in (.5,.75,1,1.25,1.5)]
    else:
        values = [0,1,2,3] if row['type']=='integer' else [0,.1,.25,.5]
    values = [max(spec.get('min',-1e9),min(spec.get('max',1e9),v)) for v in values]
    return sorted({round(v) if row['type']=='integer' else round(v,9) for v in values})


def _parameters(built,mode,prompt):
    rows = []
    doc = built['document']
    if mode=='compare':
        return [_parameter('ebn0_db','Eb/N₀ / dB',[0,2,4,6,8,10],0)]
    if mode=='monte_carlo':
        return []
    if mode=='ablation':
        label = _ablate(deepcopy(doc),prompt)
        return [_parameter('ablation',label,[0,1],0,'select',{0:'原链路',1:label})]
    designs = _design_axes(doc)
    for row in built['parameters']:
        key = row['path'].split('/')[-1]
        if row['path'].startswith('globals/'):
            bounds = {'sample_rate':(16,48000),'sample_count':(32,c.CONFIG['max_samples']),'symbol_rate':(1,100000)}
            row['spec'] = dict(min=bounds[key][0],max=bounds[key][1])
            if key=='sample_count':
                row['type']='integer'
        row['values'] = _recommended(row)
        if len(row['values'])>1:
            rows.append(row)
    preferred = ('step_size','mu','half_taps','taps','feedback_taps','bandwidth','rolloff',
                 'regularization','floor','baudrate','retries','precision','interval_ms',
                 'factor','columns','compensate','symbol_rate')
    if mode!='optimize':
        preferred = (*NOISE,'db','degrees','hz','echo',*preferred)
    def priority(row):
        key = row['path'].split('/')[-1]
        label = row['label'].split()[-1]
        if (len(label)>1 and label in prompt or
             any(hint in prompt and key==param for hint,param in
                 [('衰减','db'),('相偏','degrees'),('频偏','hz'),('学习步长','step_size'),
                  ('回波','echo'),('噪声','esn0_db'),('符号率','symbol_rate')])):
            return -1
        return preferred.index(key) if key in preferred else len(preferred)
    rows.sort(key=priority)
    return designs+rows if mode=='optimize' else rows+designs


def _ablate(doc,prompt):
    if doc.get('graph'):
        raise ValueError('消融实验请选择线性工程。分支工程可用单因素切换处理参数。')
    blocks = doc['program']['blocks']
    kinds = [b['kind'] for b in blocks]
    pairs = [('bit_flip',),('rx_equalizer',),('board_equalizer',),('board_fir',),('board_agc',),('board_dc',),
             ('board_iq',),('board_clock',),('board_carrier',),('hamming_encode','hamming_decode'),
             ('repeat_encode','repeat_decode'),('conv_encode','conv_decode'),('interleave','deinterleave'),
             ('scramble','descramble'),('attenuation',),('phase_shift',),('awgn',)]
    prompt=prompt.lower().replace('汉明','hamming').replace('awgn','噪声').replace('agc','增益')
    terms=('均衡','滤波','增益','载波','hamming','卷积','重复','交织','扰码','衰减','相位','噪声',
           'arq','重传','时钟','直流','补偿','翻转','故障')
    requested=next((t for t in terms if t in prompt),None)
    for b in blocks:
        if b['kind']=='uart_link':
            params=b['params']
            if params.get('fault') and requested in (None,'故障'):
                params['fault']=0
                wb.build_document(doc)
                return '关闭链路故障注入'
            if params.get('arq') and requested in (None,'arq','重传'):
                params['arq']=0
                wb.build_document(doc)
                return '关闭 ARQ 重传'
        if b['kind']=='demod_baseband' and b['params'].get('equalizer') and requested in (None,'均衡'):
            b['params']['equalizer']=0
            wb.build_document(doc)
            return '关闭基带均衡'
    for pair in pairs:
        if not all(k in kinds for k in pair):
            continue
        if requested and requested not in c.BLOCKS[pair[0]]['label'].lower():
            continue
        removed=next(b['id'] for b in blocks if b['kind']==pair[0])
        for k in pair:
            blocks.remove(next(b for b in blocks if b['kind']==k))
        if not any(b['kind'] in c.CHANNELS for b in blocks):
            blank=c.preset(['ideal'])['blocks'][0]
            blank['id']=removed
            blocks.insert(kinds.index(pair[0]),blank)
        wb.build_document(doc)
        return '移除'+'与'.join(c.BLOCKS[k]['label'] for k in pair)
    for b in blocks:
        for key,term in [('equalize','均衡'),('compensate','补偿')]:
            if b['params'].get(key) is True and requested in (None,term):
                b['params'][key]=False
                wb.build_document(doc)
                return '关闭'+c.BLOCKS[b['kind']]['params'][key]['label']
    raise ValueError('请选择当前链路中可移除的编码对、均衡、噪声或重传环节。')


def _canonical(scheme,eb,seed):
    width = next(w for w,k in MOD.items() if k==scheme)
    es = eb+10*math.log10(width)
    p = c.preset(['random_bits','mod_'+scheme,'awgn','demod_'+scheme,'sink'],
                 {0:{'count':2048},2:{'esn0_db':es}})
    p['seed']=seed
    return {'document_schema':2,'name':f'{NAMES[scheme]}  AWGN  Eb/N₀ {eb:g} dB','program':p,'tools':[]}


def _axis(raw,rows):
    if not isinstance(raw,dict) or not isinstance(raw.get('values'),list) or not 1<=len(raw['values'])<=21:
        raise ValueError('每个参数轴需要 1 至 21 个候选值。')
    row = next((r for r in rows if r['path']==raw.get('path')),None)
    if row is None:
        raise ValueError('请从当前实验的参数目录选择扫描轴。')
    spec = row['spec']
    values = []
    for v in raw['values']:
        if row['type']=='boolean':
            if v not in (True,False,1,0):
                raise ValueError('开关参数请选择 0 或 1。')
            v = bool(v)
        elif row['type']=='select':
            if type(v) is not int or v not in spec['choices']:
                raise ValueError(row['label']+' 的枚举值超出候选范围。')
        elif row['path']=='ebn0_db':
            v=c.numeric(v,'Eb/N₀',-10,50)
        else:
            v=c.numeric(v,row['label'],spec.get('min',-1e9),spec.get('max',1e9),row['type']=='integer')
        if v in values:
            raise ValueError('参数轴的候选值须互异。')
        values.append(v)
    return {'path':row['path'],'label':row['label'],'values':values}


def plan(document, prompt='', settings=None):
    """Produce a bounded, editable design and its first runnable document."""
    if not isinstance(prompt,str) or len(prompt)>2000 or (settings is not None and not isinstance(settings,dict)):
        raise ValueError('请用 2000 字以内描述实验并填写参数。')
    options = {**_intent(prompt),**(settings or {})}
    mode = options['mode']
    if (not isinstance(mode,str) or mode not in MODES or not isinstance(options['method'],str) or
            options['method'] not in METHODS):
        raise ValueError('请选择实验方式和优化算法。')
    schemes = options['schemes']
    if not isinstance(schemes,list) or not 1<=len(schemes)<=3 or any(not isinstance(x,str) or x not in NAMES for x in schemes) or len(set(schemes))!=len(schemes):
        raise ValueError('请选择 BPSK、QPSK 或 16QAM 进行对照。')
    if mode=='compare':
        initial = document.get('program',document) if isinstance(document,dict) else {}
        document = _canonical(schemes[0],0,initial.get('seed',42) if isinstance(initial,dict) else 42)
    built = wb.build_document(document)
    base = built['document']
    ablate_prompt = options.get('ablate_prompt',prompt) if mode=='ablation' else ''
    if not isinstance(ablate_prompt,str) or len(ablate_prompt)>2000:
        raise ValueError('消融目标需要简短的文字。')
    rows = _parameters(built,mode,ablate_prompt if mode=='ablation' else prompt)
    raw = options.get('axes')
    if not raw:
        n = 0 if mode=='monte_carlo' else 2 if mode in ('factorial','optimize') else 1
        raw = [dict(path=r['path'],values=r['values']) for r in rows[:n]]
        if 'db_values' in options and raw:
            raw[0]['values']=options['db_values']
    allowed = {'monte_carlo':(0,), 'factorial':(2,), 'optimize':(1,2)}.get(mode,(1,))
    if not isinstance(raw,list) or len(raw) not in allowed:
        raise ValueError('请按实验方式选择参数轴。多因素需要两个不同参数。')
    axes = [_axis(a,rows) for a in raw]
    if len({a['path'] for a in axes})!=len(axes):
        raise ValueError('请选择两个不同的实验参数。')
    if mode=='ablation' and axes[0]['values']!=[0,1]:
        raise ValueError('消融对照按原链路、消融链路顺序运行。')
    if mode=='compare':
        base=_canonical(schemes[0],axes[0]['values'][0],base['program']['seed'])
    trials=c.numeric(options.get('trials',20 if mode=='monte_carlo' else 3),'重复次数',1,100,True)
    budget=c.numeric(options.get('budget',16),'搜索预算',1,64,True)
    patience=c.numeric(options.get('patience',6),'早停轮数',0,64,True)
    objective=options.get('objective','ber')
    if 'objective' not in options:
        kinds={b['kind'] for b in base['program']['blocks']}
        if kinds & {'mod_am','mod_fm','mod_pm','mod_dsb','mod_ssb','mod_vsb'}:
            objective='rmse'
        elif 'iq_source' in kinds:
            objective='resources'
    if not isinstance(objective,str) or objective not in GOALS:
        raise ValueError('请选择有效的优化指标。')
    limit=options.get('limit_ber')
    if limit is not None:
        limit=c.numeric(limit,'误码率上限',0,1)
    cfg=dict(mode=mode,method=options['method'],objective=objective,limit_ber=limit,trials=trials,
             budget=budget,patience=patience,schemes=schemes,axes=axes)
    if mode=='ablation':
        cfg['ablate_prompt']=ablate_prompt
    if mode=='optimize' and cfg['method']=='pareto':
        second = {'ber':'throughput','rmse':'resources','resources':'latency_ms'}.get(objective,'ber')
        secondary=options.get('secondary',second)
        if not isinstance(secondary,str) or secondary not in GOALS or secondary==objective:
            raise ValueError('Pareto 选参需要两个不同目标。')
        cfg['secondary']=secondary
    designs = math.prod(len(a['values']) for a in axes)
    if mode=='compare':
        designs*=len(schemes)
    if mode=='optimize':
        designs=min(designs,budget)
    if mode!='optimize' and mode!='monte_carlo' and designs>64:
        raise ValueError('一次对照最多 64 组参数，请缩小扫描范围。')
    total=trials*(designs+int(mode=='optimize'))
    if total>c.CONFIG['max_sweep_runs']:
        raise ValueError('一次实验最多 300 次运行，含独立复验，请缩小范围或减少重复次数。')
    title=METHODS[cfg['method']] if mode=='optimize' else MODES[mode]
    info=f'{designs} 组设计  每组 {trials} 次  配对种子从 {base["program"]["seed"]} 开始。'
    if mode=='compare':
        info+='  各调制方式共用信息比特和 Eb/N₀，单位标称符号能量，Gray 16QAM 使用近邻理论近似。'
    elif mode=='optimize':
        info+='  按'+' 和 '.join(GOALS[key][0] for key in _objectives(cfg))+' 选参，使用另一组种子复验。'
        if limit is not None:
            info+=f'  BER ≤ {limit:g}。'
    return dict(title=title,summary=info,settings=cfg,parameters=rows,axes=axes,
                estimated_runs=total,document=base)


def _coding(chain,code):
    pair = [b for b in chain if b['kind'] in c.ENCODERS or b['kind'] in c.PAIRS]
    if not code:
        for b in pair:
            chain.remove(b)
        return
    kind = 'hamming' if code==1 else 'conv' if code==2 else 'repeat'
    for j,side in enumerate(('encode','decode')):
        block = c.preset([kind+'_'+side])['blocks'][0]
        if code>=3:
            block['params']['factor']=code
        if pair:
            pair[j].update(kind=block['kind'],params=block['params'])
        else:
            name='study-'+side
            while any(b['id']==name for b in chain):
                name+='x'
            block['id']=name
            place=next(i for i,b in enumerate(chain) if b['kind'].startswith('mod_')) if not j else len(chain)-1
            chain.insert(place,block)


def _candidate(base,cfg,params,scheme):
    if scheme:
        return _canonical(scheme,params['ebn0_db'],base['program']['seed'])
    doc=deepcopy(base)
    chain=doc['program']['blocks']
    for path,v in params.items():
        if path=='ablation':
            if v:
                _ablate(doc,cfg['ablate_prompt'])
        elif path=='design/modulation':
            for b in chain:
                if b['kind'].startswith(('mod_','demod_')):
                    b['kind']=b['kind'].split('_')[0]+'_'+MOD[v]
        elif path=='design/coding':
            _coding(chain,v)
        else:
            wb.set_parameter(doc,path,v)
            if path.startswith('linear/') and path.endswith(('/factor','/columns','/width')):
                key,param=path.split('/')[1:]
                b=next(b for b in chain if b['id']==key)
                other=c.PAIRS.get(b['kind']) or next((k for k,t in c.PAIRS.items() if t==b['kind']),None)
                twins=[t for t in chain if t['kind']==other and param in t['params']]
                if len(twins)==1:
                    twins[0]['params'][param]=v
    return wb.build_document(doc)['document']


def _seeded(doc,seed):
    sample=deepcopy(doc)
    (sample['graph']['globals'] if sample.get('graph') else sample['program'])['seed']=seed
    return sample


def _trial(doc,seed,cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled('实验已取消。')
    sample=_seeded(doc,seed)
    contexts=[]
    observed=wb.run_document(sample,cancel=cancel,contexts=contexts)
    return observation_sample(sample,observed,contexts,seed)


def observation_sample(sample,observed,contexts,seed):
    m=observed['metrics']
    # Sum logical observation buffers, including branch outputs. This is a data volume,
    # independent of host timing, storage reuse, or a particular MCU memory layout.
    size=sum(a.nbytes for ctx in contexts for a in ctx.values.values())
    frames=m.get('expected_frames',m.get('frame_count',1))
    failed=m.get('frame_errors',round(m['fer']*frames) if 'fer' in m else
                 m.get('lost_frames',0)+int(m.get('bit_errors',0)>0))
    bits=m.get('compared_bits',m.get('bit_count',0))
    errors=m.get('bit_errors',0)
    row={k:m[k] for k in ('symbol_count','symbol_errors','evm_percent','rmse') if k in m}
    row.update(resources=size)
    if 'bit_count' in m:
        row.update(bit_count=bits,bit_errors=errors,frame_count=frames,frame_errors=failed)
    p=sample['program']
    wave=next((b['params'] for b in p['blocks'] if b['kind']=='wave_link'),None)
    uart=observed['result'].get('uart')
    seconds=None
    if m.get('elapsed_ms',0)>0:
        seconds=m['elapsed_ms']/1000
    elif wave:
        n=next(o['count'] for o in observed['observations'] if o['kind']=='wave_link')
        seconds=n/(wave['rate']*wave['sps'])
    elif uart:
        packet=uart['frame']['wire_bytes'] if uart.get('frame') else uart['packed_bytes']
        seconds=10*len(packet)/uart['baudrate']
    elif m.get('net_bit_rate') and bits:
        seconds=bits/m['net_bit_rate']
    elif m.get('symbol_count'):
        seconds=m['symbol_count']/p['symbol_rate']
    elif m.get('sample_count'):
        seconds=m['sample_count']/p['sample_rate']
    if seconds:
        row['seconds']=seconds
    return dict(seed=seed,metrics=row,input_hash=observed['input_hash'],token=observed['document_token'],
                checks=all(t['passed'] for t in observed['tools'] if t['kind']=='assertion'))


def _aggregate(samples):
    rows=[r['metrics'] for r in samples]
    common=set.intersection(*(set(r) for r in rows))
    m={key:sum(r[key] for r in rows) for key in sorted(common)}
    for key in ('resources','evm_percent','rmse'):
        if key in m:
            m[key]/=len(rows)
    for kind,metric in [('bit','ber'),('symbol','ser'),('frame','fer')]:
        count,errors=kind+'_count',kind+'_errors'
        if m.get(count) and errors in m:
            m[metric]=m[errors]/m[count]
            if kind=='bit':
                m['ber_interval']=interval(m[errors],m[count])
    if 'seconds' in m:
        m['latency_ms']=1000*m['seconds']/m.get('frame_count',len(rows))
        if 'bit_count' in m:
            m['throughput']=(m['bit_count']-m['bit_errors'])/m['seconds']
    return m


def _theory(doc):
    blocks=doc['program']['blocks']
    kinds=[b['kind'] for b in blocks]
    if len(blocks)==5 and kinds[0]=='random_bits' and kinds[2]=='awgn' and kinds[1].startswith('mod_') and kinds[1][4:] in NAMES:
        return theory_ber(kinds[1][4:],blocks[2]['params']['esn0_db'])


def _objectives(cfg):
    keys=[cfg['objective']]
    if cfg['mode']=='optimize' and cfg['method']=='pareto':
        keys.append(cfg['secondary'])
    return keys


def _row(index,params,description,samples,cfg,doc,scheme):
    metrics=_aggregate(samples)
    theory=_theory(doc)
    if theory is not None:
        metrics['theory_ber']=theory
        metrics['esn0_db']=doc['program']['blocks'][2]['params']['esn0_db']
    keys=_objectives(cfg)
    limit=cfg['limit_ber']
    if limit is not None and 'ber' not in metrics:
        raise ValueError('误码率约束需要已接收的数字比特。')
    utility=[]
    for key in keys:
        if key not in metrics:
            raise ValueError('当前链路缺少'+GOALS[key][0]+'测量，请更换优化指标。')
        scale=GOALS[key][1]
        v=metrics[key]
        utility.append((v if key=='throughput' else scale)/(v+scale))
    violation=max(0,metrics['ber']-limit) if limit is not None else 0.
    passed=all(s['checks'] for s in samples)
    score=100*(sum(utility)/len(keys) if passed and not violation else -violation-int(not passed))
    def fmt(key,v):
        if key=='design/modulation':
            return NAMES[MOD[v]]
        if key=='design/coding':
            return CODES[v]
        if key=='ablation':
            return description[key] if v else '原链路'
        return description[key]+' '+str(v)
    label=NAMES[scheme] if scheme else '  '.join(fmt(k,v) for k,v in params.items())
    return dict(index=index,label=label or '累计 '+str(len(samples))+' 次',
                x=next(iter(params.values()),len(samples)),params=params,
                metrics=metrics,score=score,feasible=passed and violation==0,pareto=False,
                seeds=[s['seed'] for s in samples],input_hash=samples[0]['input_hash'],
                token=samples[0]['token'],trials=len(samples),assertions_passed=passed)


def _rank(rows,cfg):
    objectives=[{'metric':k,'direction':'max' if k=='throughput' else 'min'} for k in _objectives(cfg)]
    front=pareto_indices(rows,objectives)
    for r in rows:
        r['pareto']=r['index'] in front
    return max(rows,key=lambda r:r['score'])


def _saved_trial(row,doc,seed):
    metrics=row.get('metrics') if isinstance(row,dict) else None
    measured={'resources','symbol_count','symbol_errors','evm_percent','rmse','bit_count','bit_errors',
              'frame_count','frame_errors','seconds'}
    if (not isinstance(metrics,dict) or 'resources' not in metrics or
            set(metrics)-measured or not metrics.get('seconds',1) or
            ('bit_count' in metrics and 'bit_errors' not in metrics) or
            ('seconds' in metrics and not metrics.get('frame_count',1)) or
            any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in metrics.values()) or
            type(row.get('checks')) is not bool or not isinstance(row.get('input_hash'),str) or
            row.get('seed')!=seed or row.get('token')!=wb.build_document(_seeded(doc,seed))['token']):
        raise ValueError('测量记录与工程、参数或种子不匹配。')
    return row


def run(document, settings, progress=None, cancel=None, resume=None, restore_count=None):
    """Reuse local checkpoints. For imports, remeasure the requested prefix and verify each sample."""
    spec=plan(document,settings=settings)
    base,cfg,axes=spec['document'],spec['settings'],spec['axes']
    mode=cfg['mode']
    grid=list(product(*(range(len(a['values'])) for a in axes)))
    seed=base['program']['seed']
    trials=cfg['trials']
    saved=resume['samples'] if resume else []
    selection=resume.get('selection') if resume else None
    if resume and (resume.get('settings')!=cfg or not isinstance(saved,list) or
                   len(saved)!=resume.get('completed') or len(saved)>spec['estimated_runs']):
        raise ValueError('检查点与本次实验计划不一致。')
    if selection is not None and (mode!='optimize' or type(selection) is not int or
                                  not 0<=selection<len(saved)//trials):
        raise ValueError('请选择已测量的候选方案。')
    ledger=[]
    rows=[]
    objectives=_objectives(cfg)
    scales='，'.join(GOALS[k][0]+' '+str(GOALS[k][1]) for k in objectives)
    state=dict(title=spec['title'],completed=0,total=spec['estimated_runs'],complete=False,
               rows=rows,best=None,verification=None,settings=cfg,summary=spec['summary'],
               samples=ledger,selection=selection,
               scoring='评分越高越优。吞吐率用 x/(x+s)，其余用 s/(x+s)，各项等权平均乘 100。'
                       '违反 BER 约束按超限幅度扣分。尺度 s 为 '+scales+'。',
               measurement='吞吐率按正确比特数除以传输时间，时延为每帧平均传输时长。资源表示各级观测数组的逻辑字节总数。BER 区间采用 95% Wilson 法。')
    desc={a['path']:a['label'] for a in axes}
    if mode=='optimize':
        current={r['path']:r['value'] for r in spec['parameters']}
        origin=[min(range(len(a['values'])),key=lambda i:abs(a['values'][i]-current[a['path']])) for a in axes]
        budget=min(cfg['budget'],len(grid))
        order=((None,k) for k in search(grid,origin,cfg['method'],seed,budget,rows))
    else:
        schemes=cfg['schemes'] if mode=='compare' else [None]
        order=product(schemes,range(len(grid)))

    def tick(phase):
        if progress and (state['completed']>len(saved) or state['complete']):
            progress(deepcopy(dict(state,phase=phase)))

    def evaluate(doc,params,scheme,held_out=False):
        samples=[]
        first=(seed+(1000003 if held_out else 0))%4294967295
        for i in range(trials):
            pos=len(ledger)
            if pos==restore_count:
                raise Cancelled('已恢复全部测量记录。')
            sample_seed=(first+i)%4294967295
            if pos<len(saved) and restore_count is None:
                trial=_saved_trial(saved[pos],doc,sample_seed)
            else:
                trial=_trial(doc,sample_seed,cancel)
                if pos<len(saved) and trial!=saved[pos]:
                    raise ValueError(f'第 {pos+1} 次测量记录与工程复测结果不一致。')
            samples.append(trial)
            ledger.append(trial)
            state['completed']+=1
            if mode=='monte_carlo':
                rows.append(_row(i,params,desc,samples,cfg,doc,scheme))
            if i+1<trials:
                tick('独立复验' if held_out else '实验测量')
        if mode=='monte_carlo':
            return rows[-1]
        return _row(chosen['index'] if held_out else len(rows),params,desc,samples,cfg,doc,scheme)

    stale=0
    winner=None
    state['stop_reason']='budget' if mode=='optimize' and budget<len(grid) else 'complete'
    try:
        for scheme,choice in order:
            params={a['path']:a['values'][v] for a,v in zip(axes,grid[choice])}
            doc=_candidate(base,cfg,params,scheme)
            row=evaluate(doc,params,scheme)
            if mode=='monte_carlo':
                state['best'],winner=row,doc
            else:
                rows.append(row)
                best=_rank(rows,cfg)
                if best is row:
                    state['best'],winner=best,doc
                    stale=0
                elif cfg['method']=='pareto' and row['pareto']:
                    stale=0
                else:
                    stale+=1
            if state['completed']<state['total']:
                tick('实验测量')
            if mode=='optimize' and cfg['patience'] and stale>=cfg['patience'] and len(rows)<budget:
                state['stop_reason']='early_stop'
                state['planned']=state['total']
                state['total']=state['completed']+trials
                break
        chosen=state['best']
        if mode=='optimize':
            if selection is not None:
                if selection>=len(rows):
                    raise ValueError('请选择已测量的候选方案。')
                chosen=rows[selection]
                winner=_candidate(base,cfg,chosen['params'],None)
            state['verification']=evaluate(winner,chosen['params'],None,True)
            state['verified']=chosen['feasible'] and state['verification']['feasible']
    except Cancelled:
        state['stop_reason']='cancelled'
        return state
    state['complete']=True
    state['document']=winner
    key=cfg['objective']
    report=f"{state['completed']} 次运行  {chosen['label']}  {GOALS[key][0]} {chosen['metrics'][key]:.6g}。"
    if mode=='optimize':
        check=state['verification']
        report+='  独立复验 '+f"{check['metrics'][key]:.6g}  "+('约束通过。' if state['verified'] else '请核对约束。')
    if mode=='compare':
        db=min(r['x'] for r in rows)
        comparison='，'.join(f"{r['label']}  {r['metrics']['ber']:.4g}" for r in rows if r['x']==db)
        report=f"{state['completed']} 次运行  Eb/N₀ {db:g} dB 时的 BER  {comparison}。"
    if mode=='ablation':
        report+=f"  消融前后变化 {rows[1]['metrics'][key]-rows[0]['metrics'][key]:+.6g}。"
    state['summary']=report
    tick('完成')
    return state
