"""Rolling forecasts with an untouched comparison period and a controlled excitation experiment."""
import hashlib

import numpy as np
from scipy import signal

from src.advanced_analysis import estimate_ar_model
from src.communication_instruments_v063 import _network
from src.communications import numeric


def _excitation(seed):
    """Equal input power, shared measurement noise and the same independent validation waveform."""
    rng = np.random.default_rng(seed)
    n, fs = 2048, 2048
    t = np.arange(n)/fs
    taps = np.array([.7, -.3, .15, 0., .4])
    test = rng.standard_normal(n)
    target = signal.lfilter(taps, [1], test)
    noise = .02*rng.standard_normal(n)
    pn = 2*signal.max_len_seq(11, length=n)[0].astype(float)-1
    rows = []
    for name, x in [('单音', np.sin(2*np.pi*128*t)), ('扫频', signal.chirp(t, 8, 1, 1016)), ('PN 序列', pn)]:
        x = x/np.sqrt(np.mean(x*x))
        y = signal.lfilter(taps, [1], x)+noise
        # Discard startup transients, which would make a single tone appear full rank.
        A = np.lib.stride_tricks.sliding_window_view(x, len(taps))[:, ::-1]
        fitted, _, rank, _ = np.linalg.lstsq(A, y[len(taps)-1:], rcond=None)
        h = _network(y, x, fs)
        error = signal.lfilter(fitted, [1], test)-target
        rows.append(dict(name=name, rank=int(rank), taps=fitted.tolist(), hz=h['hz'],
                         gain=h['gain_db'], coverage=len(h['hz'])/257,
                         rmse=float(np.sqrt(np.mean(error**2)))))
    return dict(taps=taps.tolist(), sample_rate=fs, rows=rows)


def _scores(y, predicted):
    diff = np.asarray(predicted)-y
    scale = np.linalg.norm(diff)
    return dict(rmse=float(scale/np.sqrt(len(y))), mae=float(np.mean(abs(diff))),
                lag1=float(diff[1:]@diff[:-1]/scale**2) if scale else 0.)


def _rolling(x, orders, window, horizon, count, reveal):
    # Each test origin is later than all validation targets. Within a fold only past observations enter the fit.
    starts = window+np.arange(count)
    if reveal:
        starts = np.r_[starts, starts+count+horizon-1]
    target = starts+horizon-1
    y = x[target]
    rows = []
    for p in [0, *orders]:
        forecasts, errors, unstable = [], [], 0
        for t in starts:
            if p == 0:
                forecasts.append(float(x[t-1]))
                continue
            fit = estimate_ar_model(x[t-window:t], p, horizon)
            value = fit['forecast'][-1]
            if not np.isfinite(value) or abs(value)>1e100:
                raise ValueError(f'AR({p}) 预测发散，请降低阶数或预测步长。')
            forecasts.append(value)
            if t < window+count:
                errors.append(fit['noise_variance'])
                unstable += int(fit['stability_radius'] >= 1)
        row = dict(order=p, forecast=forecasts, validation=_scores(y[:count], forecasts[:count]),
                   fitted=float(np.sqrt(np.mean(errors))) if p else None, unstable=unstable)
        if reveal:
            row['test'] = _scores(y[count:], forecasts[count:])
        rows.append(row)
    best = min(rows, key=lambda r:(r['validation']['rmse'], r['order']))
    return dict(rows=rows, selected=best['order'], actual=y.tolist(), indices=target.tolist())


def experiment(payload, state=None):
    def integer(key, label, default, low, high):
        return numeric(payload.get(key, default), label, low, high, True)

    seed = integer('seed','种子',42,0,2**32-1)
    if payload.get('mode')=='excitation':
        return dict(mode='excitation', seed=seed, **_excitation(seed))
    window = integer('window','历史窗口',128,16,1024)
    horizon = integer('horizon','预测步长',1,1,32)
    count = integer('count','每段预测点数',128,8,256)
    start = integer('start','起点',0,0,10**8)
    orders = payload.get('orders',[1,8,32,64])
    if not isinstance(orders,list) or not 1<=len(orders)<=6:
        raise ValueError('请选择 1 到 6 个 AR 阶数。')
    orders = sorted({numeric(p,'阶数',1,min(window//2,64),True) for p in orders})
    reveal = payload.get('reveal') is True
    length = window+2*(count+horizon-1)
    source = payload.get('source','demo')
    if source=='demo':
        if start>0:
            raise ValueError('样例从第 0 点开始。')
        x = signal.lfilter([1.], [1.,-.8], np.random.default_rng(seed).standard_normal(length))
    elif source=='observed':
        if state is None or state.bundle is None:
            raise ValueError('请先在信号工作区生成或导入信号。')
        x = np.asarray(state.bundle.observed[start:start+length],float)
    elif source=='saved':
        samples = payload.get('samples')
        if not isinstance(samples,list) or len(samples)!=length or any(type(i) not in (int,float) for i in samples):
            raise ValueError('请提供对应区间的数值采样。')
        x = np.asarray(samples,float)
    else:
        raise ValueError('请选择预测数据。')
    if x.shape != (length,) or not np.isfinite(x).all() or np.max(abs(x))>1e30:
        raise ValueError(f'从第 {start} 点起需要 {length} 个有效采样，请缩短窗口或减少预测点数。')
    digest = hashlib.sha256(x.astype('<f8').tobytes()).hexdigest()
    if 'digest' in payload and digest != payload['digest']:
        raise ValueError('原始信号已改变，请重新运行验证。')
    result = _rolling(x,orders,window,horizon,count,reveal)
    result['indices'] = [start+t for t in result['indices']]
    config = dict(source=source,window=window,horizon=horizon,count=count,start=start,seed=seed,orders=orders,digest=digest)
    if reveal:
        config.update(source='saved',samples=x.tolist())
    return dict(mode='forecast',config=config,reveal=reveal,**result)
