"""Execute a digital baseband reference with the same framing as the online endpoints."""
from binascii import crc_hqx
import math

import numpy as np

from src import communication_board_batch as batch
from src import communication_board_dsp as dsp
from src import communication_board_online as online
from src import communication_runtime as runtime


def packet(kind, tag, seq, attempt, count=0, data=b''):
    return batch.packet(kind,tag,seq,attempt,count,data,version=3)


def trace_record(t, index, attempt):
    return {'index':index+1, 'attempt':attempt,
            'timings_us':{},**{k:t[k] for k in ('nodes','syndromes','viterbi')}}


def merge_traces(tx, rx):
    endpoints = {role:t for role,t in [('tx',tx),('rx',rx)] if t}
    if not endpoints:
        return None
    if len({(t['index'],t['attempt']) for t in endpoints.values()}) != 1 or len(endpoints)<2:
        first = min(endpoints.values(),key=lambda t:(t['index'],t['attempt']))
        return {**first,'endpoints':endpoints}
    return {'index':rx['index'],'attempt':rx['attempt'],
            'endpoints':endpoints,
            **{k:{**tx[k],**rx[k]} for k in ('nodes','syndromes','viterbi','timings_us')}}


def evm(steps, nodes):
    """RMS vector error for the captured frame, relative to original mapped symbols."""
    tx = next((s['id'] for s in steps if s['kind'].startswith('mod_')),None)
    rx = next((steps[i-1]['id'] for i,s in enumerate(steps) if s['kind'].startswith('demod_')),None)
    if tx not in nodes or rx not in nodes or steps[-1]['id'] not in nodes:
        return None
    before, after = np.asarray(nodes[tx],dtype=float), np.asarray(nodes[rx],dtype=float)
    if before.shape!=after.shape or not before.size or not np.isfinite(after).all():
        return None
    energy = np.sum(before**2)
    if energy:
        return 100*math.sqrt(float(np.sum((after-before)**2)/energy))
    return None


def annotate(result, steps, trace, source_count):
    frames, metrics = result['frames'], result['metrics']
    bad_frames = 0
    rtt, failures = [], 0
    for row in frames:
        wrong = row['delivered'] and row['source_hex'] != row['sink_hex']
        bad_frames += int(not row['delivered'] or wrong)
        for event in row['events']:
            if event['event']=='acked' and event.get('rtt_ms') is not None:
                rtt.append(event['rtt_ms'])
            failures += int(event['event']=='biz_error')
    nodes = trace['nodes'] if trace else {}
    if trace:
        row = frames[trace['index']-1]
        source = dsp.unpack_bits(bytes.fromhex(row['source_hex']),source_count)
        output = nodes.get(steps[-1]['id'],[])
        trace['errors'] = [n for n,(a,b) in enumerate(zip(source,output),1) if a!=b]
        for i,step in enumerate(steps):
            if step['kind'] in ('board_errors','bit_flip') and step['id'] in nodes and steps[i-1]['id'] in nodes:
                before, after = nodes[steps[i-1]['id']], nodes[step['id']]
                trace['injected_errors'] = [n for n,(a,b) in enumerate(zip(before,after),1) if a!=b]
    metrics.update(fer=bad_frames/len(frames), business_crc_errors=failures, error_frames=bad_frames,
                   ack_ms=sum(rtt)/len(rtt) if rtt else None, evm_percent=evm(steps,nodes),
                   mean_retransmissions=metrics['retransmissions']/len(frames))
    result.update(nodes=nodes,syndromes=trace['syndromes'] if trace else {},trace=trace)
    return result


