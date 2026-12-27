"""Link diagnostics grounded in observation arrays and same-input desktop trials."""
from copy import deepcopy
import math
import re

import numpy as np

from src import communications as c, communication_studio as studio
from src import communication_workbench_v0412 as wb
from src.communication_study import observation_sample, _aggregate


def _summary(doc, run, contexts):
    names = ('bit_count','bit_errors','ber','coded_bit_count','coded_ber','coded_bit_errors','symbol_errors','fer','evm_percent',
             'clipped_samples','sync_score','hamming_syndromes','effective_rate','net_bit_rate','rmse','ser')
    values={key:run['metrics'][key] for key in names if run['metrics'].get(key) is not None}
    costs=_aggregate([observation_sample(doc,run,contexts,run['seed'])])
    values.update((name,costs[name]) for name in ('throughput','latency_ms','resources') if name in costs)
    return values


def _finding(node, title, detail, action, severity='info'):
    return dict(node=node, title=title, detail=detail, action=action, severity=severity)


def _evm(ref, data):
    if ref is None or data is None or ref.shape!=data.shape or not ref.size:
        return None
    rms = float(np.linalg.norm(ref))
    return 100*float(np.linalg.norm(data-ref))/rms if rms else None


def _trace(blocks, values, path):
    """Measure differences at actual decision interfaces, before and after decoding."""
    findings, stages, sources, stack = [],[],[],[]
    symbols = coded = previous = None
    for block in blocks:
        key,kind = block['id'],block['kind']
        spec=c.BLOCKS[kind]
        x=values.get(key)
        if x is None or x.ndim!=1 or not len(x):
            previous=None
            continue
        row=dict(node=path+key,label=spec['label'],count=int(x.size),peak=float(np.max(np.abs(x.astype(complex)))))
        stages.append(row)
        if spec['category']=='source':
            sources.append(x)
        elif kind in c.ENCODERS:
            stack.append((kind,previous))
        if kind.startswith('mod_'):
            symbols,coded=x,previous
        elif np.iscomplexobj(x) and symbols is not None and np.iscomplexobj(symbols):
            evm=_evm(symbols,x)
            if evm is not None:
                row['evm_percent']=evm
                gain=np.vdot(symbols,x)/np.vdot(symbols,symbols)
                row['phase_deg']=float(np.angle(gain,deg=True))
                row['gain']=float(abs(gain))
        ref=None
        if kind.startswith('demod_') and kind!='demod_baseband':
            ref=coded
            if previous is not None and symbols is not None and previous.shape==symbols.shape and np.iscomplexobj(symbols):
                gain=np.vdot(symbols,previous)/max(float(np.vdot(symbols,symbols).real),1e-12)
                phase=float(np.angle(gain,deg=True))
                scatter=_evm(symbols*gain,previous)
                if scatter is not None:
                    findings.append(_finding(path+key,'判决前星座',
                        f'投影增益 {abs(gain):.3f}，相位 {phase:.2f}°，去除公共增益和旋转后的 EVM {scatter:.2f}%。',
                        '对照载波恢复前后的星座与判决点。','watch' if scatter>30 else 'info'))
        elif kind in c.PAIRS and stack and c.PAIRS[kind]==stack[-1][0]:
            _,ref=stack.pop()
        elif kind=='sink' and sources:
            ref=np.concatenate(sources)
        if (ref is not None and ref.shape==x.shape and np.isin(ref,[0,1]).all() and np.isin(x,[0,1]).all()):
            indices=np.flatnonzero(x!=ref)+1
            row.update(errors=int(indices.size),positions=indices[:12].tolist())
            if indices.size and kind!='sink':
                findings.append(_finding(path+key,'判决差错' if kind.startswith('demod_') else '译码后残留差错',
                    f'{spec["label"]} 输出 {len(x)} 位，{len(indices)} 位与对应输入不同，首处为第 {indices[0]} 位。',
                    '比较上游信道和下一次纠错后的错误位数。','watch'))
        if kind in ('awgn','sample_awgn','complex_awgn','analog_awgn','bandlimited_awgn') and previous is not None and previous.shape==x.shape:
            noise=float(np.linalg.norm(x-previous))
            power=float(np.linalg.norm(previous))
            if noise>0 and power>0:
                snr=20*math.log10(power/noise)
                row['observed_snr_db']=snr
                findings.append(_finding(path+key,'噪声与信号功率',
                    f'按本级输入与输出之差估算，样本信噪比为 {snr:.2f} dB。',
                    '保持信道设置，尝试更低阶调制或纠错编码。','watch' if snr<6 else 'info'))
        if kind in ('phase_shift','frequency_offset','attenuation') and previous is not None and x.shape==previous.shape:
            mask=np.abs(previous)>1e-8
            z=x[mask]*np.conj(previous[mask])
            if len(z)>1 and kind=='frequency_offset':
                pairs=mask[:-1] & mask[1:]
                delta=x*np.conj(previous)
                if pairs.any():
                    step=np.angle(np.vdot(delta[:-1][pairs],delta[1:][pairs]),deg=True)
                    findings.append(_finding(path+key,'信道频偏',f'设置 {block["params"]["hz"]:g} Hz，每采样相位变化 {step:.3f}°。',
                        '对照接收机频偏估计与残余相位。'))
            if len(z)>0 and kind=='phase_shift':
                findings.append(_finding(path+key,'信道相位旋转',f'观测到旋转 {np.angle(np.sum(z),deg=True):.2f}°。','检查解调器的相位补偿设置。'))
            if len(z)>0 and kind=='attenuation':
                findings.append(_finding(path+key,'信道增益',f'幅度比 {np.linalg.norm(x)/np.linalg.norm(previous):.3f}。','检查接收电平和增益补偿。'))
        previous=x
    return stages,findings


