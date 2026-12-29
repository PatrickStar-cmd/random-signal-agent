"""Receiver stages shared by the recognition bench and live Scratch replay."""
import numpy as np
from scipy import signal

from src import communication_dsp as dsp

ANALOG = ('am', 'dsb', 'fm')
LINEAR = ('bpsk', 'qpsk', 'psk8', 'qam16', 'qam64')
ASK = ('ook', 'ask2', 'ask4')
FSK = ('fsk2', 'fsk4', 'msk')
WAVES = LINEAR + ASK + FSK + ('ofdm',)
TIMING = ('分段积分', 'Gardner', 'Mueller and Müller')
EQ = ('直通', 'CMA', 'MMA', 'LMS', 'NLMS', 'RLS', 'DFE')
KINDS = ('rx_capture_tune', 'rx_capture_clock', 'rx_capture_equalize', 'rx_capture_analog')
LABELS = dict(zip(WAVES + ANALOG, ('BPSK', 'QPSK', '8PSK', '16QAM', '64QAM', 'OOK', '2ASK',
                                    '4ASK', 'BFSK', '4FSK', 'MSK', 'OFDM', 'AM', 'DSB-SC', 'FM')))


def register(block, number, field):
    def select(label, names):
        return field(label, 0, 'select', choices=list(range(len(names))), choice_labels=dict(enumerate(names)))
    block(KINDS[0], '录波选频与载波补偿', 'demodulator', '对 I/Q 录波选频、低通并补偿残余频偏和相位。',
          center=number('选频中心 / Hz', 0, -5e8, 5e8), bandwidth=number('提取带宽 / Hz  0 全带', 0, 0, 1e9),
          cfo=number('残余频偏 / Hz', 0, -5e8, 5e8), phase=number('相位 / °', 0, -360, 360))
    block(KINDS[1], '录波定时与符号恢复', 'demodulator', '从 I/Q 录波抽样。幅移与频移键控映射到等效判决坐标。',
          modulation=select('录波制式', [LABELS[k] for k in WAVES]), timing=select('定时恢复', TIMING),
          sps=number('每符号采样点', 1, 1, 512), start=number('首段起点 / 点', 0, 0, 4096, True),
          spacing=number('频率间隔 / Hz', 500, .000001, 1e9),
          nfft=number('OFDM FFT 点数', 64, 8, 4096, True), cp=number('循环前缀', 16, 1, 2048, True))
    block(KINDS[2], '录波盲均衡与判决反馈', 'demodulator', '盲均衡或判决导向自适应均衡，记录分段残差。',
          method=select('均衡算法', EQ), taps=number('抽头数', 5, 1, 15, True), step=number('学习步长', .008, .00001, .2))
    block(KINDS[3], '模拟录波解调', 'demodulator', '对 AM 包络检波、双边带相干检波或 FM 相位差鉴频。',
          method=select('解调算法', [LABELS[k] for k in ANALOG]))


def mapping(name):
    if name in LINEAR:
        return name
    return 'qpsk' if name in ('fsk4', 'ask4', 'ofdm') else 'bpsk'


def norm(x):
    return x / max(float(np.mean(abs(x)**2))**.5, 1e-15)


def tune(x, fs, center=0, bandwidth=0, cfo=0, phase=0):
    t = np.arange(len(x)) / fs
    if center:
        x = x * np.exp(-2j*np.pi*center*t)
    if 0 < bandwidth < fs:
        h = signal.firwin(min(513, 2*int(4*fs/bandwidth)+1), bandwidth/fs, window=('kaiser', 7))
        x = signal.fftconvolve(x, h, mode='same')
    return x * np.exp(-1j*(2*np.pi*cfo*t + np.deg2rad(phase)))


def analog(x, fs, method):
    if method == 2:
        y = np.angle(x[1:]*x[:-1].conj())*fs/(2*np.pi)
        return np.r_[y[0], y]
    return abs(x)-np.mean(abs(x)) if method == 0 else x.real


def segments(x, start, sps):
    # Integrate each symbol without discarding fractional sample offsets.
    edges = np.rint(np.arange(int((len(x)-start)/sps)+1)*sps).astype(int)+start
    if len(edges) < 2:
        raise ValueError('请扩大采样窗口或减小每符号采样点数。')
    return np.diff(np.r_[0, np.cumsum(x)][edges]) / np.diff(edges)


def frequency_segments(x, start, sps, fs):
    # The jump between adjacent symbols is arbitrary for non-continuous FSK.
    inc = x[1:]*x[:-1].conj()
    if sps<2:
        return segments(np.r_[np.angle(inc),np.angle(inc[-1])],start,sps)*fs/(2*np.pi)
    edges = np.rint(np.arange(int((len(x)-start)/sps)+1)*sps).astype(int)+start
    if len(edges)<2:
        raise ValueError('请扩大频移键控采样窗口。')
    sums = np.r_[0,np.cumsum(inc)]
    return np.angle(sums[edges[1:]-1]-sums[edges[:-1]])*fs/(2*np.pi)


