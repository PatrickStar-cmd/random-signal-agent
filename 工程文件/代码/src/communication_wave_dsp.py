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


def synchronize(samples, sps):
    # Differential correlation removes a common phase and constant phase step.
    best, start = -1., 0
    for offset in range(3*sps+1):
        total, energy, previous = 0j, 0., 0j
        for k,pilot in enumerate(TRAINING):
            a = offset+k*sps
            z = sum(samples[a:a+sps])/sps * conj(pilot)
            if k:
                total += z*conj(previous)
                energy += .5*(abs(z)**2+abs(previous)**2)
            previous = z
        score = abs(total)/(energy+1e-8)
        if score>best:
            start, best = offset, score
    n = len(samples)//sps-3
    data = [sum(samples[a:a+sps])/sps for a in range(start,start+n*sps,sps)]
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
    for key,kind,a,_,_ in steps:
        start = clock_us()
        if kind=='wave_link':
            output = raw
        elif kind=='board_sync':
            data,offset,score = synchronize(impair(raw,cfg,draws),cfg[5])
            info.update(offset=offset,score=score,locked=score>=cfg[8]/100)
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
