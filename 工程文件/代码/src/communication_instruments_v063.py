"""Additional measurements on the same finite capture as the four-channel bench."""
import math

import numpy as np
from scipy import signal

from src.communication_board_link import HEADER, MAGIC, crc16_bytes, encode_frame
from src.communications import constellation, demodulate


def uart_packets(message):
    """RS1 recording with one damaged frame, its retransmission, and a gap."""
    bits = np.unpackbits(np.frombuffer(message.encode(), np.uint8))
    first, retry, last = (encode_frame(bits, i) for i in (0, 1, 3))
    damaged = retry[:-1]+bytes([retry[-1] ^ 1])
    return first+damaged+retry+last


def _db(power):
    return 10*np.log10(np.maximum(power, 1e-24))


def _rms(x):
    return float(np.sqrt(np.mean(abs(x)**2)))


def _vector(a, b, scheme, phase, sps):
    if scheme in ('analog', 'bits'):
        return None
    x = a[phase::sps]
    if not len(x):
        return None
    if b is None:
        _, indices = demodulate(x, scheme)
        ref = constellation(scheme)[1][indices]
    else:
        ref = b[phase::sps]
    norm = _rms(ref)
    if not norm:
        return None
    error = (x-ref)/norm
    amplitude = (abs(x)-abs(ref))/norm
    angular = np.degrees(np.angle(x*ref.conj()))
    reliable = (abs(x)>0) & (abs(ref)>0)
    evm = _rms(error)
    return dict(reference='B' if b is not None else 'nearest', evm=100*evm,
                mer_db=-20*math.log10(evm) if evm else None,
                phase_rms=_rms(angular[reliable]) if reliable.any() else None,
                amplitude_rms=100*_rms(amplitude), i=error.real.tolist(), q=error.imag.tolist(),
                amplitude=(100*amplitude).tolist(), phase=angular.tolist())