def _recovery(result, blocks, findings):
    def at(*kinds):
        return next(('linear/'+b['id'] for b in blocks if b['kind'] in kinds),None)
    advanced=result.get('advanced',{})
    rec=advanced.get('recovery') or result.get('baseband',{}).get('recovery',{})
    frame=rec.get('frame',{})
    if 'detected' in frame:
        ok=frame['detected']
        findings.append(_finding(at('rx_complete','rx_frame','rx_burst_sync'),'帧同步'+('锁定' if ok else '失锁'),
            f'相关峰 {frame.get("peak",0):.3f}，起始符号 {frame.get("start_symbol","待定位")}。',
            '核对训练序列长度、相关阈值和频偏补偿。','info' if ok else 'error'))
    frequency=rec.get('frequency',{}).get('estimated_hz')
    if frequency is not None:
        findings.append(_finding(at('rx_complete','rx_frequency','rx_ofdm_frequency'),'载波频偏',
            f'接收机估计 {frequency:.3f} Hz。','与信道频偏比较，检查补偿后剩余旋转。'))
    timing=rec.get('timing',{})
    if timing:
        estimates=[f'{label} {timing[k]:.4g}' for k,label in (('frequency_ppm','时钟偏差 ppm'),('phase_step','相位步长')) if isinstance(timing.get(k),(int,float))]
        if estimates:
            findings.append(_finding(at('rx_complete','rx_timing','demod_baseband'),'符号定时','，'.join(estimates),'结合眼图检查抽样位置。'))
    m=result['metrics']
    clipped=advanced.get('adc',{}).get('clipped_samples',0) or m.get('clipped_samples',0)
    if clipped:
        findings.append(_finding(at('adc','pcm_encode','tx_clip_filter','pa_nonlinearity'),'幅度削顶',
            f'当前量程下统计到 {clipped} 次削顶。','查看峰值，扩大量程或调整前级增益。','error'))
    eq=rec.get('equalizer',{})
    if eq:
        msg=f'训练符号 {eq.get("training_symbols",0)}，权重更新 {eq.get("updates",0)} 次。'
        if eq.get('forward_coefficients') and not eq.get('training_symbols'):
            msg='固定前馈系数 '+', '.join(f'{x:.3g}' for x in eq['forward_coefficients'])+'。'
        if eq.get('training_final_mse') is not None and eq.get('training_initial_mse') is not None:
            msg+=f' 均方误差 {eq["training_initial_mse"]:.4g} → {eq["training_final_mse"]:.4g}。'
        findings.append(_finding(at('rx_equalizer','demod_baseband'),'均衡收敛',msg,'比较训练前后误差和判决结果。'))
    for b in blocks:
        k,p=b['kind'],b['params']
        if k in ('complex_multipath','isi_channel','time_multipath') or k=='wave_link' and p.get('echo'):
            findings.append(_finding('linear/'+b['id'],'多径与码间干扰',
                '当前路径参数  '+str(p.get('taps',p.get('echo',p.get('paths','时变路径'))))[:96],
                '固定训练序列，对比启用均衡前后的误差。'))
        if k=='wave_link' and 'sync_score' in m:
            threshold=next(t['params']['threshold']/100 for t in blocks if t['kind']=='board_sync')
            locked=m['sync_score']>=threshold
            findings.append(_finding(at('board_sync'),'符号同步'+('锁定' if locked else '失锁'),
                f'相关度 {m["sync_score"]:.3f}，阈值 {threshold:.2f}。','检查训练序列和采样时钟。','info' if locked else 'error'))


