"""Three OFDMA services over a decode-and-forward relay chain."""
from copy import deepcopy

import numpy as np

from src import communications as c, communication_workbench_v0412 as wb
from src.communication_codecs import crc

SERVICES = ('海况采样','科考短报文','海底灰度图')


def _packet(data):
    bits = np.unpackbits(np.frombuffer(data, dtype=np.uint8))
    return ''.join(map(str,np.r_[bits,crc(bits,16)]))


def program(option):
    wave = (128 + 90*np.sin(2*np.pi*3*np.arange(32)/32)).round().astype(np.uint8)
    text = '科考站 02  海况正常'.encode().ljust(32)
    y,x = np.indices((8,8))
    image = (30 + y*16 + 90*(y>=3+np.cos(x*1.7))).astype(np.uint8)
    users = {i:dict(pattern=_packet(data)) for i,data in enumerate((wave.tobytes(),text,image.tobytes()))}
    users[4] = dict(scheduler=option+1,weights='3,2,1',powers='1,0.8,1.2',arrival_gap=0)
    users[5] = dict(gains='1,0.8+0.15j,0.62-0.1j',snrs='27,27,27')
    return c.preset(['bit_pattern']*3 + ['mod_qpsk','tx_ofdma','ofdma_channel','rx_ofdma','demod_qpsk','sink'],users)

def _check(bits):
    return bool(np.array_equal(crc(bits[:-16],16),bits[-16:]))


def relay(doc,scenario,capture=wb.run_document):
    """Each hop remodulates its own received bits. CRC failures release no payload."""
    p = doc['program']
    sources = p['blocks'][:3]
    if [b['kind'] for b in sources]!=['bit_pattern']*3:
        raise ValueError('科考网络需要三个带 CRC16 的业务源。')
    if not {'tx_ofdma','ofdma_channel','rx_ofdma'} <= {b['kind'] for b in p['blocks']}:
        raise ValueError('请保留 OFDMA 调度、信道和接收积木。')
    packets = [np.array(list(b['params']['pattern']),dtype=np.uint8) for b in sources]
    if [len(b) for b in packets]!=[272,272,528] or not all(_check(b) for b in packets):
        raise ValueError('三路业务分别需要 256、256、512 个信息位和对应的 16 位 CRC。')
    first = None
    hops = []
    services = [dict(label=s,delivered=True,bits=len(b)-16,delay_ms=0.) for s,b in zip(SERVICES,packets)]
    route = ['水下中继站','海面浮标','岸站']
    if scenario=='recovery':
        route.insert(1,'备用中继站')
    tx = packets
    for i,label in enumerate(route):
        attempt = deepcopy(doc)
        a = attempt['program']
        a['seed'] = (p['seed']+i*1000003)%4294967295
        channel = next(b['params'] for b in a['blocks'] if b['kind']=='ofdma_channel')
        outage = i==0 and scenario!='normal'
        if outage:
            channel.update(gains='0.001,0.001,0.001',snrs='0,0,0',noise=True)
        for source,bits in zip(a['blocks'],tx):
            source['params']['pattern'] = ''.join(map(str,bits))
        contexts = []
        # Linked instruments trace the original transmission. End-to-end totals include every hop.
        result = (capture if i==0 else wb.run_document)(attempt,contexts=contexts)
        if first is None:
            first = result
        raw = result['result']['metrics']
        report = result['result']['advanced']['wireless']['rx_ofdma']
        data = contexts[-1].values[a['blocks'][-1]['id']].astype(np.uint8)
        if len(data)!=1072 or len(report['users'])!=3:
            raise ValueError('请保留三个独立的 OFDMA 业务流与完整接收载荷。')
        rx = np.split(data,[272,544])
        passed = [_check(b) for b in rx]
        hops.append(dict(label=label,seed=a['seed'],crc=passed,bit_errors=raw['bit_errors'],
                         duration_ms=1000*report['duration_seconds'],energy=raw['tx_energy'],
                         fairness=report['fairness'],outage=outage))
        for service,user in zip(services,report['users']):
            service.update(power=user['power'],cells=user['allocated_cells'])
            service['delay_ms'] += user['mean_delay_seconds']*1000
        if outage and scenario=='recovery':
            continue  # Successful failover starts from the source queue.
        for service,ok in zip(services,passed):
            service['delivered'] &= ok
        if not any(s['delivered'] for s in services):
            break
        # Inactive users keep their slot reservations but transmit idle symbols.
        tx = [b if s['delivered'] else np.zeros_like(b) for b,s in zip(rx,services)]
    switch_ms = 5 if scenario=='recovery' else 0
    total_ms = sum(h['duration_ms'] for h in hops)+switch_ms
    bits = sum(s['bits'] for s in services if s['delivered'])
    counts = sum(s['delivered'] for s in services)
    m = dict(delivery_rate=counts/3,delivered_bits=bits,lost_packets=3-counts,throughput=bits*1000/total_ms,
             latency_ms=total_ms,seconds=total_ms/1000,tx_energy=sum(h['energy'] for h in hops),
             bit_errors=sum(h['bit_errors'] for h in hops),bit_count=1072*len(hops),
             retries=int(scenario=='recovery'),hops=len(hops),switch_ms=switch_ms,
             fairness=report['fairness'],sensor_delay_ms=services[0]['delay_ms'],
             message_delay_ms=services[1]['delay_ms'],image_delay_ms=services[2]['delay_ms'])
    m['ber'] = m['bit_errors']/m['bit_count']
    return m,dict(hops=hops,services=services,switch_ms=switch_ms),first
