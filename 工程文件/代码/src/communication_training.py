"""Blind training. A student package contains only observations and the editing contract."""
from collections import Counter, defaultdict
import hashlib
from itertools import combinations
import json
import os
from pathlib import Path
from random import Random
import re
import secrets
from statistics import mean
from threading import Lock

from src import communication_faults as dsp
from src.communications import numeric


TASK = 'diting-training-task-1'
SUBMISSION = 'diting-training-submission-1'
KEY = 'diting-training-key-1'
WEIGHTS = dict(diagnosis=25, evidence=20, control=15, repair=20, validation=15, reflection=5)
MODES = ('guide', 'practice', 'exam')
LOCATIONS = {'tx': '发送端', 'channel': '传输环境', 'rx': '接收端'}
_lock = Lock()


def _private_path(data_dir, token):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}', token):
        raise ValueError('请使用领取题目时的自练凭据。')
    root = data_dir or os.environ.get('RS_AGENT_DATA_DIR', Path(__file__).resolve().parents[1] / 'data')
    return Path(root) / 'training' / (hashlib.sha256(token.encode()).hexdigest() + '.json')


def _persist(path, session):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix('.part')
    tmp.write_text(json.dumps(session, ensure_ascii=False, allow_nan=False), encoding='utf8')
    tmp.replace(path)


def _integer(value, name, lo, hi):
    return numeric(value, name, lo, hi, True)


def _text(value, limit=2000):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'请填写 {limit} 字以内的文字。')
    return value.strip()


def _choice(values, options, name):
    if not isinstance(values, list) or any(not isinstance(v, str) or v not in options for v in values):
        raise ValueError(f'请从目录中选择{name}。')
    return list(dict.fromkeys(values))


def _weights(values):
    if not isinstance(values, dict) or values.keys() != WEIGHTS.keys():
        raise ValueError('请填写六项评分权重。')
    weights = {k: numeric(values[k], '评分权重', 0, 100) for k in WEIGHTS}
    if abs(sum(weights.values()) - 100) > 1e-6:
        raise ValueError('各项评分权重之和应为 100。')
    return weights


def _permissions(config, catalog, mode):
    kinds = [b['kind'] for b in catalog['blocks']]
    params = [b['kind'] + '.' + k for b in catalog['blocks'] for k in b['params']]
    meters = [i['id'] for i in catalog['instruments']]
    tools = _choice(config.get('instruments', meters), meters, '允许的仪器')
    if not tools:
        raise ValueError('请至少选择一种测量仪器。')
    return dict(allowed_blocks=_choice(config.get('allowed_blocks', kinds), kinds, '维修积木'),
                locked_params=_choice(config.get('locked_params', []), params, '锁定参数'),
                instruments=tools,
                hints=_integer(config.get('hints', 0 if mode == 'exam' else 3), '提示级别', 0, 3),
                max_attempts=_integer(config.get('max_attempts', int(mode == 'exam')), '尝试次数', 0, 100),
                weights=_weights(config.get('weights', WEIGHTS)))


def _blocks(task, blocks):
    """Fixed bricks keep their values and relative order. Other bricks can move around them."""
    blocks = dsp.normalize_blocks(blocks)
    allowed = set(task['allowed_blocks'])
    fixed = [b for b in task['initial'] if b['kind'] not in allowed]
    if fixed != [b for b in blocks if b['kind'] not in allowed]:
        raise ValueError('请只在教师开放的维修积木范围内拼接。')
    if task['locked_params']:
        params = {b['kind']: b['params'] for b in task['initial']}
        defaults = {b['kind']: b['params'] for b in dsp.catalog()['blocks']}
        for b in blocks:
            k = b['kind']
            for name, value in b['params'].items():
                if k + '.' + name in task['locked_params']:
                    if value != params.get(k, {}).get(name, defaults[k][name]['value']):
                        raise ValueError(f'{k} 的 {name} 为本次实训的固定参数。')
    return blocks


def _scenarios(config, catalog, seed):
    if 'choices' not in config:
        yield dsp.make_spec(config, seed)
        return
    ids = _choice(config['choices'], [f['id'] for f in catalog['faults']], '随机故障范围')
    n = _integer(config.get('fault_count', 1), '随机组合数量', 1, min(3, len(ids)))
    candidates = list(combinations(ids, n))
    Random(seed).shuffle(candidates)
    for group in candidates:
        yield dsp.make_spec(dict(config, faults=[{'id': k} for k in group]), seed)


