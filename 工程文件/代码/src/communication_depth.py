"""Frame-wide, one-based links between retained transmitter and receiver observations."""
import copy
import re
from collections import Counter

import numpy as np

from src import communication_codecs as codecs, communication_dsp as dsp
from src import communication_polar as polar, communications as c
from src import communication_workbench_v0412 as wb
from src.communication_bit_trace import DATA_POSITIONS, BASE
from src.communication_link_diagnosis import causes


def _digits(values):
    return (np.asarray(values, np.uint8) + 48).tobytes().decode('ascii')


def _hard(values):
    return (values < 0).astype(np.uint8) if values.dtype.kind == 'f' else values


def _codes(text):
    return np.frombuffer(text.encode('ascii'), np.uint8) - 48


def _positions(mask):
    return (np.flatnonzero(mask) + 1).tolist()


def _hist(values):
    return sorted(Counter(values.tolist()).items())


def _bursts(errors, window):
    """Continuous runs and inter-error spacing use transmitted order."""
    edges = np.diff(np.r_[0, errors, 0])
    lengths = np.flatnonzero(edges < 0) - np.flatnonzero(edges > 0)
    w = min(window, len(errors))
    cum = np.r_[0, errors.cumsum()]
    rates = (cum[w:] - cum[:-w]) / w
    peak = int(rates.argmax())
    return dict(count=int(errors.sum()), lengths=_hist(lengths), longest=int(lengths.max(initial=0)),
                gaps=_hist(np.diff(np.flatnonzero(errors))), window=w,
                start=peak + 1, peak=float(rates[peak]), rates=rates.round(7).tolist())