def _board(record, blocks):
    if not isinstance(record,dict) or record.get('source')!='device':
        raise ValueError('请先选择含板端实测的记录。')
    spec=(record.get('document') or {}).get('program')
    if not isinstance(spec,dict) or c.normalize(spec)['blocks']!=blocks:
        raise ValueError('当前画布与采集配置有差异，请载入采集时的工程。')
    a,b=record.get('reference'),record.get('result')
    if not isinstance(a,dict) or not isinstance(b,dict):
        raise ValueError('请选择含参考与回读的完整实验记录。')
    a,b=a.get('trace') or a,b.get('trace') or b
    if any(not isinstance(t,dict) or not isinstance(t.get('nodes'),dict) for t in (a,b)):
        raise ValueError('请选择包含采样节点的两组记录。')
    if (a.get('index'),a.get('attempt'))!=(b.get('index'),b.get('attempt')):
        raise ValueError('请选择相同帧号和发送次数的电脑参考与回读。')
    rows=[]
    for block in blocks:
        key=block['id']
        if key not in a.get('nodes',{}) or key not in b.get('nodes',{}):continue
        ref=np.asarray(a['nodes'][key],dtype=float)
        out=np.asarray(b['nodes'][key],dtype=float)
        if (not ref.size or ref.shape!=out.shape or ref.ndim not in (1,2) or
                not np.isfinite(ref).all() or not np.isfinite(out).all()):
            raise ValueError('两端采样维数或有效长度有差异。')
        row=dict(node='linear/'+key,label=c.BLOCKS[block['kind']]['label'],count=len(ref))
        if ref.ndim==1 and np.isin(ref,[0,1]).all() and np.isin(out,[0,1]).all():
            row['errors']=int(np.count_nonzero(ref!=out))
        else:
            row['evm_percent']=_evm(ref,out)
            row['rmse']=float(np.sqrt(np.mean((ref-out)**2)))
        rows.append(row)
    if not rows:raise ValueError('请选择包含逐级输出的调试记录。')
    return rows


