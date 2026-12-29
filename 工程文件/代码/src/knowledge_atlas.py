"""Curated concepts linked to real Scratch blocks, experiments and impairment measurements."""
from functools import cache
import json
from pathlib import Path

from src import communication_faults as training, communications as comm


FAULT_TOPICS = {
    'frequency': ('frequency', 'carrier', 'qpsk', 'ofdm_cfo'),
    'phase': ('phase', 'coherent', 'qpsk'),
    'phase_noise': ('phase_noise', 'psk8', 'carrier'),
    'timing': ('timing', 'eye', 'gardner'),
    'drift': ('drift', 'clock', 'resampling'),
    'frame': ('frame', 'correlation', 'fer'),
    'awgn': ('awgn', 'snr', 'ber'),
    'multipath': ('multipath', 'isi', 'dfe', 'nlms'),
    'burst': ('burst', 'interleave', 'rs'),
    'bandwidth': ('bandwidth', 'eye', 'rrc'),
    'iq': ('iq', 'constellation', 'qam64'),
    'dc': ('dc', 'mean', 'constellation'),
    'clip': ('clip', 'papr', 'pa'),
    'equalizer': ('lms', 'nlms', 'rls'),
    'coding': ('syndrome', 'hamming', 'crc'),
}


@cache
def catalog():
    data = json.loads((Path(__file__).parents[1] / 'config/knowledge-atlas.json').read_text('utf8'))
    nodes = {n['id']: dict(n, domain=domain, faults=[]) for domain, group in data.items() for n in group}
    for node in nodes.values():
        for target in node['related']:
            adjacent = nodes[target]['related']
            if node['id'] not in adjacent:
                adjacent.append(node['id'])
    for key, concepts in FAULT_TOPICS.items():
        for concept in concepts:
            nodes[concept]['faults'].append(key)
    return dict(nodes=list(nodes.values()), domains=list(data),
                blocks={k: {s: block[s] for s in ('label', 'description', 'category')}
                        for k, block in comm.BLOCKS.items() if k != 'sink'},
                presets={k: p['label'] for k, p in comm.PRESETS.items()},
                faults=training.FAULTS, instruments=training.INSTRUMENTS)
