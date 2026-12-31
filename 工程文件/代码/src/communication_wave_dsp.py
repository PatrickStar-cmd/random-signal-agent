"""Preamble acquisition and burst receiver shared by the desktop and MicroPython."""
import math

# Repeated QPSK training word. No payload bits enter the receiver.
WORD = (0, 1, 3, 0, 2, 3, 2, 0, 0, 3, 1, 2, 1, 1, 3, 2)
TRAINING = [complex(1-(k&2), 1-2*(k&1)) / math.sqrt(2) for k in WORD]*2


def conj(z):
    return complex(z.real,-z.imag)


def pairs(values):
    return [(v.real, v.imag) for v in values]


def phasor(angle):
    return complex(math.cos(angle), math.sin(angle))


def envelope(payload):
    return [0j]+TRAINING+[complex(i,q) for i,q in payload]+[0j,0j]


def impair(samples, cfg, draws):
    rate, sps, echo = cfg[1], cfg[5], cfg[7]/1000
    sigma = 0 if cfg[13]>=6000 else math.sqrt(.5*10**(-cfg[13]/1000))
    step = 2*math.pi*cfg[6]/(1000*rate*sps)
    phase = math.pi*cfg[15]/18000
    out = []
    for i,value in enumerate(samples):
        if i>=sps:
            value += echo*samples[i-sps]
        point = value*phasor(phase+(i-sps)*step)
        if sigma:
            point += sigma*math.sqrt(-2*math.log(next(draws)))*phasor(2*math.pi*next(draws))
        out.append(point)
    return out


def convolve(x, taps):
    center = len(taps)//2
    return [sum(taps[j]*x[k+center-j] for j in range(max(0,k+center-len(x)+1),min(len(taps),k+center+1)))
            for k in range(len(x))]


def pulse(sps, beta):
    p = math.pi
    taps = []
    for i in range(-3*sps,3*sps+1):
        t = i/sps
        if i==0:
            v = 1+beta*(4/p-1)
        elif abs(abs(4*beta*t)-1)<1e-5:
            v = beta/math.sqrt(2)*((1+2/p)*math.sin(p/(4*beta))+(1-2/p)*math.cos(p/(4*beta)))
        else:
            v = (math.sin(p*t*(1-beta))+4*beta*t*math.cos(p*t*(1+beta)))/(p*t*(1-(4*beta*t)**2))
        taps.append(v)
    return taps


