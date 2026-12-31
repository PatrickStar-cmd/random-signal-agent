"""Block transfer for normalized receiver replay and continuous clock calibration."""
from binascii import crc32
from math import isfinite
from struct import Struct

EDGES = [256+448*k for k in range(9)]


def _sample_count(ep):
    channel = next(i for i, step in enumerate(ep['steps']) if step['kind']=='wave_link')
    offset = len(ep['wire_config'])-len(ep['steps']) if ep['role']=='rx' else 30
    return ep['wire_config'][offset+channel]


def upload(ep, samples, nonce, token, transfer):
    """The device acknowledges the cumulative length and CRC of the exact input bytes."""
    if not isinstance(samples,list) or len(samples)!=_sample_count(ep):
        raise ValueError('ADC 回放长度与波形工程不一致。')
    fmt = '<ff' if ep['language']=='micropython' else '<dd'
    iq = Struct(fmt)
    payload = bytearray()
    for p in samples:
        if not isinstance(p,(list,tuple)) or len(p)!=2 or not all(
                type(v) in (int,float) and isfinite(v) for v in p):
            raise ValueError('回放需要有限的归一化 ADC 双通道样本。')
        try:
            payload.extend(iq.pack(*p))
        except OverflowError:
            raise ValueError('采样值超出所选固件的浮点量程。') from None
    step = iq.size*16
    digest = 0
    for i in range(0,len(payload),step):
        part = payload[i:i+step]
        digest = crc32(part,digest)
        reply = transfer(f'PART {nonce} {token} {i//iq.size} {part.hex()}')
        if reply.get('count')!=(i+len(part))//iq.size or reply.get('crc32')!=digest:
            raise ValueError('回放样本数量或 CRC32 与设备回执不一致。')
    return {'count':len(samples),'crc32':digest,'format':fmt}


class Acquisition:
    """Assemble the two hardware channels without keeping invalid trigger padding."""
    def __init__(self,ep,calibrate):
        self.data = {}
        self.parts = {'tx':[],'rx':[]}
        self.micro = ep['language']=='micropython'
        cfg = ep['wire_config']
        self.swing = cfg[4]/100
        self.calibrate = calibrate
        self.rate = 800 if calibrate else cfg[5]*cfg[1]
        self.count = 4096 if calibrate else _sample_count(ep)
        self.triggered = ep['role']=='rx'

    def add(self,row):
        side = row.get('side')
        if side not in self.parts or side in self.data:
            raise ValueError('采集通道或数据块顺序异常。')
        part = self.parts[side]
        if row['type']=='samples':
            values = row.get('values')
            if (row.get('offset')!=len(part) or not isinstance(values,list) or not 1<=len(values)<=64
                    or len(part)+len(values)>self.count):
                raise ValueError('采集数据块序号或点数异常。')
            part.extend(values)
            return
        tx = side=='tx'
        if self.micro:
            unit,scale,limit = ('duty_u16',32767,65535) if tx else ('read_u16',32768,65535)
        else:
            unit,scale,limit = ('pwm10',512,1023) if tx else ('adc12',2048,4095)
        start = row['valid_start']
        if (row['sample_rate']!=self.rate or not part or start<0 or start+len(part)!=self.count
                or (self.calibrate or tx) and start!=0
                or any(not (0<=i<=limit and 0<=q<=limit and t>=0) for i,q,t in part)):
            raise ValueError('硬件采集区间、量程或采样率异常。')
        times = [t for i,q,t in part]
        intervals = [b-a for a,b in zip(times,times[1:])]
        if not intervals or min(intervals)<0 or times[-1]<=times[0]:
            raise ValueError('本机时间戳异常。')
        acq = dict(counts=[[i,q] for i,q,t in part],timestamps_us=times,
                   baseline=[v/32 for v in row['baseline32']],scale=scale,full_scale=limit,
                   unit=unit,swing=self.swing,order='IQ',valid_start=start,valid_end=self.count,
                   trigger_index=start if self.triggered else None,
                   time_origin='trigger' if self.triggered else 'start',
                   sample_rate=self.rate,missed_deadlines=row['missed_deadlines'],
                   measured_sample_rate=1e6*len(intervals)/(times[-1]-times[0]),
                   mean_interval_us=(times[-1]-times[0])/len(intervals),
                   max_jitter_us=max(abs(v-1e6/self.rate) for v in intervals))
        if self.calibrate:
            for k in ('edge_us','edge_bracket_us'):
                if len(row[k])!=len(EDGES):
                    raise ValueError('请重新采集完整的校准边沿。')
                acq[k] = [v or None for v in row[k]]
        self.data[side] = acq
        part.clear()


def normalized(acq):
    return [[(v-base)/(acq['scale']*acq['swing']) for v,base in zip(pair,acq['baseline'],strict=True)]
            for pair in acq['counts']]


def calibration(captures):
    if set(captures)!={'tx','rx'}:
        raise ValueError('时钟校准需要发送和接收两侧的完整记录。')
    return dict(source='board_calibration',rate=800,edges=EDGES,
                sent=normalized(captures['tx']),samples=normalized(captures['rx']),
                acquisition=captures['rx'],tx_acquisition=captures['tx'])