def reference(compiled, fields):
    program = compiled['program']
    blocks = program['blocks']
    steps = online.steps(program)
    if any(b['kind'] in online.aut.KINDS for b in blocks):
        steps = [(key,'ideal' if k in online.aut.KINDS else k,a,b,pos) for key,k,a,b,pos in steps]
    bridge = next((i for i,b in enumerate(blocks) if b['kind']=='uart_link'),None)
    cfg = online.link_config(blocks)
    if 'wave' in cfg:
        from src import communication_board_wave
        return communication_board_wave.reference(compiled,fields)
    nonce = '000000000000'
    tag = crc_hqx(nonce.encode(),0xffff)
    selected = first = sample = None
    tx,rx = [],[]
    elapsed = 0.
    local = fields.copy()
    # Capture desktop node values for the source view even when USB tracing is off.
    for index in range(cfg['frames']):
        local[25] = 0 if first is None or (selected is None and fields[25] in (0,index+1)) else -1
        observer = runtime.CURRENT.get()
        if observer:
            observer.check()
        if index:
            elapsed += cfg['interval_ms']
        values, sent, valid = dsp.run_steps(steps if bridge is None else steps[:bridge+1],local,index,1,[])
        source = sent['source']
        if bridge is None:
            trace = trace_record(sent,0,1)
            errors = sum(a!=b for a,b in zip(source,values))
            metrics = {'expected_frames':1,'received_frames':1,'lost_frames':0,'compared_bits':len(source),
                       'bit_errors':errors, 'ber':errors/len(source),'fer':float(bool(errors)),
                       'evm_percent':evm(blocks,trace['nodes']),'business_crc_errors':int(not valid)}
            return {**trace,'trace':trace,'metrics':metrics}, trace, (1,source,values)
        payload = dsp.pack_wire(values,fields)
        tx.append(batch.event(index,0,'source',elapsed,dsp.pack_bits(source)))
        delivered = False
        for attempt in range(1, 2 + cfg['arq']*cfg['retries']):
            fault = dsp.fault(fields,index,attempt)
            drop = fault==2 or dsp.drop_data(fields,index,attempt)
            received = None
            acknowledged = False
            anomaly = drop or fault in (1,3)
            if drop:
                tx.append(batch.event(index,attempt,'drop_data',elapsed))
            else:
                elapsed += dsp.delay_ms(fields,index,attempt)
                raw = bytearray(packet('D',tag,index,attempt,fields[28],payload))
                if fault==1:
                    bit = cfg['fault_bit']-1
                    raw[batch.HEADER.size+bit//8] ^= 1 << (7-bit%8)
                tx.append(batch.event(index,attempt,'flip' if fault==1 else 'send',elapsed,raw))
                elapsed += batch.wire_ms(raw,cfg['baudrate'])
                valid = crc_hqx(raw[:-2],0xffff)==int.from_bytes(raw[-2:],'big')
                rx.append(batch.event(index,attempt,'received' if valid else 'crc_error',elapsed,raw))
                if valid:
                    incoming = dsp.unpack_wire(raw[batch.HEADER.size:-2],fields)
                    sink, received, accepted = dsp.run_steps(steps[bridge:],local,index,attempt,incoming)
                    anomaly |= received['anomaly'] or sink!=source
                    if not accepted:
                        rx.append(batch.event(index,attempt,'biz_error',elapsed,dsp.pack_bits(sink)))
                    else:
                        if delivered:
                            rx.append(batch.event(index,attempt,'duplicate',elapsed))
                        else:
                            rx.append(batch.event(index,attempt,'deliver',elapsed,dsp.pack_bits(sink)))
                            delivered = True
                            if sample is None:
                                sample = (index+1,source,sink)
                        if cfg['arq']:
                            rx.append(batch.event(index,attempt,'drop_ack' if fault==3 else 'ack_sent',elapsed))
                            if fault!=3:
                                ack = packet('A',tag,index,attempt)
                                rtt = batch.wire_ms(ack,cfg['baudrate'])
                                elapsed += rtt
                                tx.append({**batch.event(index,attempt,'acked',elapsed,ack),'rtt_ms':rtt})
                                acknowledged = True
                elif local[25] == 0:
                    received = {'nodes':{blocks[bridge]['id']:dsp.unpack_wire(raw[batch.HEADER.size:-2],fields)},
                                'syndromes':{},'viterbi':{}}
            if first is None or (selected is None and (fields[25]==index+1 or fields[25]==0 and anomaly)):
                captured = merge_traces(trace_record(sent,index,attempt),
                                        trace_record(received,index,attempt) if received else None)
                if first is None:
                    first = captured
                if fields[25]==index+1 or fields[25]==0 and anomaly:
                    selected = captured
            if not cfg['arq'] or acknowledged:
                break
            elapsed += cfg['timeout_ms']
            tx.append(batch.event(index,attempt,'timeout',elapsed))
            if attempt==cfg['retries']+1:
                tx.append(batch.event(index,attempt,'exhausted',elapsed))
    # Wireless latency depends on the radio and network, not the UART setting.
    if cfg['medium']:
        elapsed = None
        for item in tx:
            item.pop('rtt_ms',None)
    result = batch.summarize(cfg,nonce,tx,rx,elapsed,fields[27],fields[28],version=3)
    return annotate(result,blocks,selected,fields[27]), first, sample


def desktop_result(compiled):
    from src.communications import CONFIG
    fields = online.parameters(compiled)
    batch_result, first, sample = reference(compiled,fields)
    program, blocks = compiled['program'], compiled['program']['blocks']
    nodes = first['nodes']
    # Plot the same attempt as the displayed sink, even after an initial drop.
    if sample and 'frames' in batch_result:
        row = batch_result['frames'][sample[0]-1]
        if sample[0]!=1 or row['delivery_attempt']!=1:
            steps = online.steps(program)
            bridge = next(i for i,b in enumerate(blocks) if b['kind']=='uart_link')
            fields[25] = sample[0]
            index, attempt = sample[0]-1,row['delivery_attempt']
            out, tx, _ = dsp.run_steps(steps[:bridge+1],fields,index,1,[])
            incoming = dsp.unpack_wire(dsp.pack_wire(out,fields),fields)
            _, rx, _ = dsp.run_steps(steps[bridge:],fields,index,attempt,incoming)
            nodes = {**tx['nodes'],**rx['nodes']}
    for b in blocks:
        if b['id'] in nodes:
            runtime.enter(b)
            values = np.asarray(nodes[b['id']])
            data = values[:,0]+1j*values[:,1] if values.ndim==2 else values.astype(np.uint8)
            rate = None
            if 'wave' in first and values.ndim==2:
                is_sample = b['kind'] in online.hw.SAMPLE_KINDS | {'board_rrc','tx_identified_model','wave_link'}
                rate = fields[1]*(fields[5] if is_sample else 1)
            runtime.record(b,data,rate)
    idx, source, sink = sample or (None,[],[])
    n = CONFIG['plot_points']
    link = online.link_config(blocks)
    m = batch_result['metrics']
    uart = {'baudrate':link['baudrate'],'valid_bits':fields[28],'display_frame':idx}
    if 'frames' in batch_result:
        uart.update(batch=batch_result,frame=batch.sample_frame(batch_result['frames'][0],fields[28]))
    text = None
    sources = [b for b in blocks if b['kind'] in online.SOURCES]
    if sink and all(b['kind']=='text' for b in sources):
        text = {'sent':bytes(dsp.pack_bits(source)).decode('utf8'),
                'received':bytes(dsp.pack_bits(sink)).decode('utf8','replace')}
    observed = next((nodes[b['id']] for b in reversed(blocks)
                     if b['id'] in nodes and b['kind'] in online.CHANNELS | {'uart_link','board_sync','board_carrier','board_equalizer'}),[])
    iq = bool(observed and isinstance(observed[0], (tuple,list)))
    constellation = None
    if iq and sink:
        scheme = next(b['kind'][4:] for b in blocks if b['kind'].startswith('mod_'))
        width, ideal = dsp.constellation(scheme)
        constellation = {'scheme':scheme,'i':[z[0] for z in observed[:n]],'q':[z[1] for z in observed[:n]],
                         'count':min(n,len(observed)),'ideal_i':[z[0] for z in ideal],'ideal_q':[z[1] for z in ideal],
                         'labels':[format(i,'0'+str(width)+'b') for i in range(len(ideal))]}
    uart['iq'] = bool(link['mode'])
    if 'wave' in link:
        demod = next(i for i,b in enumerate(blocks) if b['kind'].startswith('demod_'))
        fields[28] = compiled['plan'][demod]['count']
    return {'token':compiled['token'],'model':compiled['model'],'plan':compiled['plan'],'summary':compiled['summary'],
            'transport':compiled['transport'],'seed':program['seed'],'uart':uart if 'frames' in batch_result else None,
            'text':text,'constellation':constellation,
            'metrics':{**m,'bit_count':m['compared_bits'],'coded_bit_count':fields[28],
                       'effective_rate':fields[27]/fields[28],'symbol_count':len(observed)},
            'sink':{'kind':'digital','values':sink,'reference':source,'sample_rate':None,
                    'count':len(sink),'plot_count':min(n,len(sink))},
            'channel':{'symbol_rate':link.get('wave',{}).get('rate',program['symbol_rate']),'count':len(observed),'plot_count':min(n,len(observed)),
                       'i':[pt[0] for pt in observed[:n]] if iq else observed[:n],
                       'q':[pt[1] for pt in observed[:n]] if iq else [0]*min(n,len(observed))}}