def _trials(program,metrics):
    blocks=program['blocks']
    kinds=[b['kind'] for b in blocks]
    for idx,b in enumerate(blocks):
        k,p=b['kind'],b['params']
        updates=[]
        if k.startswith('demod_') and p.get('compensate') is False:
            updates.append(('打开接收增益与相位补偿',dict(compensate=True)))
        if k=='adc' and p['full_scale']<16:
            updates.append(('扩展 ADC 输入量程',dict(full_scale=min(16,max(2,p['full_scale']*2)))))
        if k=='demod_baseband':
            if any(t in kinds for t in ('timing_offset','clock_drift')):updates.append(('启用 Gardner 自动定时',dict(timing_mode=3,sample_offset=0)))
            if 'isi_channel' in kinds:updates.append(('启用判决反馈均衡',dict(equalizer=3)))
        if k=='board_equalizer':updates.append(('调整均衡学习步长',dict(mu=.3)))
        if k=='rx_equalizer':updates.append(('调整自适应均衡步长',dict(step_size=.05)))
        for label,params in updates:
            if all(p[name]==value for name,value in params.items()):continue
            other=deepcopy(program)
            other['blocks'][idx]['params'].update(params)
            yield label,other
    if 'wave_link' in kinds and 'board_sync' in kinds:
        for kind,title in [('board_carrier','加入载波恢复'),('board_equalizer','加入训练均衡')]:
            if kind in kinds:continue
            other=deepcopy(program)
            pos=kinds.index('board_carrier' if kind=='board_equalizer' and 'board_carrier' in kinds else 'board_sync')
            other['blocks'].insert(pos+1,{'id':'repair-'+kind,'kind':kind,'params':{}})
            yield title,other
    if 'mod_qpsk' in kinds and 'demod_qpsk' in kinds and metrics.get('bit_errors'):
        other=deepcopy(program)
        for b in other['blocks']:
            if b['kind'] in ('mod_qpsk','demod_qpsk'):b['kind']=b['kind'].replace('qpsk','bpsk')
        yield '改用 BPSK 收发对照',other
    if any(t in kinds for t in ('random_bits','pn_bits','text','bit_pattern')) and not set(kinds)&c.ENCODERS:
        for idx,t in enumerate(kinds):
            if t in ('mod_bpsk','mod_qpsk') and 'demod_'+t[4:] in kinds:
                other=deepcopy(program)
                other['blocks'].insert(kinds.index('demod_'+t[4:])+1,{'id':'repair-h74-rx','kind':'hamming_decode','params':{}})
                other['blocks'].insert(idx,{'id':'repair-h74-tx','kind':'hamming_encode','params':{}})
                yield '加入 Hamming (7,4) 纠错对照',other
                break


def _verify(doc, run, before):
    def quality(m):
        return (m.get('fer',0),m.get('ber',0),m.get('clipped_samples',0),m.get('evm_percent',0))
    best=quality(before)
    repair=None
    for label,program in _trials(doc['program'],before):
        candidate={**doc,'program':program}
        try:
            checked=wb.build_document(candidate)['document']
            trial=[]
            result=wb.run_document(checked,contexts=trial)
        except ValueError:
            continue
        if result['input_hash']!=run['input_hash']:continue
        after=_summary(checked,result,trial)
        if quality(after)<best:
            best=quality(after)
            repair=dict(title=label,document=checked,metrics=after,input_hash=result['input_hash'])
    return repair


def _paired_receiver(raw):
    """Restore matching decoder types and parameters while retaining receiver IDs."""
    program=studio.pair_parameters(raw)
    mod=None
    encoders=[]
    for b in program['blocks']:
        kind=b['kind']
        expected=None
        if kind.startswith('mod_'):
            mod=kind[4:]
        elif mod and kind.startswith(('demod_','soft_')):
            expected=kind.split('_')[0]+'_'+mod
        elif kind in c.ENCODERS:
            encoders.append(b)
        elif kind in c.PAIRS and encoders:
            tx=encoders.pop()
            if c.PAIRS[kind]!=tx['kind']:
                expected=next((k for k,v in c.PAIRS.items() if v==tx['kind']),None)
        if expected and expected in c.BLOCKS and expected!=kind:
            b.update(kind=expected,params={k:v for k,v in b['params'].items() if k in c.BLOCKS[expected]['params']})
    return studio.pair_parameters(program)