def _confidence(symbols, scheme, sent, received, selected):
    """Margins are geometric distances to nearest Voronoi boundaries."""
    labels, ideal = dsp.constellation(scheme)
    width = labels.shape[1]
    decision = _hard(received)
    errors = sent != decision
    wrong = np.pad(errors, (0, -len(errors) % width)).reshape(-1, width).any(1)
    if len(symbols) != len(wrong):
        raise ValueError('请选择按符号对齐的星座解调器。')
    # PSK and square QAM have a common nearest-neighbour distance.
    step = float(abs(ideal[0] - ideal[1:]).min())
    if scheme == 'psk8':
        angle = np.pi / 8
        margin = abs(symbols) * np.sin(angle - abs((np.angle(symbols / ideal[0]) + angle) % (2*angle) - angle))
        xcuts, ycuts = [], []
    else:
        def cuts(values):
            levels = np.unique(values)
            return (levels[:-1] + levels[1:]) / 2
        xcuts, ycuts = cuts(ideal.real), cuts(ideal.imag)
        dx = abs(symbols.real[:, None] - xcuts).min(1)
        dy = abs(symbols.imag[:, None] - ycuts).min(1, initial=np.inf)
        margin = np.minimum(dx, dy)
    weak = margin < step / 8
    is_soft = received.dtype.kind == 'f'
    if is_soft:
        llr = received
        model = '软解调器原始 LLR'
    else:
        tx = dsp.map_bits(sent, scheme)[0]
        variance = max(float(np.mean(abs(symbols-tx)**2)), 1e-12)
        llr = np.concatenate([dsp.soft_demod(z, scheme, variance) for z in np.array_split(symbols, max(1, len(symbols)//2048))])[:len(sent)]
        model = '判决残差估计噪声功率  Max Log LLR'
    bands = np.digitize(abs(llr), [1, 2, 4, 8, 16])
    bins = []
    for i, name in enumerate(['0 至 1', '1 至 2', '2 至 4', '4 至 8', '8 至 16', '≥ 16']):
        mask = bands == i
        bins.append(dict(label=name, total=int(mask.sum()), errors=int(errors[mask].sum())))
    number = selected // width
    return dict(scheme=scheme, width=width, model=model, bins=bins,
                xcuts=list(xcuts), ycuts=list(ycuts), i=symbols.real.round(7).tolist(), q=symbols.imag.round(7).tolist(),
                llr=llr.round(6).tolist(), ideal=[[float(z.real), float(z.imag), _digits(label)] for z, label in zip(ideal, labels)],
                margin=margin.round(7).tolist(), weak=_digits(weak), errors=_digits(wrong), threshold=step/8,
                wrong=int(wrong.sum()), risk=int(weak.sum()), risk_errors=int((weak & wrong).sum()),
                number=number+1, lane=selected % width+1,
                i_margin=float(dx[number]) if len(xcuts) else None, q_margin=float(dy[number]) if len(ycuts) else None)


def _encode_layout(kind, params, owners, length, selected):
    """A parity cell opens its group, a padding cell has owner zero.
    For a transform code the locator is an anchor, not a systematic data position.
    """
    count = len(owners)
    if kind == 'interleave':
        columns = params['columns']
        out = np.pad(owners, (0, length-count)).reshape(-1, columns).T.ravel()
        return out, selected % columns * (length//columns) + selected//columns
    if kind == 'repeat_encode':
        return np.repeat(owners, params['factor']), selected * params['factor']
    if kind == 'conv_encode':
        return np.r_[np.repeat(owners, 2), np.zeros(4, int)], 2 * selected
    if kind in ('crc_append', 'scramble'):
        out = np.pad(owners, (0, length-count), constant_values=owners[0])
        return out, selected
    if kind == 'puncture':
        keep = codecs.puncture_mask(count, params['rate'])
        return owners[keep], min(length-1, int(keep[:selected].sum()))
    if kind == 'polar_encode':
        n, k, size = polar.dimensions(params)
        indices = polar.information(n, k, params['design'])[:size]
    elif kind == 'ldpc_encode':
        n, size, indices = 128, 64, np.arange(64)
    elif kind == 'hamming_encode':
        n, size, indices = 7, 4, np.array(DATA_POSITIONS)
    else:
        raise ValueError('深度追踪支持 Hamming、重复码、卷积码、LDPC、Polar、CRC、扰码、打孔和交织。')
    groups = np.pad(owners, (0, -count % size)).reshape(-1, size)
    out = np.repeat(groups[:, :1], n, axis=1)
    out[:, indices] = groups
    return out.ravel(), int(selected // size * n + indices[selected % size])


def _affected(kind, params, data, encoded, index):
    """Counterfactual code positions from flipping one encoder input."""
    if kind == 'conv_encode':
        return (2 * index + np.array([1, 2, 3, 5, 6])).tolist()
    if kind == 'repeat_encode':
        start = index*params['factor']+1
        return list(range(start, start+params['factor']))
    if kind == 'polar_encode':
        n, _, size = polar.dimensions(params)
    elif kind == 'ldpc_encode':
        n, size = 128, 64
    elif kind == 'hamming_encode':
        n, size = 7, 4
    else:
        return []
    group, pos = divmod(index, size)
    flipped = data[group*size:(group+1)*size].copy()
    flipped[pos] ^= 1
    word = c.hamming_encode(flipped) if kind=='hamming_encode' else codecs.encode(kind, flipped, params)
    start = group*n
    return [start+i for i in _positions(word != encoded[start:start+n])]


def _change(source, before, after):
    old = source != before
    new = source != after
    states = np.select([old & new, old, new], [1, 2, 3], 0)
    return dict(before=int(old.sum()), after=int(new.sum()), saved=int((old & ~new).sum()),
                added=int((new & ~old).sum()), remaining=int((new & old).sum()),
                gain=int(old.sum()-new.sum()), status=_digits(states))


def _hamming(data, encoded, received, after, index, owners):
    word_index, offset = divmod(index, 4)
    sent = encoded.reshape(-1, 7)
    rx = received.reshape(-1, 7)
    _, syndrome = c.hamming_decisions(received)
    wrong = sent != rx
    counts = wrong.sum(1)
    corrected = rx.copy()
    rows = np.flatnonzero(syndrome)
    corrected[rows, syndrome[rows]-1] ^= 1
    bad = (corrected != sent).any(1)
    before = rx[:, DATA_POSITIONS].ravel()[:len(data)]
    labels = np.select([counts == 0, ~bad, syndrome == 0], [0, 1, 3], 2)
    current = int(syndrome[word_index])
    item = dict(word=word_index+1, position=DATA_POSITIONS[offset]+1, syndrome=current, sent=_digits(sent[word_index]),
                received=_digits(rx[word_index]), corrected=_digits(corrected[word_index]),
                wrong=_positions(wrong[word_index]), left=_positions(corrected[word_index] != sent[word_index]))
    stats = dict(words=len(sent), histogram=_hist(counts), single=int((counts == 1).sum()), multiple=int((counts >= 2).sum()),
                 corrected=int((labels == 1).sum()), miscorrected=int((labels == 2).sum()), missed=int((labels == 3).sum()),
                 failed=int(bad.sum()), labels=_digits(labels), owner=owners[::4].tolist(), selected=item)
    return stats, before, [
        f"第 {item['word']} 码字  {item['sent']}   目标码位 {item['position']}",
        f"收到 {item['received']}   错位 {item['wrong'] or '无'}",
        f"综合征 {current}   " + (f"翻转第 {current} 位" if current else '直接保留'),
        f"纠正后 {item['corrected']}   残留错位 {item['left'] or '无'}",
        f"信息位 {int(data[index])} → {int(before[index])} → {int(after[index])}"]


def _decode_steps(block, target, sent, received, after, index, owners):
    kind, q = block['kind'], block['params']
    hard = _hard(received)
    steps, fields, before = [], {}, None
    if kind == 'hamming_decode':
        fields['hamming'], before, steps = _hamming(target, sent, hard, after, index, owners)
    if kind == 'repeat_decode':
        copies = hard.reshape(-1, q['factor'])
        group = copies[index]
        before = copies[:, 0]
        steps = [f"副本 {j+1}  判决 {v}   累计 {int(group[:j+1].sum())} 票为 1" for j, v in enumerate(group)]
        steps.append(f"多数表决  {int(group.sum())} / {len(group)} 票为 1   结果 {after[index]}")
        fields['reference'] = '首个副本'
    if kind in ('conv_decode', 'conv_soft_decode'):
        soft = kind == 'conv_soft_decode'
        fn = codecs.soft_viterbi if soft else c.viterbi_decode
        bits, trace = fn(received, True, window=(max(0, index-5), index+7))
        fields['viterbi'] = trace
        if soft:
            # Preserve erased depunctured slots as neutral evidence in both decoders.
            before = codecs.soft_viterbi(np.sign(received)) if np.any(received==0) else c.viterbi_decode(hard)
            fields['reference'] = '硬判决 Viterbi'
        steps.append(f"第 {index+1} 步送出 { _digits(sent[2*index:2*index+2]) }   状态顺序 00 01 10 11")
        for row in trace['history']:
            scores = '  '.join('∞' if s is None else f'{s:.4g}' for s in row['scores'])
            steps.append(f"第 {row['step']} 步   路径代价 {scores}   前驱 {_digits(row['predecessors'])}")
        for row in reversed(trace['survivor']):
            steps.append(f"回溯第 {row['step']} 步   状态 {row['state']:02b}   输出 {row['bit']}")
        steps.append(f"第 {index+1} 位   发送 {target[index]}   译码 {bits[index]}")
    if kind == 'ldpc_decode':
        position, lane = divmod(index, 64)
        before = hard.reshape(-1, 128)[:, :64].ravel()[:len(target)]
        history = []
        def record(iteration, llr, syndrome):
            v = float(llr[position, lane])
            failed = int(syndrome[position].sum())
            history.append(dict(iteration=iteration, llr=v, failed=failed))
            steps.append(f'迭代 {iteration}   LLR {v:.5g}   判决 {int(v < 0)}   本码字违反 {failed} 项校验')
        steps.append(f'第 {position+1} 码字   第 {lane+1} 位   输入 LLR {received[position*128+lane]:.5g}')
        codecs.ldpc_decode(received, q['iterations'], q['scale'], observe=record)
        fields['ldpc'] = history
    if kind == 'polar_decode':
        n, k, size = polar.dimensions(q)
        locations = polar.information(n, k, q['design'])
        group, local = divmod(index, size)
        u = int(locations[local])
        samples = np.clip(received[group*n:(group+1)*n], -120, 120)
        history = []
        steps.append(f'第 {group+1} 码字   数据位 {local+1} 对应极化输入 u[{u+1}]')
        def prune(i, candidates, kept):
            if i < u:
                return
            correct = sum(int(bits[u] == target[index]) for _, bits in kept)
            history.append(dict(step=i+1, candidates=len(candidates), kept=len(kept), correct=correct, metric=float(kept[0][0])))
            steps.append(f'极化位 {i+1}   候选 {len(candidates)}   保留 {len(kept)}   目标位正确 {correct}   最小代价 {kept[0][0]:.4g}')
        bits, result = polar.decode_word(samples, locations, 1 if q['method'] == 0 else q['list_size'], observe=prune)
        steps.append(f"CRC {'通过' if result['crc_pass'] else '校验失败'}   最终选择 {bits[local]}")
        fields['polar'] = history
    if kind == 'crc_check':
        width = q['width']
        expected = codecs.crc(hard[:-width], width)
        passed = bool(np.array_equal(expected, hard[-width:]))
        errors = _positions(sent[:-width] != hard[:-width])
        fields['crc'] = dict(passed=passed, errors=errors, check_errors=_positions(sent[-width:] != hard[-width:]))
        steps = [f'数据差错 {len(errors)} 位   接收校验 {_digits(hard[-width:])}',
                 f'按接收数据重算 CRC-{width}   {_digits(expected)}',
                 ('通过' if passed else '检出差错') + f'   目标位置 {index+1}   接收 {after[index]}']
    if before is not None:
        fields['change'] = _change(target, before, after)
        fields['change']['before_bits'] = _digits(before)
        fields.setdefault('reference', '译码前数据位')
    return dict(id=block['id'], kind=kind, label=c.BLOCKS[kind]['label'], steps=steps,
                error_count=int((hard!=sent).sum()), index=index+1, **fields)

def _branch(name, source, bits, selected, context=None, stages=()):
    output = np.asarray(bits, np.uint8)
    if output.shape != source.shape:
        raise ValueError('两侧接收机需要相同长度的信息位。')
    rows = [f'发送位 {selected+1}   {source[selected]}']
    if context:
        for label, position in stages:
            row = next((v for v in context.observations if v['kind'] == label), None)
            if row and position < row['count']:
                value = context.values[row['id']][position]
                rows.append(f"{row['label']}   第 {position+1} 位   {value:.5g}")
    rows.append(f'交付位 {selected+1}   {output[selected]}')
    return dict(name=name, bits=_digits(output), errors=int((source!=output).sum()), steps=rows)


def _verify_interleaver(doc, source_hash):
    """Use the same seed for actual matched encoder/decoder runs."""
    result = []
    for columns in (1, 2, 4, 8, 16, 32, 64):
        candidate = copy.deepcopy(doc['program'])
        blocks = candidate['blocks']
        pair = [b for b in blocks if b['kind'] in ('interleave', 'deinterleave')]
        if len(pair) > 2:
            raise ValueError('深度对照请选择一对交织器。')
        if pair:
            if columns == 1:
                candidate['blocks'] = [b for b in blocks if b not in pair]
            else:
                for block in pair:
                    block['params']['columns'] = columns
        elif columns > 1:
            tx = next(i for i,b in enumerate(blocks) if b['kind'].startswith('mod_'))
            rx = next(i for i,b in enumerate(blocks) if b['kind'].startswith(('soft_', 'demod_')))
            for index, kind in [(rx+1, 'deinterleave'), (tx, 'interleave')]:
                blocks.insert(index, dict(id='depth-'+kind, kind=kind, params=dict(columns=columns)))
        obs = wb.run_document(candidate)
        if obs['source_hash'] != source_hash:
            raise ValueError('交织对照需要相同的信源。')
        m = obs['result']['metrics']
        result.append(dict(columns=columns, errors=m['bit_errors'], ber=m['ber'], coded=m['coded_bit_count']))
    return result


def _describe(record, question):
    change = record.get('change')
    confidence = record.get('confidence')
    h = record.get('hamming')
    metrics = record['metrics']
    bit, total = record['bit'], record['count']
    errors = metrics['bit_errors']
    lines = [f"种子 {record['seed']}   {total} 位中 {errors} 位误码   BER {errors/total:.4%}。"]
    if change:
        lines.append(f"{change['reference']} 有 {change['before']} 位错误，恢复 {change['saved']} 位，新增 {change['added']} 位，净减少 {change['gain']} 位。")
    if h:
        item = h['selected']
        lines.append(f"{h['words']} 个码字中单错 {h['single']} 个，多错 {h['multiple']} 个，误纠 {h['miscorrected']} 个，漏检 {h['missed']} 个。")
        text = f"第 {bit} 位关联第 {item['word']} 码字，发送 {item['sent']}，收到 {item['received']}。"
        if item['wrong']:
            text += "错位序号异或得综合征 " + ' ⊕ '.join(map(str,item['wrong'])) + f" = {item['syndrome']}。"
        if item['syndrome']:
            text += f"翻转第 {item['syndrome']} 个码位后得到 {item['corrected']}，"
            text += f"仍有错位 {item['left']}。" if item['left'] else '成功恢复原码字。'
            if item['position']==item['syndrome'] and item['position'] not in item['wrong']:
                text += f"译码器按单错规则翻转原本正确的码位，导致第 {bit} 位新增错误。"
        elif item['wrong']:
            text += '零综合征使译码器保留了错误码字。'
        lines.append(text)
    burst = record['bursts']['sink']
    lines.append(f"最终最长连续误码 {burst['longest']} 位。{burst['window']} 位窗口的最高 BER 为 {burst['peak']:.3%}，起点 {burst['start']}。")
    if confidence:
        lines.append(f"星座判错 {confidence['wrong']} 个符号，低裕量区包含 {confidence['risk']} 个符号，其中 {confidence['risk_errors']} 个判错。")
    if len(record['branches']) >= 2:
        a, b = (record['branches'][k] for k in record['compare'])
        truth = _codes(record['layers'][0]['bits'])
        wrong_a, wrong_b = _codes(a['bits'])!=truth, _codes(b['bits'])!=truth
        overlap = np.bincount(2*wrong_a + wrong_b, minlength=4).tolist()
        metrics.update(dict(zip(('共同正确','A独立恢复','B独立恢复','共同错误'),overlap)))
        lines.append(f"{a['name']} 与 {b['name']} 各有 {a['errors']}、{b['errors']} 个错误。"
                     f"分别独立恢复 {overlap[1]}、{overlap[2]} 位，共同错误 {overlap[3]} 位。")
    record['summary'] = '\n'.join(lines)
    answer = []
    if re.search('交织|突发', question):
        if 'deinterleaved' in record['bursts']:
            before, after = [record['bursts'][key]['longest'] for key in ('decision','deinterleaved')]
            answer.append(f'判决到解交织，最长误码串从 {before} 位变为 {after} 位。')
        answer.extend(f"{v['columns']} 列  {v['errors']} 位误码" for v in record.get('experiment', []))
        if not record.get('experiment'):
            answer.append('在突发与交织页运行同种子列数对照，按最终误码数选择候选。')
    if '软判决' in question and not any(v['kind']=='conv_soft_decode' for v in record['lessons']):
        answer.append('在工程列表选择软判决 Viterbi，查看同一解调输入下仅软判决恢复的信息位。')
    elif re.search('方案|分支|接收机|软判决|哪些位|挽救', question) and len(record['branches']) >= 2:
        src = record['layers'][0]['bits']
        for branch, other in [(a,b), (b,a)]:
            restored = [i+1 for i,(v,w,t) in enumerate(zip(branch['bits'],other['bits'],src)) if v==t and w!=t]
            answer.append(f"{branch['name']} 独立恢复 {len(restored)} 位。前 24 个位置 {restored[:24] or '无'}。")
    if h and re.search('码字|误纠|分布|集中|新增', question):
        wrong = [i+1 for i,v in enumerate(h['labels']) if v in '23']
        answer.append(f"有残留差错的码字共 {len(wrong)} 个，编号 {'、'.join(map(str,wrong[:32])) or '无'}" + (' 等。' if len(wrong)>32 else '。'))
    if confidence and re.search('判决|星座|调制|误码|哪', question):
        n = confidence['number']
        answer.append(f"所选位置关联第 {n} 个符号，判决裕量 {confidence['margin'][n-1]:.5g}，"
                      + ('该符号存在判错。' if confidence['errors'][n-1]=='1' else '该符号判决正确。'))
    if record.get('diagnosis'):
        answer.append(record['diagnosis']['summary'])
    record['answer'] = '\n'.join(answer+lines)


def run(payload):
    doc = wb.build_document(payload.get('document'))['document']
    graph = doc.get('graph')
    blocks = doc['program']['blocks']
    if blocks[0]['kind']=='iq_source' or any(b['kind']=='uart_link' and (
            b['params']['frames']>1 or b['params']['fault'] or b['params']['arq']) for b in blocks):
        raise ValueError('请选择有发送参考的单帧仿真工程。')
    contexts, symbols = [], {}
    def observe(ctx):
        def collect(block, samples, scheme):
            symbols[ctx.scope] = samples
            return samples
        ctx.on_decision_samples = collect
        if ctx.scope=='tail' and graph['merge']['domain']=='llr':
            symbols['tail'] = ctx.resume['variables']['decision_symbols']
    experiment = wb.run_document(doc, contexts=contexts, on_context=observe)
    result, ctx = experiment['result'], contexts[-1]
    values = ctx.values
    blocks = ctx.compiled['program']['blocks']
    if result['sink']['kind'] != 'digital':
        raise ValueError('请使用数字信源与数字信宿，例如 Hamming QPSK。')
    source = np.asarray(result['sink']['reference'], np.uint8)
    sink = np.asarray(result['sink']['values'], np.uint8)
    errors = source != sink
    question = str(payload.get('question',''))[:600]
    selected = re.search(r'第\s*(\d{1,8})\s*(?:个信息|信息|个)?位', question)
    bit = int(selected.group(1)) if selected else payload.get('bit', int(np.argmax(errors))+1)
    window = payload.get('window', 32)
    if type(bit) is not int or not 1 <= bit <= len(source):
        raise ValueError(f'信息位序号应在 1 至 {len(source)} 之间。')
    if type(window) is not int or not 1 <= window <= 32768:
        raise ValueError('滑动窗口应为 1 至 32768 位。')
    metrics = dict(bit_count=len(source), bit_errors=int(errors.sum()), ber=float(errors.mean()), 信息位=bit)
    layers, stack, lessons, stages = [], [], [], []
    bursts = {'sink':_bursts(errors, window)}
    record = dict(bit=bit, count=len(source), seed=experiment['seed'], input_hash=experiment['input_hash'],
                  metrics=metrics, layers=layers, lessons=lessons, bursts=bursts, question=question,
                  traceable=not graph and all(b['kind'] in BASE or b['kind'] in c.SOURCES for b in blocks))
    owners = np.arange(1, len(source)+1)
    index = bit-1
    def layer(key, title, bits, status=None, mapping=None, position=None):
        owner = owners if mapping is None else mapping
        states = np.zeros(len(owner), np.uint8) if status is None else status
        row = dict(key=key, title=title, status=_digits(np.where(owner==0, 5, states)), owner=owner.tolist(),
                   index=(index if position is None else position)+1)
        if bits is not None:
            row['bits'] = _digits(_hard(bits))
        layers.append(row)
        return row
    layer('source','原始信息',source)
    before = source
    baseline = None
    actual = None
    for block in blocks:
        kind, params = block['kind'], block['params']
        if kind in c.SOURCES:
            continue
        after = values[block['id']]
        if kind in c.ENCODERS:
            stack.append((before, after, owners, index))
            owners, index = _encode_layout(kind, params, owners, len(after), index)
            layer(kind, c.BLOCKS[kind]['label'].replace(' 编码', ''), after)['affected'] = _affected(
                kind, params, before, after, stack[-1][-1])
        elif kind.startswith('mod_'):
            actual = before
            scheme = kind[4:]
            if scheme not in ('bpsk', 'qpsk', 'psk8', 'qam16', 'qam64', 'qam256'):
                raise ValueError('请选择 BPSK、QPSK、8PSK、16QAM、64QAM 或 256QAM 链路。')
        elif kind.startswith(('soft_', 'demod_')):
            if graph and graph['merge']['domain']=='llr':
                after = values['merge-output']
            if ctx.scope not in symbols:
                raise ValueError('请选择保留判决采样的单帧仿真工程。')
            obs = _confidence(symbols[ctx.scope], scheme, actual, after, index)
            record['confidence'] = obs
            width = obs['width']
            bad = _hard(after) != actual
            bursts['decision'] = _bursts(bad, window)
            metrics.update(coded_bit_errors=int(bad.sum()), coded_bit_count=len(bad), 低裕量符号=obs['risk'])
            flags = np.where(_codes(obs['errors']), 1, _codes(obs['weak'])*4)
            groups = np.pad(owners, (0, -len(owners)%width)).reshape(-1,width)
            anchor = groups[np.arange(len(groups)), (groups!=0).argmax(1)]
            layer('symbols',scheme.upper()+' 符号',None,flags,anchor,index//width)
            layer(kind,'接收判决',after,np.where(bad,1,np.repeat(flags==4,width)[:len(after)]*4))
            stages.append((kind,index))
        elif kind in ('uart_loopback','uart_link'):
            actual = before
            layer(kind,'UART 接收',after,after!=before)
        elif kind == 'bit_flip':
            layer(kind,'指定翻转',after,after!=stack[-1][1])
        elif kind in c.PAIRS:
            original, sent, old_owners, old_index = stack.pop()
            if kind == 'deinterleave':
                bursts['deinterleaved'] = _bursts(_hard(after)!=original,window)
                record['matrix'] = dict(columns=params['columns'], rows=len(sent)//params['columns'],
                                        tx=_digits(sent), rx=_digits(_hard(before)), owner=owners.tolist(),
                                        selected=index+1, original=old_index+1)
            data = _decode_steps(block, original, sent, before, after, old_index, old_owners)
            owners, index = old_owners, old_index
            if data['steps']:
                lessons.append(data)
            if 'hamming' in data:
                record['hamming'] = data['hamming']
                h = data['hamming']
                metrics.update(单错码字=h['single'], 多错码字=h['multiple'], 误纠码字=h['miscorrected'], 漏检码字=h['missed'])
            if 'change' in data:
                baseline = _codes(data['change']['before_bits'])
                reference = data['reference']
            elif baseline is not None:
                if kind == 'crc_check':
                    baseline = baseline[:len(original)]
                elif kind == 'descramble':
                    baseline = baseline ^ codecs.pn(len(original), params['degree'], params['initial'])
                elif kind == 'deinterleave':
                    baseline = baseline.reshape(params['columns'],-1).T.ravel()[:len(original)]
                else:
                    baseline = None
            status = (_hard(after)!=original).astype(np.uint8)
            if baseline is not None:
                delta = _change(original, baseline, after)
                status = _codes(delta['status'])
            layer(kind, data['label'].split(' ')[0], after,status)
            stages.append((kind,index))
        before = after
    if actual is None:
        raise ValueError('请使用单帧星座调制或 UART 链路。')
    flags = errors.astype(np.uint8)
    branches = []
    if baseline is not None:
        change = _change(source, baseline, sink)
        change['reference'] = reference
        record['change'] = change
        flags = _codes(change['status'])
        metrics.update(恢复位=change['saved'], 新增错位=change['added'], 净恢复=change['gain'])
    layer('sink','最终信息',sink,flags)
    if graph:
        for branch, context in zip(experiment['graph_result']['branches'], contexts):
            branches.append(_branch(branch['name'],source,branch['result']['sink']['values'],index,context,stages))
        branches.append(_branch('汇合结果',source,sink,index,ctx,stages))
    else:
        if baseline is not None:
            branches.append(_branch(reference,source,baseline,index))
        branches.append(_branch('当前接收机',source,sink,index,ctx,stages))
        if payload.get('other'):
            other_ctx = []
            other = wb.run_document(payload['other'], contexts=other_ctx)
            def channel(context):
                obs = next((o for o in reversed(context.observations) if o['kind'] in c.CHANNELS), None)
                return obs and obs['sha256']
            if not channel(ctx) or channel(ctx)!=channel(other_ctx[-1]) or experiment['source_hash']!=other['source_hash']:
                raise ValueError('请选择相同信源和信道采样的对照工程。')
            branches = [branches[-1], _branch('对照接收机', source, other['result']['sink']['values'],index,other_ctx[-1],stages)]
    record['branches'] = branches
    pair = payload.get('compare',[0,1])
    if len(branches)>1:
        if (not isinstance(pair,list) or len(pair)!=2 or
                not all(type(i) is int and 0<=i<len(branches) for i in pair) or pair[0]==pair[1]):
            raise ValueError('请选择两个不同的接收结果。')
        record['compare'] = pair
    record['interleave_trial'] = bool(not graph and 'confidence' in record and all(b['kind']!='bit_flip' for b in blocks))
    if record['interleave_trial'] and (payload.get('experiment') or '交织' in question):
        record['experiment'] = _verify_interleaver(doc, experiment['source_hash'])
    if payload.get('verify') or re.search('相位|频偏|噪声|信道|衰落',question):
        diagnosis = causes(doc)
        record['diagnosis'] = dict(summary=diagnosis['summary'], metric=diagnosis['metric'], rows=[
            dict(title=r['title'], edits=r['edits'], change=r['change']) for r in diagnosis['rows'][:8]])
    _describe(record, question)
    return record
