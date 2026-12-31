"""Clock, analogue front-end and held-out model measurements for joint validation."""
import hashlib
import json

import numpy as np
from scipy import interpolate, optimize, signal

from src import communication_board_online as online, communication_board_wave as board
from src import communication_instruments as instruments, communication_wave_dsp as wave
from src import communications as c, identification as ident


def _iq(values, name):
    z = np.asarray(values, float)
    if z.ndim != 2 or z.shape[1] != 2 or not 64 <= len(z) <= ident.MAX_ROWS or not np.isfinite(z).all():
        raise ValueError(name + '需要 64 到 600000 对有效 I/Q 采样。')
    return z[:, 0] + 1j*z[:, 1]


def _pair(z):
    return [float(z.real), float(z.imag)]


def _array(z):
    return np.column_stack((z.real, z.imag)).tolist()


def _board_frame(record):
    from src.joint_validation import unpack
    compiled, fields, trace = unpack(record)
    w = trace.get('wave')
    if not w:
        raise ValueError('请选择含 PWM 和 ADC 波形的记录。')
    blocks = compiled['program']['blocks']
    link = next(b['id'] for b in blocks if b['kind']=='wave_link')
    sent = trace.get('endpoints',{}).get('tx',{}).get('nodes',{}).get(link, w['sent'])
    return dict(w, sent=sent, rate=fields[1]*fields[5], compiled=compiled, fields=fields,
                swing=fields[4]/100, id=record.get('batch'), settings=record.get('settings', {}))


def _inputs(row):
    tx, rx = row.get('tx_acquisition') or {}, row.get('acquisition') or {}
    rate = c.numeric(row.get('rate'), '发送采样率', 1e-9, 1e12)
    fs = c.numeric(row.get('rx_rate', rate), '接收采样率', 1e-9, 1e12)
    y = _iq(row.get('samples', row.get('y')), '接收端')
    if tx.get('counts'):
        x = (_iq(tx['counts'], '发送端') - complex(*tx['baseline']))/(tx['scale']*tx['swing'])
    else:
        x = _iq(row.get('sent', row.get('x')), '发送端')
    if rate != fs:
        rows, _ = instruments._align([(x, rate, 'TX'), (y, fs, 'RX')], fs)
        x, y = (r[0] for r in rows)
    n = min(len(x), len(y))
    a, b = row.get('valid', [rx.get('valid_start', 0), rx.get('valid_end', n)])
    a = c.numeric(a, '有效起点', 0, n-64, True)
    b = c.numeric(b, '有效终点', a+64, n, True)
    return x[:n], y[:n], fs, a, b


def _clock_demo(p):
    seed = c.numeric(p.get('seed', 7071), '随机种子', 0, 2**32-1, True)
    ppm = c.numeric(p.get('ppm', 100), '相对采样率偏差', -1000, 1000)
    n = c.numeric(p.get('count', 4096), '校准采样数', 128, 65536, True)
    rng = np.random.default_rng(7071)
    f, phase = rng.uniform(-.18, .18, 31), rng.uniform(0, 2*np.pi, 31)

    def analytic(t):
        return np.exp(1j*(2*np.pi*t[:, None]*f + phase)).sum(axis=1)/np.sqrt(len(f))

    t = np.arange(n)
    x = analytic(t)
    y = .84*np.exp(.27j)*analytic((t-3.25)/(1+ppm*1e-6))
    noise = np.random.default_rng(seed).normal(size=(2, n))
    y += .012-.018j + (noise[0]+1j*noise[1])*np.linalg.norm(y)/np.sqrt(2000*n)
    return dict(x=_array(x), y=_array(y), rate=p.get('rate', 800), continuous=True)