def clock_loop(x, start, sps, method, points):
    z = norm(x)
    t = start+(sps-1)/2
    def sample(at):
        k = int(at)
        return z[k]+(z[min(k+1,len(z)-1)]-z[k])*(at-k)
    values = []
    errors = []
    times = []
    period = sps
    last = 0
    while t <= len(x)-1:
        current = sample(t)
        if values:
            previous = values[-1]
            if method == 1:
                error = ((previous-current)*sample((last+t)/2).conjugate()).real
            else:
                d0 = points[abs(previous-points).argmin()]
                d1 = points[abs(current-points).argmin()]
                error = (d0.conjugate()*current - d1.conjugate()*previous).real
            error = max(-1., min(1., error))
            period = max(.99*sps, min(1.01*sps, period+.00002*error))
        else:
            error = 0.
        values.append(current)
        times.append(t)
        errors.append(error)
        last = t
        t += period+.01*error
    if not values:
        raise ValueError('首符号中心需要落在录波内。')
    return np.asarray(values), dict(timing_errors=errors[::max(1,len(errors)//100)], period=period)


def recover(x, fs, p):
    mode = WAVES[p['modulation']]
    start, sps = p['start'], p['sps']
    details = dict(scheme=LABELS[mode], start=start, sps=sps)
    if start >= len(x):
        raise ValueError('请将采样起点移入录波窗口。')
    if mode == 'ofdm':
        n, cp = p['nfft'], p['cp']
        count = (len(x)-start)//(n+cp)
        if count < 1 or cp > n:
            raise ValueError('请核对 OFDM 循环前缀和完整符号长度。')
        rows = x[start:start+count*(n+cp)].reshape(count,-1)[:,cp:]
        carriers = np.fft.fft(rows, axis=1)/np.sqrt(n)
        return norm(carriers.ravel()), fs*n/(n+cp), dict(details, groups=count, nfft=n, cp=cp)
    if mode in ASK+FSK:
        m = 4 if mode in ('ask4','fsk4') else 2
        if mode in FSK:
            freq = frequency_segments(x,start,sps,fs)
            u = freq/p['spacing']+(m-1)/2
        else:
            amp = segments(abs(x), start, sps)
            low, high = np.percentile(amp, [5,95])
            u = (amp-low)*(m-1)/max(1e-12, high-low)
        # Preserve the distance to the nearest decision threshold in equivalent I/Q.
        if m==2:
            y = (1-2*u).astype(complex)
        else:
            first = (u>=1.5).astype(float)
            second = u-2*first
            y = (1-2*first+1j*(1-2*second))/np.sqrt(2)
        return y, fs/sps, details
    if p['timing'] and sps>=2:
        y, extra = clock_loop(x, start, sps, p['timing'], dsp.constellation(mode)[1])
        details.update(extra)
    else:
        y = segments(x, start, sps)
    return norm(y), fs/sps, details


def equalize(x, points, method, taps, step):
    if method == 0:
        return x, {'method': EQ[0]}
    depth = taps + (2 if method==6 else 0)
    weights = np.zeros(depth,complex)
    weights[0] = 1
    samples = np.zeros_like(weights)
    inv = np.eye(depth,dtype=complex)*4
    out = np.empty(len(x),complex)
    modulus = np.mean(abs(points)**4)/np.mean(abs(points)**2)
    mma = np.mean(points.real**4)/np.mean(points.real**2)
    update = []
    for j,z in enumerate(x):
        samples[1:taps] = samples[:taps-1]
        samples[0] = z
        y = weights @ samples
        d = points[np.argmin(abs(points-y))]
        out[j] = y
        if j % max(1, len(x)//100)==0:
            update.append(float(abs(d-y)))
        e = d-y
        if method==1:
            e = (modulus-abs(y)**2)*y
        if method==2:
            e = (mma-y.real**2)*y.real + 1j*(mma-y.imag**2)*y.imag
        if method==5:
            g = inv @ samples.conj()
            g /= .995 + samples @ g
            weights += g*e
            inv = (inv - np.outer(g, samples @ inv))/.995
        else:
            gain = step / (.01+np.vdot(samples,samples).real) if method in (1,2,4,6) else step
            weights += gain*e*samples.conj()
        if method==6:
            samples[-1],samples[-2] = samples[-2],d
        if abs(y)>100:
            raise ValueError('均衡发散，请降低学习步长。')
    return out, {'method':EQ[method], 'residual':update, 'weights_i':weights.real.tolist(),'weights_q':weights.imag.tolist()}