def _validate_solution(spec, permissions, seeds):
    # Construct a reference using the same fixed bricks and parameters as the learner.
    allowed = permissions['allowed_blocks']
    initial = {b['kind']: b['params'] for b in spec['initial']}
    solution = [b for b in spec['initial'] if b['kind'] not in allowed]
    weights = permissions['weights']
    spec['observe_only'] = not (weights['repair'] or weights['validation'])
    for block in spec['solution']:
        k = block['kind']
        if k == 'rx_equalizer' and k not in allowed and 'rx_linear' in allowed:
            k = 'rx_linear'
            block = dsp.normalize_blocks([dict(kind=k)])[0]
        if k in allowed:
            for name, value in initial.get(k, {}).items():
                if k + '.' + name in permissions['locked_params']:
                    block['params'][name] = value
            solution.append(block)
    spec['solution'] = spec['initial'] if dsp.diagnosis_only(spec) else solution
    for trial in [*seeds, spec['seed']]:
        s = dict(spec, seed=trial)
        signal, truth = dsp.capture(s)
        before = dsp.receive(signal, spec['initial'], truth, plots=False)['metrics']
        after = dsp.receive(signal, spec['solution'], truth, plots=False)['metrics']
        if not dsp.passed(s, before, after):
            return None
    return signal


def _create(payload, publish, data_dir):
    config = payload.get('config', {})
    catalog = dsp.catalog()
    mode = config.get('mode', 'exam' if publish else 'practice')
    if mode not in MODES or (mode == 'exam' and not publish):
        raise ValueError('课堂考核请使用教师工作台发布的实训题包。')
    case = next((c for c in catalog['cases'] if c['id'] == config.get('case_id')), {})
    level = _integer(config.get('level', case.get('level', 1)), '难度', 1, 4)
    title = _text(config.get('title', ''), 120) or (
        '通信故障盲测' if publish else case.get('title', '随机通信盲测'))
    goal = _text(config.get('goal', '')) or (
        '根据观测判断链路状态，提交仪器证据和修复或保留方案。' if publish or not case else case['goal'])
    permissions = _permissions(config, catalog, mode)
    count = _integer(payload.get('count', 1), '出题份数', 1, 64) if publish else 1
    seed = _integer(config.get('seed', secrets.randbelow(2**31)), '题目种子', 0, 2**31 - 1)
    keys, tasks = [], []
    for i in range(count):
        # Candidate and validation samples use disjoint seed ranges across all variants.
        seeds = [(seed + i + j * 64) % (2**31) for j in (1, 2)]
        for spec in _scenarios(config, catalog, (seed + i) % (2**31)):
            signal = _validate_solution(spec, permissions, seeds)
            if signal is not None:
                break
        else:
            raise ValueError(f'第 {i + 1} 题参考链路复验未达标，请调整故障条件或维修权限。')
        task_id = secrets.token_hex(12)
        rules = dict(schema=TASK, id=task_id, title=title, goal=goal, mode=mode, level=level, local=not publish,
                     initial=spec['initial'], frames=spec['frames'], scheme=spec['scheme'], **permissions)
        tasks.append(dict(rules, capture=signal))
        keys.append(dict(id=task_id, spec=spec, rules=rules, validation_seeds=seeds))
    if publish:
        return dict(tasks=tasks, key=dict(schema=KEY, assignments=keys),
                    check=f'{count} 份题目已通过初始链路、参考方案和两组独立样本复验。')
    token = secrets.token_urlsafe(24)
    with _lock:
        _persist(_private_path(data_dir, token), dict(key=keys[0], attempts=0))
    return dict(task=tasks[0], token=token)


