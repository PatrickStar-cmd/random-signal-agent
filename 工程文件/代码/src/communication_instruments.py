"""Synchronized virtual instruments for experiment, signal and hardware windows."""
import math
from fractions import Fraction
import numpy as np
from scipy import signal

from src.communications import constellation, demodulate, numeric
from src.communication_sweep import interval
from src.communication_measurements import analyze
from src import communication_instruments_v063 as bench

SCHEMES = ('bpsk', 'qpsk', 'psk8', 'qam16', 'qam64')
MAX_WINDOW = 8192


def _generator(options, start, size):
    """Return a repeatable pair of observed and clean samples at the same clock."""
    fs = numeric(options.get('sample_rate', 4096), '发生器采样率', .001, 1e9)
    kind = options.get('kind', 'qpsk')
    level = numeric(options.get('amplitude', 1), '幅度', 0, 1e6)
    seed = numeric(options.get('seed', 42), '种子', 0, 2**31-1, True)
    snr = numeric(options.get('snr', 18), '采样信噪比', -40, 120)
    phase = math.radians(numeric(options.get('phase', 0), '相位', -360, 360))
    sps = numeric(options.get('sps', 8), '每符号采样点数', 1, 256, True)
    rng, noise = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(2)]
    n = start+size
    t = np.arange(start, n)/fs
    if kind in SCHEMES or kind=='bits':
        points = np.array([0.,1.]) if kind=='bits' else constellation(kind)[1]
        symbols = rng.choice(points, math.ceil(n/sps))
        x = np.repeat(symbols, sps)[start:n]
    elif kind in ('uart', 'rs1'):
        message = options.get('text','Diting')
        if not isinstance(message,str) or not 1<=len(message)<=100:
            raise ValueError('请输入 1 到 100 个串口字符。')
        frames = []
        stream = bench.uart_packets(message) if kind=='rs1' else message.encode()
        for value in stream:
            word = [(value>>i)&1 for i in range(8)]
            parity = options.get('parity','none')
            if parity!='none':
                word.append((sum(word)+int(parity=='odd'))%2)
            frames.extend([0,*word,1])
        x = np.take([1,1,*frames,1],np.arange(start,n)//sps,mode='wrap').astype(float)
    elif kind=='noise':
        x = rng.standard_normal(n)[start:]
    else:
        f = numeric(options.get('frequency', fs/32), '波形频率', 0, fs/2)
        angle = 2*math.pi*f*t+phase
        if kind=='sine':
            x = np.sin(angle)
        elif kind=='square':
            x = signal.square(angle)
        elif kind in ('chirp','dual'):
            f2 = numeric(options.get('frequency2', fs/4), '第二频率', 0, fs/2)
            x = ((np.sin(angle)+np.sin(2*math.pi*f2*t+phase))/2 if kind=='dual' else
                 signal.chirp(t % 1, f, 1, f2, phi=math.degrees(phase)))
        else:
            raise ValueError('请选择发生器波形。')
    x = x*level
    if kind=='bits':
        return x, x, fs
    offset = numeric(options.get('offset_hz',0),'载波频偏',-fs/2,fs/2)
    z = x*np.exp(1j*(phase+2*np.pi*offset*t)) if kind in SCHEMES else x
    if snr<120:
        # Use the nominal RMS so noise is identical across overlapping windows.
        rms = level*{'sine':math.sqrt(.5),'chirp':math.sqrt(.5),'dual':.5}.get(kind,1)
        w = noise.standard_normal((n,2))[start:]
        w = (w[:,0]+1j*w[:,1])/math.sqrt(2) if np.iscomplexobj(z) else w[:,0]
        z = z+w*rms*10**(-snr/20)
    return z, x, fs


def _signals(state):
    if state is None or state.bundle is None:
        return {}
    b = state.bundle
    channels = {'observed':('原始观测', b.observed)}
    if b.has_clean_reference:
        channels['clean'] = ('纯净参考', b.clean)
    if state.processed is not None:
        channels['processed'] = ('处理结果',state.processed.signal)
    return channels


def _job_window(jobs, session, spec, offset, count):
    key, block = spec.get('id'), spec.get('block_id')
    if not isinstance(key,str) or not isinstance(block,str):
        raise ValueError('请选择已运行的积木。')
    parts = []
    while count>0:
        window = jobs.window(session,key,block,offset,min(count,1024),spec.get('branch'))
        part = np.array(window['i'])+1j*np.array(window['q'])
        parts.append(part)
        offset += len(part)
        count -= len(part)
        if offset>=window['count'] or not len(part):
            break
    return np.concatenate(parts), window.get('sample_rate'), str(spec.get('label',window['label']))[:100]


def _channel(spec, start, count, generated, state, jobs, session):
    source = spec.get('source')
    if source=='generator':
        ref = spec.get('reference') is True
        return generated[int(ref)],generated[2],'发生器参考' if ref else '发生器输出'
    if source=='session':
        key = spec.get('key')
        available = _signals(state)
        if not isinstance(key,str) or key not in available:
            raise ValueError('请先在信号工作台生成、导入或录制信号。')
        name,array = available[key]
        return array[start:start+count],state.bundle.config.sample_rate,name
    if source=='job' and jobs is not None:
        return _job_window(jobs,session,spec,start,count)
    if source!='data':
        raise ValueError('请选择仪器输入。')
    def axis(key):
        values = spec.get(key)
        if not isinstance(values,list) or not values:
            raise ValueError('需要一维采样序列。')
        v = values[start:start+count]
        if any(type(x) not in (int,float) for x in v):
            raise ValueError('采样点应为数值。')
        return np.asarray(v,float)
    x = axis('i')
    if spec.get('q') is not None:
        iq = axis('q')
        if len(x)!=len(iq):
            raise ValueError('请对齐 I 与 Q 的采样长度。')
        x = x+1j*iq
    return x,spec.get('sample_rate'),str(spec.get('label','导入数据'))[:100]


def _db(power):
    return 10*np.log10(np.maximum(power,1e-24))


def _spectrum(x,fs):
    real = not x.imag.any()
    v = x.real if real else x
    f,p = signal.welch(v,fs,nperseg=min(len(x),512),detrend=False,return_onesided=real)
    if not real:
        f,p = np.fft.fftshift(f),np.fft.fftshift(p)
    # Equal-tail 99% occupied bandwidth, using the edges of retained PSD bins.
    df = fs/min(len(x),512)
    integral = np.cumsum(p)
    lo,hi = np.searchsorted(integral,[.005*integral[-1],.995*integral[-1]])
    lower,upper = max(0 if real else -fs/2,f[lo]-df/2),min(fs/2,f[hi]+df/2)
    win = signal.windows.hann(len(x),sym=False)
    fft = np.abs(np.fft.fft(v*win))/win.sum()
    freq = np.fft.fftfreq(len(x),1/fs)
    if real:
        freq = np.fft.rfftfreq(len(x),1/fs)
        fft = fft[:len(freq)]
        fft[1:len(fft)-int(len(x)%2==0)] *= 2
    else:
        freq,fft = np.fft.fftshift(freq),np.fft.fftshift(fft)
    return dict(fft_hz=freq.tolist(),fft=fft.tolist(),psd_hz=f.tolist(),psd_db=_db(p).tolist(),
                peak_hz=float(freq[np.argmax(fft)]) if fft.any() else None,
                band=[float(lower),float(upper)] if p.any() else None,
                bandwidth=float(upper-lower) if p.any() else 0.)


def _eye(x,sps,phase):
    if sps<2 or len(x)<3*sps:
        return None
    # Center each two-UI trace at the selected decision instant.
    y = x.real
    rows = np.lib.stride_tricks.sliding_window_view(y,2*sps+1)[phase::sps]
    if not len(rows):
        return None
    lo,hi = np.quantile(y,[.05,.95])
    mid = (lo+hi)/2
    center = rows[:,sps]
    upper,lower = center[center>=mid],center[center<mid]
    height = float(np.quantile(upper,.05)-np.quantile(lower,.95)) if len(upper) and len(lower) else None
    # Crossings use a fractional-sample interpolation and circular UI phases.
    k = np.flatnonzero((y[1:]>=mid)!=(y[:-1]>=mid))
    width = jitter = None
    if len(k)>=2:
        p = (k+(mid-y[k])/(y[k+1]-y[k]))/sps
        avg = np.angle(np.mean(np.exp(2j*math.pi*p)))/(2*math.pi)
        errors = (p-avg+.5)%1-.5
        jitter = float(np.std(errors))
        width = float(1-np.ptp(np.quantile(errors,[.05,.95])))
    return dict(traces=rows[:100].tolist(),height=height,width_ui=width,jitter_ui=jitter,
                threshold=float(mid),crossings=len(k),count=len(rows))


def _decisions(a,b,scheme,frame_size):
    if not len(a) or scheme=='analog':
        return None,None
    scatter = None
    if scheme=='bits':
        actual = a.real>=.5
        expected = b.real>=.5 if b is not None else None
    else:
        labels,ideal = constellation(scheme)
        actual,indices = demodulate(a,scheme)
        expected = None
        reference = ideal[indices]
        if b is not None:
            expected,decision = demodulate(b,scheme)
            reference = ideal[decision]
        error = abs(a-reference)**2
        evm = 100*math.sqrt(error.sum()/(abs(reference)**2).sum())
        groups = []
        for j,point in enumerate(ideal):
            values = a[indices==j]
            centroid = values.mean() if len(values) else None
            groups.append(dict(ideal=[point.real,point.imag],count=len(values),
                               center=[centroid.real,centroid.imag] if centroid is not None else None,
                               bits=''.join(map(str,labels[j]))))
        scatter = dict(groups=groups,evm=evm,reference='B' if b is not None else 'nearest',
                       i=a.real[:2048].tolist(),q=a.imag[:2048].tolist(),symbols=len(a))
    if expected is None:
        return scatter,None
    wrong = actual!=expected
    whole = len(wrong)//frame_size
    frames = wrong[:whole*frame_size].reshape(whole,frame_size).sum(axis=1)
    lost = int(np.count_nonzero(frames))
    errors = int(wrong.sum())
    return scatter,dict(bits=len(wrong),bit_errors=errors,ber=errors/len(wrong),
                        ber_ci=interval(errors,len(wrong)),frames=whole,frame_errors=lost,
                        fer=lost/whole if whole else None,fer_ci=interval(lost,whole) if whole else None,
                        wrong_bits=np.flatnonzero(wrong).tolist(),frame_counts=frames.tolist())


def _correlation(a,b,fs):
    size = min(len(a)//4,256)
    if size<4:
        return None
    # Positive lag means A arrives after B. Suppress bins with negligible support.
    x,y = a-a.mean(),b-b.mean()
    scale = np.linalg.norm(x)*np.linalg.norm(y)
    if scale==0:
        return None
    r = signal.correlate(x,y,method='fft')/scale
    bins = signal.correlation_lags(len(x),len(y))
    top = int(np.argmax(abs(r)))
    f,c = signal.csd(y,x,fs,nperseg=size,return_onesided=False)
    aa = signal.welch(x,fs,nperseg=size,return_onesided=False)[1]
    bb = signal.welch(y,fs,nperseg=size,return_onesided=False)[1]
    valid = (aa>1e-10*aa.max())&(bb>1e-10*bb.max())
    coherence = np.divide(abs(c)**2,aa*bb,out=np.zeros_like(aa),where=valid)
    return dict(lag=int(bins[top]),peak=float(abs(r[top])),lags=bins.tolist(),amplitude=abs(r).tolist(),
                hz=np.fft.fftshift(f).tolist(),csd_db=np.fft.fftshift(_db(abs(c))).tolist(),
                coherence=np.fft.fftshift(np.minimum(1.,coherence)).tolist())


def _time_frequency(x,fs,method):
    if len(x)<8:
        return None
    if method=='morlet':
        # Six-radian Morlet wavelets, normalized to equal filter energy.
        freqs = np.geomspace(2*fs/len(x),.48*fs,40)
        idx = np.arange(0,len(x),max(1,math.ceil(len(x)/180)))
        power = []
        for f in freqs:
            scale = 6*fs/(2*math.pi*f)
            half = min(len(x),math.ceil(4*scale))
            t = np.arange(-half,half+1)/scale
            wave = np.exp(6j*t-.5*t*t)
            z = signal.fftconvolve(x,wave/np.linalg.norm(wave),mode='same')
            power.append(abs(z[idx])**2)
        return dict(method=method,hz=freqs.tolist(),samples=idx.tolist(),db=_db(power).tolist())
    real = not x.imag.any()
    size = min(len(x),128)
    hop = max(1,size//4,math.ceil(len(x)/180))
    freqs,t,z = signal.stft(x.real if real else x,fs,nperseg=size,noverlap=size-hop,
                            return_onesided=real,boundary=None,padded=False)
    if not real:
        freqs,z = np.fft.fftshift(freqs),np.fft.fftshift(z,axes=0)
    return dict(method=method,hz=freqs.tolist(),samples=(t*fs).tolist(),db=_db(abs(z)**2).tolist())


def _align(rows, fs):
    """Common timeline with a band-limited rate change and no extrapolated samples."""
    n = min(math.floor((len(x)-1)*fs/rate)+1 for x,rate,_ in rows)
    aligned, origins = [], []
    for x, rate, label in rows:
        ratio = Fraction(fs/rate).limit_denominator(4096)
        up, down = ratio.numerator, ratio.denominator
        if not up or up > 4096 or abs(float(ratio)*rate/fs-1)*n > .01:
            raise ValueError('采样率相差过大或时间轴误差超过 0.01 点，请先转换采样率。')
        origins.append(dict(original_hz=rate,original_count=len(x),up=up,down=down,
                            peak_hz=_spectrum(x,rate)['peak_hz']))
        if up != down and n > 1:
            # Bound the intermediate output for short captures with a large upsampling factor.
            end = math.ceil((n-1)*down/up)+1+math.ceil(10*max(up,down)/up)
            x = signal.resample_poly(x[:end],up,down,padtype='line')
        aligned.append((x[:n],rate,label))
    return aligned,dict(rate_hz=fs,common_band_hz=min(r for _,r,_ in rows)/2,channels=origins)


def measure(payload,state=None,jobs=None,session=None):
    """Compute all views from exactly the same finite capture."""
    if payload.get('mode')=='sources':
        return {'sources':[dict(source='session',key=k,label=name,count=len(x),sample_rate=state.bundle.config.sample_rate)
                           for k,(name,x) in _signals(state).items()]}
    channels = payload.get('channels')
    if not isinstance(channels,list) or not 1<=len(channels)<=4 or not all(isinstance(c,dict) for c in channels):
        raise ValueError('请选择 1 到 4 路仪器输入。')
    if payload.get('mode')=='probe':
        if len(channels)!=2 or any(c.get('source')!='job' for c in channels):
            raise ValueError('请接入观测积木和发送参考。')
        # EVM covers the complete node output even when the dial shows only a preview.
        count = numeric(payload.get('count'),'符号数',1,262144,True)
        a,b = (_job_window(jobs,session,c,0,count)[0] for c in channels)
        if len(a)!=count or len(b)!=count:
            raise ValueError('请对齐两路积木的符号数。')
        power = np.sum(abs(b)**2)
        evm = float(100*np.sqrt(np.sum(abs(a-b)**2)/power)) if power else None
        return dict(evm=evm,channels=[dict(i=x.real[:1024].tolist(),q=x.imag[:1024].tolist()) for x in (a,b)])
    start = numeric(payload.get('offset',0),'窗口起点',0,262143,True)
    count = numeric(payload.get('count',1024),'窗口长度',1,MAX_WINDOW,True)
    sps = numeric(payload.get('sps',1),'每符号采样点数',1,256,True)
    phase = numeric(payload.get('phase',sps//2),'判决采样位置',0,sps-1,True)
    scheme = payload.get('scheme','qpsk')
    if scheme not in (*SCHEMES,'bits','analog'):
        raise ValueError('请选择星座判决方式。')
    method = payload.get('transform','stft')
    if method not in ('stft','morlet','waterfall'):
        raise ValueError('请选择时频方法。')
    frame_size = numeric(payload.get('frame_size',64),'每帧位数',1,65536,True)
    options = payload.get('generator',{})
    if not isinstance(options,dict):
        raise ValueError('请填写发生器参数。')
    generated = _generator(options,start,count) if any(s.get('source')=='generator' for s in channels) else None
    rows = []
    for spec in channels:
        x,rate,label = _channel(spec,start,count,generated,state,jobs,session)
        x = np.asarray(x,complex)
        if not len(x) or x.ndim!=1 or not np.isfinite(x).all() or np.max(abs(x))>1e30:
            raise ValueError('请检查输入采样与窗口起点。')
        rate = numeric(rate,'采样率',1e-9,1e12) if rate is not None else None
        rows.append((x,rate,label))
    # A zero offset gives a shared time origin even across independent sample rates.
    fs = rows[0][1] if all(rate for _,rate,_ in rows) else None
    alignment = None
    if fs and any(rate!=fs for _,rate,_ in rows):
        if start:
            raise ValueError('不同采样率的通道请将窗口起点设为 0，以共享时间原点。')
        rows,alignment = _align(rows,fs)
    n = min(len(x) for x,_,_ in rows)
    values = [x[:n] for x,_,_ in rows]
    a,b = values[0],values[1] if len(values)>1 else None
    trigger = payload.get('trigger','free')
    level = numeric(payload.get('level',0),'触发电平',-1e30,1e30)
    if trigger not in ('free','rising','falling','clip','residual','decision','loss'):
        raise ValueError('请选择触发方式。')
    event = 0
    if trigger in ('rising','falling'):
        candidates = np.flatnonzero((a.real[:-1]<level)&(a.real[1:]>=level) if trigger=='rising'
                                    else (a.real[:-1]>level)&(a.real[1:]<=level))
        event = int(candidates[0])+1 if len(candidates) else None
    scatter,errors = _decisions(a[phase::sps],b[phase::sps] if b is not None else None,scheme,frame_size)
    views = analyze(values,fs or 1,payload.get('analysis',{}),sps,scheme)
    views.update(bench.analyze(values,fs or 1,scheme,phase,sps,payload.get('analysis',{}),views))
    if trigger in ('clip','residual'):
        if trigger=='residual' and b is None:
            raise ValueError('请将对照序列接入 B 路。')
        where = np.flatnonzero(abs(a if trigger=='clip' else a-b)>abs(level))
        event = int(where[0]) if len(where) else None
    if trigger=='decision':
        if not errors:
            raise ValueError('请接入对应判决的 B 路参考。')
        width = 1 if scheme=='bits' else constellation(scheme)[0].shape[1]
        event = phase+errors['wrong_bits'][0]//width*sps if errors['bit_errors'] else None
    if trigger=='loss':
        if not views['sync']:
            raise ValueError('请接入不少于 16 点的同步参考。')
        event = next(iter(views['sync']['losses']),None)
    return dict(**views,sample_rate=fs,count=n,offset=start,trigger=event,alignment=alignment,
                channels=[dict(label=label,sample_rate=rate,i=x.real.tolist(),q=x.imag.tolist(),
                               rms=float(np.sqrt(np.mean(abs(x)**2))),peak=float(max(abs(x))))
                          for x,(_,rate,label) in zip(values,rows)],
                spectrum=_spectrum(a,fs or 1),constellation=scatter,eye=_eye(a,sps,phase),errors=errors,
                correlation=_correlation(a,b,fs or 1) if b is not None else None,
                timefreq=_time_frequency(a,fs or 1,method))
