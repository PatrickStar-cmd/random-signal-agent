"""Single-hydrophone BPSK experiments with fixed training and unseen payloads."""
import hashlib
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
from scipy.signal import fftconvolve

from src import communication_dsp as dsp
from src.communications import numeric

FS, FC, SPS = 96000, 18000, 16
HEADER, BITS, GUARD = 64, 128, 64
STRIDE = (HEADER + BITS + 2 * GUARD) * SPS
SOURCES = {'shallow': '浅海双径 仿真', 'coast': '近岸多径 仿真', 'black': '马里亚纳海沟 Black 实测回放'}
# UWA Channels versioned record, https://doi.org/10.5281/zenodo.21287414
FILES = {'black.mat': '16307b935cac01d02902e04a265f08cd', 'black_noise.mat': '75f955908bfa7bf3261b0f855e8b0bbe'}
NOISE_LOCK = Lock()


def _cache():
    return Path(os.environ.get('UWA_CHANNELS_CACHE', Path.home()/'.cache'/'uwa-channels'))


@lru_cache(maxsize=4)
def _verify(path, modified, size):
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
    if digest != FILES[path.name]:
        raise ValueError('请核对 UWA Channels 21287414 的 ' + path.name + ' 文件。')


def _black(tx, start, element, seed):
    import uwa_channels as uwa

    for name in FILES:
        path = _cache()/name
        if not path.is_file():
            raise ValueError('请将 black.mat 和 black_noise.mat 放入 UWA_CHANNELS_CACHE 指定的目录。')
        stat = path.stat()
        _verify(path, stat.st_mtime_ns, stat.st_size)
    with uwa.load_channel(str(_cache()/'black.mat')) as channel, uwa.load_noise(str(_cache()/'black_noise.mat')) as noise:
        start_index = round(start * float(channel['params']['fs_delay'][0, 0]))
        y = uwa.replay(tx, FS, [element], channel, start=start_index)
        # The official noise generator consumes NumPy's legacy global generator.
        with NOISE_LOCK:
            state = np.random.get_state()
            try:
                np.random.seed(seed)
                w = uwa.noisegen(y.shape, FS, [element], noise)
            finally:
                np.random.set_state(state)
    return y[:, 0], w[:, 0], start_index


def _simulate(tx, source, start, doppler, seed):
    rng = np.random.default_rng(seed)
    t = np.arange(len(tx)) / FS
    # Resample the passband, shifting both the carrier and the symbol clock.
    u = t * (1 + doppler / FC) + (doppler * start % 1) / FC
    y = np.interp(u, t, tx, left=0, right=0)
    paths = [(1, .68)] if source == 'shallow' else [(1, .62), (3, -.49), (6, .32)]
    for delay, gain in paths:
        echo = np.interp(u - delay * SPS / FS, t, tx, left=0, right=0)
        y += gain * echo * (1 + .12*np.sin(2*np.pi*.24*(start+t)))
    return y, rng.standard_normal(len(y)), round(start * FS)


def _burst(source, start, count, seed, snr, cfg, header, pulse):
    rng = np.random.default_rng(seed)
    bits = rng.integers(0, 2, size=(count, BITS), dtype=np.uint8)
    payload = dsp.map_bits(bits.ravel(), 'bpsk')[0].reshape(count, BITS)
    symbols = np.column_stack((np.broadcast_to(header, (count, HEADER)), payload))
    impulse = np.zeros((count, STRIDE))
    impulse[:, GUARD*SPS:(GUARD+HEADER+BITS)*SPS:SPS] = symbols.real
    carrier = np.exp(2j * np.pi * FC * np.arange(impulse.size) / FS)
    tx = (fftconvolve(impulse.ravel(), pulse, mode='same') * carrier.real).reshape(count, -1)
    tx /= np.linalg.norm(tx, axis=1, keepdims=True)
    tx = tx.ravel()
    noise_seed = seed ^ 0x5FC640C3
    if source == 'black':
        clean, noise, index = _black(tx, start, cfg['element'], noise_seed)
    else:
        clean, noise, index = _simulate(tx, source, start, cfg['doppler_hz'], noise_seed)
    # Use the same frame interval, including guards, for both powers.
    clean, noise = clean[:len(tx)], noise[:len(tx)]
    power = float(np.mean(clean**2))
    noise *= np.sqrt(power / np.mean(noise**2)) * 10**(-snr/20)
    rx = clean + noise
    baseband = fftconvolve(rx * carrier.conj(), pulse, mode='same')
    meta = dict(source=source, label=SOURCES[source], start_s=start, start_index=index,
                index_rate=25000 if source == 'black' else FS, seed=seed, noise_seed=noise_seed,
                signal_power=power, noise_power=float(np.mean(noise**2)), snr_db=snr,
                count=count, duration_s=len(tx)/FS, rx_hash=hashlib.sha256(rx.astype('<f8')).hexdigest())
    return baseband.reshape(count, -1), symbols, bits, meta


