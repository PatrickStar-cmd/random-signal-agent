"""Integrated experiments: workspaces, evidence revisions and portable course records."""
import base64
from contextlib import closing
from copy import deepcopy
import csv
from functools import lru_cache
import hashlib
from io import BytesIO, StringIO
import json
from uuid import uuid4
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED
import zlib

from src import communications as c, communication_delivery_v0412 as delivery
from src import communication_research as research, communication_training as training
from src import communication_workbench_v0412 as workbench
from src import knowledge, knowledge_studies
from src.communication_conclusions import render
from src.workbench import VERSION, LIMITS

STAGES = ['随机信号与统计分析','信源编码与数字基带','模拟与数字调制','信道与接收','故障诊断与自主接收','通信系统综合设计','自主研究与实验成果']
STEPS = ['需求分析','系统搭建','测量对照','优化复验','成果提交']
MODES = dict(guided='引导学习', independent='自主实验', design='综合设计', exam='考核模式')
RIGS = dict(modulation='调制解调', sync='同步', equalizer='均衡', coding='编码', ofdm='OFDM', system='系统性能')
SCHEMA = 'diting-capstone-1'
DEFAULT_STEPS = ['写下要解决的问题、已知条件和预测。','搭建可运行的链路，检查端口和参数。','固定输入，比较两种方案的观测值。','选择方案并以新种子独立复验。','写下结论、适用条件与改进方向。']


def stage_for(kinds):
    text=' '.join(kinds)
    for stage,keys in ((6,('mimo','business','ofdm','spatial','mac_','packet','relay','cfar')),
                       (5,('blind','capture','recognition')), (4,('multipath','sync','equaliz','fading','phase_noise')),
                       (3,('mod_','analog','carrier','_am','_fm','_pm')), (2,('encode','code','bits','pulse','text'))):
        if any(k in text for k in keys):
            return stage
    return 1


@lru_cache(maxsize=1)
def catalog():
    from src import capstone_missions
    missions=capstone_missions.catalog()
    topics=knowledge_studies.TOPICS
    atlas=knowledge.concepts()
    resources=[]

    def add(kind,key,title,summary,stage,blocks=(),more=''):
        labels=[c.BLOCKS[k]['label'] for k in blocks if k in c.BLOCKS]
        text=' '.join([title,summary,more,*labels])
        ids=knowledge.related_nodes(text,blocks)
        aliases=[a for k in ids for a in [atlas[k]['title'],*atlas[k]['aliases']]]
        resources.append(dict(type=kind,key=str(key),title=title,summary=summary,stage=stage,
                              search=' '.join(dict.fromkeys([text,*blocks,*aliases])),nodes=ids))
    for m in missions:
        add('mission',m['id'],m['title'],m['goal'],m['stage'],more=RIGS[m['rig']]+' '+m['objective'])
    for index,lesson in enumerate(delivery.courses()):
        d=delivery.course(lesson['id'])['document']
        add('course',lesson['id'],lesson['title'],lesson['objective'],[3,3,2,4,4,4,4,6,6,5,6,6][index],
            [b['kind'] for b in d['program']['blocks']])
    for i,(title,module,_,aim,steps,*_) in enumerate(research.LESSONS,1):
        add('lesson',i,title,aim,[2,2,2,2,2,4,4,4,4,5,5,6][i-1],more=module+' '+steps)
    tc=training.run(dict(action='catalog'))
    instruments={r['id']:r['name'] for r in tc['instruments']}
    for case in tc['cases']:
        add('training',case['id'],case['title'],case['goal'],5,
            more=' '.join(instruments[i] for i in case['instruments']))
    for key,topic in topics.items():
        add('study',key,topic['title'],topic['question'],1 if key in ('01','02') else 7,more=' '.join(topic['keywords']))
    for key,preset in c.PRESETS.items():
        kinds=[b['kind'] for b in preset['program']['blocks']]
        add('board' if key.startswith('board_') else 'preset',key,preset['label'],
            ' → '.join(c.BLOCKS[k]['label'] for k in kinds),6 if key.startswith('board_') else stage_for(kinds),kinds)
    return dict(resources=resources,stages=STAGES,steps=STEPS,modes=MODES,missions=missions,rigs=RIGS,
                nodes={key:n['title'] for key,n in atlas.items()},defaultSteps=DEFAULT_STEPS)