def _task(raw):
    if not isinstance(raw, dict) or raw.get('schema') != TASK or raw.get('mode') not in MODES:
        raise ValueError('请导入学生实训题包。')
    if not isinstance(raw.get('capture'), dict) or not raw.get('id'):
        raise ValueError('题包需要接收信号与任务编号。')
    rules = _permissions(raw, dsp.catalog(), raw['mode'])
    return dict(schema=TASK, id=_text(raw['id'], 64), title=_text(raw['title'], 120), local=raw['local'],
                goal=_text(raw['goal']), mode=raw['mode'], level=_integer(raw['level'], '难度', 1, 4),
                frames=_integer(raw['frames'], '帧数', 2, 16), scheme=raw['scheme'],
                initial=dsp.normalize_blocks(raw['initial']), capture=raw['capture'], **rules)


def _measure(task, blocks, frame=0):
    frame = _integer(frame, '测量帧', 0, task['frames'])
    result = dsp.receive(task['capture'], _blocks(task, blocks), frame=frame)
    result['plots'] = [p for p in result['plots'] if p['id'] in task['instruments']]
    return result


def _hint(task, payload):
    """Only use the student's visible observations, hypotheses and controls."""
    level = _integer(payload.get('level'), '提示级别', 1, 3)
    if level > task['hints']:
        raise ValueError('当前题目的提示已用完。')
    answer = payload.get('answer', {})
    catalog = dsp.catalog()
    candidate = next((f for f in catalog['faults'] if any(
        guess.get('id') == f['id'] for guess in answer.get('guesses', []))), None)
    tools = [m['name'] for m in catalog['instruments'] if m['id'] in task['instruments']
             and (not candidate or m['id'] in candidate['instruments'])]
    data = _measure(task, answer.get('blocks', task['initial']))
    m = data['metrics']
    frame = max(data['frames'], key=lambda row: row['evm_percent'])
    if level == 1:
        if 0 < m['crc_rate'] < 1:
            failed = next(r['frame'] for r in data['frames'] if not r['crc_rate'])
            return f'第 {failed} 帧首次出现校验异常。请选取该帧与校验通过的帧，对照波形、同步和译码结果。'
        return f'第 {frame["frame"]} 帧的导频误差最大。请对照首尾帧，观察偏移、旋转或扩散从哪里开始。'
    if candidate:
        present = {e['instrument'] for e in answer.get('evidence', [])}
        checked = present.intersection(candidate['instruments'])
        check = '已记录相关测量，试着排除相似现象。' if checked else '请补充支持或推翻这一假设的测量。'
        if level == 2:
            return f'你的假设是{candidate["name"]}，预期现象为{candidate["symptom"]}。{check}'
        return f'检验假设时可参考{candidate["principle"]}。保留原链路，每次只改变一项，对比同步率和校验通过率。'
    if level == 2:
        return f'用{"、".join(tools[:2])}对照异常帧和相邻帧，保存证据并标注位置。当前导频 EVM 为 {m["evm_percent"]:.2f}%。'
    if m['lock_rate'] < 1:
        return '先对照各帧同步状态与相关峰，调整同步处理后再次测量，再检查数据判决。'
    if m['crc_rate'] < 1:
        return '检查旋转速度、星座形状和校验异常帧的关系，分别验证同步、均衡和译码的影响。'
    return '校验已通过。检查导频残差和接收余量，比较保持原样与接入补偿后的测量，考虑正常链路的可能。'