def shape_rrc(symbols, sps, beta):
    x = [0j]*(len(symbols)*sps)
    for k,z in enumerate(symbols):
        x[k*sps+sps//2] = z
    shaped = convolve(x,pulse(sps,beta))
    peak = max(abs(z) for z in shaped)
    return [z/peak for z in shaped]


def transmit(payload,cfg):
    symbols = [0j]*cfg[22]+envelope(payload)
    if cfg[14]:
        return shape_rrc(symbols,cfg[5],cfg[14]/100)
    return [z for z in symbols for _ in range(cfg[5])]


def matched(x,sps,beta):
    taps = pulse(sps,beta) if beta else [1.]*sps
    norm = sum(v*v for v in taps)
    return convolve(x,[v/norm for v in taps])


def lowpass(x,taps,sps):
    h = []
    for k in range(taps):
        u = math.pi*(k-taps//2)/sps
        h.append((math.sin(u)/u if u else 1)*(.54-.46*math.cos(2*math.pi*k/(taps-1))))
    scale = sum(h)
    return convolve(x,[v/scale for v in h])


def resample(x,rate):
    out = []
    for k in range(len(x)):
        t = min(k*rate,len(x)-1)
        i = int(t)
        out.append(x[i]+(x[min(i+1,len(x)-1)]-x[i])*(t-i))
    return out


def remove_dc(x,pilot):
    dc = sum(pilot)/len(pilot)
    return [z-dc for z in x]


def apply_agc(x,pilot):
    rms = math.sqrt(sum(abs(z)**2 for z in pilot)/len(pilot))
    return [z/max(rms,.001) for z in x]


def balance_iq(x,pilot):
    power = sum(z.real**2 for z in pilot)
    leakage = sum(z.real*z.imag for z in pilot)/max(power,1e-6)
    q = sum((z.imag-leakage*z.real)**2 for z in pilot)
    scale = math.sqrt(power/max(q,1e-6))
    return [complex(z.real,(z.imag-leakage*z.real)*scale) for z in x]


def decision(x,i,sps,filtered):
    return x[i+sps//2] if filtered else sum(x[i:i+sps])/sps


def frame_search(samples,sps,extra,filtered):
    # Differential correlation removes a common phase and constant phase step.
    best, start = -1., 0
    for offset in range((3+extra)*sps+1):
        total, energy, previous = 0j, 0., 0j
        for k,pilot in enumerate(TRAINING):
            a = offset+k*sps
            z = decision(samples,a,sps,filtered)*conj(pilot)
            if k:
                total += z*conj(previous)
                energy += .5*(abs(z)**2+abs(previous)**2)
            previous = z
        score = abs(total)/(energy+1e-8)
        if score>best:
            start, best = offset, score
    return start,best


def synchronize(samples, sps, filtered=False):
    start,best = frame_search(samples,sps,0,filtered)
    n = len(samples)//sps-3
    data = [decision(samples,a,sps,filtered) for a in range(start,start+n*sps,sps)]
    return data,start,best


def recover(data, rate):
    repeated = sum(data[k+16]*conj(data[k]) for k in range(16))
    omega = math.atan2(repeated.imag, repeated.real)/16
    h = sum(data[k]*phasor(-omega*k)*conj(p) for k,p in enumerate(TRAINING))/len(TRAINING)
    gain = abs(h)
    angle = math.atan2(h.imag,h.real)
    restored = [x*phasor(-angle-k*omega)/max(gain,.001) for k,x in enumerate(data)]
    return restored, omega*rate/(2*math.pi), angle*180/math.pi, gain


def equalize(data, taps, mu):
    # Train on the known preamble, then freeze the weights for the payload.
    weights = [1+0j]+[0j]*(taps-1)
    for _ in range(6):
        for k in range(taps-1,len(TRAINING)):
            x = [data[k-j] for j in range(taps)]
            error = TRAINING[k]-sum(w*v for w,v in zip(weights,x))
            step = mu*error/(.001+sum(abs(v)**2 for v in x))
            weights = [w+step*conj(v) for w,v in zip(weights,x)]
    out = [sum(weights[j]*data[k-j] for j in range(taps))
           for k in range(len(TRAINING),len(data))]
    return out,pairs(weights)


def process_wave(steps,cfg,raw,clipped,draws):
    info = {'clipped':clipped,'taps':[],'frequency_hz':None,'phase_deg':None,'gain':None}
    nodes,times = {},{}
    sps,base,filtered = cfg[5],0,False
    for key,kind,a,b,_ in steps:
        start = clock_us()
        if kind=='wave_link':
            output = raw
            x = impair(raw,cfg,draws)
            info['injected'] = pairs(x)
        elif kind=='board_frame':
            pos,_ = frame_search(x,sps,cfg[22],False)
            base = max(0,min(pos-sps,cfg[22]*sps))
            info['base'] = base
            output = x = x[base:base+len(x)-cfg[22]*sps]
        elif kind=='board_clock':
            ratio = 1+a/1e6
            output = x = resample(resample(x,ratio) if b else x,1/ratio)
        elif kind=='board_dc':
            output = x = remove_dc(x,x[sps:33*sps])
        elif kind=='board_agc':
            output = x = apply_agc(x,x[sps:33*sps])
        elif kind=='board_iq':
            output = x = balance_iq(x,x[sps:33*sps])
        elif kind=='board_fir':
            output = x = lowpass(x,a,sps)
        elif kind=='board_match':
            output = x = matched(x,sps,cfg[14]/100)
            filtered = True
        elif kind=='board_sync':
            data,offset,score = synchronize(x,sps,filtered)
            info.update(offset=offset+base,score=score,locked=score>=cfg[8]/100)
            output = data[len(TRAINING):]
        elif kind=='board_carrier':
            data,hz,phase,gain = recover(data,cfg[1])
            info.update(frequency_hz=hz,phase_deg=phase,gain=gain)
            output = data[len(TRAINING):]
        elif kind=='board_equalizer':
            output,info['taps'] = equalize(data,a,cfg[9]/1000)
        else:
            raise ValueError('Unknown receiver stage')
        times[key] = elapsed_us(clock_us(),start)
        nodes[key] = pairs(output)
    return nodes,times,info


# The device generator inlines the clock helpers from the shared board DSP module.
if __name__ == 'src.communication_wave_dsp':
    from src.communication_board_dsp import clock_us, elapsed_us