def diagnose(document,record=None):
    if not isinstance(document,dict) or (not document.get('graph') and
            (not isinstance(document.get('program'),dict) or not isinstance(document['program'].get('blocks'),list))):
        raise ValueError('请选择有效的通信工程。')
    document={k:v for k,v in document.items() if k in ('document_schema','name','program','graph','graphActiveBranch','tools')}
    try:
        built=wb.build_document(document)
    except ValueError as exc:
        match=re.search(r'第\s*(\d+)\s*块',str(exc))
        blocks=[] if document.get('graph') else document['program']['blocks']
        node='linear/'+blocks[int(match[1])-1]['id'] if match and 0<int(match[1])<=len(blocks) else None
        if not node:
            match=next((b for b in blocks if isinstance(b,dict) and b.get('kind') in c.BLOCKS
                        and c.BLOCKS[b['kind']]['label'] in str(exc)),None)
            if match and match.get('id'): node='linear/'+match['id']
        report=dict(valid=False,findings=[_finding(node,'工程检查',str(exc),'检查端口类型、收发配对与参数。','error')],stages=[])
        if not document.get('graph') and blocks:
            for fix in (_paired_receiver,studio.complete_receiver):
                try:
                    candidate={**document,'program':fix(document['program'])}
                    checked=wb.build_document(candidate)['document']
                    trial=[]
                    result=wb.run_document(checked,contexts=trial)
                    report['repair']=dict(title='补全并配对接收端',document=checked,metrics=_summary(checked,result,trial))
                    break
                except ValueError:continue
        return report
    doc=built['document']
    blocks=doc['program']['blocks']
    ctx=[]
    run=wb.run_document(doc,contexts=ctx)
    metrics=_summary(doc,run,ctx)
    stages,findings=[],[]
    if built['kind']=='linear':
        stages,findings=_trace(blocks,ctx[0].values,'linear/')
        _recovery(run['result'],blocks,findings)
    else:
        graph=doc['graph']
        prefix=graph['prefix']
        stages,findings=_trace(prefix,ctx[0].values,'shared/')
        for index,branch in enumerate(graph['branches']):
            lane=branch['id']+'/'
            rows,notes=_trace(prefix+branch['blocks'],ctx[index].values,lane)
            nodes={lane+b['id'] for b in branch['blocks']}
            stages.extend(r for r in rows if r['node'] in nodes)
            findings.extend(r for r in notes if r['node'] in nodes)
            errors=run['metrics'].get(branch['id']+'.bit_errors')
            if errors is not None:
                findings.append(_finding(lane+branch['blocks'][-1]['id'],branch['name']+' 独立判决',
                    f'使用共享信道输入，译码后有 {errors} 个差错位。','比较各分支的判决和合并结果。','watch' if errors else 'info'))
        merge=next(o for o in run['observations'] if o['scope']=='merge')
        stages.append(dict(node='merge',label=merge['label'],count=merge['count']))
        rows,notes=_trace(prefix+graph['tail'],ctx[-1].values,'tail/')
        tail={'tail/'+b['id'] for b in graph['tail']}
        stages.extend(r for r in rows if r['node'] in tail)
        findings.extend(r for r in notes if r['node'] in tail)
    answer=dict(valid=True,token=built['token'],input_hash=run['input_hash'],seed=run['seed'],metrics=metrics,stages=stages,findings=findings)
    if record is not None:
        answer['board']=_board(record,blocks)
        wave=(record['result'].get('trace') or {}).get('wave',{})
        if wave:
            findings.append(_finding(next(('linear/'+b['id'] for b in blocks if b['kind']=='wave_link'),None),
                '板端波形回读',f'相关度 {float(wave["score"]):.3f}，削顶 {int(wave["clipped"])} 次。',
                '对照本帧 ADC 波形与参考。','watch' if wave['clipped'] or not wave['locked'] else 'info'))
    if built['kind']=='linear' and (metrics.get('bit_errors') or metrics.get('clipped_samples') or metrics.get('fer')):
        answer['repair']=_verify(doc,run,metrics)
    if not findings:findings.append(_finding(None,'链路运行完成',run['result']['summary'],'选择逐级输出查看信号。'))
    findings.sort(key=lambda f:('error','watch','info').index(f['severity']))
    return answer


