"""Framed UART batches, shared desktop reference and USB telemetry accounting."""
from binascii import crc_hqx
from struct import Struct

import numpy as np

HEADER = Struct('>2sBBHHBH')
DELIMITER, ESCAPE = 0x7e, 0x7d


def read_ms(cfg, coded_bits):
    # Worst case every byte is escaped, plus time to service the UART.
    return 100 + (2 * (13 + (coded_bits+7)//8) + 2) * 10_000 // cfg['baudrate']


def idle_ms(cfg, coded_bits):
    attempts = 1 + cfg['arq'] * cfg['retries']
    # A run may deliberately suppress all DATA for several consecutive frames.
    quiet = cfg['frames'] if cfg['fault'] == 2 and cfg['fault_every'] == 1 else 2
    frame_ms = cfg['interval_ms'] + attempts*(cfg['arq']*cfg['timeout_ms'] + read_ms(cfg,coded_bits) + 200)
    return 20_000 + quiet*frame_ms


def enabled(params):
    return params.get('frames', 1) > 1 or bool(params.get('arq') or params.get('fault'))


def packet(kind, session, seq, attempt, count=0, payload=b'', version=2):
    body = HEADER.pack(b'RS', version, ord(kind), session, seq, attempt, count) + payload
    return body + crc_hqx(body, 0xffff).to_bytes(2, 'big')


def sample_frame(row, valid_bits):
    sent = next(e for e in row['events'] if e['attempt'] == 1 and e['event'] in ('send', 'flip', 'drop_data'))
    raw = bytes.fromhex(sent['data'])
    wire = b''
    if raw:
        stuffed = raw.replace(b'\x7d', b'\x7d\x5d').replace(b'\x7e', b'\x7d\x5e')
        wire = b'\x7e' + stuffed + b'\x7e'
    return {'sequence':row['sequence'], 'valid_bits':valid_bits, 'frame_bytes':list(raw), 'wire_bytes':list(wire),
            'crc16':int.from_bytes(raw[-2:],'big') if raw else None}


def wire_ms(raw, baud):
    octets = len(raw) + 2 + raw.count(DELIMITER) + raw.count(ESCAPE)
    return octets * 10_000 / baud


def fault_at(cfg, index, attempt):
    delta = index + 1 - cfg['fault_first']
    return (delta >= 0 and (delta == 0 or cfg['fault_every'] and delta % cfg['fault_every'] == 0)
            and cfg['fault_attempt'] in (0, attempt))


def event(seq, attempt, kind, at, data=b''):
    return {'seq': seq, 'attempt': attempt, 'event': kind, 'ms': at, 'data': data.hex()}


def _checked_packet(raw, tag, seq, attempt, kind, count, version=2):
    if (len(raw) != HEADER.size + (count+7)//8 + 2 or
            HEADER.unpack_from(raw) != (b'RS', version, ord(kind), tag, seq, attempt, count)):
        raise ValueError('回读帧的类型、序号、尝试次数或有效长度异常。')
    return int.from_bytes(raw[-2:], 'big') == crc_hqx(raw[:-2], 0xffff)


def summarize(cfg, nonce, tx, rx, elapsed_ms, source_bits, coded_bits, *, version=2, compact=False):
    base = int(nonce[-4:], 16)
    tag = crc_hqx(nonce.encode('ascii'), 0xffff)
    frames = [{'index': n+1, 'sequence': (base+n) & 65535, 'attempts': 0, 'delivered': False,
               'confirmed': False, 'events': []} for n in range(cfg['frames'])]
    tx_kinds = ('source', 'send', 'flip', 'drop_data', 'acked', 'timeout', 'exhausted')
    rx_kinds = ('received', 'crc_error', 'deliver', 'duplicate', 'ack_sent', 'drop_ack')
    if version == 3:
        rx_kinds += ('biz_error',)
    max_attempt = 1 + cfg['arq'] * cfg['retries']
    totals = dict(attempts=0, data_transmissions=0, retransmissions=0, crc_errors=0, duplicates=0,
                  timeouts=0, exhausted_frames=0, confirmed_frames=0, bit_errors=0)
    for role, records, allowed in [('tx', tx, tx_kinds), ('rx', rx, rx_kinds)]:
        for item in records:
            seq, attempt, kind = item['seq'], item['attempt'], item['event']
            if type(seq) is not int or not 0 <= seq <= 65535 or (seq-base) % 65536 >= len(frames):
                raise ValueError('连续收发回读的帧序号越界。')
            row = frames[(seq-base) % 65536]
            if (kind not in allowed or type(attempt) is not int or
                    not (attempt == 0 if kind == 'source' else 1 <= attempt <= max_attempt)):
                raise ValueError('回读事件的角色或尝试次数异常。')
            raw = bytes.fromhex(item.get('data', ''))
            if kind in ('source', 'deliver', 'biz_error'):
                if len(raw) != (source_bits+7)//8 or (source_bits % 8 and raw[-1] & ((1 << (-source_bits % 8))-1)):
                    raise ValueError('信源或信宿回读的有效位数异常。')
            elif kind in ('received', 'crc_error', 'send', 'flip') and (raw or not compact):
                valid = _checked_packet(raw, tag, seq, attempt, 'D', coded_bits, version)
                if valid != (kind not in ('crc_error', 'flip')):
                    raise ValueError('板端 CRC 状态与电脑复算结果不一致。')
            elif kind == 'acked' and not _checked_packet(raw, tag, seq, attempt, 'A', 0, version):
                raise ValueError('确认帧 CRC 校验失败。')
            if kind == 'source':
                if 'source_hex' in row:
                    raise ValueError('信源帧重复。')
                row['source_hex'] = raw.hex()
            elif kind in ('send', 'flip', 'drop_data'):
                if attempt != row['attempts'] + 1:
                    raise ValueError('发送尝试序号不连续。')
                row['attempts'] = attempt
                totals['attempts'] += 1
                totals['data_transmissions'] += kind != 'drop_data'
                totals['retransmissions'] += attempt > 1
            elif kind == 'deliver':
                if row['delivered']:
                    raise ValueError('信宿重复交付同一帧。')
                row.update(delivered=True, delivery_attempt=attempt, sink_hex=raw.hex())
            elif kind == 'acked':
                row['confirmed'] = True
                totals['confirmed_frames'] += 1
            elif kind in ('crc_error', 'duplicate', 'timeout', 'exhausted'):
                counter = {'crc_error':'crc_errors', 'duplicate':'duplicates', 'timeout':'timeouts', 'exhausted':'exhausted_frames'}
                totals[counter[kind]] += 1
            row['events'].append({**item, 'role': role})
    order = ('source','send','flip','drop_data','received','crc_error','biz_error','duplicate','deliver',
             'ack_sent','drop_ack','acked','timeout','exhausted')
    for row in frames:
        if 'source_hex' not in row or not row['attempts'] or (row['confirmed'] and not row['delivered']):
            raise ValueError('收发两端的运行记录不完整。')
        for n in range(1, row['attempts']+1):
            names = [e['event'] for e in row['events'] if e['attempt'] == n]
            if cfg['arq']:
                outcomes = names.count('acked') + names.count('timeout')
                exhausted = n == max_attempt and 'timeout' in names
                if (outcomes != 1 or ('acked' in names and ('ack_sent' not in names or n != row['attempts'])) or
                        names.count('exhausted') != int(exhausted) or
                        (n == row['attempts'] and n < max_attempt and 'timeout' in names)):
                    raise ValueError('停等确认、超时与重传记录不完整。')
            accepted = names.count('received') - names.count('biz_error')
            if (accepted != names.count('deliver') + names.count('duplicate') or
                    names.count('ack_sent') + names.count('drop_ack') != cfg['arq'] * accepted):
                raise ValueError('接收端校验、交付与回送确认的记录不完整。')
        row['events'].sort(key=lambda e: (e['attempt'], order.index(e['event'])))
        if row['delivered']:
            totals['bit_errors'] += (int(row['source_hex'],16) ^ int(row['sink_hex'],16)).bit_count()
    received = sum(row['delivered'] for row in frames)
    compared = received * source_bits
    metrics = {**totals, 'expected_frames': len(frames), 'received_frames': received,
               'lost_frames': len(frames)-received, 'delivery_rate': received/len(frames),
               'first_success_rate': sum(row.get('delivery_attempt')==1 for row in frames)/len(frames),
               'compared_bits': compared, 'ber': totals['bit_errors']/compared if compared else None,
               'elapsed_ms': elapsed_ms, 'goodput_bps': compared*1000/elapsed_ms if elapsed_ms else None}
    return {'frames': frames, 'metrics': metrics}


def simulate(cfg, nonce, batches):
    """Run the same DATA/ACK rules over an ideal 8N1 wire with scheduled faults."""
    tx, rx = [], []
    elapsed = 0.
    base = int(nonce[-4:], 16)
    session = crc_hqx(nonce.encode('ascii'), 0xffff)
    for index, (source, coded, sink) in enumerate(batches):
        seq = (base+index) & 65535
        if index:
            elapsed += cfg['interval_ms']
        tx.append(event(seq, 0, 'source', elapsed, np.packbits(source).tobytes()))
        delivered = False
        for attempt in range(1, 2 + cfg['arq'] * cfg['retries']):
            fault = cfg['fault'] if fault_at(cfg, index, attempt) else 0
            raw = bytearray(packet('D', session, seq, attempt, len(coded), np.packbits(coded).tobytes()))
            if fault == 1:
                bit = cfg['fault_bit']-1
                raw[HEADER.size+bit//8] ^= 1 << (7-bit%8)
            if fault == 2:
                tx.append(event(seq, attempt, 'drop_data', elapsed))
            else:
                tx.append(event(seq, attempt, 'flip' if fault==1 else 'send', elapsed, raw))
                elapsed += wire_ms(raw, cfg['baudrate'])
                valid = crc_hqx(raw[:-2], 0xffff) == int.from_bytes(raw[-2:], 'big')
                rx.append(event(seq, attempt, 'received' if valid else 'crc_error', elapsed, raw))
                if valid:
                    if delivered:
                        rx.append(event(seq, attempt, 'duplicate', elapsed))
                    else:
                        rx.append(event(seq, attempt, 'deliver', elapsed, np.packbits(sink).tobytes()))
                    delivered = True
                    if cfg['arq']:
                        rx.append(event(seq, attempt, 'drop_ack' if fault==3 else 'ack_sent', elapsed))
                        if fault != 3:
                            ack = packet('A', session, seq, attempt)
                            elapsed += wire_ms(ack, cfg['baudrate'])
                            tx.append(event(seq, attempt, 'acked', elapsed, ack))
                            break
            if not cfg['arq']:
                break
            elapsed += cfg['timeout_ms']
            tx.append(event(seq, attempt, 'timeout', elapsed))
            if attempt == cfg['retries']+1:
                tx.append(event(seq, attempt, 'exhausted', elapsed))
    return summarize(cfg, nonce, tx, rx, elapsed, len(source), len(coded))
