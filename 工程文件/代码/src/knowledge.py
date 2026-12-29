"""A session library. Original experiments stay in their application stores."""
import base64
import hashlib
import json
import math
import os
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

import numpy as np

from src import knowledge_atlas as atlas
from src.workbench import VERSION, snapshot, restore

KINDS = dict(note='观测档案', experiment='随机信号', project='工程版本', study='扫描与优化',
             research='研究专题', training='实训复盘', material='资料', conclusion='结论', journal='研究日志')
HEAD = ('id', 'kind', 'title', 'summary', 'created', 'source', 'project', 'tags', 'star', 'node_ids',
        'auto_tags', 'metrics', 'seed', 'version', 'refs', 'status', 'conditions', 'revision', 'subtype', 'series', 'kinds')
LEVELS = ('待验证', '验证中', '获得支持', '存在分歧', '已复验', '已归档')


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def fold(value):
    return unicodedata.normalize('NFKC', str(value)).lower().replace(chr(183), ' ').replace('₀', '0')


def terms(text):
    for part in re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+', fold(text)):
        if part[0].isascii() or len(part) == 1:
            yield part
        else:
            yield from (part[i:i+2] for i in range(len(part)-1))


def numeric(row):
    return {k: v for k, v in (row or {}).items() if type(v) in (float, int) and math.isfinite(v)}


@lru_cache(maxsize=1)
def concepts():
    return {n['id']: n for n in atlas.catalog()['nodes']}


def related_nodes(text, blocks=()):
    text = fold(text)
    result = []
    for key, n in concepts().items():
        if set(blocks).intersection(n['blocks']):
            result.append(key)
            continue
        for alias in [n['title'], *n['aliases']]:
            word = fold(alias)
            if len(word) < 2 or word not in text:
                continue
            if word.isascii() and not re.search(r'(?<![a-z0-9])'+re.escape(word)+r'(?![a-z0-9])', text):
                continue
            result.append(key)
            break
    return result


def program_data(item):
    doc = item.get('document') or {}
    p = doc.get('program', {})
    blocks = p.get('blocks', [])
    kinds = [b['kind'] for b in blocks]
    conditions = {k:p[k] for k in ('sample_rate', 'symbol_rate') if k in p}
    if blocks:
        conditions['source_kind'] = kinds[0]
        for b in blocks:
            k, q = b['kind'], b.get('params', {})
            if k.startswith('mod_'):
                conditions['scheme'] = k[4:].upper()
            for param in ('ebn0_db', 'esn0_db', 'snr_db'):
                if param in q:
                    conditions[param] = q[param]
            if 'awgn' in k or 'multipath' in k or k.endswith('_channel'):
                conditions['channel'] = (conditions.get('channel','')+' '+k).strip()
        if 'hamming_encode' in kinds:
            conditions['code_rate'] = 4/7
    if 'ber' in item.get('metrics', {}) and item['kind'] != 'training':
        conditions['denominator'] = '信息位'
    if item.get('seed') is None:
        item['seed'] = p.get('seed')
    item['kinds'] = kinds
    item['conditions'] = {**conditions, **item.get('conditions', {})}


def measurements(result):
    """Recover individual seeds without counting cumulative Monte Carlo rows twice."""
    from src.communication_study import _aggregate
    samples=iter(result.get('samples',[]))
    monte=result.get('settings',{}).get('mode')=='monte_carlo'
    points=[]
    rows=list(result.get('rows',[]))
    verification=result.get('verification')
    if verification:
        rows.append(verification)
    for row in rows:
        params=row.get('params',{})
        axis=next((k for k in ('ebn0_db','esn0_db','snr_db') if k in params),next(iter(params),''))
        label=row.get('label','')
        base=dict(label=label,group=label,axis=axis or '测点',level=params.get(axis,0 if monte else row.get('x',0)),
                  stage='verify' if row is verification else 'design',candidate=row.get('index',0))
        for _ in range(1 if monte else row.get('trials',1)):
            sample=next(samples,None)
            if sample is None:
                points.append(dict(base,seed=row.get('seed'),metrics=numeric(row.get('metrics')),
                                   input_hash=row.get('input_hash','')))
                break
            metrics=numeric(_aggregate([sample]))
            metrics.update({k:v for k,v in numeric(row['metrics']).items() if k in ('ebn0_db','esn0_db','snr_db','theory_ber')})
            points.append(dict(base,seed=sample['seed'],metrics=metrics,input_hash=sample['input_hash']))
    return points