def _answer(task, raw):
    if not isinstance(raw, dict):
        raise ValueError('请提交实训作答。')
    guesses, evidence, history = [], [], []
    ids = [f['id'] for f in dsp.catalog()['faults']]
    for g in raw.get('guesses', []):
        k = g.get('id')
        if k == 'normal' and len(raw['guesses']) == 1:
            continue
        if k not in ids or g.get('location') not in LOCATIONS or any(t['id'] == k for t in guesses):
            raise ValueError('请选择不同的故障类型，并填写对应位置。')
        start = _integer(g.get('start', 1), '起始帧', 1, task['frames'])
        end = _integer(g.get('end', task['frames']), '结束帧', start, task['frames'])
        guesses.append(dict(id=k, location=g['location'], start=start, end=end,
                            confidence=numeric(g.get('confidence', 50), '置信度', 0, 100)))
    if len(raw.get('evidence', [])) > 32 or len(raw.get('history', [])) > 300:
        raise ValueError('每份作答最多保存 32 条取证和 300 条操作记录。')
    for e in raw.get('evidence', []):
        if e.get('instrument') not in task['instruments']:
            raise ValueError('请使用本次实训开放的仪器。')
        frame = _integer(e.get('frame', 0), '取证帧', 0, task['frames'])
        evidence.append(dict(instrument=e['instrument'], frame=frame, blocks=_blocks(task, e['blocks']),
                             note=_text(e.get('note', '')), claim=_text(e.get('claim', ''))))
    for item in raw.get('history', []):
        event = dict(time=_integer(item.get('time', 0), '记录时间', 0, 10**8), event=_text(item['event'], 500))
        if 'blocks' in item:
            event['blocks'] = _blocks(task, item['blocks'])
        history.append(event)
    attempts = _integer(raw.get('attempts', 1), '提交次数', 1, task['max_attempts'] or 100000)
    return dict(student=_text(raw.get('student', ''), 100) or '我的实验', guesses=guesses,
                blocks=_blocks(task, raw['blocks']), evidence=evidence,
                control=_text(raw.get('control', ''), 4000), reflection=_text(raw.get('reflection', ''), 4000),
                history=history, elapsed=_integer(raw.get('elapsed', 0), '实验用时', 0, 10**8),
                hints=_integer(raw.get('hints', 0), '提示次数', 0, task['hints']), attempts=attempts)


def _single_change(left, right):
    if len(left) > len(right):
        left, right = right, left
    if len(left) + 1 == len(right):
        return any(left == right[:i] + right[i + 1:] for i in range(len(right)))
    if len(left) != len(right) or left == right:
        return False
    differences = [(a, b) for a, b in zip(left, right) if a != b]
    if len(differences) == 1:
        a, b = differences[0]
        return a['kind'] != b['kind'] or sum(a['params'][k] != b['params'][k] for k in a['params']) == 1
    # One block moved to another socket.
    return any([b for b in left if b != block] == [b for b in right if b != block]
               for block in left if block in right)


def _diagnosis(faults, guesses, info):
    if not faults:
        return float(not guesses)
    result = 0
    for f in faults:
        guess = next((g for g in guesses if g['id'] == f['id']), None)
        if guess:
            overlap = max(0, min(f['end'], guess['end']) - max(f['start'], guess['start']) + 1)
            union = max(f['end'], guess['end']) - min(f['start'], guess['start']) + 1
            result += .6 + .2 * (info[f['id']]['location'] == guess['location']) + .2 * overlap / union
    return result / max(len(faults), len(guesses))