def _network(a, b, fs):
    """H1 estimator from the cross-spectrum, retaining excited bins only."""
    if b is None or len(a)<16 or not np.ptp(b):
        return None
    size = min(512, len(a)//2)
    real = not (a.imag.any() or b.imag.any())
    x, y = (b.real, a.real) if real else (b, a)
    kw = dict(fs=fs, nperseg=size, detrend=False, return_onesided=real)
    f, xy = signal.csd(x, y, **kw)
    xx, yy = (signal.welch(v, **kw)[1] for v in (x, y))
    ok = xx > xx.max()*1e-7
    indices = np.argsort(f)
    k = indices[ok[indices]]
    if not len(k):
        return None
    h = xy[k]/xx[k]
    coherence = np.divide(abs(h)**2*xx[k], yy[k], out=np.zeros(len(k)), where=yy[k]>0)
    freq = f[k]
    angle = np.angle(h)
    delay = np.full(len(k), np.nan)
    # Group delay across an unexcited band is undefined.
    for span in np.split(np.arange(len(k)), np.flatnonzero(np.diff(freq)>1.5*fs/size)+1):
        if len(span)>1:
            angle[span] = np.unwrap(angle[span])
            delay[span] = -np.gradient(angle[span], 2*np.pi*freq[span])
    return dict(hz=freq.tolist(), gain_db=_db(abs(h)**2).tolist(), phase_deg=np.degrees(angle).tolist(),
                coherence=np.clip(coherence, 0, 1).tolist(),
                delay=[float(v) if np.isfinite(v) else None for v in delay], step=fs/size)


def _phase_noise(a, b, fs):
    if len(a)<32 or not a.any():
        return None
    def analytic(x):
        return x if x.imag.any() else signal.hilbert(x.real)
    z = analytic(a)
    aided = b is not None and bool(b.any())
    if aided:
        z = z*analytic(b).conj()
    if not z.any():
        return None
    t = np.arange(len(z), dtype=float)
    t -= t.mean()
    angles = np.unwrap(np.angle(z))
    slope = (t @ angles)/(t @ t)
    residual = angles-angles.mean()-slope*t
    f, density = signal.welch(residual, fs, nperseg=min(len(a), 1024), detrend=False)
    # SSB L(f) is half the one-sided phase PSD at positive offsets.
    integral = np.cumsum(density[1:])*(f[1]-f[0])
    return dict(hz=f[1:].tolist(), ssb_db=_db(density[1:]/2).tolist(), aided=aided,
                frequency=float(slope*fs/(2*np.pi)), rms_deg=math.degrees(_rms(residual)),
                integrated_deg=np.degrees(np.sqrt(integral)).tolist())


def _edges(x, fs):
    """Fractional rising edge times, with corresponding falling edges."""
    if len(x)<4 or not np.ptp(x):
        return None, None
    lo, hi = np.quantile(x, [.05, .95])
    level = float((lo+hi)/2 if lo<hi else (x.max()+x.min())/2)
    high = x>=level
    change = np.flatnonzero(high[:-1]!=high[1:])
    times = (change+(level-x[change])/(x[change+1]-x[change]))/fs
    rising, falling = times[high[change+1]], times[high[change]]
    if len(rising)<2:
        return None, None
    periods = np.diff(rising)
    mean = float(periods.mean())
    down = falling[np.searchsorted(falling, rising[:-1])]
    half = len(periods)//2
    drift = 1/periods[-half:].mean()-1/periods[:half].mean() if half else None
    counter = dict(level=level, frequency=1/mean, period=mean, cycles=len(periods),
                   duty=float(np.mean((down-rising[:-1])/periods)),
                   drift=float(drift) if half else None, rates=(1/periods).tolist())
    if len(periods)<2:
        return counter, None
    tie = rising-rising[0]-np.arange(len(rising))*mean
    diff = np.diff(periods)
    hist, bins = np.histogram(tie, bins=min(48, math.ceil(math.sqrt(len(tie)))))
    jitter = dict(tie=tie.tolist(), periods=(periods-mean).tolist(), cycle=diff.tolist(),
                  period_rms=float(periods.std()), tie_rms=_rms(tie), tie_pp=float(np.ptp(tie)),
                  cycle_rms=_rms(diff), bin_center=((bins[1:]+bins[:-1])/2).tolist(), hist=hist.tolist())
    return counter, jitter


def _distortion(x, fs):
    """Single real tone in the I channel, Hann main lobe integration."""
    n = len(x)
    if n<32 or not np.ptp(x):
        return None
    y = x-x.mean()
    power = abs(np.fft.rfft(y*signal.windows.hann(n, sym=False)))**2
    power[0] = 0
    if n%2==0:
        power[-1] *= .5
    peak = int(np.argmax(power))
    if peak<3 or peak>=len(power)-2:
        return None
    # Interpolate between neighboring Hann bins to keep harmonics aligned.
    l, c, r = np.sqrt(power[peak-1:peak+2])
    center = peak+2*(r-l)/(l+2*c+r)
    base = float(power[peak-2:peak+3].sum())
    if not base:
        return None
    residual = power.copy()
    residual[peak-2:peak+3] = 0
    noise = float(residual.sum())
    harmonics = []
    remaining = residual.copy()
    for multiple in range(2, 11):
        k = round(multiple*center)
        if k>n//2:
            break
        band = slice(k-2, k+3)
        harmonics.append(float(remaining[band].sum()/base))
        remaining[band] = 0
    spur = int(np.argmax(residual))
    spur_ratio = min(1e24, float(residual[spur]/power[peak]))
    return dict(frequency=center*fs/n, thd=100*math.sqrt(sum(harmonics)) if harmonics else None,
                thdn=100*math.sqrt(noise/base), sinad=-float(_db(noise/base)),
                sfdr=-float(_db(spur_ratio)), spur_hz=spur*fs/n,
                harmonic_db=_db(harmonics).tolist(), hz=np.fft.rfftfreq(n, 1/fs).tolist(),
                db=_db(power/power[peak]).tolist())


def _sounder(a, b, fs, channel):
    if not channel or channel['rank']!=len(channel['i']):
        return None
    power = np.array(channel['power'])
    if not power.any():
        return None
    power /= power.sum()
    # Frequency correlation implied by the measured power delay profile.
    corr = abs(np.fft.rfft(power, n=1024))
    offsets = np.arange(len(corr))*fs/1024
    def crossing(level):
        ix = np.flatnonzero(corr<=level)
        return float(offsets[ix[0]]) if len(ix) else None
    # Track the strongest delay using normalized blockwise cross products.
    lag = channel['peak']
    step = max(8, math.ceil((len(a)-lag)/256))
    pieces = (len(a)-lag)//step
    doppler = None
    if pieces>=8:
        take = pieces*step
        src = b[:take].reshape(pieces, step)
        rx = a[lag:lag+take].reshape(pieces, step)
        weights = np.sum(abs(src)**2, axis=1)
        h = np.divide((src.conj()*rx).sum(axis=1), weights,
                      out=np.zeros(pieces, complex), where=weights>0)
        f, p = signal.periodogram(h, fs/step, window='hann', detrend=False, return_onesided=False)
        if p.any():
            f, p = np.fft.fftshift(f), np.fft.fftshift(p)
            doppler = dict(hz=f.tolist(), db=_db(p/p.max()).tolist(), peak=float(f[p.argmax()]))
    return dict(tau=(np.arange(len(power))/fs).tolist(), pdp_db=_db(power).tolist(),
                hz=offsets.tolist(), corr=corr.tolist(), bw50=crossing(.5), bw90=crossing(.9),
                rms=channel['rms_delay'], mean=channel['mean_delay'], doppler=doppler)


def _protocol(logic, mode, phase, sps):
    frames = logic['frames']
    bad = sum(not f['stop'] or not f['parity'] for f in frames)
    uart = bytes(f['value'] for f in frames)
    if mode not in ('uart', 'rs1', 'packet'):
        raise ValueError('请选择 UART、RS1 或实验分包。')
    records = []
    if mode=='packet':
        bits = logic['levels'][0][phase::sps]
        stream = np.packbits(bits[:len(bits)//8*8]).tobytes()
    else:
        stream = uart
    pos = 0
    if mode=='uart' and MAGIC in uart:
        mode = 'rs1'
    header = HEADER.size if mode=='rs1' else 4
    seen, accepted = set(), set()
    previous = None
    while mode!='uart' and pos+header+2<=len(stream):
        if mode=='rs1':
            pos = stream.find(MAGIC, pos)
            if pos<0 or pos+header+2>len(stream):
                break
        seq = int.from_bytes(stream[pos+header-4:pos+header-2], 'big')
        length = int.from_bytes(stream[pos+header-2:pos+header], 'big')
        count = (length+7)//8 if mode=='rs1' else length
        end = pos+header+count+2
        if end>len(stream):
            if mode=='packet':
                break
            pos += 1
            continue
        crc = crc16_bytes(stream[pos:end-2])==stream[end-2:end]
        valid = crc and (mode=='packet' or all(f['stop'] and f['parity'] for f in frames[pos:end]))
        # Extend the 16-bit wire sequence through wrap-around before finding gaps.
        key = seq if previous is None else previous+(seq-previous+32768)%65536-32768
        previous = key
        records.append(dict(sequence=seq, start=frames[pos]['start'] if mode=='rs1' else phase+pos*8*sps,
                            size=count, crc=crc, valid=valid, retry=key in seen,
                            payload=stream[pos+header:end-2].hex(' ').upper()))
        seen.add(key)
        if valid:
            accepted.add(key)
        pos = end
    if not stream:
        return None
    missing = max(seen)-min(seen)+1-len(accepted) if seen else 0
    return dict(mode=mode, bytes=len(stream), hex=stream[:64].hex(' ').upper(),
                uart_errors=bad if mode!='packet' else None, packets=records,
                missing=missing, retries=sum(r['retry'] for r in records),
                crc_errors=sum(not r['crc'] for r in records), accepted=len(accepted))


def analyze(values, fs, scheme, phase, sps, options, views):
    a = values[0]
    b = values[1] if len(values)>1 else None
    counter, jitter = _edges(a.real, fs)
    stats = [dict(mean_i=float(x.real.mean()), mean_q=float(x.imag.mean()),
                  power=float(np.mean(abs(x)**2)), span=float(np.ptp(x.real))) for x in values]
    return dict(vector=_vector(a,b,scheme,phase,sps), network=_network(a,b,fs),
                phase_noise=_phase_noise(a,b,fs), jitter=jitter, counter=counter,
                distortion=_distortion(a.real,fs), sounder=_sounder(a,b,fs,views['channel']),
                protocol=_protocol(views['logic'],options.get('protocol','uart'),phase,sps),
                statistics=stats)
