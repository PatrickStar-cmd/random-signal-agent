"""Linked instruments: one shared payload axis, frozen raw samples and reference checks."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import math
import numpy as np

from src import baseband
from src import capstone_missions as missions
from src import communication_dsp as dsp
from src import communication_study as study
from src import communication_workbench_v0412 as wb
from src import communications as c
from src.communication_instruments import _spectrum
from src.workbench import VERSION


RIGS = {
    'modulation': ('调制解调', 'complex_receiver'),
    'sync': ('同步', 'complex_receiver'),
    'equalizer': ('均衡', 'recovery_linear_nlms'),
    'coding': ('编码', 'digital'),
    'ofdm': ('OFDM', 'ofdm'),
    'system': ('系统性能', 'digital')
}
SCHEMES = ('bpsk','qpsk','psk8','qam16','qam64','qam256','ook','dbpsk','dqpsk')


def example(key):
    preset = c.PRESETS[RIGS[key][1]]
    p = deepcopy(preset['program'])
    if key in ('coding','system'):
        for b in p['blocks']:
            if b['kind']=='attenuation':
                b['params']['db']=0
            if b['kind']=='awgn':
                b['params']['esn0_db']=2
    return dict(document_schema=2, name=RIGS[key][0]+'联合测量', program=p)


def _capture(document, frame, detailed=True, condition=None):
    # Each frame is a new reception with a deterministic, disjoint seed.
    base=(document['graph']['globals'] if document.get('graph') else document['program'])['seed']
    seed=(base+frame-1)%4294967295
    decisions={}
    def attach(ctx):
        def record(block, symbols, scheme):
            decisions[ctx.scope]=(np.asarray(symbols),scheme)
            return symbols
        ctx.on_decision_samples=record
    observed={}
    def capture(doc,contexts):
        run=wb.run_document(doc,contexts=contexts,on_context=attach)
        observed.update(doc=doc,contexts=contexts,run=run)
        return run

    if condition:
        mid,scenario=condition['mission'],condition['scenario']
        mission=next((m for m in missions.MISSIONS if m['id']==mid),None)
        if not mission or scenario not in missions.SCENARIOS or document.get('graph'):
            raise ValueError('请使用综合设计的单链路方案与对应工况。')
        trial=missions._measure(mid,document,scenario,seed,capture=capture)
    else:
        capture(study._seeded(document,seed),[])
    doc,contexts,run=observed['doc'],observed['contexts'],observed['run']
    sample=study.observation_sample(doc,run,contexts,seed)
    totals=study._aggregate([sample])
    metrics={k:v for k,v in {**run['result']['metrics'],**totals}.items()
             if type(v) in (int,float) and math.isfinite(v)}
    out=dict(seed=seed,frame=frame,token=run['document_token'],source_hash=run['source_hash'],
             input_hash=run['input_hash'],metrics=metrics)
    if condition:
        # Waveforms are taken before any retry or relay. Task readouts cover the entire delivery.
        if mid in ('05','06'):
            out['first_metrics']=dict(metrics)
        metrics.update(trial['metrics'])
        if mid=='06':
            metrics['fer']=int(trial['metrics']['lost_packets']>0)
        spec=next(s for s in mission['scenarios'] if s['id']==scenario)
        params={a['id']:a['params'] for a,b in zip(doc['program']['blocks'],document['program']['blocks'])
                if a['params']!=b['params']}
        out.update(condition=dict(mission=mid,scenario=scenario,label=spec['label'],parameters=params),
                   delivery=trial['extra'])
    if not detailed:
        return out
    result=run['result']
    ctx=contexts[0]
    if run['graph_result']:
        branch=document.get('graphActiveBranch',document['graph']['branches'][0]['id'])
        i=next(i for i,b in enumerate(run['graph_result']['branches']) if b['id']==branch)
        ctx=contexts[i]
        result=run['graph_result']['branches'][i]['result']
        out['branch']=branch
        # Signal panels display the selected branch, system statistics refer to the merged sink.
    return out, result, ctx, decisions.get(ctx.scope)


def _window_signals(result, ctx, decision):
    rows=ctx.compiled['program']['blocks']
    arrays=ctx.values
    k=[b['kind'] for b in rows]
    label='符号'
    width=1
    scheme=''
    clock=ctx.compiled['program']['symbol_rate']
    base=result.get('baseband')
    bits=result['sink'].get('kind')=='digital'
    words=None
    llr=None
    cloud=result.get('constellation') or {}
    mod=next((i for i,name in enumerate(k) if name.startswith('mod_')),None)
    # Board reference runs expose samples through their constellation instead of the DSP observer.
    if not decision and mod is not None and cloud.get('scheme') in SCHEMES:
        if len(cloud['i'])==len(arrays[rows[mod]['id']]):
            decision=(np.asarray(cloud['i'])+1j*np.asarray(cloud['q']),cloud['scheme'])
    if base:
        tx=np.asarray(base['line_levels'])
        rx=np.asarray(base['decision_levels'])
        scheme=base['scheme']
    elif decision and mod is not None:
        rx,scheme=decision
        tx=arrays[rows[mod]['id']]
        if scheme in SCHEMES:
            width=dsp.constellation(scheme)[0].shape[1]
            if scheme in ('dbpsk','dqpsk'):
                tx=tx[1:]*tx[:-1].conj()
                rx=rx[1:]*rx[:-1].conj()
        if 'hamming_decode' in k and 'hamming_encode' in k and k[mod-1]=='hamming_encode':
            before=arrays[rows[k.index('hamming_decode')-1]['id']]
            if len(before)%7==0 and before.dtype.kind in 'biu':
                _,words=c.hamming_decisions(before)
        llr=next((arrays[b['id']] for b in rows if b['kind'].startswith('soft_')),None)
    elif 'iq_source' in k and cloud.get('i'):
        rx=np.asarray(cloud['i'])+1j*np.asarray(cloud['q'])
        return None,rx,dict(label=label,width=1,scheme='I/Q 录波',clock=clock),None,None
    else:
        # Baseband captures and signal-only courses may have no demodulator.
        sink=result['sink']
        rx=np.asarray(sink.get('values',[]))
        tx=np.asarray(sink.get('reference',[]))
        label='信息位' if bits else '采样点'
        clock=sink.get('sample_rate') or (result['metrics'].get('net_bit_rate') if bits else None)
        scheme='数字信宿' if bits else '信号信宿'
    size=min(len(tx),len(rx))
    if not size:
        raise ValueError('请使用有发送参考与接收数据的工程，或载入本组示例。')
    return tx[:size],rx[:size],dict(label=label,width=width,scheme=scheme,clock=clock),words,llr


def _eye(result, ctx, origin, end):
    """Map complete payload coordinates to the receiver timing loop, keeping the original samples."""
    rec=result.get('advanced',{}).get('recovery',{})
    rows=ctx.compiled['program']['blocks']
    blocks={b['kind']:b for b in rows}
    base=result.get('baseband')
    if base:
        i=next(i for i,b in enumerate(rows) if b['kind'] in ('demod_baseband','demod_pam'))
        params=rows[i]['params']
        tx=next(b['params'] for b in rows if b['kind'] in ('mod_baseband','mod_pam'))
        wave=ctx.values[rows[i-1]['id']]
        sps=tx['sps']
        pulse,guard,_=baseband.frame_layout(len(base['line_levels']),tx,rows)
        delay=guard+len(pulse)//2
        if params['filter']==1:
            wave=np.convolve(wave,pulse[::-1]/np.dot(pulse,pulse))
            delay=guard+len(pulse)-1
        elif params['filter']==2:
            wave=baseband.linear_channel(wave,'lowpass_channel',params,base['sample_rate'],sps)
        rec=base.get('recovery',{})
        indices=np.arange(origin,end)+rec.get('training_symbols',0)
        timing=rec.get('timing')
        phase=np.asarray(timing['phases'])[indices] if timing else np.full(len(indices),params['sample_offset'])
        centers=delay+(indices+phase)*sps
    elif 'rx_matched' in blocks and rec.get('timing',{}).get('phases'):
        matched=blocks['rx_matched']['id']
        wave=ctx.values[matched].real
        obs=next(o for o in ctx.observations if o['id']==matched)
        sps=obs['sample_rate']/obs['symbol_rate']
        timing=rec['timing']
        indices=np.arange(origin,end,dtype=float)
        if 'tx_pilots' in blocks:
            indices+=1+np.floor(indices/blocks['tx_pilots']['params']['interval'])
        if 'tx_frame' in blocks:
            indices+=rec.get('frame',{}).get('start_symbol',0)+blocks['tx_frame']['params']['length']
        else:
            indices+=2*blocks['tx_rrc']['params']['span']
        phase=np.interp(indices,np.arange(len(timing['phases']))*timing['phase_step'],timing['phases'])
        centers=sps*(indices+phase)
    else:
        return None
    step=min(32,max(2,int(round(sps))))
    at=centers[:,None]+np.linspace(-sps,sps,2*step+1)
    traces=np.interp(at,np.arange(len(wave)),wave,left=0,right=0)
    return dict(label='均衡前眼图' if base else '匹配滤波眼图',values=traces.tolist(),
                centers=centers.tolist(),sps=sps,timing=phase.tolist(),unit='符号')


def _auxiliary(result, ctx, tx, rx, start, end, data, options):
    advanced=result.get('advanced') or result.get('baseband') or {}
    recovery=advanced.get('recovery',{})
    selected=rx[start:end]
    if tx is not None:
        reference=tx[start:end]
        data['error_power']=(abs(selected-reference)**2).tolist()
        data['phase']=np.angle(selected*reference.conj(),deg=True).tolist()
    if options['clock'] and len(selected)>1:
        s=_spectrum(selected,options['clock'])
        data['spectrum']={k:s[k] for k in ('psd_hz','psd_db','peak_hz','bandwidth')}
    eq=recovery.get('equalizer',{})
    if eq:
        if 'weights_i' in eq:
            data['taps']=np.hypot(eq['weights_i'],eq['weights_q']).tolist()
        else:
            data['taps']=eq.get('forward_coefficients',[])
        trace=eq.get('error_trace',[])
        data['training']=[dict(symbol=r['symbol'],mse=r['mse']) for r in trace]
        data['algorithm']=eq.get('algorithm',eq.get('method','均衡器'))
    frame=recovery.get('frame',{})
    data['sync']={k:frame[k] for k in ('correlation','correlation_step','start_symbol','peak') if k in frame}
    if 'estimated_hz' in recovery.get('frequency',{}):
        data['sync']['frequency']=recovery['frequency']['estimated_hz']
    ofdm=advanced.get('ofdm')
    if ofdm and ofdm.get('data_carriers'):
        carriers=ofdm['data_carriers']
        d=dict(carriers=carriers,nfft=ofdm['nfft'],cp=ofdm['cp'])
        if ofdm.get('channel_i'):
            d['magnitude']=np.hypot(ofdm['channel_i'],ofdm['channel_q']).tolist()
        d['evm']=result.get('analysis',{}).get('ofdm_evm')
        data['ofdm']=d
    mimo=advanced.get('wireless',{}).get('rx_mimo_ofdm')
    if mimo and tx is not None:
        h=mimo['channel_estimate']
        magnitude=np.linalg.norm(np.hypot(h['i'],h['q']),axis=(1,2))
        n=len(magnitude)
        index=np.arange(len(tx))//2%n
        power=np.bincount(index,abs(tx)**2,minlength=n)
        error=np.bincount(index,abs(rx-tx)**2,minlength=n)
        evm=100*np.sqrt(np.divide(error,power,out=np.zeros(n),where=power>0))
        cp=next(b['params']['cp'] for b in ctx.compiled['program']['blocks'] if b['kind']=='tx_mimo_ofdm')
        data['ofdm']=dict(carriers=mimo['subcarriers'],streams=2,nfft=n,cp=cp,magnitude=magnitude.tolist(),
                          evm=dict(carriers=mimo['subcarriers'],percent=evm.tolist()))
    data['eye']=_eye(result,ctx,start,end)
    if not data['eye'] and options['label']=='符号':
        data['eye']=dict(label='相邻判决点',unit='符号',values=np.lib.stride_tricks.sliding_window_view(
            np.pad(rx.real,(1,1),mode='edge'),3)[start:end].tolist())


def _measure(doc,rig,frame,offset,count,condition):
    out,result,ctx,decision=_capture(doc,frame,condition=condition)
    tx,rx,options,syndromes,llr=_window_signals(result,ctx,decision)
    if offset>=len(rx):
        raise ValueError(f'当前工程共有 {len(rx)} 个{options["label"]}，请调整窗口起点。')
    end=min(offset+count,len(rx))
    b=rx[offset:end]
    data=dict(i=b.real.tolist(),q=b.imag.tolist())
    if tx is not None:
        a=tx[offset:end]
        data.update(tx_i=a.real.tolist(),tx_q=a.imag.tolist())
    _auxiliary(result,ctx,tx,rx,offset,end,data,options)
    scheme=options['scheme']
    width=options['width']
    if scheme in SCHEMES:
        labels,points=dsp.constellation(scheme)
        def bits(v):
            if scheme=='ook':
                return dsp.decisions(v,scheme)[0]
            return labels[np.argmin(abs(v[:,None]-points)**2,axis=1)].reshape(-1)
        origin,stop=offset*width,min(end*width,result['metrics'].get('coded_bit_count',end*width))
        sent,actual=bits(a)[:stop-origin],bits(b)[:stop-origin]
        data.update(sent=sent.tolist(),received=actual.tolist(),bit_origin=origin,
                    wrong=np.flatnonzero(sent!=actual).tolist(),bit_label='调制映射位')
        if llr is not None:
            data.update(llr=llr[origin:stop].tolist(),llr_label='软解调器 LLR')
        elif scheme not in ('dbpsk','dqpsk','ook'):
            var=float(np.mean(abs(tx-rx)**2))
            if var>0:
                data.update(llr=dsp.soft_demod(b,scheme,var)[:stop-origin].tolist(),llr_label='估算 LLR  Max-log')
        if syndromes is not None:
            data.update(syndromes=syndromes[origin//7:(stop+6)//7].tolist(),word_origin=origin//7)
            flip=next((r for r in ctx.compiled['program']['blocks'] if r['kind']=='bit_flip'),None)
            if flip:
                actual=ctx.values[flip['id']][origin:stop]
                data.update(received=actual.tolist(),wrong=np.flatnonzero(sent!=actual).tolist(),bit_label='指定翻转后码位')
    elif result.get('baseband'):
        rows=ctx.compiled['program']['blocks']
        line=next((j for j,b in enumerate(rows) if b['kind'].startswith('line_') and b['kind'].endswith('_encode')),None)
        if line is not None and len(ctx.values[rows[line-1]['id']])==len(tx):
            sent=ctx.values[rows[line-1]['id']][offset:end]
            decoded=next(b for b in rows if b['kind'].startswith('line_') and b['kind'].endswith('_decode'))
            actual=ctx.values[decoded['id']][offset:end]
            data.update(sent=sent.tolist(),received=actual.tolist(),wrong=np.flatnonzero(sent!=actual).tolist(),
                        bit_origin=offset,bit_label='线路码输入位')
    elif options['label']=='信息位':
        data.update(sent=a.tolist(),received=b.tolist(),wrong=np.flatnonzero(a!=b).tolist(),
                    bit_origin=offset,bit_label='信息位')
    out.update(options,data=data,offset=offset,count=end-offset,total=len(rx),version=VERSION,
               measured_at=datetime.now(timezone.utc).isoformat(),
               project_version=doc.get('projectVersion'),
               tx_hash=hashlib.sha256(np.ascontiguousarray(tx).tobytes()).hexdigest() if tx is not None else None)
    if rig=='system':
        rows=[]
        block=(frame-1)//4*4+1
        for j in range(block,block+4):
            v=out if j==frame else _capture(doc,j,False,condition=condition)
            rows.append({k:v[k] for k in ('seed','frame','metrics','source_hash')})
        out['frames']=rows
    return out


def run(payload):
    rig=payload.get('rig','modulation')
    if rig not in RIGS:
        raise ValueError('请选择联合仪器组合。')
    doc=example(rig) if payload.get('example') else payload.get('document')
    doc=wb.build_document(doc)['document']
    frame=c.numeric(payload.get('frame',1),'独立帧',1,64,True)
    offset=c.numeric(payload.get('offset',0),'窗口起点',0,10000000,True)
    count=c.numeric(payload.get('count',128),'窗口长度',8,512,True)
    now=_measure(doc,rig,frame,offset,count,payload.get('condition'))
    result=dict(rig=rig,document=doc,current=now)
    if payload.get('baseline'):
        ref=wb.build_document(payload['baseline'])['document']
        old=_measure(ref,rig,frame,offset,count,payload.get('baseCondition'))
        if any(now[k]!=old[k] for k in ('source_hash','seed','label','clock','offset','count','tx_hash','scheme','width')):
            raise ValueError('请选择发送序列、种子、速率和窗口相同的基线，再对照接收结果。')
        result.update(baseline=old,reference=ref)
    return result
