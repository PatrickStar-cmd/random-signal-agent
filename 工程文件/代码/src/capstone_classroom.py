"""Portable five-stage coursework, teacher-only replay and revision handling."""
import math
import re
import secrets
from uuid import uuid4

from src import capstone_missions as missions
from src import communications as c
from src.communication_delivery_v0412 import compare
from src.communication_workbench_v0412 import build_document

TASK = 'diting-capstone-task-1'
KEY = 'diting-capstone-key-1'
WORK = 'diting-capstone-submission-1'
RETURN = 'diting-capstone-feedback-1'
WEIGHTS = [15, 15, 20, 15, 20, 15]
STAGES = ['需求分析', '系统搭建', '测量对照', '优化复验', '成果提交']
MANUAL = (0, 3, 5)


def _text(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f'请填写完整文字，每项最多 {limit} 字。')
    return value.strip().replace(chr(183), ' ')


def _packet(value, schema):
    if not isinstance(value, dict) or value.get('schema') != schema:
        raise ValueError('请选择当前环节的综合实验文件。')
    return value


def _five(values):
    if not isinstance(values, list) or len(values) != len(STAGES):
        raise ValueError('请检查五个实验阶段。')
    return values


def _allowed(kinds):
    if not isinstance(kinds, list) or any(not isinstance(k, str) or k not in c.BLOCKS for k in kinds):
        raise ValueError('请检查任务开放积木。')
    return list(dict.fromkeys(kinds))


def _document(raw, allowed):
    if not isinstance(raw, dict) or raw.get('graph'):
        raise ValueError('综合设计任务采用单链路积木工程。')
    source = {k: raw[k] for k in ('name', 'program', 'document_schema', 'tools') if k in raw}
    doc = build_document(source)['document']
    kinds = {b['kind'] for b in doc['program']['blocks']} - {'sink'}
    if allowed and not kinds.issubset(allowed):
        names = '、'.join(c.BLOCKS[k]['label'] for k in sorted(kinds-set(allowed)))
        raise ValueError(f'请在教师开放范围内选择积木，当前超出范围的积木为 {names}。')
    return doc


def _task(raw):
    _packet(raw, TASK)
    mission = next((m for m in missions.catalog() if m['id'] == raw.get('mission')), None)
    if not mission:
        raise ValueError('请选择综合实验。')
    hints = raw.get('hints')
    if type(hints) is not int or not 0 <= hints <= 4:
        raise ValueError('提示级别可选 0 至 4。')
    weights = raw.get('weights')
    if (not isinstance(weights, list) or len(weights) != 6 or
            any(type(w) is not int or w < 0 for w in weights) or sum(weights) != 100):
        raise ValueError('请填写六个非负整数权重，合计 100 分。')
    required = _five(raw.get('requirements'))
    if not all(type(v) is bool for v in required):
        raise ValueError('请选择各阶段要求。')
    minimum = raw.get('minimum')
    if type(minimum) is not int or not 1 <= minimum <= 6:
        raise ValueError('测量对照要求可选 1 至 6 组。')
    allowed = _allowed(raw.get('allowed'))
    return dict(schema=TASK, id=_text(raw.get('id'), 64, True), mission=raw['mission'], objective=mission['objective'],
                title=_text(raw.get('title'), 80, True), goal=_text(raw.get('goal'), 600, True),
                steps=[_text(s, 500, True) for s in _five(raw.get('steps'))],
                requirements=required, minimum=minimum, hints=hints, weights=weights, allowed=allowed,
                mode='exam', document=_document(raw.get('document'), allowed))


def _publish(cfg):
    mission = next((m for m in missions.catalog() if m['id'] == cfg.get('mission')), None)
    if not mission:
        raise ValueError('请选择综合实验。')
    doc = missions.run(dict(action='start', mission=mission['id'], design=cfg.get('design', 'baseline')))['document']
    task = _task(dict(schema=TASK, id=uuid4().hex, mission=mission['id'],
                      title=cfg.get('title', mission['title']), goal=cfg.get('goal', mission['goal']),
                      document=doc, steps=cfg.get('steps', mission['steps']),
                      weights=cfg.get('weights', WEIGHTS), requirements=cfg.get('requirements', [True]*5),
                      minimum=cfg.get('minimum', 2), hints=cfg.get('hints', 0), allowed=cfg.get('allowed', [])))
    seeds = secrets.SystemRandom().sample(range(100000, 2147483647), 3)
    return dict(task=task, key=dict(schema=KEY, task=task, seeds=seeds))


def _scene(raw):
    scene = raw.get('scenario','normal')
    if scene not in ('normal','stress','recovery'):
        raise ValueError('请指定实验工况。')
    return scene