def _plot(chart):
    """Compact class reports while retaining complete traces and peaks."""
    x, y = chart['x'], chart['y']
    size = len(x)
    if size <= 320:
        return chart
    if 'stride' in chart:
        width = chart['stride']
        count = 320 // width
        starts = [round(i * (size // width - 1) / (count - 1)) * width for i in range(count)]
        indices = [start + j for start in starts for j in range(width)]
    elif chart['type'] == 'scatter':
        indices = [round(i * (size - 1) / 319) for i in range(320)]
    else:
        indices = []
        for i in range(160):
            points = range(i * size // 160, (i + 1) * size // 160)
            indices.extend(sorted({min(points, key=y.__getitem__), max(points, key=y.__getitem__)}))
    return dict(chart, x=[x[j] for j in indices], y=[y[j] for j in indices])


def _evidence(task, evidence, signal, faults, info):
    """Re-run the selections instead of accepting student-provided measurements."""
    covered = set()
    for e in evidence:
        result = dsp.receive(signal, e['blocks'], frame=e['frame'])
        e['plot'] = _plot(next(p for p in result['plots'] if p['id'] == e['instrument']))
        e['metrics'] = result['frames'][e['frame'] - 1] if e['frame'] else result['metrics']
        for f in faults:
            meters = set(info[f['id']]['instruments']).intersection(task['instruments'])
            if (not meters or e['instrument'] in meters) and (not e['frame'] or f['start'] <= e['frame'] <= f['end']):
                covered.add(f['id'])
    if not evidence:
        return 0
    coverage = len(covered) / len(faults) if faults else 1
    return .7 * coverage + .3 * any(e['claim'] or e['note'] for e in evidence)


def _grade_one(key, raw):
    spec, task = key['spec'], key['rules']
    answer = _answer(task, raw)
    signal, truth = dsp.capture(spec)
    before = dsp.receive(signal, spec['initial'], truth, plots=False)
    after = dsp.receive(signal, answer['blocks'], truth, plots=False)
    reference = dsp.receive(signal, spec['solution'], truth, plots=False)
    fixed = dsp.passed(spec, before['metrics'], after['metrics'])
    trials = []
    for seed in key['validation_seeds']:
        s = dict(spec, seed=seed)
        sample, held = dsp.capture(s)
        initial = dsp.receive(sample, spec['initial'], held, plots=False)['metrics']
        repaired = dsp.receive(sample, answer['blocks'], held, plots=False)['metrics']
        trials.append(dict(passed=dsp.passed(s, initial, repaired), baseline=initial, repaired=repaired))
    valid = sum(t['passed'] for t in trials)
    faults = spec['faults']
    info = {f['id']: f for f in dsp.catalog()['faults']}
    diagnosis = _diagnosis(faults, answer['guesses'], info)
    evidence = _evidence(task, answer['evidence'], signal, faults, info)
    records = answer['evidence']
    steps = [task['initial']] + [e['blocks'] for e in records] + [answer['blocks']]
    changed = any(_single_change(a, b) for a, b in zip(steps, steps[1:]))
    # A fixed receiver can also compare different time windows on the same instrument.
    timed = any(a['instrument'] == b['instrument'] and a['blocks'] == b['blocks'] and a['frame'] != b['frame']
                for i, a in enumerate(records) for b in records[:i])
    control = (.6 + .4 * bool(answer['control'])) if changed or timed else 0
    # In observation tasks, award preservation points in proportion to the diagnosis.
    decision = diagnosis if dsp.diagnosis_only(spec) else 1
    fractions = dict(diagnosis=diagnosis, evidence=evidence, control=control, repair=fixed * decision,
                     validation=valid / len(trials) * decision, reflection=float(bool(answer['reflection'])))
    scores = {k: round(fractions[k] * v, 2) for k, v in task['weights'].items()}
    passed = bool(diagnosis == 1 and (spec['observe_only'] or (fixed and valid == len(trials))))
    feedback = [f'{LOCATIONS[info[f["id"]]["location"]]}第 {f["start"]} 至 {f["end"]} 帧出现'
                f'{info[f["id"]]["name"]}。{info[f["id"]]["principle"]}' for f in faults]
    if not faults:
        feedback.append('链路正常。请结合导频、同步与校验结果判断是否需要额外处理。')
    feedback.append(f'独立复验通过 {valid}/{len(trials)} 组。')
    if diagnosis < 1:
        feedback.append('请对照实际故障的位置和持续帧数，复核原来的判断。')
    if evidence < 1:
        feedback.append('可补充异常时段的仪器读数与观察结论。')
    if control < 1:
        feedback.append('请保留单项变化的前后测量，并解释变化的原因。')
    if not fixed and not spec['observe_only']:
        feedback.append('请按参考链路逐级排查，对照修复前后的同步、校验和误码。')
    return dict(id=task['id'], student=answer['student'], score=round(sum(scores.values()), 2),
                scores=scores, weights=task['weights'], faults=faults, solution=spec['solution'],
                baseline=before['metrics'], repaired=after['metrics'], reference=reference['metrics'],
                baseline_frames=before['frames'], frames=after['frames'], reference_frames=reference['frames'],
                passed=passed, validation=dict(passed=valid, total=len(trials), trials=trials),
                feedback=''.join(feedback), answer=answer)


def _stats(reviews):
    confusion, count, correct = defaultdict(Counter), Counter(), Counter()
    meters, errors = Counter(), Counter()
    exact = 0
    for row in reviews:
        answer = row['answer']
        actual = {f['id'] for f in row['faults']} or {'normal'}
        guesses = {g['id'] for g in answer['guesses']} or {'normal'}
        count.update(actual)
        correct.update(actual & guesses)
        exact += int(guesses == actual)
        for k in actual & guesses:
            confusion[k][k] += 1
        missing, extra = sorted(actual - guesses), sorted(guesses - actual)
        if len(missing) == len(extra) == 1:
            confusion[missing[0]][extra[0]] += 1
        else:
            # Multi-label omissions and extras do not imply a particular substitution.
            for k in missing:
                confusion[k]['漏判'] += 1
            for k in extra:
                confusion['额外标记'][k] += 1
        meters.update(e['instrument'] for e in answer['evidence'])
        for key, label in [('diagnosis', '类型、位置或时段判断偏差'), ('evidence', '测量证据欠缺'),
                           ('control', '单变量对照欠缺'), ('repair', '维修或保留决策偏差'),
                           ('validation', '独立样本复验失分'), ('reflection', '反思待补充')]:
            if row['scores'][key] < row['weights'][key]:
                errors[label] += 1
    return dict(count=len(reviews), average=round(mean(r['score'] for r in reviews), 2),
                accuracy=exact / len(reviews), mean_elapsed=mean(r['answer']['elapsed'] for r in reviews),
                mean_attempts=mean(r['answer']['attempts'] for r in reviews),
                mean_ber_before=mean(r['baseline']['ber'] for r in reviews),
                mean_ber_after=mean(r['repaired']['ber'] for r in reviews),
                confusion=dict(confusion), instruments=meters, errors=dict(errors.most_common()),
                knowledge=[dict(id=k, count=n, correct=correct[k], accuracy=correct[k] / n)
                           for k, n in sorted(count.items())])


def _grade(key, submissions):
    if not isinstance(submissions, list) or not 1 <= len(submissions) <= 64:
        raise ValueError('每批请选择 1 至 64 份实训提交。')
    assignments = {}
    for package in key if isinstance(key, list) else [key]:
        if not isinstance(package, dict) or package.get('schema') != KEY:
            raise ValueError('请导入相应的教师答案包。')
        for entry in package['assignments']:
            assignments[entry['id']] = entry
    reviews = []
    for s in submissions:
        if not isinstance(s, dict) or s.get('schema') != SUBMISSION:
            raise ValueError('请选择学生提交文件。')
        if s.get('id') not in assignments:
            raise ValueError('请匹配学生题目编号和教师答案包。')
        reviews.append(_grade_one(assignments[s['id']], s['answer']))
    return dict(reviews=reviews, stats=_stats(reviews))


def _submit(task, payload, data_dir):
    token = payload.get('token')
    reveal = payload.get('action') == 'reveal'
    if not task['local']:
        if reveal:
            raise ValueError('导入题目由教师统一揭晓。')
        answer = _answer(task, payload.get('answer'))
        return dict(submission=dict(schema=SUBMISSION, id=task['id'], answer=answer))
    path = _private_path(data_dir, token)
    if not path.is_file():
        raise ValueError('请重新领取当前自练题目。')
    session = json.loads(path.read_bytes())
    key = session['key']
    if key['id'] != task['id']:
        raise ValueError('自练凭据与题目编号需要匹配。')
    if reveal and key['rules']['mode'] != 'guide' and not session['attempts']:
        raise ValueError('请提交自练判断后再查看讲解。')
    number = max(1, session['attempts']) if reveal else session['attempts'] + 1
    answer = _answer(key['rules'], dict(payload['answer'], attempts=number))
    review = _grade_one(key, answer)
    if reveal:
        return dict(review=review)
    with _lock:
        if number != json.loads(path.read_bytes())['attempts'] + 1:
            raise ValueError('本次作答已提交。')
        _persist(path, dict(key=key, attempts=number))
    return dict(review=review, submission=dict(schema=SUBMISSION, id=task['id'], answer=answer))


def run(payload, data_dir=None):
    action = payload.get('action')
    if action == 'catalog':
        return dict(dsp.catalog(), weights=WEIGHTS)
    if action == 'convert':
        return dict(config=dsp.from_program(payload.get('program')))
    if action in ('create', 'publish'):
        return _create(payload, action == 'publish', data_dir)
    if action == 'grade':
        return _grade(payload.get('key'), payload.get('submissions'))
    task = _task(payload.get('task'))
    if action == 'check':
        _measure(task, task['initial'])
        return dict(task=task)
    if action == 'measure':
        return _measure(task, payload.get('blocks'), payload.get('frame', 0))
    if action == 'hint':
        return dict(text=_hint(task, payload))
    if action in ('submit', 'reveal'):
        return _submit(task, payload, data_dir)
    raise ValueError('请选择实训操作。')