def run_custom(p):
    """Measure an arbitrary student-built document, including graph and assertion blocks."""
    doc=deepcopy(p['document'])
    verify=p['action']=='verify'
    seed=doc['program']['seed']
    seeds=[(seed+i)%4294967295 for i in (104729,130363,15485863)] if verify else [p.get('seed',seed)]
    rows=[]
    for value in seeds:
        doc['program']['seed']=value
        if doc.get('graph'):
            doc['graph']['globals']['seed']=value
        r=workbench.run_document(doc)
        metrics=knowledge.numeric(r['metrics'])
        checks=[dict(label=t['id'],passed=t['passed'],actual=t.get('actual',t.get('value')),target=t.get('metric'))
                for t in r['tools'] if t['kind']=='assertion']
        rule=p.get('rule')
        if rule and rule.get('metric'):
            key,op,target=rule['metric'],rule['op'],float(rule['value'])
            if key not in metrics:
                raise ValueError('当前工程缺少指定的测量指标 '+key)
            checks.append(dict(label=key,passed=workbench.OPERATORS[op](metrics[key],target),
                               actual=metrics[key],target=f'{op} {target:g}'))
        rows.append(dict(seed=r['seed'],metrics=metrics,scenario='normal',token=r['document_token'],
                         input_hash=r['input_hash'],checks=checks,passed=all(c['passed'] for c in checks)))
    if not verify:
        return dict(**rows[0],summary='当前工程实测  '+r['result']['summary'])
    common=set.intersection(*(set(r['metrics']) for r in rows))
    mean={k:sum(r['metrics'][k] for r in rows)/len(rows) for k in common}
    return dict(summary='3 组独立种子  '+str(sum(r['passed'] for r in rows))+' 组完成全部条件',
                trials=rows,passed=all(r['passed'] for r in rows),metrics=mean,
                checks=[dict(label='种子 '+str(r['seed']),actual=sum(t['passed'] for t in r['checks']),
                             target=len(r['checks']),passed=r['passed']) for r in rows])


def signature(doc):
    p=doc['program']
    # Layout, names and annotations are independent of computational results.
    blocks=[(b['kind'],b.get('params',{}),b['id']) for b in p['blocks']]
    return [blocks, {k:p.get(k) for k in ('sample_count','sample_rate','symbol_rate','seed')},
            doc.get('graph') or {},doc.get('tools') or []]


def state_of(project,row):
    if row['kind'] in ('note','training'):
        return '外部记录'
    current=(signature(project['document'])==signature(row['document'])
             and row.get('scenario','normal')==project.get('scenario','normal'))
    if row['id']==project.get('baseline'):
        return '历史对照基线'
    if not current:
        return '待复测'
    return '独立复验结果' if row['kind']=='verify' else '当前结果'


def checklist(project):
    notes=project['notes']
    evidence=project['evidence']
    flags=[state_of(project,r) for r in evidence]
    checks=[('目标和预测',project['goal'].strip() and notes[0].strip()),('设计说明',notes[1].strip()),
            ('当前方案测量',any(r['kind']=='measure' and signature(project['document'])==signature(r['document'])
                                  and r.get('scenario','normal')==project.get('scenario','normal') for r in evidence)),
            ('方案对照',len({knowledge.encode(signature(r['document']))+' '+r.get('scenario','normal')
                            for r in evidence if r['kind']=='measure'})>=2),
            ('图表和图注',any(r.get('image') and r.get('caption','').strip() for r in evidence)),
            ('数据分析',notes[2].strip()),('独立复验','独立复验结果' in flags),
            ('优化说明',notes[3].strip()),('结论与适用条件',notes[4].strip())]
    return [dict(label=label,passed=bool(ok)) for label,ok in checks]