def _same(a,b):
    return all(a[k]==b[k] for k in ('program','tools'))


def _evidence(raw, task):
    if not isinstance(raw, dict) or raw.get('kind') not in ('measure', 'verify', 'rig', 'note', 'training'):
        raise ValueError('请选择测量、仪器、实训、复验或笔记记录。')
    metrics = raw.get('metrics') or {}
    if not isinstance(metrics, dict):
        raise ValueError('请检查测量指标。')
    row = dict(kind=raw['kind'], title=_text(raw.get('title', ''), 500),
               summary=_text(raw.get('summary', ''), 6000),
               caption=_text(raw.get('caption',''), 1000), scenario=_scene(raw),
               metrics={k: v for k,v in metrics.items() if type(v) in (int, float) and math.isfinite(v)})
    image = raw.get('image')
    if image and isinstance(image,str) and re.fullmatch(r'data:image/(?:png|webp|jpeg);base64,[A-Za-z0-9+/=]+',image):
        row['image'] = image
    if row['kind'] in ('measure','verify'):
        row['document'] = _document(raw.get('document'), task['allowed'])
    if row['kind'] == 'measure':
        seed = raw.get('seed')
        if type(seed) is not int or not 0 <= seed < 4294967296:
            raise ValueError('测量记录需要有效种子。')
        row['seed'] = seed
    return row


def _work(task, raw):
    if not isinstance(raw, dict) or raw.get('task') != task['id']:
        raise ValueError('提交文件与本次任务编号不匹配。')
    doc = _document(raw.get('document'), task['allowed'])
    notes = [_text(n, 6000) for n in _five(raw.get('notes'))]
    for name, required, note in zip(STAGES, task['requirements'], notes):
        if required and not note:
            raise ValueError(f'请先填写「{name}」的阶段记录。')
    evidence = raw.get('evidence')
    if not isinstance(evidence, list) or len(evidence) > 16:
        raise ValueError('请选择最多 16 份证据。')
    evidence = [_evidence(e,task) for e in evidence]
    groups = [e for e in evidence if e['kind'] == 'measure']
    if len(groups) > 6 or len(evidence)-len(groups)>10:
        raise ValueError('请选择最多 6 组核心测量与 10 份辅助证据。')
    scenario = _scene(raw)
    relevant = {e['kind'] for e in evidence if 'document' in e and e['scenario']==scenario and _same(e['document'],doc)}
    if task['requirements'][2]:
        if len(groups) < task['minimum'] or 'measure' not in relevant:
            raise ValueError(f"请附至少 {task['minimum']} 组测量，其中包含当前方案的实测记录。")
    if task['requirements'][3] and 'verify' not in relevant:
        raise ValueError('请附当前方案的复验记录。')
    return dict(task=task['id'], student=_text(raw.get('student'), 80, True),
                notes=notes, document=doc, evidence=evidence, scenario=scenario)


def _snapshot(work):
    return {k:work[k] for k in ('id','revision','student','task','notes','document','scenario')}


def _prior(task, work, prior):
    if prior is None:
        return None
    if not isinstance(prior,dict) or prior.get('task') != task['id'] or prior.get('student') != work['student']:
        raise ValueError('请选择同一任务和同一学生的上次提交。')
    revision = prior.get('revision')
    if type(revision) is not int or revision < 1:
        raise ValueError('请检查上次提交版本。')
    return dict(id=_text(prior.get('id'),64,True), revision=revision,
                task=task['id'], student=work['student'], scenario=_scene(prior),
                document=_document(prior.get('document'),task['allowed']),
                notes=[_text(n,6000) for n in _five(prior.get('notes'))])


def _diff(before, work, scores=None):
    old, new = scores or ({}, {})
    diff = compare(dict(document=before['document'], metrics=old), dict(document=work['document'], metrics=new))
    if before['scenario']!=work['scenario']:
        diff['parameters'].append(dict(path='工况',before=before['scenario'],after=work['scenario']))
    diff['notes'] = [dict(stage=name, before=a, after=b) for name,a,b in zip(STAGES,before['notes'],work['notes']) if a!=b]
    return diff


def _submit(task,raw):
    work = _work(task,raw)
    previous = _prior(task,work,raw.get('previous'))
    work.update(schema=WORK, id=uuid4().hex, previous=previous, revision=previous['revision']+1 if previous else 1,
                changes=_text(raw.get('changes',''),3000, bool(previous)))
    return dict(submission=work, snapshot=_snapshot(work), diff=_diff(previous,work) if previous else None)