def _timing(rate, n, stamps, missed):
    target = np.arange(n)*1e6/rate
    schedule = np.floor(target+.5)
    out = dict(max_error_us=float(abs(schedule-target).max()), local_hz=None, max_jitter_us=None,
               missed=missed, gap=None)
    if stamps is not None:
        times = np.asarray(stamps, float)
        if times.ndim != 1 or len(times) != n or not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
            raise ValueError('时间戳应覆盖有效区间，按微秒递增。')
        intervals = np.diff(times)
        gap = np.flatnonzero(intervals > 1.75e6/rate)
        if gap.size:
            out['gap'] = int(gap[0])+1
            intervals = intervals[:out['gap']-1]
            if len(intervals) < 63:
                raise ValueError('首段连续采集不足 64 点，请选择断点之后的连续段。')
        out.update(local_hz=float(1e6/intervals.mean()),
                   max_jitter_us=float(abs(intervals-1e6/rate).max()))
    return out


def _pilot(x, y, curve, start, width, span):
    """Local normalized correlation followed by fractional delay least squares."""
    idx = np.arange(start, start+width)
    pilot = y[idx]-y[idx].mean()
    segment = x[start-span:start+width+span]
    kernel = np.ones(width)
    energy = np.convolve(abs(segment)**2, kernel, 'valid') - abs(np.convolve(segment, kernel, 'valid'))**2/width
    peaks = abs(signal.correlate(segment, pilot, 'valid'))/np.maximum(np.sqrt(energy.clip(0))*np.linalg.norm(pilot), 1e-15)
    k = int(peaks.argmax())
    secondary = float(peaks[abs(np.arange(len(peaks))-k) > 3].max(initial=0))
    peak = float(peaks[k])
    ok = 0 < k < 2*span and peak >= .45 and secondary < .97*peak
    delay = span-k
    if ok:
        def loss(dt):
            ref = curve(idx-dt)
            ref -= ref.mean()
            return np.linalg.norm(pilot - (np.vdot(ref, pilot)/np.vdot(ref, ref))*ref)**2
        fitted = optimize.minimize_scalar(loss, bounds=(delay-1, delay+1), method='bounded')
        if fitted.fun < loss(delay):
            delay = float(fitted.x)
    return dict(n=int(start+width//2), delay=delay, valid=bool(ok), peak=peak, secondary=secondary)


def _anchors(row, x, y, curve, rate, a, b):
    tx, rx = row.get('tx_acquisition') or {}, row.get('acquisition') or {}
    if row.get('edges') and tx.get('edge_us') and rx.get('edge_us'):
        anchors = []
        for edge, t, r, bracket in zip(row['edges'], tx['edge_us'], rx['edge_us'], rx['edge_bracket_us'], strict=True):
            valid = t is not None and r is not None and a <= edge < b
            anchors.append(dict(n=r*rate/1e6 if valid else edge,
                                delay=(r-t)*rate/1e6 if valid else None, valid=valid, bracket_us=bracket))
        return 'edge', anchors
    continuous = row.get('continuous', False) and b-a >= 1024
    span = min(64, (b-a)//12)
    width = 128 if continuous else min(96, (b-a)//2-span)
    starts = np.rint(np.linspace(a+span, b-span-width if continuous else a+span, 9 if continuous else 1))
    return 'pilot' if continuous else 'frame', [_pilot(x, y, curve, int(s), width, span) for s in starts]


def _offset(anchors, mode, split):
    good = [pt for pt in anchors if pt['valid']]
    train = [pt for pt in good if pt['n'] < split]
    for pt in anchors:
        pt.update(error=None, held=pt['n'] >= split)
    if not train or (mode != 'frame' and len(train) < 3):
        return dict(delay=None, ppm=None, rms_delay=None, end_error=None)
    if mode == 'frame':
        return dict(delay=train[0]['delay'], ppm=None, rms_delay=None, end_error=None)
    slope, intercept = np.polyfit([pt['n'] for pt in train], [pt['delay'] for pt in train], 1)
    for pt in good:
        pt['error'] = float(pt['delay'] - (slope*pt['n']+intercept))
    return dict(delay=float(intercept/(1-slope)), ppm=float(1e6*slope/(1-slope)),
                rms_delay=float(np.sqrt(np.mean([p['error']**2 for p in train]))),
                end_error=good[-1]['error'] if good[-1]['held'] else None)


def _response(x, y, rate):
    # The two rows of this matrix are the I and Q gains including cross-coupling.
    matrix, _, rank, _ = np.linalg.lstsq(np.c_[x.real, x.imag, np.ones(len(x))], np.c_[y.real, y.imag], rcond=None)
    imbalance = leakage = None
    if rank == 3:
        i, q = matrix[:2].T
        u, v = np.linalg.norm(i), np.linalg.norm(q)
        if min(u, v) > 1e-10:
            imbalance = float(20*np.log10(u/v))
            leakage = float(20*np.log10(max(1e-12, abs(i@q)/(u*v))))
    opts = dict(fs=rate, nperseg=min(128, len(x)//2), return_onesided=False)
    hz, cross = signal.csd(x, y, **opts)
    _, power = signal.welch(x, **opts)
    response = [dict(hz=float(hz[k]), gain_db=float(20*np.log10(max(abs(cross[k])/power[k], 1e-12))))
                for k in hz.argsort() if power[k] > 1e-4*power.max()]
    return dict(imbalance_db=imbalance, crosstalk_db=leakage, response=response)


def _adc(rx, b, voltage):
    """Keep counts and calibrated millivolts distinct from normalized receiver input."""
    counts = np.asarray(rx['counts'], float)[:b-rx['valid_start']]
    limit = rx['full_scale']
    threshold = 32 if rx['unit']=='read_u16' else 2
    clipped = int(np.any((counts < threshold) | (counts > limit-threshold), axis=1).sum())
    out = {k:rx[k] for k in ('unit','full_scale','order','baseline','scale','swing','valid_start')}
    out.update(clipped=clipped, window=[counts.min(axis=0).tolist(), counts.max(axis=0).tolist()])
    if voltage is not None:
        points = np.asarray(voltage,float)
        if points.shape != (2,4) or not np.isfinite(points).all():
            raise ValueError('为 I、Q 两路分别填入两个计数与实测毫伏值。')
        low, v1, high, v2 = points.T
        if np.any((low<0) | (high>limit) | (high<=low) | (v2<=v1)):
            raise ValueError('请按递增顺序填写量程内的两个计数和对应的实测电压。')
        slope = (v2-v1)/(high-low)
        offset = v1-low*slope
        out.update(mv_per_count=slope.tolist(), mv_offset=offset.tolist(),
                   mv_window=(np.array(out['window'])*slope+offset).tolist())
    return out


def calibrate(p):
    """Estimate timing on the calibration interval. Score a separate untouched tail."""
    source = p.get('source', 'demo')
    if source == 'demo':
        row = _clock_demo(p)
    elif source == 'pairs':
        row = p
    elif source == 'board':
        row = p['record']
        if row.get('source') != 'board_calibration':
            row = _board_frame(row)
    else:
        raise ValueError('请选择校准来源。')
    x, y, rate, a, b = _inputs(row)
    rx = row.get('acquisition') or {}
    timing = _timing(rate, b-a, rx.get('timestamps_us', row.get('timestamps_us')), rx.get('missed_deadlines'))
    if timing['local_hz'] is None and row.get('measured_sample_rate'):
        timing['local_hz'] = row['measured_sample_rate']
    notes = []
    if timing['gap']:
        b = a+timing['gap']
        notes.append('时间戳出现中断，使用首段连续记录。')
    curve = interpolate.CubicSpline(np.arange(a, b), x[a:b], extrapolate=False)
    mode, anchors = _anchors(row, x, y, curve, rate, a, b)
    split = a+(b-a)*(3 if mode != 'frame' else 2)//4
    if row.get('fields'):
        cfg = row['fields']
        split = min((cfg[22]+1+len(wave.TRAINING))*cfg[5], b-8)
    clock = _offset(anchors, mode, split)
    if mode == 'frame':
        notes.append('短帧测量相对时移，估计漂移请使用连续导频或边沿校准。')
    if any(not pt['valid'] for pt in anchors):
        notes.append('部分锚点缺失或相关峰有歧义，请增加训练带宽并检查触发。')
    adc = _adc(rx,b,p.get('voltage')) if rx.get('counts') else None
    clipped = adc['clipped'] if adc else row.get('clipped')
    out = dict(source=source, count=len(y), valid=[a,b], coverage=(b-a)/len(y), rate=rate, timing=timing,
               mode=mode, anchors=anchors, **clock, clipped=clipped, gain=None, phase_deg=None, dc=[None,None],
               raw_nmse=None, aligned_nmse=None, noise_rms=None, response=[], imbalance_db=None, crosstalk_db=None,
               trace=[], note=' '.join(notes), held_start=split, compared=0, adc=adc)
    if clock['delay'] is None:
        return out
    n = np.arange(a, b)
    tx = (n-clock['delay'])/(1+(clock['ppm'] or 0)*1e-6)
    keep = (tx >= a) & (tx <= b-1)
    n, tx = n[keep], tx[keep]
    ref = x[np.rint(tx).astype(int)] if mode == 'edge' else curve(tx)
    train, test = n < split, n >= split
    if min(train.sum(), test.sum()) < 8:
        raise ValueError('请增加校准段与复验段的有效覆盖。')
    h, dc = np.linalg.lstsq(np.c_[ref[train], np.ones(train.sum())], y[n[train]], rcond=None)[0]
    predicted = h*ref+dc
    residual = abs(y[n]-predicted)
    out.update(gain=float(abs(h)), phase_deg=float(np.angle(h, deg=True)), dc=_pair(dc),
               raw_nmse=ident._score(y[n[test]], x[n[test]]), aligned_nmse=ident._score(y[n[test]], predicted[test]),
               noise_rms=float(np.sqrt(np.mean(residual[test]**2))), compared=int(test.sum()),
               aligned_valid=[int(n[0]),int(n[-1])+1], **_response(ref, y[n], rate))
    out['trace'] = [dict(n=int(n[k]), x=_pair(x[n[k]]), y=_pair(y[n[k]]), aligned=_pair(predicted[k]),
                         raw_error=float(abs(x[n[k]]-y[n[k]])), error=float(residual[k]))
                    for k in np.linspace(0, len(n)-1, min(512,len(n)), dtype=int)]
    if adc:
        for point in out['trace']:
            point['counts'] = rx['counts'][point['n']-a]
            if 'mv_per_count' in adc:
                point['mv'] = [v*m+bias for v,m,bias in zip(point['counts'],adc['mv_per_count'],adc['mv_offset'])]
    return out


def _demo_batches(rrc):
    """Three independent PRBS starts. Apply distortion before the software channel."""
    rows = []
    for initial, amplitude in ((1, 60), (127, 60), (367, 70)):
        blocks = c.PRESETS['board_hw_receiver']['program']['blocks']
        kinds = [b['kind'] for b in blocks]
        index = kinds.index('wave_link')
        if rrc:
            kinds.insert(index, 'board_rrc')
            kinds.insert(index+2, 'board_match')
        params = {kinds.index(b['kind']):dict(b['params']) for b in blocks}
        params[0]['initial'] = initial
        params[kinds.index('wave_link')]['amplitude'] = amplitude
        compiled = online.build(c.preset(kinds, params))
        fields = online.parameters(compiled)
        _, trace, _ = board.reference(compiled, fields)
        x = _iq(trace['wave']['sent'], '发送端')
        # The ADC observes a nonlinear, dispersive front end and independent read noise.
        u = x*amplitude/60
        y = signal.lfilter([.93+.06j, .14-.04j, -.045], [1], x*(1-.18*abs(u)**2+.04*abs(u)**4))
        noise = np.random.default_rng(initial).normal(size=(2,len(x)))
        y += .002*(noise[0] + 1j*noise[1])
        rows.append(dict(id=f'PN9-{initial}', x=_array(x), y=_array(y), rate=fields[1]*fields[5],
                         compiled=compiled, fields=fields, swing=amplitude/100, settings={'amplitude':amplitude}))
    return rows


def _batch(row):
    x, y, fs, a, b = _inputs(row)
    fields = row.get('fields')
    bits = None
    initial = None
    nominal = x
    if fields:
        nominal = board.nominal_frontend(x, fields, quantized=bool(row.get('tx_acquisition')))
        program = row['compiled']['program']
        source = next((p for p in program['blocks'] if p['kind']=='pn_bits'), None)
        initial = source['params']['initial'] if source else None
        _, _, (_, bits, _) = board.reference(row['compiled'], fields)
    digest = hashlib.sha256(np.c_[x,y].astype('<c16').tobytes()).hexdigest()
    info = dict(id=str(row.get('id') or digest[:12]), hash=digest, rate=fs, count=b-a, valid=[a,b],
                pn_initial=initial, amplitude=row.get('swing'), input_hash=hashlib.sha256(x.astype('<c16').tobytes()).hexdigest(),
                bits_hash=hashlib.sha256(bytes(bits)).hexdigest() if bits is not None else None)
    return dict(x=x, y=y, nominal=np.asarray(nominal), valid=slice(a,b), info=info, row=row)


def _receive(batch, values):
    row = batch['row']
    if 'compiled' not in row:
        return dict(evm=None, locked=None, bit_errors=None, bits=None)
    result, trace, _ = board.replay(row['compiled'], row['fields'], _array(values))
    blocks = row['compiled']['program']['blocks']
    mod = next(i for i,b in enumerate(blocks) if b['kind'].startswith('mod_'))
    demod = next(b for b in blocks if b['kind'].startswith('demod_'))
    tx = [bit for b in blocks[:mod] for bit in trace['nodes'][b['id']]] if all(
        b['kind'] in online.SOURCES for b in blocks[:mod]) else trace['nodes'][blocks[mod-1]['id']]
    rx = trace['nodes'][demod['id']]
    metrics = result['metrics']
    return dict(evm=metrics['evm_percent'], locked=trace['wave']['locked'], symbols=metrics['symbol_count'],
                bit_errors=sum(v != w for v,w in zip(tx,rx,strict=True)), bits=len(tx),
                payload_errors=metrics['bit_errors'], payload_bits=metrics['compared_bits'],
                crc_ok=not metrics['business_crc_errors'] if any(b['kind']=='crc_check' for b in blocks) else None)


def _rank(x, order, depth, warmup=0):
    matrix = ident.wave.basis(x, order, depth)[warmup:]
    s = np.linalg.svd(matrix, compute_uv=False)
    rank = int(np.count_nonzero(s > max(matrix.shape)*np.finfo(float).eps*s[0]))
    return rank, float(s[0]/s[-1]) if rank == matrix.shape[1] else None


def models(p):
    """Select on a separate acquisition, then replay each candidate on the frozen test frame."""
    source = p.get('source', 'demo')
    if source == 'demo':
        rows = _demo_batches(p.get('rrc', True))
    elif source in ('board', 'pairs'):
        rows = p.get('records')
        if not isinstance(rows, list) or len(rows) != 3 or not all(isinstance(r,dict) for r in rows):
            raise ValueError('请依次选择校准、选模和复验三份独立批次。')
        if source == 'board':
            rows = [_board_frame(r) for r in rows]
        else:
            rows = [{k:r[k] for k in ('id','rate','x','y','rx_rate','valid') if k in r} for r in rows]
    else:
        raise ValueError('请选择模型复验来源。')
    train, val, test = [_batch(r) for r in rows]
    batches = [b['info'] for b in (train,val,test)]
    if any(len({b[key] for b in batches}) < 3 for key in ('id','hash')):
        raise ValueError('校准、选模和复验请使用三次独立采集。')
    identity = hashlib.sha256(json.dumps(batches[:2], sort_keys=True).encode()).hexdigest()
    x, y = (train[k][train['valid']] for k in ('x','y'))
    u, v = (val[k][val['valid']] for k in ('x','y'))
    peak = float(abs(x).max())
    if not 1e-15 <= peak <= 1e15:
        raise ValueError('训练批次需要有幅度变化的有效激励。')
    rank, condition = _rank(x, 5, 1)
    depth = 3
    warmup = depth-1
    nominal = dict(key='nominal', label='标称 PWM RC ADC' if source != 'pairs' else '单位增益',
                   rank=None, terms=0, params=None)
    for batch, key in ((train,'train'),(val,'validation')):
        sl = batch['valid']
        nominal[key] = ident._score(batch['y'][sl][warmup:], batch['nominal'][sl][warmup:])
    candidates = [nominal]
    for key, label, order, d in [('gain','复增益',1,1), ('fir','短 FIR',1,depth), ('poly','记忆多项式',5,depth)]:
        r, cond = _rank(x, order, d, warmup)
        terms = (order+1)//2*d
        item = dict(key=key, label=label, rank=r, terms=terms, condition=cond, train=None, validation=None,
                    test=None, evm=None, locked=None, bit_errors=None, bits=None, params=None)
        fit = ident._fit(x,y,u,v,order,d,warmup,peak) if r == terms else None
        if fit:
            params = dict(source='联合验证 '+identity[:12], rate_hz=batches[0]['rate'], peak=peak, drive=1,
                          order=order, depth=d, coefficients=fit['coefficients'])
            item.update(train=fit['train'], validation=fit['validation'], params=params)
        candidates.append(item)
    valid = [r for r in candidates if r['validation'] is not None]
    limit = min(r['validation'] for r in valid) + .25
    chosen = next(r for r in valid if r['validation'] <= limit)
    # Test data enters only after the validation decision. Each frame has its own filter state.
    sl = test['valid']
    z = test['x']
    pred = {}
    for item in valid:
        q = item['params']
        if q:
            values = np.zeros_like(z)
            values[sl] = ident.apply_model(q,z[sl],{})
        else:
            values = test['nominal'].copy()
            values[:sl.start] = values[sl.stop:] = 0
        pred[item['key']] = values
        item.update(test=ident._score(test['y'][sl][warmup:],values[sl][warmup:]), **_receive(test, values))
    prediction = pred[chosen['key']]
    indices = np.linspace(sl.start,sl.stop-1,min(512,sl.stop-sl.start),dtype=int)
    trace = [dict(n=int(k), x=_pair(z[k]), y=_pair(test['y'][k]), nominal=_pair(pred['nominal'][k]),
                  prediction=_pair(prediction[k])) for k in indices]
    raw = test['row']
    test_input = dict(x=_array(z),y=_array(test['y']),prediction=_array(prediction),rate=batches[2]['rate'],
                      program=raw.get('compiled',{}).get('program'),settings=raw.get('settings',{}))
    note = '按选模 NMSE 选择，差距在 0.25 dB 内优先参数较少的模型。'
    if rank < 3:
        note += ' 训练激励幅度层次不足，建议使用根升余弦成形。'
    return dict(source=source, identity=identity, rank=rank, condition=condition, counts=[b['count'] for b in batches],
                batches=batches, selected=chosen['key'], models=candidates, measured=_receive(test,test['y']),
                trace=trace, params=chosen['params'], test_input=test_input, note=note, warmup=warmup)
