"""Follow one source bit through the retained arrays of the desktop modem."""
import numpy as np

from src import communications as c
from src.communication_workbench_v0412 import run_document

DATA_POSITIONS = (2, 4, 5, 6)
BASE = {'hamming_encode', 'hamming_decode', 'bit_flip', 'interleave', 'deinterleave',
        'mod_bpsk', 'mod_qpsk', 'mod_qam16', 'demod_bpsk', 'demod_qpsk', 'demod_qam16',
        'phase_shift', 'attenuation', 'dropout', 'ideal', 'awgn', 'sink', 'uart_loopback', 'uart_link'}


def _word(values):
    return ''.join(str(int(v)) for v in values)


def _point(z):
    return [float(z.real), float(z.imag)]


def _symbols(scheme, pos, transmitted, observed, decisions, rate):
    """Use the receiver's actual compensated input, including samples outside the preview."""
    labels, points = c.constellation(scheme)
    j, lane = divmod(pos, labels.shape[1])
    tx, rx = transmitted[j], decisions[j]
    sent, decided = int(np.argmin(abs(tx - points))), int(np.argmin(abs(rx - points)))
    lo, hi = max(0, j - 8), min(len(transmitted), j + 9)
    return dict(scheme=scheme, number=j+1, lane=lane+1, time_s=j/rate, tx=_point(tx),
                rx=_point(observed[j]), decision=_point(rx), delta=_point(rx-tx),
                sent=_word(labels[sent]), decided=_word(labels[decided]), chosen=_point(points[decided]),
                ideal=[_point(z) for z in points],
                cloud=[_point(z) for z in decisions[::max(1, (len(decisions)+383)//384)]],
                window=dict(start=lo+1, tx=[_point(z) for z in transmitted[lo:hi]],
                            rx=[_point(z) for z in observed[lo:hi]],
                            decision=[_point(z) for z in decisions[lo:hi]]))


def trace(payload):
    doc = payload.get('document')
    if not isinstance(doc, dict) or not isinstance(doc.get('program'), dict):
        raise ValueError('请选择一个可运行的通信工程。')
    if doc.get('graph'):
        raise ValueError('逐位追踪请选择单路收发链路。并行接收可拖动多只编号探针同步观察。')
    compiled = c.build(doc['program'])
    if payload.get('token') is not None and payload['token'] != compiled['token']:
        raise ValueError('工程已变化，请重新运行后追踪。')
    blocks = compiled['program']['blocks']
    if compiled['source_kind'] != 'digital' or blocks[0]['kind'] == 'iq_source' or any(
            b['kind'] not in BASE and b['kind'] not in c.SOURCES for b in blocks):
        raise ValueError('逐位追踪支持 BPSK、QPSK、16QAM 或单帧 UART，可搭配 Hamming(7,4)、交织和指定位翻转。')
    if compiled.get('online') or any(b['kind'] == 'uart_link' and (
            b['params'].get('frames', 1) > 1 or b['params'].get('fault') or b['params'].get('arq'))
            for b in blocks):
        raise ValueError('请在单帧模式下追踪。')

    decisions = []

    def capture(ctx):
        def observe(block, symbols, scheme):
            decisions.append(symbols)
            return symbols
        ctx.on_decision_samples = observe

    contexts = []
    run = run_document(doc, contexts=contexts, on_context=capture)
    result, values = run['result'], contexts[0].values
    original, received = result['sink']['reference'], result['sink']['values']
    errors = [j+1 for j, (a, b) in enumerate(zip(original, received)) if a != b]
    bit = payload.get('bit', errors[0] if errors else 1)
    if type(bit) is not int or not 1 <= bit <= len(original):
        raise ValueError(f'请选择第 1 至 {len(original)} 位。')

    j = bit-1
    expected = original[j]
    source_offset = 0
    stages, stack, related = [], [], {j}
    symbol = transmitted = encoded = None
    before = np.asarray(original)
    for b in blocks:
        k, key = b['kind'], b['id']
        after = values[key]
        item = dict(id=key, kind=k, label=c.BLOCKS[k]['label'])
        if k in c.SOURCES:
            if source_offset <= j < source_offset + len(after):
                item.update(position=j-source_offset+1, value=expected, input_position=bit)
                stages.append(item)
            source_offset += len(after)
            continue

        item['input_position'] = j+1
        if k == 'hamming_encode':
            start = (j // 4) * 7
            word = after[start:start+7]
            stack.append((j, word))
            # The decoder can change the selected data bit because of errors elsewhere
            # in its codeword. Track the positions of those contributors as well.
            related = {i//4*7 + DATA_POSITIONS[i%4] for i in related} | set(range(start, start+7))
            j = start + DATA_POSITIONS[j % 4]
            item.update(codeword=start//7+1, word=_word(word), word_position=j-start+1)
        elif k == 'interleave':
            stack.append((j, None))
            columns = b['params']['columns']
            rows = len(after) // columns
            related = {i % columns * rows + i // columns for i in related}
            j = j % columns * rows + j // columns
            item.update(columns=columns, rows=rows)
        elif k.startswith('mod_'):
            transmitted = after
            width = c.constellation(k[4:])[0].shape[1]
            item.update(lane=j%width+1, bits=_word(before[j//width*width:(j//width+1)*width]).ljust(width, '0'))
        elif k.startswith('demod_'):
            symbol = _symbols(k[6:], j, transmitted, before, decisions[0], compiled['program']['symbol_rate'])
            item.update(input_position=symbol['number'], label_bits=symbol['decided'], lane=symbol['lane'])
            item['related_errors'] = [i+1 for i in sorted(related) if after[i] != encoded[i]]
            transmitted = None
        elif k == 'bit_flip':
            changed = result['node_details'][key]
            item.update(changed=changed)
            pos = (changed['codeword']-1)*7 + changed['position']
            item['related_errors'] = [pos] if pos-1 in related and after[pos-1] != encoded[pos-1] else []
        elif k == 'deinterleave':
            j, _ = stack.pop()
            columns = b['params']['columns']
            rows = len(before) // columns
            related = {i % rows * columns + i // rows for i in related}
            encoded = encoded.reshape(columns, -1).T.ravel()[:len(after)]
        elif k == 'hamming_decode':
            start = j//7*7
            word = before[start:start+7]
            syndrome = int(result['node_details'][key]['syndromes'][start//7])
            corrected = word.copy()
            if syndrome:
                corrected[syndrome-1] ^= 1
            j, sent = stack.pop()
            item.update(codeword=start//7+1, word_position=DATA_POSITIONS[j%4]+1,
                        word=_word(word), syndrome=syndrome, corrected=_word(corrected), sent=_word(sent),
                        wrong=(np.flatnonzero(word != sent)+1).tolist(),
                        remaining=(np.flatnonzero(corrected != sent)+1).tolist())
            related = {i//7*4 + DATA_POSITIONS.index(i%7) for i in related if i%7 in DATA_POSITIONS}
            encoded = encoded.reshape(-1, 7)[:, DATA_POSITIONS].ravel()[:len(after)]

        if k.startswith('mod_') or k in ('uart_loopback', 'uart_link'):
            encoded = before
        if transmitted is not None:
            index = j//width
            item.update(position=index+1, point=_point(after[index]))
            if not k.startswith('mod_'):
                item.update(input_position=index+1, delta=_point(after[index]-before[index]))
        else:
            item.update(position=j+1, value=int(after[j]), mismatch=int(after[j]) != expected)
        stages.append(item)
        before = after

    lo, hi = max(0, bit-13), min(len(original), bit+12)
    return dict(bits=dict(start=lo+1, source=original[lo:hi], sink=received[lo:hi]),
                token=result['token'], input_hash=run['input_hash'], seed=result['seed'],
                count=len(original), bit=bit, sent=expected, received=received[bit-1], errors=errors,
                first_error=next((s['id'] for s in stages if s.get('related_errors') or s.get('mismatch')), None),
                first_bit_error=next((s['id'] for s in stages if s.get('mismatch')), None),
                stages=stages, symbol=symbol)