def coach(p):
    project=p['project']
    step=project['step']
    assignment=project.get('assignment') or {}
    mode=assignment.get('mode') or project['mode']
    limit=min(assignment.get('hints',4),dict(guided=4,independent=3,design=2,exam=0)[mode]
              if not assignment else 4)
    if limit<=0:
        return dict(limit=0,advice='按任务要求完成测量并提交证据。',question='',nodes=[],resources=[])
    level=max(1,min(int(p.get('level',1)),limit))
    items=catalog()
    mission=next((m for m in items['missions'] if m['id']==project['mission']),{})
    doc=project['document']
    rows=project['evidence']
    active=[r for r in rows if r['kind'] in ('measure','verify','rig')
            and signature(doc)==signature(r['document']) and r.get('scenario')==project.get('scenario')]
    tips=[]
    try:
        workbench.build_document(doc)
    except (ValueError,KeyError) as exc:
        tips.append('检查连接与参数  '+str(exc))
    if any(state_of(project,r)=='待复测' for r in rows) and not active:
        tips.append('方案已变动，固定种子重测当前链路。')
    if step>=2 and not any(r['kind']=='rig' for r in active):
        tips.append('在联合仪器中保存一处关键位置，记录方案、测点与读数。')
    latest=next((r for r in reversed(active) if r['kind'] in ('verify','measure')),None)
    failed=[]
    if latest:
        failed=[str(c['label']) for c in latest['details'].get('checks',[]) if not c['passed']]
        if failed:
            tips.append('优先核对 '+ '、'.join(failed[:3])+'，固定输入只改一个参数。')
        if latest['metrics'].get('ber')==0:
            tips.append('本次观测零误码。增加独立样本，检查误码率上界。')
    baseline=next((r for r in rows if r['id']==project.get('baseline')),None)
    if baseline and latest and baseline['details'].get('input_hash') and latest['details'].get('input_hash'):
        if baseline['details']['input_hash']!=latest['details']['input_hash']:
            tips.append('两次输入标识不同，配对比较前请统一信源、种子和样本数。')
    questions=mission.get('questions') or ['如果输入统计规律改变，结论还成立吗？']
    q=questions[step%len(questions)]
    if latest and latest['metrics']:
        metric=next((k for k in ['ber','evm_percent','throughput','rmse'] if k in latest['metrics']),next(iter(latest['metrics'])))
        q=f"本轮 {metric} 为 {latest['metrics'][metric]:.5g}。"+q
    hints=mission.get('guidance') or [project['steps'][step],'检查各级端口与采样率。',
              '固定输入，保留基线后再改一个积木参数。','使用相同输入测量差值，再用不同种子复验，并结合误差范围下结论。']
    kinds=[b['kind'] for b in doc['program']['blocks']]
    nodes=knowledge.related_nodes(' '.join(failed+tips),kinds)
    linked=list(dict.fromkeys([*mission.get('nodes',[]),*nodes]))
    linked=[n for n in linked if n in items['nodes']]
    recs=sorted((r for r in items['resources'] if r['type'] in ('lesson','course','training','study')),
                key=lambda r:len(set(linked[:8])&set(r['nodes'])),reverse=True)
    return dict(advice=hints[level-1],level=level,limit=limit,diagnostics=tips,question=q,
                nodes=linked[:6],resources=[r for r in recs if set(linked)&set(r['nodes'])][:3])


def report(project,fmt):
    from src.communication_conclusions import CHAPTERS
    notes=project['notes']
    figures=[]
    lines=[]
    for i,row in enumerate(project['evidence'],1):
        status=state_of(project,row)
        caption=row.get('caption') or row['title']
        lines.append(f"[{i}] {caption}  {status}  {row['summary']}")
        if row.get('note'):
            lines.append(row['note'])
        values='，'.join(f"{k} {v:.6g}" for k,v in knowledge.numeric(row['metrics']).items())
        lines.append(values)
        if row.get('image'):
            figures.append(dict(title=caption,category=status,created=row['created'],note=row['summary'],
                                version=VERSION,seed=row['details'].get('seed'),image=row['image'],marked=''))
    doc=project['document']
    p=doc['program']
    chain=' → '.join(c.BLOCKS[b['kind']]['label'] for b in p['blocks'])
    fields='  '.join(f"{k} {p[k]}" for k in ['seed','sample_rate','sample_count','symbol_rate'] if k in p)
    params='\n'.join(b['kind']+'  '+knowledge.encode(b['params']) for b in p['blocks'] if b.get('params'))
    text=[project['goal'],notes[0],chain+'\n'+notes[1],fields+'\n'+params,notes[2],
          '\n'.join(lines),notes[3],notes[4]]
    sections=[dict(title=title,text=body[:12000]) for title,body in zip(CHAPTERS,text) if body.strip()]
    return render(figures,dict(title=project['title'][:100],author=project.get('author','')[:80],
                               sections=sections,format=fmt))


