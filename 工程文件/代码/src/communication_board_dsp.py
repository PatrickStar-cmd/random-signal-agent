"""Digital baseband algorithms shared by the desktop reference and MicroPython targets."""
import math
import struct
import time
from binascii import unhexlify


if hasattr(time, 'ticks_us'):
    clock_us = time.ticks_us
    elapsed_us = time.ticks_diff
elif hasattr(time, 'ticks_ms'):
    def clock_us():
        return time.ticks_ms() * 1000

    def elapsed_us(end, start):
        return time.ticks_diff(end // 1000, start // 1000) * 1000
else:
    def clock_us():
        return time.perf_counter_ns() // 1000

    def elapsed_us(end, start):
        return end - start


def pack_bits(bits):
    data = bytearray((len(bits) + 7) // 8)
    for i, bit in enumerate(bits):
        data[i // 8] |= bit << (7 - i % 8)
    return data


def unpack_bits(data, count):
    return [(data[i // 8] >> (7 - i % 8)) & 1 for i in range(count)]


def pn(count, degree, state):
    tap = 4 if degree == 9 else 1
    bits = []
    for _ in range(count):
        bits.append(state & 1)
        feedback = (state ^ (state >> tap)) & 1
        state = (state >> 1) | (feedback << (degree - 1))
    return bits, state


def crc_bits(bits, width):
    poly = 0x1021 if width == 16 else 0x04c11db7
    mask = (1 << width) - 1
    crc = mask
    for bit in bits:
        feedback = (crc >> (width - 1)) ^ bit
        crc = (crc << 1) & mask
        if feedback:
            crc ^= poly
    return [(crc >> shift) & 1 for shift in range(width - 1, -1, -1)]


def hamming_encode(bits):
    bits = bits + [0] * (-len(bits) % 4)
    out = []
    for i in range(0, len(bits), 4):
        a, b, c, d = bits[i:i+4]
        out.extend((a ^ b ^ d, a ^ c ^ d, a, b ^ c ^ d, b, c, d))
    return out


def hamming_decode(bits):
    out, syndromes = [], []
    for i in range(0, len(bits), 7):
        word = bits[i:i+7]
        syndrome = 0
        for j, bit in enumerate(word):
            if bit:
                syndrome ^= j + 1
        if syndrome:
            word[syndrome-1] ^= 1
        syndromes.append(syndrome)
        out.extend((word[2], word[4], word[5], word[6]))
    return out, syndromes


def conv_encode(bits):
    # (7,5) in octal, with two terminating zeroes.
    a = b = 0
    out = []
    for bit in bits + [0, 0]:
        out.extend((bit ^ a ^ b, bit ^ b))
        a, b = bit, a
    return out


def viterbi(bits, capture):
    # Retain one predecessor per trellis state, with ties going to the first path.
    costs = [0, 65535, 65535, 65535]
    history = []
    path = bytearray(2 * len(bits))
    for i in range(0, len(bits), 2):
        updated = [65535] * 4
        for state in range(4):
            a, b = state >> 1, state & 1
            for bit in (0, 1):
                nxt = 2 * bit + a
                cost = costs[state] + (bits[i] ^ bit ^ a ^ b) + (bits[i+1] ^ bit ^ b)
                if cost < updated[nxt]:
                    updated[nxt] = cost
                    path[2*i+nxt] = state
        costs = updated
        if capture and len(history) < 64:
            history.append([-1 if cost == 65535 else cost for cost in costs])
    decoded = [0] * (len(bits) // 2)
    state = 0
    for i in range(len(decoded)-1, -1, -1):
        decoded[i] = state >> 1
        state = path[4*i+state]
    return decoded[:-2], history


def transpose_bits(bits, columns):
    bits = bits + [0] * (-len(bits) % columns)
    out = []
    for i in range(columns):
        out.extend(bits[i::columns])
    return out


def constellation(scheme):
    if scheme in ('bpsk', 'dbpsk'):
        return 1, [(1., 0.), (-1., 0.)]
    if scheme == 'dqpsk':
        return 2, [(1., 0.), (0., 1.), (0., -1.), (-1., 0.)]
    if scheme == 'qpsk':
        axis = 1 / math.sqrt(2)
        levels = (axis, -axis)
        return 2, [(i, q) for i in levels for q in levels]
    if scheme == 'qam16':
        levels = [n / math.sqrt(10) for n in (-3, -1, 3, 1)]
        return 4, [(i, q) for i in levels for q in levels]
    raise ValueError('Unknown modulation')


def modulate(bits, scheme):
    width, points = constellation(scheme)
    differential = scheme in ('dbpsk', 'dqpsk')
    symbols = [(1., 0.)] if differential else []
    bits = bits + [0] * (-len(bits) % width)
    for pos in range(0, len(bits), width):
        idx = 0
        for bit in bits[pos:pos+width]:
            idx = 2 * idx + bit
        i, q = points[idx]
        if differential:
            a, b = symbols[-1]
            i, q = a*i - b*q, a*q + b*i
        symbols.append((i, q))
    return symbols


def demodulate(symbols, scheme):
    width, points = constellation(scheme)
    differential = scheme in ('dbpsk', 'dqpsk')
    bits = []
    for n in range(1 if differential else 0, len(symbols)):
        i, q = symbols[n]
        if differential:
            a, b = symbols[n-1]
            i, q = a*i + b*q, a*q - b*i
        best = 0
        distance = 1e30
        for idx, (x, y) in enumerate(points):
            d = (i-x)*(i-x) + (q-y)*(q-y)
            if d < distance:
                best, distance = idx, d
        for shift in range(width-1, -1, -1):
            bits.append((best >> shift) & 1)
    return bits


def random_stream(cfg, index, attempt, stream):
    # Mix the frame index before the first draw, including one-draw loss and jitter streams.
    state = cfg[12] + index*1009 + attempt*9176 + stream*65537
    for _ in range(2):
        state = ((state ^ (state >> 16)) * 0x45d9f3b) & 0xffffffff
    state = (state ^ (state >> 16)) % 2147483647 or 1
    while True:
        state = (state * 16807) % 2147483647
        yield state / 2147483647


def fault(cfg, index, attempt):
    delta = index + 1 - cfg[6]
    period = cfg[7]
    if delta >= 0 and (delta == 0 or period and delta % period == 0) and cfg[8] in (0, attempt):
        return cfg[5]
    return 0


def drop_data(cfg, index, attempt):
    return next(random_stream(cfg, index, attempt, 4)) < cfg[22] / 1000000


def delay_ms(cfg, index, attempt):
    return cfg[23] + int(next(random_stream(cfg, index, attempt, 5)) * (cfg[24] + 1))


def burst_length(cfg, index, attempt):
    delta = index + 1 - cfg[19]
    period = cfg[20]
    if attempt != 1 or not cfg[18] or delta < 0 or (delta and (not period or delta % period)):
        return 0
    if cfg[21] and period and (delta // period) % 2:
        return cfg[21]
    return cfg[18]


def channel_errors(bits, cfg, index, attempt):
    changed = list(bits)
    if cfg[16]:
        draws = random_stream(cfg, index, attempt, 3)
        probability = cfg[16] / 1000000
        for i in range(len(bits)):
            if next(draws) < probability:
                changed[i] ^= 1
    start = cfg[17] - 1
    for i in range(start, min(start + burst_length(cfg, index, attempt), len(bits))):
        changed[i] ^= 1
    return changed


def pack_wire(values, cfg):
    if cfg[10] == 0:
        return pack_bits(values)
    payload = bytearray()
    if cfg[10] == 1:
        for i, q in values:
            payload.extend(struct.pack('>ff', i, q))
    else:
        scale = (1 << (cfg[11] - 1)) - 1
        for point in values:
            for sample in point:
                value = min(scale, int(abs(sample) * scale + 0.5))
                if sample < 0:
                    value = -value
                if cfg[11] != 8:
                    payload.append((value >> 8) & 255)
                payload.append(value & 255)
    return payload


def unpack_wire(payload, cfg):
    if cfg[10] == 0:
        return unpack_bits(payload, cfg[28])
    if cfg[10] == 1:
        return [struct.unpack('>ff', payload[i:i+8]) for i in range(0, len(payload), 8)]
    scale = (1 << (cfg[11] - 1)) - 1
    width = 2 if cfg[11] == 8 else 4
    fmt = '>bb' if width == 2 else '>hh'
    symbols = []
    for pos in range(0, len(payload), width):
        i, q = struct.unpack(fmt, payload[pos:pos+width])
        symbols.append((i / scale, q / scale))
    return symbols


def add_awgn(symbols, snr, draws):
    sigma = math.sqrt(0.5 * 10 ** (-snr / 10))
    out = []
    for i, q in symbols:
        radius = math.sqrt(-2 * math.log(next(draws))) * sigma
        theta = 2 * math.pi * next(draws)
        out.append((i + radius * math.cos(theta), q + radius * math.sin(theta)))
    return out


def rotate(symbols, gain, angle):
    a, b = gain * math.cos(angle), gain * math.sin(angle)
    return [(a*i - b*q, a*q + b*i) for i, q in symbols]


def run_steps(steps, cfg, index, attempt, data):
    """Execute one side of a Scratch chain. The receiver only consumes UART samples."""
    capture = cfg[25] in (0, index + 1)
    trace = {'nodes': {}, 'timings_us': {}, 'syndromes': {}, 'viterbi': {}, 'anomaly': False}
    valid = True
    gain, angle = 1., 0.
    bits_rng = random_stream(cfg, index, 1, 1)
    noise_rng = random_stream(cfg, index, attempt, 2)
    for key, kind, a, b, position in steps:
        count = cfg[30 + position]
        start = clock_us() if capture else 0
        source = None
        if kind in ('bit_pattern', 'text'):
            source = unpack_bits(unhexlify(cfg[29]), count)
        elif kind == 'random_bits':
            source = [int(next(bits_rng) < 0.5) for _ in range(count)]
        elif kind == 'pn_bits':
            state = b
            tap = 4 if a == 9 else 1
            for _ in range((index * count) % ((1 << a) - 1)):
                state = (state >> 1) | (((state ^ (state >> tap)) & 1) << (a-1))
            source = pn(count, a, state)[0]
        elif kind == 'crc_append':
            data = data + crc_bits(data, a)
        elif kind == 'crc_check':
            valid = valid and crc_bits(data[:-a], a) == data[-a:]
            data = data[:-a]
        elif kind in ('scramble', 'descramble'):
            mask = pn(len(data), a, b)[0]
            data = [bit ^ m for bit, m in zip(data, mask)]
        elif kind == 'repeat_encode':
            data = [bit for bit in data for _ in range(a)]
        elif kind == 'repeat_decode':
            data = [int(sum(data[i:i+a]) > a // 2) for i in range(0, len(data), a)][:count]
        elif kind == 'hamming_encode':
            data = hamming_encode(data)
        elif kind == 'hamming_decode':
            data, syndromes = hamming_decode(data)
            data = data[:count]
            if any(syndromes):
                trace['anomaly'] = True
            if capture:
                trace['syndromes'][key] = syndromes
        elif kind == 'conv_encode':
            data = conv_encode(data)
        elif kind == 'conv_decode':
            data, history = viterbi(data, capture)
            data = data[:count]
            if capture:
                trace['viterbi'][key] = history
        elif kind == 'interleave':
            data = transpose_bits(data, a)
        elif kind == 'deinterleave':
            data = transpose_bits(data, len(data) // a)[:count]
        elif kind == 'bit_flip':
            data = list(data)
            data[7*(a-1) + b-1] ^= 1
            trace['anomaly'] = True
        elif kind.startswith('mod_'):
            data = modulate(data, kind[4:])
        elif kind == 'attenuation':
            factor = 10 ** (-cfg[14] / 2000)
            data = [(factor*i, factor*q) for i, q in data]
            gain *= factor
        elif kind == 'phase_shift':
            phi = cfg[15] * math.pi / 18000
            data = rotate(data, 1., phi)
            angle += phi
        elif kind == 'awgn':
            data = add_awgn(data, cfg[13] / 100, noise_rng)
        elif kind.startswith('demod_'):
            if a and (gain != 1. or angle):
                data = rotate(data, 1. / gain, -angle)
            data = demodulate(data, kind[6:])[:count]
        elif kind == 'board_errors':
            damaged = channel_errors(data, cfg, index, attempt)
            if damaged != data:
                trace['anomaly'] = True
            data = damaged
        elif kind not in ('uart_link', 'ideal', 'sink'):
            raise ValueError('Unsupported board block')
        if source is not None:
            data = data + source
            trace['source'] = data
        if capture:
            trace['timings_us'][key] = elapsed_us(clock_us(), start)
            trace['nodes'][key] = source if source is not None else data
    trace['anomaly'] = trace['anomaly'] or not valid
    return data, trace, valid
