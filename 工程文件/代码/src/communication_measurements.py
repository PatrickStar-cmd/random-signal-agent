"""The six analysis views consume exactly the samples on the bench."""
import math

import numpy as np
from scipy import signal

from src.communications import constellation, numeric


def _symbol_clock(x):
    # A rectilinear symbol stream concentrates changes at one phase of its clock.
    energy = abs(np.diff(x))**2
    if not energy.any():
        return 1, 0
    total = energy.sum()
    upper = min(256, len(x)//10)
    if upper < 2:
        return 1, 0
    # A divisor of the true period also collects all edges. Prefer the largest
    # near-maximal concentration, after subtracting the uniform-noise floor.
    indices = np.arange(1, len(x))
    scores = []
    for n in range(2, upper+1):
        hist = np.bincount(indices % n, weights=energy, minlength=n)
        peak = int(hist.argmax())
        scores.append(((hist[peak]/total-1/n)/(1-1/n), n, peak))
    best = max(scores)[0]
    if best < .28:
        return 1, 0
    return max((n, p) for v, n, p in scores if v > best*.93)


def _carrier(x, order=1):
    # Remove the constellation's rotational symmetry before estimating the
    # residual slope. Reference-aided measurements have order one.
    p = x**order
    n = 1 << (8*len(p)-1).bit_length()
    delta = 2*np.pi*np.fft.fftfreq(n)[np.abs(np.fft.fft(p,n)).argmax()]
    k = np.arange(len(x))
    # Resolve bin-scale error on long windows by fitting unwrapped block phases.
    windows = np.array_split(k, max(1, min(64, len(x)//8)))
    z = p*np.exp(-1j*delta*k)
    averages = np.array([z[w].mean() for w in windows])
    if len(windows) > 1:
        t = np.array([w.mean() for w in windows])
        t -= t.mean()
        delta += t @ np.unwrap(np.angle(averages))/(t @ t)
    return delta/order


def _modulation(a, b, fs, sps):
    if len(a)<16 or not np.ptp(a):
        return None
    period, boundary = _symbol_clock(a)
    inferred = period > 1
    if not inferred:
        period = sps
    mid = (boundary+period//2)%period
    x = a[mid::period]
    if len(x)<8 or not np.any(x):
        return None
    # Average each rectangular plateau to estimate the modulation from
    # statistically independent symbols instead of repeated noisy samples.
    if inferred:
        count = (len(a)-boundary)//period
        idx = slice(boundary,boundary+count*period)
        x = a[idx].reshape(-1,period).mean(axis=1)
        ref = b[idx].reshape(-1,period).mean(axis=1) if b is not None else None
        mid = boundary+(period-1)/2
    else:
        ref = b[mid::period] if b is not None else None
    if not x.any():
        return None
    x = x/np.sqrt(np.mean(abs(x)**2))
    k = np.arange(len(x))
    aided = ref is not None and np.any(ref)
    if aided:
        z = x*np.conj(ref)
        slope = _carrier(z)
        angle = np.angle(np.sum(z*np.exp(-1j*slope*k)))
    # Compare unit-power ideal constellations with a small complexity penalty
    # so a clean QPSK cloud is not classified as the QPSK subset of 8PSK.
    candidates = []
    for name, order in [('bpsk',2),('qpsk',4),('psk8',8),('qam16',4),('qam64',4)]:
        ideal = constellation(name)[1]
        if not aided:
            slope = _carrier(x,order)
            rotated = x*np.exp(-1j*slope*k)
            angle = np.angle(np.mean(rotated**order)/np.mean(ideal**order))/order
        corrected = x*np.exp(-1j*(angle+k*slope))
        if not aided and name.startswith('qam'):
            # Refine carrier phase and gain from hard decisions.
            for _ in range(4):
                estimate = ideal[np.argmin(abs(corrected[:,None]-ideal),axis=1)]
                z = corrected*np.conj(estimate)
                slope += np.angle(np.vdot(z[:-1],z[1:]))
                gain = np.vdot(estimate,x*np.exp(-1j*k*slope))/np.sum(abs(estimate)**2)
                angle = np.angle(gain)
                corrected = x*np.exp(-1j*(angle+k*slope))/(abs(gain) or 1)
        error = np.min(abs(corrected[:,None]-ideal)**2,axis=1).mean()
        score = error+.006*math.log2(len(ideal))
        candidates.append((score,name,slope,angle,error,corrected))
    _, scheme, slope, angle, err, y = min(candidates,key=lambda row:row[0])
    phase = np.angle(np.exp(1j*(angle-slope*mid/period)))
    return dict(kind=scheme,sps=period,estimated=inferred,baud=fs/period,
                frequency=float(slope*fs/(2*np.pi*period)),phase_deg=float(np.degrees(phase)),
                aided=bool(aided),rms_error=math.sqrt(err),count=len(x),
                i=y.real[:1024].tolist(),q=y.imag[:1024].tolist())


def _response(num, den, fs):
    with np.errstate(divide='ignore',invalid='ignore'):
        w,h = signal.freqz(num,den,worN=256,include_nyquist=True)
    if not np.isfinite(h).all():
        raise ValueError('频率响应包含奇点，请调整滤波器分母。')
    phase = np.unwrap(np.angle(h))
    return dict(hz=(w*(fs/(2*np.pi))).tolist(),
                gain_db=(20*np.log10(np.maximum(abs(h),1e-12))).tolist(),
                phase_deg=np.degrees(phase).tolist(),delay=(-np.gradient(phase,w)).tolist())


def _channel(a,b,fs,taps):
    if b is None or len(a)<8 or not np.ptp(b):
        return None
    order = min(taps,len(a)//3)
    # Fit the measured causal convolution, dropping unknown pre-window inputs.
    u = np.lib.stride_tricks.sliding_window_view(b,order)[:,::-1]
    h,_,rank,_ = np.linalg.lstsq(u,a[order-1:],rcond=None)
    power = abs(h)**2
    out = _response(h,[1],fs)
    indices = np.arange(len(power))
    weights = power/power.sum() if power.any() else np.zeros_like(power)
    mean = float(np.sum(indices*weights))
    spread = math.sqrt(np.sum((indices-mean)**2*weights))
    out.update(i=h.real.tolist(),q=h.imag.tolist(),power=power.tolist(),rank=int(rank),
               peak=int(np.argmax(power)),mean_delay=mean/fs,rms_delay=spread/fs)
    return out


def _synchronization(a,b,fs,sps):
    if b is None or len(a)<16 or not b.any():
        return None
    # Track integer sample delay relative to B and the residual carrier in
    # consecutive time windows. Positive delay means A trails B.
    step = min(len(a),max(32,sps*8,math.ceil(len(a)/128)))
    depth = min(16,step//4)
    t, delays, phases, scores, rates = [], [], [], [], []
    for first in range(0,len(a)-step+1,step):
        x = a[first:first+step]
        ref = np.pad(b[max(0,first-depth):first+step+depth],
                     (max(0,depth-first),max(0,first+step+depth-len(b))))
        transfer = signal.correlate(ref,x,mode='valid',method='direct')
        energy = np.convolve(abs(ref)**2,np.ones(step),'valid') * np.sum(abs(x)**2)
        strength = np.divide(abs(transfer),np.sqrt(energy),out=np.zeros(len(energy)),where=energy>0)
        pos = int(np.argmax(strength-1e-12*abs(np.arange(len(strength))-depth)))
        z = x*np.conj(ref[pos:pos+step])
        t.append(first+step//2)
        delays.append(depth-pos)
        phases.append(float(np.degrees(np.angle(z.sum()))))
        scores.append(float(min(1,strength[pos])))
        rates.append(float(np.angle(np.vdot(z[:-1],z[1:]))*fs/(2*np.pi)))
    locked = np.array(scores)>=.7
    losses = np.flatnonzero(locked[:-1]&~locked[1:])+1
    return dict(samples=t,timing=delays,phase=phases,frequency=rates,score=scores,
                locked=locked.tolist(),lock_ratio=float(locked.mean()),
                acquisition=next((t[i] for i in np.flatnonzero(locked)),None),
                losses=[t[i] for i in losses],step=step)


def _noise(a,b):
    x = (a-b if b is not None else a).real
    if len(x)<8 or not np.ptp(x):
        return None
    mu = float(x.mean())
    x = x-mu
    sigma = float(np.sqrt(np.mean(x*x)))
    if not sigma:
        return None
    u = x/sigma
    hist,edges = np.histogram(u,bins=min(48,max(8,int(math.sqrt(len(x))))),density=True)
    t = (edges[:-1]+edges[1:])/2
    # Gaussian ML fit uses mean and standard deviation. Laplace ML uses
    # median and mean absolute deviation around the median.
    gauss = np.exp(-t*t/2)/math.sqrt(2*math.pi)
    median = np.median(u)
    scale = np.mean(abs(u-median))
    laplace = np.exp(-abs(t-median)/scale)/(2*scale)
    gaussian_ll = -(math.log(2*math.pi)+1)/2
    laplace_ll = -math.log(2*scale)-1
    r = signal.correlate(u,u,method='fft')[len(x)-1:len(x)+127]/len(x)
    return dict(mean=mu,sigma=sigma,power=sigma*sigma,center=(mu+t*sigma).tolist(),
                density=(hist/sigma).tolist(),gauss=(gauss/sigma).tolist(),
                laplace=(laplace/sigma).tolist(),acf=r.tolist(),reference=b is not None,
                best='gaussian' if gaussian_ll>=laplace_ll else 'laplace')


def _logic(values,fs,opts,sps):
    level = numeric(opts.get('threshold',.5),'逻辑电平',-1e30,1e30)
    baud = numeric(opts.get('baud',0),'UART 波特率',0,1e12)
    parity = opts.get('parity','none')
    if parity not in ('none','odd','even'):
        raise ValueError('请选择无校验、奇校验或偶校验。')
    width = fs/baud if baud else sps
    lines = [(v.real>=level).astype(np.int8) for v in values]
    levels = lines[0]
    records = []
    start = 0
    frame = 10+int(parity!='none')
    if width>=1:
        for i in np.flatnonzero(np.diff(levels,prepend=1)==-1):
            if i<start:
                continue
            ticks=(i+(np.arange(frame)+.5)*width).astype(int)
            if ticks[-1]>=len(levels):
                break
            bits = levels[ticks]
            if bits[0]:
                continue
            data = int(np.packbits(bits[1:9],bitorder='little')[0])
            valid = parity=='none' or int(bits[1:10].sum()%2)==int(parity=='odd')
            records.append(dict(start=int(i),end=int(ticks[-1]),value=data,parity=valid,stop=bool(bits[-1])))
            start = i+frame*width-.5
    return dict(levels=[x.tolist() for x in lines],edges=[int(np.count_nonzero(np.diff(x))) for x in lines],
                frames=records,baud=fs/width,samples_per_bit=width,parity=parity)


def _filter(options,fs):
    def taps(key,default):
        row = options.get(key,default)
        if not isinstance(row,list) or not 1<=len(row)<=33:
            raise ValueError('请填写 1 到 33 个滤波器系数。')
        return np.asarray([numeric(v,'滤波器系数',-1e6,1e6) for v in row])
    num,den = taps('num',[.25,.5,.25]),taps('den',[1])
    if not np.any(num) or abs(den[0])<1e-10:
        raise ValueError('请填写有效分子，分母首项应为非零值。')
    # Express the transfer function in positive powers of z before finding
    # its roots. FIRs include the poles at zero from the delay elements.
    degree = max(len(num),len(den))
    def roots(a):
        z = np.roots(np.pad(a,(0,degree-len(a))))
        if not np.isfinite(z).all():
            raise ValueError('请核对滤波器系数。')
        return [[v.real,v.imag] for v in z]
    zeros,poles = roots(num),roots(den)
    response = _response(num,den,fs)
    return dict(**response,zeros=zeros,poles=poles,stable=all(math.hypot(*v)<1 for v in poles))


def analyze(values,fs,options,sps,scheme):
    if not isinstance(options,dict):
        raise ValueError('请填写仪器分析设置。')
    a = values[0]
    b = values[1] if len(values)>1 else None
    depth = numeric(options.get('taps',16),'信道抽头数',1,32,True)
    return dict(modulation=None if scheme in ('analog','bits') else _modulation(a,b,fs,sps),channel=_channel(a,b,fs,depth),
                sync=_synchronization(a,b,fs,sps),noise=_noise(a,b),logic=_logic(values,fs,options,sps),
                filter=_filter(options,fs))