def header(item):
    brief = {k:item[k] for k in HEAD if k in item}
    brief['summary'] = brief['summary'][:360]
    return brief


def normalize(raw):
    item = dict(created=now(), version=VERSION, title='', summary='', note='', metrics={}, refs=[],
                project='', tags=[], details={}, status='', star=False, document=None, points=[], source='手动记录')
    item.update(raw)
    if item.get('kind') not in KINDS or not isinstance(item['title'], str) or not item['title'].strip():
        raise ValueError('请选择记录类型并填写标题。')
    for key in ('title','summary','source','note','status','project','created'):
        if not isinstance(item[key],str):
            raise ValueError('请检查记录的文字字段。')
        item[key] = item[key].strip().replace(chr(183),' ')
    for key in ('refs','tags'):
        if not isinstance(item[key],list) or not all(isinstance(s,str) for s in item[key]):
            raise ValueError('请检查标签和引用编号。')
        item[key] = list(dict.fromkeys(s.strip().replace(chr(183),' ') for s in item[key] if s.strip()))
    if item['status'] and item['kind']=='conclusion' and item['status'] not in LEVELS:
        raise ValueError('请选择结论状态。')
    item['metrics'] = numeric(item['metrics'])
    program_data(item)
    tags = [KINDS[item['kind']],item.get('subtype',''),item['conditions'].get('scheme','')]
    item['auto_tags'] = [t for t in tags if t]
    return item