def _acquire(slot, header):
    # Search the guard interval on a known TDMA grid using only the public preamble.
    windows = np.lib.stride_tricks.sliding_window_view(slot, (HEADER-1)*SPS+1)[:2*GUARD*SPS+1, ::SPS]
    corr = np.einsum('ij,j->i', windows, header.conj())
    power = np.sum(np.abs(windows)**2, axis=1)
    score = np.abs(corr) / np.sqrt(np.maximum(HEADER*power, 1e-30))
    k = int(score.argmax())
    if score[k] < .44:
        return k, float(score[k]), None
    frame = slot[k:k+(HEADER+BITS)*SPS:SPS]
    return k, float(score[k]), frame / (corr[k] / HEADER)


def _fit(rows, symbols, header, cfg):
    frames, targets = [], []
    for slot, tx in zip(rows, symbols):
        _, _, received = _acquire(slot, header)
        if received is not None:
            frames.append(received)
            targets.append(tx)
    if not frames:
        raise ValueError('训练帧捕获失败，请调整训练起点或多普勒频移。')
    params = dict(algorithm=1, half_taps=cfg['taps']//2, step_size=cfg['step'])
    _, fit = dsp.equalize(np.concatenate(frames), dsp.constellation('bpsk')[1],
                          params, training=np.concatenate(targets))
    return np.array(fit['weights_i']) + 1j*np.array(fit['weights_q']), len(frames)


def _detect(rows, header, weights):
    # Frozen coefficients, no input labels. A missing frame has no bit decisions.
    half = len(weights)//2
    for i, slot in enumerate(rows):
        k, score, frame = _acquire(slot, header)
        row = dict(frame=i+1, sample=i*STRIDE+k, correlation=score, captured=frame is not None)
        if frame is None:
            yield row, {}
            continue
        eq = np.convolve(frame, weights.conj(), mode='full')[half:half+len(frame)]
        outputs = {'direct': frame[HEADER:], 'nlms': eq[HEADER:]}
        yield row, {name: (dsp.decisions(x, 'bpsk')[0], x.real.round(5).tolist()) for name, x in outputs.items()}


def _grade(observations, bits, duration):
    frames = []
    for (row, decisions), truth in zip(observations, bits):
        for name, (estimate, values) in decisions.items():
            failures = np.flatnonzero(estimate != truth)
            row[name] = dict(errors=len(failures), first=int(failures[0])+1 if failures.size else None,
                             indices=(failures+1).tolist(), values=values)
        frames.append(row)
    total = len(frames)
    captured = sum(r['captured'] for r in frames)
    metrics = []
    for name, label in [('direct', '直接判决'), ('nlms', 'NLMS 均衡')]:
        good = sum(r['captured'] and r[name]['errors']==0 for r in frames)
        errors = sum(r[name]['errors'] for r in frames if r['captured'])
        bad = next((r for r in frames if not r['captured'] or r[name]['errors']), None)
        metrics.append(dict(id=name, label=label, capture_rate=captured/total, lost=total-captured,
                            per=(total-good)/total, throughput=good*BITS/duration, bit_errors=errors,
                            ber=errors/(captured*BITS) if captured else None,
                            first_failure=bad['frame'] if bad else None))
    return frames, metrics


def run(payload):
    if payload.get('action') == 'catalog':
        return dict(sources=SOURCES, available=all((_cache()/f).is_file() for f in FILES))

    def value(key, default, label, low, high, integer=False):
        return numeric(payload.get(key, default), label, low, high, integer)
    cfg = dict(train_source=payload.get('train_source', 'shallow'), test_source=payload.get('test_source', 'shallow'),
               train_start=value('train_start', 2, '训练起点', 0, 35), test_start=value('test_start', 20, '复验起点', 0, 35),
               seed=value('seed', 704, '种子', 0, 2**32-2, True), element=value('element', 0, '阵元', 0, 7, True),
               snr_db=value('snr_db', 0, '复验信噪比', -30, 30), doppler_hz=value('doppler_hz', 1, '仿真多普勒频移', -20, 20),
               taps=value('taps', 7, '抽头数', 3, 25, True), step=value('step', .1, '学习步长', .001, .8))
    if any(cfg[key] not in tuple(SOURCES) for key in ('train_source','test_source')):
        raise ValueError('请选择水声信道。')
    if cfg['taps']%2 == 0:
        raise ValueError('请选择奇数个均衡抽头。')
    if cfg['train_source'] == cfg['test_source'] and abs(cfg['train_start']-cfg['test_start']) < 1:
        raise ValueError('同一信道的训练与复验起点至少相隔一秒。')
    header = dsp.public_preamble(HEADER, 'bpsk')
    pulse = dsp.rrc(dict(sps=SPS, span=8, rolloff=.25))
    rows, tx, _, train = _burst(cfg['train_source'], cfg['train_start'], 3, cfg['seed'], 12, cfg, header, pulse)
    weights, train['captured'] = _fit(rows, tx, header, cfg)
    train.update(weights_i=weights.real.tolist(), weights_q=weights.imag.tolist())
    test, _, bits, holdout = _burst(cfg['test_source'], cfg['test_start'], 10, cfg['seed']+1, cfg['snr_db'], cfg, header, pulse)
    observations = list(_detect(test, header, weights))
    frames, receivers = _grade(observations, bits, holdout['duration_s'])
    return dict(config=cfg, training=train, holdout=holdout, receivers=receivers, frames=frames,
                sample_rate=FS, carrier_hz=FC, symbol_rate=FS//SPS, preamble=HEADER, payload=BITS,
                guard=GUARD, frame_energy=1, slot_samples=STRIDE)