def bundle(project):
    buffer=BytesIO()
    raw=knowledge.encode(project).encode()
    measure=StringIO(newline='')
    table=csv.writer(measure)
    table.writerow(['ref','kind','scenario','seed','metric','value','status'])
    with ZipFile(buffer,'w',ZIP_DEFLATED) as z:
        z.writestr('project.json',raw)
        z.writestr('manifest.json',knowledge.encode(dict(schema=SCHEMA,version=VERSION,
                   project_sha256=hashlib.sha256(raw).hexdigest())))
        z.writestr('scratch/document.json',knowledge.encode(project['document']))
        z.writestr('report.pdf',report(project,'pdf')[0])
        z.writestr('report.md',report(project,'md')[0])
        for i,row in enumerate(project['evidence'],1):
            prefix=f'evidence/{i:03d}'
            z.writestr(prefix+'/document.json',knowledge.encode(row['document']))
            z.writestr(prefix+'/observation.json',knowledge.encode(row['details']))
            if row.get('image'):
                z.writestr(prefix+'/capture.png',base64.b64decode(row['image'].split(',',1)[1],validate=True))
            for trial in row['details'].get('trials',[]) or [row]:
                for metric,value in knowledge.numeric(trial['metrics']).items():
                    table.writerow([i,row['kind'],trial.get('scenario',row.get('scenario')),
                                    trial.get('seed',row['details'].get('seed')),metric,value,state_of(project,row)])
        z.writestr('measurements.csv',measure.getvalue().encode('utf-8-sig'))
        z.writestr('checklist.json',knowledge.encode(checklist(project)))
        z.writestr('README.md','# 谛听 综合设计实验\n\n实验中心 → 导入项目可恢复工程、检查点、任务和证据。'
                   ' measurements.csv 按 ref 追溯 evidence 目录中的工况、输入、种子和方案。')
        if sum(i.file_size for i in z.infolist())>LIMITS['experiment_package_bytes']:
            raise ValueError('项目包展开后超过 64 MiB，请精简录波或快照。')
    return buffer.getvalue(),'application/zip'


def unpack(data):
    try:
        with ZipFile(BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>LIMITS['experiment_package_bytes']:
                raise ValueError('请选择展开后至多 64 MiB 的项目。')
            raw=z.read('project.json')
            m=json.loads(z.read('manifest.json'))
    except (BadZipFile,KeyError,RuntimeError) as exc:
        raise ValueError('请选择综合设计项目 ZIP。') from exc
    if m.get('schema')!=SCHEMA or hashlib.sha256(raw).hexdigest()!=m.get('project_sha256'):
        raise ValueError('综合设计包校验失败。')
    return dict(json.loads(raw),id=uuid4().hex)


def validate(project):
    if not (isinstance(project,dict) and project.get('id') and project.get('title','').strip()
            and project.get('mode') in MODES and project.get('step') in range(5)
            and len(project.get('notes',[]))==len(project.get('steps',[]))==5
            and isinstance(project.get('evidence'),list)):
        raise ValueError('请检查项目名称、模式和五个阶段的记录。')
    from src.communication_studio import validate_document
    validate_document(project['document'])
    if project.get('mission') and project['mission'] not in {m['id'] for m in catalog()['missions']}:
        raise ValueError('请选择目录内的综合设计。')
    if project.get('scenario','normal') not in ('normal','stress','recovery'):
        raise ValueError('请检查项目工况。')
    for row in project['evidence']:
        image=row.get('image','')
        if image:
            if not image.startswith('data:image/png;base64,'):
                raise ValueError('请使用 PNG 测量快照。')
            base64.b64decode(image.split(',',1)[1],validate=True)
    return project


def handle(library,session,op,p):
    if op=='catalog':
        return catalog()
    if op=='rig':
        from src import capstone_rigs
        return capstone_rigs.run(p)
    if op=='classroom':
        from src import capstone_classroom
        return capstone_classroom.run(p)
    if op=='mission':
        from src import capstone_missions
        if not p.get('mission') and p['action'] in ('measure','verify'):
            return run_custom(p)
        return capstone_missions.run(p)
    if op=='coach':
        return coach(p)
    if op=='check':
        return dict(checks=checklist(p['project']))
    if op=='export':
        proj=validate(p['project'])
        fmt=p.get('format','zip')
        return bundle(proj) if fmt=='zip' else report(proj,fmt)
    with closing(library.connect(session)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS capstones (id TEXT PRIMARY KEY, updated TEXT, header TEXT, body BLOB)")
        if op=='list':
            return dict(items=[json.loads(r[0]) for r in db.execute('SELECT header FROM capstones ORDER BY updated DESC')])
        if op=='get':
            row=db.execute('SELECT body FROM capstones WHERE id=?',(p['id'],)).fetchone()
            if not row:
                raise KeyError('请选择当前会话的综合设计项目。')
            return json.loads(zlib.decompress(row[0]))
        if op in ('save','import'):
            proj=validate(unpack(p['data']) if op=='import' else p['project'])
            if op=='import':
                from src.communication_studio import validate_document
                for record in proj['evidence']+proj['checkpoints']:
                    validate_document(record['document'])
            proj.update(updated=knowledge.now(),version=VERSION)
            header={k:proj.get(k) for k in ('id','title','step','mission','mode','updated','completed','goal')}
            header['count']=len(proj['evidence'])
            db.execute('INSERT OR REPLACE INTO capstones VALUES(?,?,?,?)',
                       (proj['id'],proj['updated'],knowledge.encode(header),zlib.compress(knowledge.encode(proj).encode(),1)))
            return header
    raise ValueError('请选择综合实验操作。')
