"""Export original normalized receive samples, before software impairments or calibration."""
import numpy as np

from src import communication_iq as iq, communications as c
from src import joint_calibration as calibration


def _source(p):
    source = p.get('source','demo')
    if source=='demo':
        return calibration._clock_demo(p),'simulation'
    if source=='pairs':
        return p,'pairs'
    item = p['record']
    if item.get('source')=='board_calibration':
        return item,'board_calibration'
    row = calibration._board_frame(item)
    if 'replay_samples' in item:
        row['samples'] = item['replay_samples']
    return row,item.get('origin',item['source'])


def _captures(row,rx,offset,start,first,rate):
    captures = [{'core:sample_start':offset,'core:global_index':start,'core:frequency':0}]
    stamps = rx.get('timestamps_us',row.get('timestamps_us'))
    if stamps is not None:
        intervals = np.diff(np.asarray(stamps,float))*rate/1e6
        lost = 0
        for i in np.flatnonzero(intervals>1.75):
            lost += round(float(intervals[i]))-1
            point = first+int(i)+1
            captures.append({'core:sample_start':offset+point,'core:global_index':start+point+lost})
    return captures


def export(payload):
    p = payload.get('input') or dict(source='board',record=payload['record'])
    result = payload.get('result') or {}
    row,origin = _source(p)
    rx = row.get('acquisition') or {}
    data = calibration._iq(row.get('samples',row.get('y')),'接收端')
    n = len(data)
    if n>iq.MAX_SAMPLES:
        raise ValueError('请选择 262144 点以内的接收记录。')
    rate = c.numeric(row.get('rx_rate',row['rate']),'采样率',16,1e9)
    # A waveform's own offset is a sync estimate, not the file coordinate.
    desc = {**{k:row[k] for k in ('metadata','captures','annotations','global_index') if k in row},
            **rx,**p.get('record',{}),**p}
    meta = desc.get('metadata',{})
    offset = desc.get('offset',meta.get('global',{}).get('core:offset',0))
    start = desc.get('global_index',offset)
    first,last = row.get('valid',[rx.get('valid_start',0),rx.get('valid_end',n)])
    ratio = rate/result['rate'] if result else 1.
    def sample(k):
        return round(k*ratio)
    a,b = map(sample,result['valid']) if result else (first,last)
    if not 0<=a<b<=n:
        raise ValueError('请检查有效采样范围。')
    captures = desc.get('captures',meta.get('captures')) or _captures(row,rx,offset,start,first,rate)
    marks = list(desc.get('annotations',meta.get('annotations',[])))
    def mark(i,j,label):
        lo,hi = max(i,0),min(j,n)
        if lo<hi:
            marks.append({'core:sample_start':offset+lo,'core:sample_count':hi-lo,'core:label':label})
    mark(a,b,'有效采样')
    if 'sps' in row and row.get('locked'):
        sync = row['offset']
        end = sync+32*row['sps']
        mark(sync,end,'同步训练序列')
        mark(end,end+len(row['sent'])-(35+row['fields'][22])*row['sps'],'载荷')
    if 'held_start' in result:
        split = sample(result['held_start'])
        mark(a,split,'校准')
        mark(split,b,'独立复验')
        for k,anchor in enumerate(result['anchors'],1):
            if anchor['valid']:
                i = sample(anchor['n'])
                mark(i,i+1,'锚点 '+str(k))
    header = {'core:datatype':'cf64_le','core:version':'1.2.6','core:sample_rate':rate,'core:offset':offset,
              'core:description':'谛听 联合验证 归一化接收 I/Q',
              'core:extensions':[{'name':'randomsign','version':'0.7.1','optional':True}],
              'randomsign:source':origin,'randomsign:valid':[a,b]}
    measured = rx.get('measured_sample_rate',row.get('measured_sample_rate'))
    if measured:
        header['randomsign:measured_sample_rate'] = measured
    archive = iq.archive_recording(data,{'global':header,'captures':captures,
                                         'annotations':sorted(marks,key=lambda m:m['core:sample_start'])})
    archive['filename'] = 'diting-adc.sigmf'
    return archive
