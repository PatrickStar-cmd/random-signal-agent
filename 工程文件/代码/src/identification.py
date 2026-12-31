"""Paired waveform identification. Each split starts with a fresh model history."""
import base64
import binascii
import hashlib
import json
import numpy as np
from scipy import signal

from src import communications as c, communication_waveform_v049 as wave


MAX_ROWS = 600_000


def coefficients(q):
    total = ((q['order'] + 1) // 2) * q['depth']
    try:
        pairs = np.array(json.loads(q['coefficients']), dtype=float)
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError('复系数请填写 [[实部,虚部],...]。') from exc
    if pairs.shape != (total, 2) or not np.isfinite(pairs).all():
        raise ValueError(f'按记忆深度和阶数填写 {total} 对有限复系数。')
    return pairs[:, 0] + 1j * pairs[:, 1]


def apply_model(q, inputs, state):
    """Shared by the Scratch execution engine and the held-out test."""
    z = np.asarray(inputs, complex) * q['drive']
    d = q['depth']
    history = state.get('history', np.zeros(d - 1, complex))
    output = wave.basis(z, q['order'], d, history) @ coefficients(q)
    if d > 1:
        state['history'] = np.concatenate((history, z))[-(d - 1):].copy()
    if not np.isfinite(output).all():
        raise ValueError('模型输出超出数值范围，请缩小输入。')
    return output


def _source(p):
    if p.get('source') == 'demo':
        rng = np.random.default_rng(700)
        x = .3 * (rng.normal(size=4096) + 1j*rng.normal(size=4096))
        y = wave.pa_model(x, dict(cubic=-.16, quintic=.02, memory=.18, depth=5, backoff_db=0))
        y += .002 * (rng.normal(size=len(x)) + 1j*rng.normal(size=len(x)))
        return x, y, 48000, '合成功放'
    rate = c.numeric(p.get('sample_rate'), '采样率', 1e-9, 1e12)
    if p.get('source') == 'capture':
        rows = p.get('channels')
        if not isinstance(rows, list) or len(rows) != 2:
            raise ValueError('接入 A 输出和 B 输入两路采样。')
        y, x = (np.asarray(ch['i'], float) + 1j*np.asarray(ch.get('q', 0), float) for ch in rows)
    elif p.get('source') == 'csv':
        try:
            raw = base64.b64decode(p['pairs'], validate=True)
            x, y = np.frombuffer(raw, dtype='<c8').reshape(-1, 2).T.astype(complex)
        except (KeyError, TypeError, ValueError, binascii.Error) as exc:
            raise ValueError('请导入成对的输入和输出采样。') from exc
    else:
        raise ValueError('请选择辨识数据。')
    if x.ndim != 1 or x.shape != y.shape or not 64 <= len(x) <= MAX_ROWS:
        raise ValueError('两路需要等长的 64 到 600000 个采样点。')
    if not (np.isfinite(x).all() and np.isfinite(y).all()):
        raise ValueError('请选择连续且数值有效的采样区间。')
    return x, y, rate, str(p.get('name') or '双通道采样')[:90]


def _align(x, y, lag):
    """Positive lag means output is late. Do not cross the split boundaries."""
    return x[max(0, -lag):len(x)-max(0, lag)], y[max(0, lag):len(y)+min(0, lag)]


def _lag(x, y):
    limit = min(128, len(x)//4)
    r = signal.correlate(y-y.mean(), x-x.mean(), mode='full')
    return int(np.argmax(abs(r[len(x)-1-limit:len(x)+limit]))) - limit


def _score(y, predicted):
    energy = np.vdot(y, y).real
    if energy <= 0:
        raise ValueError('输出采样需要包含有效信号。')
    error = y - predicted
    return float(10*np.log10(max(float(np.vdot(error, error).real/energy), 1e-30)))


def _fit(x, y, a, b, order, depth, warmup, peak):
    # Scale the basis during the solve, then store coefficients in original units.
    cols = ((order + 1)//2)*depth
    if len(x) - warmup < cols:
        return None
    basis = wave.basis(x/peak, order, depth)[warmup:]
    coeff, _, rank, _ = np.linalg.lstsq(basis, y[warmup:], rcond=None)
    if rank < cols:
        return None
    train = _score(y[warmup:], basis @ coeff)
    coeff /= np.tile(peak**np.arange(1, order+1, 2), depth)
    val = _score(b[warmup:], wave.basis(a, order, depth)[warmup:] @ coeff)
    return dict(order=order, depth=depth, terms=cols, train=train, validation=val,
                coefficients=json.dumps(np.column_stack((coeff.real, coeff.imag)).tolist(), separators=(',', ':')))


def _verify(x, y, q, warmup, threshold, start):
    # A fresh accumulator is used per recording. Within a recording history is continuous.
    state = {}
    yhat = np.concatenate([apply_model(q, x[i:i+4096], state) for i in range(0, len(x), 4096)])
    x, y, yhat = (v[warmup:] for v in (x, y, yhat))
    high = abs(x) >= threshold
    energy = abs(y-yhat)**2
    total = energy.sum()
    share = float(energy[high].sum()/total) if total else 0.
    width = min(64, len(energy))
    prefix = np.r_[0., np.cumsum(energy)]
    windows = prefix[width:] - prefix[:-width]
    first = int(windows.argmax())
    hotspot = dict(first=first, width=width, share=float(windows[first]/total) if total else 0.)
    traces = np.column_stack((x, y, yhat)).astype('<c8')
    return dict(test=_score(y, yhat), start=start+warmup, count=len(x),
                worst=int(energy.argmax()), high_fraction=float(high.mean()),
                threshold=threshold, high_error_share=share, hotspot=hotspot,
                trace=base64.b64encode(traces.tobytes()).decode('ascii'))


def run(payload):
    """Fit on the training split, choose on validation and score a frozen model separately."""
    x, y, fs, name = _source(payload)
    n = len(x)
    ends = payload.get('ends', [3*n//5, 4*n//5])
    if not isinstance(ends, list) or len(ends) != 2:
        raise ValueError('请指定训练和验证的结束位置。')
    t = c.numeric(ends[0], '训练长度', 16, n-32, True)
    v = c.numeric(ends[1], '测试起点', t+16, n-16, True)
    origin = c.numeric(payload.get('origin', 0), '原始起点', 0, 2**53-1, True)
    lag = payload.get('lag', 0)
    if lag == 'auto':
        lag = _lag(x[:t], y[:t])
    lag = c.numeric(lag, '输出延迟', -4096, 4096, True)
    depth = c.numeric(payload.get('depth', 5), '记忆深度', 1, 16, True)
    warmup = depth - 1
    if min(t, v-t, n-v) - abs(lag) - warmup < 8:
        raise ValueError('请延长各段采样，给对齐与记忆预热留出余量。')
    train_x, train_y = _align(x[:t], y[:t], lag)
    peak = float(abs(train_x).max())
    if not 1e-15 <= peak <= 1e15:
        raise ValueError('请核对输入幅度或采集激励。')
    digest = hashlib.sha256()
    for a in (x[:v], y[:v]):
        digest.update(a.astype('<c16', copy=False).tobytes())
    digest.update(json.dumps([t,v,fs,lag,depth]).encode())
    identity = digest.hexdigest()
    if payload.get('op', 'fit') == 'fit':
        val_x, val_y = _align(x[t:v], y[t:v], lag)
        candidates = [(1,1),(1,depth),(5,1),(9,1),(3,depth),(5,depth),(7,depth)]
        models = []
        for order, d in dict.fromkeys(candidates):
            row = _fit(train_x, train_y, val_x, val_y, order, d, warmup, peak)
            if row is not None:
                models.append(row)
        if not models:
            raise ValueError('训练输入能量不足，请更换激励。')
        selected = min(range(len(models)), key=lambda i: models[i]['validation'])
        return dict(models=models, selected=selected, identity=identity, name=name,
                    rate_hz=fs, origin=origin, lag=lag, warmup=warmup, sizes=[t,v-t,n-v], peak=peak)
    if payload.get('op') != 'verify' or payload.get('identity') != identity:
        raise ValueError('训练数据或对齐参数已更改，请重新拟合。')
    model = payload.get('model')
    if not isinstance(model, dict):
        raise ValueError('请选择已拟合的模型。')
    q = dict(source=name+'  '+identity[:12], rate_hz=fs, peak=peak, drive=1,
             order=model.get('order'),depth=model.get('depth'),coefficients=model.get('coefficients'))
    kinds = ['random_bits','mod_qpsk','tx_ofdm','tx_identified_model','complex_awgn','rx_ofdm','demod_qpsk','sink']
    program = c.preset(kinds,{3:q,4:{'snr_db':40}})
    program = c.build(program)['program']
    if q['depth'] > depth:
        raise ValueError('模型深度超出拟合设置。')
    tx, ty = _align(x[v:], y[v:], lag)
    threshold = float(np.quantile(abs(train_x[warmup:]), .95))
    result = _verify(tx, ty, q, warmup, threshold, origin+v+max(0,lag))
    result['test_id'] = hashlib.sha256(np.column_stack((tx,ty)).astype('<c16').tobytes()).hexdigest()
    # The new OFDM demonstration scales its excitation to the training range.
    program['blocks'][3]['params']['drive'] = max(1e-15, peak/4)
    result['program'] = program
    return result