def _replay(task, work):
    measured = []
    distinct = []
    for item in work['evidence']:
        if item['kind'] != 'measure':
            continue
        args = dict(action='measure', mission=task['mission'], document=item['document'],
                    scenario=item['scenario'], seed=item['seed'])
        row = missions.run(args)
        reference = {k:v for k,v in row['metrics'].items() if type(v) in (int,float)}
        ok = bool(reference) and all(k in item['metrics'] and math.isclose(item['metrics'][k],v,rel_tol=1e-6,abs_tol=1e-10)
                                     for k,v in reference.items())
        current = _same(item['document'],work['document']) and item['scenario']==work['scenario']
        measured.append(dict(title=item['title'], seed=item['seed'], scenario=item['scenario'],
                             matches=ok, current=current, metrics=reference))
        design = item['document']['program']
        signature = (item['scenario'], design['symbol_rate'], design['sample_rate'], design['sample_count'],
                     [(b['kind'],b['params']) for b in design['blocks']])
        if ok and signature not in distinct:
            distinct.append(signature)
    count = len(distinct)
    ratio = min(count/task['minimum'],1)
    if any(not m['matches'] for m in measured) or not any(m['current'] for m in measured):
        ratio = 0
    return measured,count,ratio


def _grade(task, seeds, raw):
    _packet(raw,WORK)
    work = _work(task,raw)
    previous = _prior(task,work,raw.get('previous'))
    revision = previous['revision']+1 if previous else 1
    if raw.get('revision') != revision:
        raise ValueError('请核对提交版本与前一版。')
    changes = _text(raw.get('changes',''),3000,bool(previous))
    replay,count,ratio = _replay(task,work)
    def verify(data):
        return missions.run(dict(action='verify',mission=task['mission'],document=data['document'],seeds=seeds))

    result = verify(work)
    diff = None
    if previous:
        diff = _diff(previous, work, (verify(previous)['metrics'], result['metrics']))
    checks = [dict(label=check['label'],passed=check['passed'],actual=check['actual'],target=check['target'])
              for check in result['checks']]
    verified = sum(c['passed'] for c in checks)/len(checks) if checks else float(result['passed'])
    weights = task['weights']
    scores = [None,weights[1],round(weights[2]*ratio,2),None,round(weights[4]*verified,2),None]
    stages = [bool(n) for n in work['notes']]
    stages[1] = True
    stages[2] = ratio==1
    stages[3] = result['passed']
    return dict(task=task['id'],id=_text(raw.get('id'),64,True),student=work['student'],revision=revision,
                stages=stages, scores=scores, checks=checks, passed=result['passed'], metrics=result['metrics'],
                replay=replay, distinct=count, changes=changes, diff=diff)


def _feedback(review, payload):
    scores = review['scores'].copy()
    for i, score in zip(MANUAL,payload.get('manual',[])):
        if type(score) in (int,float) and 0<=score<=payload['weights'][i]:
            scores[i]=round(score,2)
    if None in scores:
        raise ValueError('请按各项满分填写教师评分。')
    decision = payload.get('decision')
    if decision not in ('修改后重交','完成'):
        raise ValueError('请选择评阅意见。')
    comments = [_text(s,2000) for s in _five(payload.get('comments'))]
    if decision=='修改后重交' and not any(comments):
        raise ValueError('请在待修改阶段填写批注。')
    return dict(schema=RETURN, task=review['task'], id=review['id'], student=review['student'],
                revision=review['revision'], scores=scores, score=round(sum(scores),2),
                comments=comments, decision=decision, stages=review['stages'])


def run(payload):
    action = payload.get('action')
    if action=='publish':
        return _publish(payload['config'])
    if action=='check':
        return dict(task=_task(payload['task']))
    if action=='submit':
        return _submit(_task(payload['task']),payload['work'])
    if action in ('grade','feedback'):
        key = _packet(payload.get('key'),KEY)
        task = _task(key.get('task'))
        seeds = key.get('seeds')
        if not isinstance(seeds,list) or len(seeds)!=3 or any(type(v) is not int or v<1 or v>=2147483648 for v in seeds) or len(set(seeds))!=3:
            raise ValueError('请使用原始教师验收包。')
        if action=='feedback':
            review = _grade(task,seeds,payload['submission'])
            return dict(feedback=_feedback(review,dict(payload,weights=task['weights'])))
        batch = payload.get('submissions')
        if not isinstance(batch,list) or not 1<=len(batch)<=64:
            raise ValueError('每批请选择 1 至 64 份提交文件。')
        reviews = [_grade(task,seeds,row) for row in batch]
        if len({r['id'] for r in reviews})!=len(batch):
            raise ValueError('每份作业在同批评阅中只需导入一次。')
        return dict(reviews=reviews)
    raise ValueError('请选择综合实验教学操作。')