class Library:
    def __init__(self, store, projects, notebook, jobs):
        self.store, self.projects, self.notebook, self.jobs = store, projects, notebook, jobs
        self.root = Path(store.root)/'knowledge'
        self.root.mkdir(exist_ok=True,parents=True)

    def connect(self, session):
        name = hashlib.sha256(session.encode('utf8')).hexdigest()
        db = sqlite3.connect(self.root/(name+'.sqlite3'), timeout=30)
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, stamp TEXT, summary TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, body TEXT);
        CREATE TABLE IF NOT EXISTS events(at TEXT, item TEXT, project TEXT, message TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS texts USING fts5(id UNINDEXED, location UNINDEXED, words);
        """)
        return db

    def put(self, db, raw, stamp=''):
        item = normalize(raw)
        key = item['id']
        db.execute('DELETE FROM texts WHERE id=?',(key,))
        text = ' '.join([item['title'],item['summary'],item['note'],item['source'],*item['tags'],
                         *item['auto_tags'],*item['kinds'],*item['metrics'],encode(item['conditions'])])
        locations = item['details'].get('locations',[]) if item['kind']=='material' else []
        groups = dict.fromkeys(str(p.get('group','')) for p in item['points'])
        text += ' '+' '.join(groups)
        ids = related_nodes(text+' '+' '.join(l['text'] for l in locations),item['kinds'])
        item['node_ids'] = ids
        extra = ' '.join(concepts()[i]['title'] for i in ids)
        def add(loc,words):
            db.execute('INSERT INTO texts(id,location,words) VALUES(?,?,?)',
                       (key,loc,' '.join(terms(words))))
        add(-1,text+' '+extra)
        for i,location in enumerate(locations):
            add(i,location['text']+' '+location['label']+' '+location.get('note',''))
        db.execute('INSERT OR REPLACE INTO items VALUES(?,?,?,?)',
                   (key,stamp,encode(header(item)),encode(item)))
        return header(item)

    def get(self, db, key):
        row = db.execute('SELECT body FROM items WHERE id=?',(key,)).fetchone()
        if not row:
            raise KeyError('当前知识库中找不到这份记录。')
        return json.loads(row[0])

    def sync(self,db,session,rebuild=False):
        stamps = dict(db.execute("SELECT id,stamp FROM items WHERE stamp<>''"))
        if rebuild:
            db.execute('DELETE FROM texts')
            for row in db.execute("SELECT body FROM items WHERE stamp=''").fetchall():
                self.put(db,json.loads(row[0]))
        def needed(key,stamp):
            previous = stamps.pop(key,None)
            return rebuild or previous != str(stamp)
        def index(key,stamp,item):
            old = db.execute('SELECT body FROM items WHERE id=?',(key,)).fetchone()
            if old:
                item['edits'] = json.loads(old[0]).get('edits',{})
                item.update(item['edits'])
            self.put(db,dict(item,id=key),str(stamp))
        for path in self.notebook.directory(session).glob('*.json'):
            key, stamp = 'note_'+path.stem, path.stat().st_mtime_ns
            if not needed(key,stamp):
                continue
            n = json.loads(path.read_bytes())
            d = n['details']
            result = d.get('snapshot',{}).get('result',{}) if n['kind']=='study' else {}
            item = dict(n,kind='note',source=n['category'],subtype=n['kind'],project='',
                        original=path.stem,star=n['bookmark'],points=measurements(result))
            if n['kind']=='board':
                item['conditions'] = dict(domain='板端回读' if d.get('source')=='device' else '电脑参考')
            if n['kind'] in ('research','analysis'):
                from src.knowledge_evidence import _points
                item['points'] = list(_points(item))
            index(key,stamp,item)
        for p in self.projects.listing(session):
            for v in [p,*p['versions']]:
                key = 'project_'+p['id']+'_'+str(v['version'])
                if needed(key,v['updated']):
                    doc=self.projects.load(session,p['id'],v['version'])['document']
                    index(key,v['updated'],dict(kind='project',title=doc.get('name') or '通信工程',
                        source='积木工程',created=v['updated'],revision=v['version'],series=p['id'],
                        document=doc,metrics=(doc.get('result') or {}).get('metrics',{})))
        for path in self.jobs.receipt(session,'0'*32,True).parent.glob('*.json'):
            key,stamp='study_'+path.stem,path.stat().st_mtime_ns
            if needed(key,stamp):
                d=self.jobs.study_history(session,path.stem)
                result=d['result']
                index(key,stamp,dict(kind='study',title=result.get('title') or d['source'].get('name') or '扫描与优化',
                    created=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(),
                    summary=result.get('summary',''),document=d['source'],source='实验助手',
                    points=measurements(result),details={'snapshot':d,'id':path.stem,'chosen':(result.get('best') or {}).get('index',0),
                                                         'reference':0,'metric':d['settings'].get('objective','ber')}))
        for exp in self.store.list(session):
            key,stamp='experiment_'+exp['id'],exp['updated']
            if needed(key,stamp):
                state=self.store.load(exp['id'],session)
                if not state.bundle or state.diagnostic_lab.get('blind') and not state.diagnostic_lab.get('revealed'):
                    continue
                b=state.bundle
                index(key,stamp,dict(kind='experiment',title=exp['name'],source='信号工作区',original=exp['id'],
                    created=datetime.fromtimestamp(stamp,timezone.utc).isoformat(),seed=b.config.seed,
                    metrics=dict(mean=float(np.mean(b.observed)),std=float(np.std(b.observed)),
                                 **numeric({k:v for k,v in (state.summary or {}).items() if k not in ('mean','std')})),
                    conditions={'sample_rate':b.config.sample_rate,'source_kind':b.source},
                    summary=f'{b.config.waveform}  {b.config.noise_model}  {len(b.observed)} 点',
                    details={'config':b.config.to_dict()}))
        for key in stamps:
            self.remove(db,key)

    def remove(self,db,key):
        db.execute('DELETE FROM items WHERE id=?',(key,))
        db.execute('DELETE FROM texts WHERE id=?',(key,))
        db.execute('DELETE FROM events WHERE item=?',(key,))

    def save(self,db,raw):
        key=raw.get('id')
        updating=bool(key)
        stamp=''
        if key:
            old=self.get(db,key)
            stamp=db.execute('SELECT stamp FROM items WHERE id=?',(key,)).fetchone()[0]
            if stamp:
                fields={k:raw[k] for k in ('project','tags','star','note','refs') if k in raw}
                raw={**old,**fields,'edits':{**old.get('edits',{}),**fields}}
            else:
                raw={**old,**raw,'kind':old['kind']}
        else:
            key=uuid4().hex
        raw=dict(raw,id=key)
        if raw.get('project') and not db.execute('SELECT 1 FROM projects WHERE id=?',(raw['project'],)).fetchone():
            raise ValueError('请选择当前会话的课题。')
        brief=self.put(db,raw,stamp)
        message=('更新' if updating else '收录')+' '+brief['title']
        db.execute('INSERT INTO events VALUES(?,?,?,?)',(now(),key,brief['project'],message))
        return brief


    def pack(self,db,session,ids,whole=False):
        rows=[]
        if whole:
            ids=[r[0] for r in db.execute('SELECT id FROM items')]
        for key in dict.fromkeys(ids):
            item=self.get(db,key)
            if item['kind']=='experiment' and item.get('original'):
                state=self.store.load(item['original'],session)
                from src.dialogue_agent import ConversationState
                # Keep the measured arrays, not the surrounding conversation or upload paths.
                clean=ConversationState('',bundle=state.bundle,summary=state.summary,
                    processed=state.processed,preprocess_results=state.preprocess_results)
                manifest,raw=snapshot(clean)
                item['details'].update(manifest=json.loads(manifest),arrays=base64.b64encode(raw).decode())
            rows.append(item)
        return rows

    def import_bundle(self,session,data):
        from src import knowledge_evidence
        bundle=knowledge_evidence.unpack(data)
        project,records=bundle['project'],bundle['records']
        if not isinstance(project,dict) or not isinstance(records,list):
            raise ValueError('请选择研究成果包。')
        with closing(self.connect(session)) as db, db:
            projects=project.get('library_projects',[project])
            mapping={r['id']:uuid4().hex for r in records}
            folders={p.get('id',''):uuid4().hex for p in projects}
            for p in projects:
                value=dict(id=folders[p.get('id','')],title=p.get('title') or '导入的研究项目',
                           goal=p.get('goal',''),parent=folders.get(p.get('parent')) if p.get('parent') else '')
                db.execute('INSERT INTO projects VALUES(?,?)',(value['id'],encode(value)))
            for r in records:
                r.pop('original',None)
                r.pop('edits',None)
                r.update(id=mapping[r['id']],project=folders.get(r.get('project'),'' if 'library_projects' in project else next(iter(folders.values()),'')),
                         refs=[mapping.get(ref,ref) for ref in r.get('refs',[]) if ref in mapping])
                if r.get('series'):
                    r['series']=mapping.setdefault('series_'+r['series'],uuid4().hex)
                if r['kind']=='experiment':
                    signal(r,session)
                self.put(db,r)
            for event in project.get('library_events',[]):
                db.execute('INSERT INTO events VALUES(?,?,?,?)',(event['at'],mapping.get(event['item'],''),
                           folders.get(event['project'],''),event['message']))
            target='' if 'library_projects' in project else next(iter(folders.values()),'')
            db.execute('INSERT INTO events VALUES(?,?,?,?)',(now(),'',target,f'导入成果 {len(records)} 份'))
            return dict(count=len(records),project=target)

    def handle(self,session,op,p,client=None):
        if op=='catalog':
            from src import knowledge_studies
            return dict(atlas=atlas.catalog(),topics=knowledge_studies.run({'action':'catalog'})['topics'],
                        kinds=KINDS,levels=LEVELS,semantic=bool(os.getenv("RS_AGENT_EMBEDDING_DIR")))
        if op=='studies':
            from src import knowledge_studies
            return knowledge_studies.run(p)
        with closing(self.connect(session)) as db, db:
            folders={r[0]:json.loads(r[1]) for r in db.execute('SELECT id,body FROM projects')}
            project=folders.get(p.get('project'),{})
            key=p.get('id')
            if op in ('sync','rebuild'):
                self.sync(db,session,op=='rebuild')
                return dict(projects=list(folders.values()),items=listing(db),
                            events=[dict(row) for row in db.execute('SELECT * FROM events ORDER BY at DESC LIMIT 500')])
            if op=='folder':
                parent=p.get('parent','')
                title=p.get('title','').strip()
                if not title or (parent and parent not in folders) or (key and key not in folders):
                    raise ValueError('请填写标题并选择有效课题。')
                ancestor=parent
                while ancestor:
                    if ancestor==key:
                        raise ValueError('请选择当前课题以外的上级目录。')
                    ancestor=folders[ancestor]['parent']
                key=key or uuid4().hex
                row=dict(id=key,title=title,goal=p.get('goal',''),parent=parent)
                db.execute('INSERT OR REPLACE INTO projects VALUES (?,?)',(key,encode(row)))
                db.execute('INSERT INTO events VALUES(?,?,?,?)',(now(),'',key,'设置课题 '+title))
                return row
            if op=='save':
                return self.save(db,p['record'])
            if op=='remove':
                if not db.execute("SELECT id FROM items WHERE id=? AND stamp=''",(key,)).fetchone():
                    raise ValueError('自动收录的记录由原实验管理。')
                self.remove(db,key)
                return {'removed':True}
            if op=='get':
                r=self.get(db,key)
                r.pop('file_b64',None)
                if r['kind']=='experiment':
                    r['details'].pop('arrays',None)
                    r['details'].pop('manifest',None)
                return r
            if op=='open_signal':
                r=self.get(db,key)
                if r['kind']!='experiment':
                    raise ValueError('请选择随机信号快照。')
                return {'id':r.get('original') or self.store.save(signal(r,session),r['title'])}
            if op=='material':
                from src.knowledge_documents import extract
                return self.save(db,dict(extract(p['file'],p['data'],p.get('ocr')),project=p.get('project','')))
            if op=='original':
                r=self.get(db,key)
                if r['kind']!='material':
                    raise ValueError('请选择资料。')
                return base64.b64decode(r['file_b64']), 'application/pdf' if r['details']['filename'].lower().endswith('.pdf') else 'application/octet-stream'
            if op in ('search','ask','digest'):
                from src.knowledge_query import search,answer
                results=search(db,p,self.get)
                if op=='search':
                    return results
                response=answer(db,p,results,project,self.get,client,digest=op=='digest')
                if op=='ask' and project:
                    self.save(db,dict(kind='journal',title=p['query'][:90],summary=response['text'],
                                      refs=[r['id'] for r in response['refs']],project=project['id'],source='研究问答'))
                return response
            if op in ('analyze','export'):
                from src import knowledge_evidence as ev
                ids=p.get('ids',[])
                opts=p.get('settings',{})
                if op=='analyze':
                    return ev.analyze([self.get(db,i) for i in ids],opts)
                whole=bool(p.get('whole'))
                records=self.pack(db,session,ids,whole)
                if whole:
                    project=dict(title='知识库备份',library_projects=list(folders.values()),
                                 library_events=[dict(row) for row in db.execute('SELECT * FROM events')])
                return ev.export(records,project,opts,p.get('format','zip'))
        raise ValueError('请选择知识库操作。')


def signal(record,session):
    d=record['details']
    state=restore(encode(d['manifest']),base64.b64decode(d['arrays'],validate=True))
    from src.dialogue_agent import ConversationState
    return ConversationState(session,bundle=state.bundle,processed=state.processed,
                             summary=state.summary,preprocess_results=state.preprocess_results)


def listing(db):
    return sorted((json.loads(r[0]) for r in db.execute('SELECT summary FROM items')),
                  key=lambda h:h['created'], reverse=True)