# Keep the signal path and random stream in place during one-factor trials.
_REFERENCE = {
    'awgn':dict(esn0_db=60), 'analog_awgn':dict(snr_db=60), 'sample_awgn':dict(snr_db=60),
    'complex_awgn':dict(snr_db=60), 'bandlimited_awgn':dict(snr_db=60),
    'attenuation':dict(db=0), 'phase_shift':dict(degrees=0), 'dropout':dict(probability=0),
    'frequency_offset':dict(hz=0), 'phase_noise':dict(std=0), 'timing_offset':dict(offset=0),
    'sample_delay':dict(samples=0,fraction=0), 'clock_drift':dict(ppm=0),
    'isi_channel':dict(taps='1',origin=0), 'complex_multipath':dict(taps='1'),
    'burst_noise':dict(good_to_bad=0), 'iq_imbalance':dict(gain_db=0,phase_deg=0),
    'dc_offset':dict(i=0,q=0), 'narrowband':dict(amplitude=0),
    'adc':dict(bits=16,full_scale=2), 'burst_clock':dict(delay=0,ppm=0,hz=0),
}


def causes(document):
    """Controlled same-source comparisons. Reference interventions are distinct from receiver repairs."""
    from itertools import combinations
    doc=wb.build_document(document)['document']
    contexts=[]
    baseline=wb.run_document(doc,contexts=contexts)
    before=_summary(doc,baseline,contexts)
    names=[k for k in ('ber','fer','rmse','evm_percent','clipped_samples') if k in before]
    metric=next((k for k in names if before[k]>0),names[0] if names else None)
    if not metric:
        raise ValueError('请选择可测量判决差错、波形误差或削顶次数的链路。')
    graph=doc.get('graph')
    blocks=graph['prefix'] if graph else doc['program']['blocks']
    factors=[]
    for i,b in enumerate(blocks):
        values=_REFERENCE.get(b['kind'],{})
        changed={k:v for k,v in values.items() if b['params'].get(k)!=v}
        if changed:
            label=c.BLOCKS[b['kind']]['label']+' #'+str(i+1)
            factors.append((i,label,changed))
    rows=[]
    def trial(title,kind,candidate,edits):
        try:
            checked=wb.build_document(candidate)['document']
            trial_context=[]
            run=wb.run_document(checked,contexts=trial_context)
        except ValueError:
            return
        if run['source_hash']!=baseline['source_hash']:
            return
        after=_summary(checked,run,trial_context)
        if metric not in after:
            return
        row=dict(title=title,kind=kind,metrics=after,change=before[metric]-after[metric],
                 input_hash=run['source_hash'],edits=edits,document=checked)
        rows.append(row)
        return row

    def isolate(group):
        candidate=deepcopy(doc)
        chain=candidate['graph']['prefix'] if graph else candidate['program']['blocks']
        edits=[]
        for idx,label,values in group:
            edits.extend(f"{c.BLOCKS[chain[idx]['kind']]['params'][name]['label']}  {chain[idx]['params'][name]} → {v}" for name,v in values.items())
            chain[idx]['params'].update(values)
        return trial(' + '.join(f[1] for f in group),'factor' if len(group)==1 else 'combined',candidate,edits)

    by_factor=[]
    for factor in factors:
        row=isolate([factor])
        if row:by_factor.append((row['change'],factor))
    leaders=sorted(by_factor,key=lambda pair:pair[0],reverse=True)[:3]
    for (a,f1),(b,f2) in combinations(leaders,2):
        paired=isolate([f1,f2])
        if paired:
            paired['interaction']=paired['change']-a-b
    if not graph:
        for title,p in _trials(doc['program'],before):
            trial(title,'repair',{**doc,'program':p},[title])
    rows.sort(key=lambda row:row['change'],reverse=True)
    def strongest(kind):
        return next((r for r in rows if r['kind']==kind and r['change']>0),None)
    statements=[]
    for k,label in [('factor','单因素改善最大'),('combined','组合改善最大'),('repair','收发调整建议')]:
        r=strongest(k)
        if r:statements.append(f"{label}  {r['title']}，{metric.upper()} 从 {before[metric]:.5g} 降到 {r['metrics'][metric]:.5g}。")
    if not statements:statements.append('当前种子下基准方案表现稳定。建议使用多组种子继续配对复验。')
    return dict(metric=metric,metrics=before,input_hash=baseline['source_hash'],seed=baseline['seed'],
                rows=rows,summary=' '.join(statements))
