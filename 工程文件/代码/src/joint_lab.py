"""Joint verification actions using the same board and calibration engines as the workbench."""
import math

from src import communication_board_online as online
from src import communication_board_wave as wave
from src import communications as c


def _tolerances(payload):
    frozen = payload.get('record',{}).get('thresholds',{})
    limits = {k:float(payload.get(k,frozen.get(k,1e-6))) for k in ('atol','rtol')}
    if any(not math.isfinite(n) or n < 0 for n in limits.values()):
        raise ValueError('请输入非负的有限误差阈值。')
    return limits


def _fixed(program):
    blocks = program['blocks']
    stop = next((i for i,b in enumerate(blocks) if b['kind']=='wave_link'),None)
    if stop is None:
        raise ValueError('请选择包含 ADC 的接收工程。')
    return program['seed'],[(b['kind'],b['params']) for i,b in enumerate(blocks)
                           if i<=stop or b['kind'] in ('bit_flip','board_errors') or
                           (b['kind']=='board_clock' and b['params']['emulate'])]


def _rerun(record,program,limits,regression):
    """Regression re-executes the original PC model. Receiver edits reuse measured ADC."""
    from src import communication_online_run, joint_validation as validation
    base,fields,trace = validation.unpack(record)
    project = record['project']
    rows = project['steps']
    count = fields[27] if fields else None
    if regression:
        if fields:
            result = communication_online_run.reference(base,fields)[0]
        else:
            from src.communication_board_codegen import generate
            fresh = generate(record['document'],project.get('language','cpp'),
                             project.get('board','pico'),project.get('endpoints'))
            result = fresh.get('batch_reference',fresh['expected'])
            count = len(fresh['expected']['nodes'][rows[-1]['id']])
    else:
        edited = c.normalize(program)
        if _fixed(edited)!=_fixed(base['program']):
            raise ValueError('请保留原发送链、ADC 参数、软件扰动和随机种子。')
        current = online.build(edited)
        cfg = online.parameters(current)
        if cfg[22]!=fields[22]:
            raise ValueError('请保留原始帧搜索窗口。')
        samples = trace['wave']['samples']
        if record.get('origin')=='desktop':
            samples = record['replay_samples']
        result,_,_ = wave.replay(current,cfg,samples)
        rows = [dict(id=b['id'],kind=b['kind'],label=b['label'],
                     format='iq' if b['output']=='复基带符号' else 'bits') for b in current['plan']]
    comparison = validation.compare_outputs(record,rows,result,limits,count,regression=regression)
    t = result.get('trace') or result
    return dict(metrics=result['metrics'],nodes=t.get('nodes',{}),steps=rows,syndromes=t.get('syndromes',{}),
                elapsed=t.get('timings_us',{}),comparison=comparison)


def _analyze(p):
    from src import joint_validation as validation
    op=p.get('op')
    if op=='sigmf':
        from src.joint_recording import export
        return export(p)
    if op=='timing':
        from src.joint_calibration import calibrate
        return calibrate(p)
    if op=='model':
        from src.joint_calibration import models
        return models(p)
    if op in ('rerun','regression'):
        return _rerun(p['record'],p.get('program'),_tolerances(p),op=='regression')
    if op not in ('demo','check'):
        raise ValueError('请选择联合验证操作。')
    record = validation.demo(p['case']) if op=='demo' else p['record']
    score = validation.validate(record,peer=p.get('peer'),**_tolerances(p))
    return dict(score=score, **({'record':record} if op=='demo' else {}))


def analyze(payload):
    try:
        return _analyze(payload)
    except (TypeError,KeyError,IndexError,AttributeError,StopIteration) as exc:
        raise ValueError('请使用完整的实验记录，核对工程、帧号和采样格式。') from exc
