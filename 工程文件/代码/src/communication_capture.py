"""Unknown I/Q detection, receiver selection and export to the Scratch engine."""
import base64
import binascii
import hashlib
import io
import time
import zlib

import numpy as np
from scipy import signal
from scipy.io import wavfile

from src import communication_capture_dsp as rx
from src import communication_dsp as dsp, communication_iq as iq, communications as c
from src.communication_measurements import _symbol_clock, _carrier


def demo(scheme, seed=42):
    """Only sampled observations leave the generator. The detector has no seed argument."""
    rng = np.random.default_rng(seed)
    fs, n = 8000, 2048
    t = np.arange(n)/fs
    if scheme in rx.LINEAR:
        x = np.repeat(rng.choice(c.constellation(scheme)[1], n//4),4)
    elif scheme in rx.ASK:
        lo = .3 if scheme=='ask2' else 0
        x = np.repeat(rng.choice(np.linspace(lo,1,4 if scheme=='ask4' else 2), n//8),8)
    elif scheme in rx.FSK:
        levels = rng.choice([-3,-1,1,3] if scheme=='fsk4' else [-1,1], n//8)
        freq = np.repeat(levels*(250 if scheme=='msk' else 500),8)
        x = np.exp(2j*np.pi*np.r_[0,np.cumsum(freq[:-1])]/fs)
    elif scheme=='ofdm':
        x = np.fft.ifft(rng.choice(c.constellation('qpsk')[1], (26,64)),axis=1)*8
        x = np.column_stack((x[:,-16:],x)).ravel()[:n]
    elif scheme in rx.ANALOG:
        audio = .6*np.sin(2*np.pi*61*t)+.25*np.cos(2*np.pi*119*t)
        x = {'am':1+audio, 'dsb':audio, 'fm':np.exp(2j*np.pi*420*np.cumsum(audio)/fs)}[scheme]
    else:
        raise ValueError('请选择样例制式。')
    x = x*np.exp(1j*(2*np.pi*31.25*t+.23))+.018*(rng.standard_normal(n)+1j*rng.standard_normal(n))
    return x, fs, '谛听  试验录波'


def read_file(p):
    name, data = p['name'], p['data']
    raw = base64.b64decode(data,validate=True)
    if len(raw)>8*1024*1024:
        raise ValueError('请选择 8 MiB 以内的录波文件。')
    if p.get('sha512') and hashlib.sha512(raw).hexdigest()!=p['sha512']:
        raise ValueError('SigMF 数据 SHA-512 与元数据校验值不一致。')
    fs = p.get('sample_rate',8000)
    ext = name.lower().split('.')[-1]
    if ext=='sigmf' or p.get('metadata'):
        info = iq.import_recording(data,p.get('metadata'),name)
        return iq.samples(info['program']['blocks'][0]['params']), info['sample_rate'], name
    if ext=='wav':
        fs, a = wavfile.read(io.BytesIO(raw))
        if a.dtype.kind=='u':
            a = a.astype(float)-128
        if a.ndim==1:
            a = a[:,None]
    elif ext in ('csv','txt'):
        rows = raw.decode('utf-8-sig').strip().splitlines()
        if not rows:
            raise ValueError('文本文件需要采样列。')
        delimiter = next((d for d in (',',';','\t') if d in rows[0]),None)
        try:
            [float(x) for x in rows[0].split(delimiter)]
        except ValueError:
            rows = rows[1:]
        col_i, col_q = int(p.get('i_column',1)), int(p.get('q_column',2))
        if col_i<1 or col_q<0:
            raise ValueError('列号从 1 开始，Q 列取 0 表示实信号。')
        a = np.loadtxt(rows, delimiter=delimiter, ndmin=2, usecols=(col_i-1,col_q-1) if col_q else (col_i-1,))
        return a[:,0]+(1j*a[:,1] if col_q else 0), fs, name
    else:
        datatype = p.get('datatype','cf32_le')
        types = {'cf32':'f4','cf64':'f8','ci16':'i2','ci8':'i1'}
        key,_,endian = datatype.partition('_')
        if key not in types or endian not in ('le','be'):
            raise ValueError('请选择二进制 I/Q 数值类型和字节序。')
        a = np.frombuffer(raw, ('>' if endian=='be' else '<')+types[key]).reshape(-1,2)
    if a.dtype.kind=='i':
        a = a.astype(float)/(2**(8*a.itemsize-1))
    col_i = int(p.get('i_column',1))-1
    col_q = int(p.get('q_column',2))-1 if a.shape[1]>1 else -1
    if not 0<=col_i<a.shape[1] or not -1<=col_q<a.shape[1]:
        raise ValueError('通道编号需要落在数据列内。')
    return a[:,col_i]+(1j*a[:,col_q] if col_q>=0 else 0), fs, name


def read(p):
    if p.get('demo'):
        x, fs, name = demo(p['demo'],p.get('seed',42))
    elif p.get('file'):
        x, fs, name = read_file(p['file'])
    else:
        rec = p.get('recording',{})
        fs = rec.get('sample_rate')
        name = rec.get('name','I/Q 采样')
        if 'data' in rec:
            x = iq.samples(rec)
        else:
            a = np.asarray(rec.get('i',[]),dtype=float)
            b = np.asarray(rec.get('q',np.zeros_like(a)),dtype=float)
            if a.ndim!=1 or b.shape!=a.shape:
                raise ValueError('I 与 Q 需要等长一维采样。')
            x = a+1j*b
    fs = c.numeric(fs,'采样率',16,1e9)
    start = c.numeric(p.get('offset',0),'起点',0,len(x),True)
    count = c.numeric(p.get('count',0),'窗口长度',0,iq.MAX_SAMPLES,True)
    x = np.asarray(x[start:start+count if count else None],dtype='<c8').astype(complex)
    if not (32<=len(x)<=iq.MAX_SAMPLES and np.isfinite(x).all()) or not np.any(x):
        raise ValueError('选择 32 至 262144 个有效采样点，至少包含一个非零点。')
    return x, fs, str(name)[:120] or 'I/Q 录波'


def _runs(mask):
    return np.flatnonzero(np.diff(np.r_[0,mask,0])).reshape(-1,2)


def spectrum(x, fs):
    n = min(512,len(x)//2)
    f,p = signal.welch(x,fs,nperseg=n,detrend=False,return_onesided=False)
    f,p = np.fft.fftshift(f),np.fft.fftshift(p)
    floor = np.quantile(p,.12)
    weight = np.maximum(p-floor,0)
    total = np.cumsum(weight)
    lo,hi = np.searchsorted(total,total[-1]*np.array([.005,.995]))
    bands = []
    mask = p>max(floor*6, p.max()*.005)
    for a,b in _runs(np.convolve(mask.astype(int),np.ones(3),'same')>0):
        mid = np.average(f[a:b],weights=p[a:b])
        bands.append(dict(center_hz=float(mid),bandwidth_hz=float(fs*(b-a)/n), power=float(p[a:b].sum()*fs/n)))
    width = max(8,len(x)//128)
    energy = np.array([np.mean(abs(x[j:j+width])**2) for j in range(0,len(x),width)])
    bursts = [[int(a*width),min(len(x),int(b*width))] for a,b in _runs(energy>max(np.max(energy)/32,np.min(energy)*.5))]
    return dict(hz=f.tolist(),db=(10*np.log10(p+1e-30)).tolist(),noise_db=float(10*np.log10(floor+1e-30)),
                detected=bool(bands), center_hz=float(np.average(f,weights=p)), bandwidth_hz=float((hi-lo+1)*fs/n),
                bands=sorted(bands,key=lambda b:-b['power'])[:10],bursts=bursts,
                snr_db=float(10*np.log10(max(1e-12,weight.mean()/max(floor,1e-30)))))


def _ofdm(x, fs):
    # Fold the cyclic correlation at hypothesized symbol periods, then seek a
    # contiguous CP matching the end of the corresponding Fourier window.
    best = dict(score=0.,nfft=64,cp=16,start=0,cfo=0.)
    for n in (16,32,64,128,256,512,1024,2048):
        for cp in (n//4,n//8,n//16):
            size = cp+n
            total = min((len(x)-n)//size,64)
            if total<4 or cp*total<48:
                continue
            a,b = x[:size*total],x[n:n+size*total]
            def moving(v):
                m = v.reshape(total,size).sum(axis=0)
                return np.convolve(np.r_[m,m[:cp-1]],np.ones(cp),'valid')
            corr = moving(b*a.conj())
            score = abs(corr)/np.sqrt(np.maximum(moving(abs(a)**2)*moving(abs(b)**2),1e-25))
            start = int(score.argmax())
            if score[start] > best['score']:
                best = dict(score=float(score[start]),nfft=n,cp=cp,start=start,
                            cfo=float(np.angle(corr[start])*fs/(2*np.pi*n)))
    return best


def _cluster(v,k):
    z = np.quantile(v,(.5+np.arange(k))/k)
    for _ in range(8):
        idx = abs(v[:,None]-z).argmin(axis=1)
        z = np.array([v[idx==j].mean() if np.any(idx==j) else z[j] for j in range(k)])
    return z,float(np.std(v-z[idx])/max(1e-12,np.mean(np.diff(z))))


def _clock(x):
    sps, start = _symbol_clock(x)
    if sps>1:
        return sps,start
    # Cyclostationary envelope energy for smooth pulse shaping.
    v = abs(x)**2
    spec = abs(np.fft.rfft(v-v.mean()))
    k = int(spec[1:].argmax())+1
    if spec[k]>np.linalg.norm(spec)*.28 and k>=10:
        period = len(v)/k
        if 2<=period<=128:
            sps = round(period)
            center = int(np.argmax([v[j::sps].mean() for j in range(sps)]))
            return sps,(center-(sps-1)//2)%sps
    return 1,0


def identify(data, fs, cfg):
    x = rx.norm(data[:16384])
    sps,start = _clock(x)
    sps = cfg.get('sps',sps)
    start = cfg.get('start',start)
    if sps+start>len(x):
        raise ValueError('请选择覆盖完整符号的窗口。')
    sym = rx.norm(rx.segments(x,start,sps))
    labels = {}
    def candidate(name, score, reason, **extra):
        labels[name] = dict(scheme=name,label=rx.LABELS[name],score=round(min(.999,max(0.,float(score))),5),
                            reason=reason, sps=sps,start=start,phase=0.,cfo=0.,spacing=fs/(2*sps),nfft=64,cp=16)
        labels[name].update(extra)
    c4 = abs(np.mean(sym**4)-3*np.mean(sym**2)**2)
    delta = float(np.std(np.diff(x)))
    env = float(np.std(abs(x)))
    for name,order in zip(rx.LINEAR,(2,4,8,4,4)):
        points = c.constellation(name)[1]
        slope = _carrier(sym,order) if len(sym)>8 else 0.
        if name.startswith('qam'):
            size = 8*len(sym)
            f = np.abs(np.fft.fft(sym**4,size))
            j = int(f.argmax())
            slope = 2*np.pi*np.fft.fftfreq(size)[j]/4
        k = np.arange(len(sym))
        y = sym*np.exp(-1j*slope*k)
        phase = np.angle(np.mean(y**order)/np.mean(points**order))/order
        y *= np.exp(-1j*phase)
        if name.startswith('qam') and len(sym)>8:
            # Refine the carrier by fitting phase against provisional decisions.
            for _ in range(3):
                ref = points[abs(y[:,None]-points).argmin(axis=1)]
                e = np.angle(y*ref.conj())
                center = k-k.mean()
                drift = np.dot(center,e)/np.dot(center,center)
                slope += drift
                phase += e.mean()-drift*k.mean()
                y = sym*np.exp(-1j*(phase+slope*k))
        error = np.min(abs(y[:,None]-points)**2,axis=1).mean()
        # Fourth cumulant is insensitive to an arbitrary constant phase.
        target = abs(np.mean(points**4)-3*np.mean(points**2)**2)
        observed = abs(np.mean(y**4)-3*np.mean(y**2)**2)
        cost = error+.008*np.log2(len(points))+.015*abs(observed-target)
        score = (1.025-3.25*cost)*(.6 if delta<.12 else 1)
        angle = np.degrees(phase-slope*((sps-1)/2+start)/sps)
        candidate(name,score,f'星座残差 {np.sqrt(error)*100:.2f}%  {order} 次幂载波谱',
                  cfo=float(slope*fs/(2*np.pi*sps)),phase=float((angle+180)%360-180))
    phase_inc = x[1:]*x[:-1].conj()
    inst = np.angle(phase_inc)*fs/(2*np.pi)
    amp = abs(x)
    center = float(np.angle(phase_inc.sum())*fs/(2*np.pi))
    z = rx.tune(x,fs,cfo=center)
    phase = float(np.rad2deg(np.angle(z.mean())))
    for name in rx.ASK:
        k = 4 if name=='ask4' else 2
        values = rx.segments(amp,start,sps)
        levels,err = _cluster(values,k)
        ratio = levels[0]/max(levels[-1],1e-8)
        penalty = ((name=='ook' and ratio>.14) or (name=='ask2' and ratio<=.14))
        gap = np.min(np.diff(levels))/max(1e-10,np.mean(np.diff(levels)))
        score = 1.02-2.8*err-.09*penalty-.07*(k==4)-max(0,.5-gap)
        if env<.06 or delta<.13:
            score *= .2
        candidate(name,score,f'{k} 级包络  低高比 {ratio:.2f}  簇内偏差 {err:.3f}',cfo=center,phase=phase)
    fp, off = _symbol_clock(inst)
    if fp==1 or sps==fp:
        fp,off = sps,start
    fp,off = cfg.get('sps',fp),cfg.get('start',off)
    samples = rx.frequency_segments(x,off,fp,fs)
    for name in rx.FSK:
        m = 4 if name=='fsk4' else 2
        centers,error = _cluster(samples,m)
        spacing = max(1e-6,float(np.mean(np.diff(centers))))
        index = spacing*fp/fs
        score = 1.09-1.2*error-.045*(m==4)-env*1.4
        if (name=='msk') != (abs(index-.5)<.085):
            score -= .16
        score -= np.std(np.diff(centers))/spacing
        if fp<=1 or index<.08 or np.min(np.bincount(abs(samples[:,None]-centers).argmin(axis=1),minlength=m))<.06*len(samples):
            score *= .5
        candidate(name,score,f'{m} 组瞬时频率  调制指数 {index:.3f}',spacing=spacing,
                  cfo=float(np.mean(centers)),sps=fp,start=off)
    # Narrowband analog hypotheses depend on envelope regularity and carrier presence.
    smooth = max(0., 1-np.mean(abs(np.diff(amp)))/max(env,.01))
    carrier = abs(np.mean(z))
    rotation = np.mean(abs(np.diff(inst)))
    candidate('am',smooth+.07 if carrier>.4 and env>.06 else .05,
              f'载波占比 {carrier:.3f}  包络平滑度 {smooth:.3f}',cfo=center,phase=phase)
    candidate('dsb',smooth+.12 if env>.28 and carrier<.3 and delta<.18 else .04,
              f'抑制载波  相邻点变化 {delta:.3f}',cfo=center,phase=float(np.degrees(np.angle(np.mean(z**2))/2)))
    candidate('fm',1.08-rotation/max(np.std(inst),1.) if env<.1 else .03,
              f'包络标准差 {env:.3f}  瞬时频率变化 {rotation:.1f} Hz',cfo=center)
    cp = _ofdm(x,fs)
    score = cp.pop('score')
    candidate('ofdm',score if env>.2 and delta>.6 else score*.3,f'循环前缀相关 {score:.3f}',**cp)
    return sorted(labels.values(),key=lambda v:-v['score']), float(c4)


def _crc8(data):
    r = 0
    for x in data:
        r ^= x
        for _ in range(8):
            r = ((r<<1)^(7 if r&128 else 0))&255
    return r


def _crc(data):
    if len(data)<3:
        return []
    out = []
    if _crc8(data[:-1])==data[-1]:
        out.append('CRC8')
    for n,alg,calc in ((2,'CRC16 CCITT',lambda b:binascii.crc_hqx(b,65535)),(4,'CRC32',zlib.crc32)):
        if len(data)>n+1:
            value = calc(data[:-n])
            for endian in ('big','little'):
                if value==int.from_bytes(data[-n:],endian):
                    out.append(alg+(' BE' if endian=='big' else ' LE'))
    return out


def frames(bits, cfg):
    bits = np.asarray(bits,np.uint8)
    period = cfg.get('frame_bits',0)
    repeats = []
    if len(bits)>=48:
        # Bound only the period search; frame counts include the entire selected interval.
        z = 1.-2*bits[:65536]
        corr = signal.correlate(z,z,method='fft')[len(z)-1:]/np.arange(len(z),0,-1)
        for i in np.argsort(-corr[16:len(z)//2+1])[:6]+16:
            if corr[i]>.15:
                repeats.append(dict(bits=int(i),match=float((1+corr[i])/2)))
        if not period and repeats:
            best = max(v['match'] for v in repeats)
            period = min(v['bits'] for v in repeats if v['match']>best-.04)
    length = period or min(len(bits),4096)
    start = cfg.get('bit_offset',0)
    if not length or length>len(bits)-start:
        return dict(period=period,repeat_candidates=repeats,frames=0,fixed=[],variable=[],preamble='',
                    consistency=None,crc_rate=None,formats=[])
    rows = bits[start:start+length*((len(bits)-start)//length)].reshape(-1,length)
    runs, candidates, fixed = [], [], np.zeros(length,dtype=bool)
    if len(rows)>1:
        fixed = rows.max(axis=0)==rows.min(axis=0)
        for a,b in _runs(fixed)[:32]:
            runs.append([int(a),int(b)])
    for order in ('big','little'):
        for off in range(min(8,length)):
            stream = bits[start+off:start+off+length*min(12,len(rows))]
            n = len(stream)//length
            if not n:
                continue
            records = np.packbits(stream[:n*length].reshape(-1,length)[:,:length//8*8],axis=1,bitorder=order)
            checks = {}
            for row in records:
                for kind in _crc(bytes(row)):
                    checks[kind] = checks.get(kind,0)+1
            raw = bytes(records[0])
            print_ratio = sum(32<=x<127 for x in raw)/max(1,len(raw))
            candidates.append(dict(offset=off,byte_order=order,crc=checks,frames=n,
                                   passed=max(checks.values(),default=0),
                                   printable=round(print_ratio,3),text=raw[:100].decode('utf8','replace'),
                                   hex=raw[:100].hex(' '),
                                   length_bytes=[i+1 for i,x in enumerate(raw[:12]) if x in (len(raw),len(raw)-i-1) and x>0]))
    candidates.sort(key=lambda v:(v['passed'],v['printable']),reverse=True)
    view = candidates[0]
    return dict(period=period, repeat_candidates=repeats, frames=len(rows),fixed=runs,
                variable=_runs(~fixed)[:32].tolist(), preamble=''.join(map(str,rows[0,:min(128,runs[0][1])])) if runs and runs[0][0]==0 else '',
                consistency=float(np.mean(fixed)) if len(rows)>1 else None,
                crc_rate=view['passed']/view['frames'] if view['passed'] else None, formats=candidates)


def _program(x, fs, name, mode, tuning, clock, eq, pll, center_hz=0):
    mapped = rx.mapping(mode)
    source = dict(data=iq.encoded(x),name=name,rate_hz=fs,center_hz=center_hz,scheme=iq.SCHEMES.index(mapped))
    parts = [('iq_source',source),('rx_capture_tune',tuning)]
    if mode in rx.ANALOG:
        parts.append(('rx_capture_analog',dict(method=rx.ANALOG.index(mode))))
    else:
        parts.append(('rx_capture_clock',clock))
        if pll:
            parts.append(('rx_carrier',dict(bandwidth=.012)))
        parts.extend([('rx_capture_equalize',dict(method=eq)),('demod_'+mapped,{})])
    parts.append(('sink',{}))
    p = c.preset([k for k,_ in parts],dict(enumerate(v for _,v in parts)))
    p.update(sample_rate=min(48000,fs),symbol_rate=min(100000,max(1,fs/clock['sps'])))
    return c.build(p)['program']


def _reference(text):
    text = ''.join(str(text).split())
    if set(text)-{'0','1'}:
        raise ValueError('已知参考请填入 0 和 1。')
    return np.frombuffer(text.encode('ascii'),dtype=np.uint8)-48


def grade(bits, reference, cfg):
    """Grade the full frozen stream. A known frame size defines expected complete frames."""
    start = cfg.get('bit_offset',0)
    received = bits[start:]
    count = min(len(received),len(reference))
    mismatches = received[:count]!=reference[:count]
    errors = int(mismatches.sum())
    result = dict(expected=len(reference),compared=count,errors=errors,ber=errors/count if count else None,
                  coverage=count/len(reference) if len(reference) else None,
                  missing=len(reference)-count,extra=len(received)-count if len(reference) else None,
                  first_error=int(np.argmax(mismatches))+start if errors else None)
    size = cfg.get('frame_bits',0)
    if size and len(reference)>=size:
        total,complete = len(reference)//size,count//size
        wrong = int(np.any(mismatches[:complete*size].reshape(complete,size),axis=1).sum())
        result.update(expected_frames=total,received_frames=complete,lost_frames=total-complete,
                      error_frames=wrong,frame_error_rate=(wrong+total-complete)/total)
    return result


def _try_receiver(x, fs, mode, clock, eq, pll, truth, cfg):
    start = time.perf_counter()
    mapped = rx.mapping(mode)
    points = dsp.constellation(mapped)[1]
    y, rate, details = rx.recover(x,fs,clock)
    if pll:
        y, carrier = dsp.carrier_recover(y,mapped,.012)
        details.update(carrier)
    y, update = rx.equalize(y,points,eq,5,.008)
    details.update(update)
    bits, idx = dsp.decisions(y,mapped)
    ref = points[idx]
    evm = abs(y-ref)**2
    mse = float(evm.mean())
    angle = y*ref.conj()
    slope = np.angle(np.vdot(angle[:-1], angle[1:])) if len(angle)>1 else 0.
    # Max-log LLR magnitudes from both subsets of each bit position.
    llr = abs(dsp.soft_demod(y[:4096],mapped,max(mse,1e-7)))
    reliability = float(np.mean(np.tanh(llr/2)))
    lock = float(np.mean(evm<.25*float(np.min(abs(points[1:]-points[0]))**2)))
    check = frames(bits,cfg)
    crc = check['crc_rate']
    comparison = grade(bits,truth,cfg)
    compared,ber = comparison['compared'],comparison['ber']
    score = 1/(1+mse**.5) + .12*lock + .04*reliability + .15*(crc or 0) - (ber or 0)
    windows = np.array_split(evm,min(64,len(evm)))
    track = [float(np.sqrt(b.mean())*100) for b in windows]
    label = 'OFDM FFT' if mode=='ofdm' else rx.TIMING[clock['timing']]
    result = dict(name='  '.join([label,'Costas / PLL' if pll else '固定相位',rx.EQ[eq]]),
                  timing=clock['timing'],eq=eq,pll=pll,score=round(float(score),6),count=len(bits),
                  evm_percent=100*mse**.5,residual_hz=float(slope*rate/(2*np.pi)),stability=lock,
                  reliability=reliability,crc_rate=crc,consistency=check['consistency'],ber=ber,compared=compared,
                  convergence=track, distance_count=len(y)*len(points), elapsed_ms=(time.perf_counter()-start)*1000)
    return result, check, y, bits, details


def _validate(cfg,fs):
    limits = {'sps':(1,512),'baud':(fs/512,fs),'start':(0,4096,True),'center':(-fs/2,fs/2),
              'bandwidth':(0,fs),'cfo':(-fs/2,fs/2),'phase':(-360,360),'spacing':(.000001,fs),
              'timing':(0,2,True),'eq':(0,len(rx.EQ)-1,True),'nfft':(8,4096,True),
              'cp':(1,2048,True),'frame_bits':(0,65536,True),'bit_offset':(0,65535,True)}
    for key,limit in limits.items():
        if key in cfg:
            cfg[key] = c.numeric(cfg[key],key,*limit)
    if 'baud' in cfg:
        cfg['sps'] = fs/cfg.pop('baud')
    if 'pll' in cfg and type(cfg['pll']) is not bool:
        raise ValueError('载波环设置应为布尔值。')
    if 'scheme' in cfg and cfg['scheme'] not in rx.LABELS:
        raise ValueError('请选择有效调制方式。')


def run(payload):
    x,fs,name = read(payload)
    cfg = dict(payload.get('settings',{}))
    _validate(cfg,fs)
    spec = spectrum(x,fs)
    origin = payload.get('file') or payload.get('recording') or {}
    center_hz = c.numeric(origin.get('center_hz',0),'中心频率',0,1e12)
    record = dict(name=name,sample_rate=fs,count=len(x),center_hz=center_hz)
    if len(x)<=16384:
        record.update(i=x.real.tolist(),q=x.imag.tolist())
    else:
        record.update(data=iq.encoded(x))
    record['digest'] = hashlib.sha256(x.astype('<c8').tobytes()).hexdigest()
    out = dict(recording=record,spectrum=spec,labels=rx.LABELS)
    if payload.get('preview'):
        return out
    if payload.get('analytic'):
        if np.iscomplexobj(x) and np.any(x.imag):
            raise ValueError('生成解析信号时选择实数单通道。')
        x = signal.hilbert(x.real).astype('<c8').astype(complex)
        record.pop('i',None)
        record.pop('q',None)
        record['data'] = iq.encoded(x)
        record['digest'] = hashlib.sha256(x.astype('<c8').tobytes()).hexdigest()
    tuning = dict(center=cfg.get('center',0),bandwidth=cfg.get('bandwidth',0))
    base = rx.tune(x,fs,**tuning)
    candidates,c4 = identify(base,fs,cfg)
    best = candidates[0]
    mode = cfg.get('scheme',best['scheme'])
    chosen = next(r for r in candidates if r['scheme']==mode)
    settings = {k:chosen[k] for k in ('sps','start','spacing','cfo','phase','nfft','cp')}
    settings.update(cfg)
    settings.update(tuning,scheme=mode)
    tuning.update(phase=settings['phase'],cfo=settings['cfo'])
    shifted = rx.tune(base,fs,cfo=tuning['cfo'],phase=tuning['phase'])
    clock = {k:settings[k] for k in ('sps','start','spacing','nfft','cp')}
    clock.update(modulation=rx.WAVES.index(mode) if mode in rx.WAVES else 0,timing=0)
    metrics = dict(occupied_hz=spec['bandwidth_hz'],snr_db=spec['snr_db'],cfo_hz=tuning['cfo'],
                   phase_deg=tuning['phase'],match=chosen['score'],cumulant4=c4)
    if mode not in rx.ANALOG:
        metrics['baud'] = fs/clock['sps'] if mode!='ofdm' else fs/(clock['nfft']+clock['cp'])
    # Broad, structureless noise may match dense constellations by chance.
    uncertain = best['score']<.7 or (spec['snr_db']<2 and best['score']<.79) or np.std(base)<1e-8
    out.update(candidates=candidates,selected=mode,identified='unknown' if uncertain else best['scheme'],
               settings=settings,metrics=metrics)
    if mode in rx.ANALOG:
        y = rx.analog(shifted,fs,rx.ANALOG.index(mode))
        eq,pll=0,False
        metrics.update(rms=float(np.mean(y*y)**.5))
        out.update(receivers=[],frame=None,demodulated=y[:4096].tolist())
    else:
        evaluation = payload.get('evaluation','independent')
        if evaluation not in ('independent','guided'):
            raise ValueError('请选择独立盲测或参考辅助。')
        # Independent receivers never see the private reference, including during the final pass.
        ref = _reference(payload.get('reference','')) if evaluation=='guided' else np.empty(0,dtype=np.uint8)
        plans = [(0,0,False)]
        if mode in rx.LINEAR+('ofdm',):
            plans.extend([(0,4,True),(0,2 if mode.startswith('qam') else 1,True)])
            if mode in rx.LINEAR and clock['sps']>=2:
                plans.extend([(1,3,True),(2,6,True)])
        forced = any(k in cfg for k in ('timing','eq','pll'))
        requested = (cfg.get('timing',0),cfg.get('eq',0),cfg.get('pll',False))
        if forced and requested not in plans:
            plans.append(requested)
        # Equal observation budget for all candidates. Re-run the chosen receiver on the whole file.
        trial = shifted[:max(8192,min(len(x),cfg.get('frame_bits',0)*int(np.ceil(clock['sps']))+clock['start']))]
        if len(x)>len(trial) and clock['start']+clock['nfft']+clock['cp']>len(trial):
            trial = shifted[:16384]
        results = []
        for timing,eq,pll in plans:
            code = dict(clock,timing=timing)
            result = _try_receiver(trial,fs,mode,code,eq,pll,ref,cfg)
            results.append(((timing,eq,pll),result))
        results.sort(key=lambda item:-item[1][0]['score'])
        key,chosen_result = next(r for r in results if r[0]==requested) if forced else results[0]
        timing,eq,pll = key
        clock.update(timing=timing)
        if len(trial)<len(x):
            chosen_result = _try_receiver(shifted,fs,mode,clock,eq,pll,ref,cfg)
        winner,frame,y,bits,details = chosen_result
        settings.update(timing=timing,eq=eq,pll=pll)
        metrics.update({k:winner[k] for k in ('evm_percent','residual_hz','stability','reliability','ber','crc_rate','count')})
        bits.flags.writeable = False
        out['bit_digest'] = hashlib.sha256(bits.tobytes()).hexdigest()
        out['evaluation'] = evaluation
        if evaluation=='independent':
            ref = _reference(payload.get('reference',''))
        out['grade'] = grade(bits,ref,cfg)
        if out['grade']['expected']:
            metrics.update(out['grade'])
        out.update(receivers=[dict(r[0],selected=id_==key) for id_,r in results],decision=winner,
                   frame=frame,details=details,trial_count=len(trial),
                   symbols=dict(i=y[:2048].real.tolist(),q=y[:2048].imag.tolist()),
                   bits=''.join(map(str,bits[:65536])))
    out['program'] = _program(x,fs,name,mode,tuning,clock,eq,pll,center_hz)
    # Branches share a single recording in transit. Scratch expands it on import.
    for rec in out['receivers']:
        path = _program(x[:len(trial)],fs,name,mode,tuning,dict(clock,timing=rec['timing']),rec['eq'],rec['pll'],center_hz)
        rec['steps'] = path['blocks'][1:]
    return out
