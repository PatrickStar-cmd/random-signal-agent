"""Owned background simulations, cooperative debugger and durable sweep receipts."""
from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import json
import threading
import time
import uuid
import numpy as np
from src import communication_runtime as runtime, communication_studio as studio

DURABLE={'sweep','sweep2d','batch','target-search','workbench-task','workbench-study'}


class Job:
    def __init__(self,session,kind,payload):
        self.id=uuid.uuid4().hex;self.session=session;self.kind=kind;self.payload=copy.deepcopy(payload)
        self.cancel=threading.Event();self.condition=threading.Condition();self.status='queued';self.revision=0
        self.progress={};self.result=None;self.error=None;self.ctx=None;self.mode='step' if kind in ('debug','workbench-debug') else 'run';self.permits=0
        self.created=time.monotonic();self.accessed=self.created;self.contexts=[];self.trace=[];self.debug_total=None
        self.breakpoints=payload.get('breakpoints',[])
        if kind in ('debug','workbench-debug') and payload.get('debug_mode')=='continue': self.mode='run'
    def update(self,**changes):
        with self.condition:
            for k,v in changes.items(): setattr(self,k,copy.deepcopy(v))
            self.revision+=1;self.condition.notify_all()
    def gate(self,observation=None):
        from src import communications as c
        if observation is not None:
            if self.kind=='workbench-debug': self.trace.append(copy.deepcopy(observation))
            self.update(progress={'observation':observation,
                'completed':len(self.trace) if self.kind=='workbench-debug' else len(self.ctx.observations),
                'total':self.debug_total if self.kind=='workbench-debug' else len(self.ctx.compiled['program']['blocks'])})
        with self.condition:
            hit=next((rule for rule in self.breakpoints if observation and runtime.breakpoint_match(rule,observation)),None)
            if hit:
                self.mode='step';self.permits=0
                self.progress['breakpoint']={'rule':hit,'block_id':observation['id'],
                    'actual':observation.get(hit.get('metric','rms')),'label':observation['label']}
            if self.mode=='run' or observation and observation['kind']=='sink' and not hit: return
            self.status='paused';self.revision+=1;self.condition.notify_all()
            deadline=time.monotonic()+c.CONFIG['max_debug_idle_seconds']
            while self.mode=='step' and self.permits==0 and not self.cancel.is_set():
                remaining=deadline-time.monotonic()
                if remaining<=0: self.cancel.set();break
                self.condition.wait(min(1,remaining))
            if self.cancel.is_set(): raise runtime.Cancelled('调试已取消或等待超时。')
            if self.mode=='step': self.permits-=1
            self.status='running'
    def public(self,include_result=True):
        with self.condition:
            self.accessed=time.monotonic()
            return {'id':self.id,'kind':self.kind,'status':self.status,'revision':self.revision,'progress':copy.deepcopy(self.progress),
                'result':copy.deepcopy(self.result) if include_result else None,'error':self.error,
                'observations':copy.deepcopy(self.trace if self.kind=='workbench-debug' else self.ctx.observations if self.ctx else [])}


class Jobs:
    def __init__(self,root,slots):
        from pathlib import Path
        from src import communications as c
        self.root=Path(root)/'communication-jobs';self.slots=slots;self.lock=threading.RLock();self.jobs={};self.graph_caches={}
        self.executor=ThreadPoolExecutor(max_workers=c.CONFIG['max_studio_jobs'],thread_name_prefix='communication')
    def receipt(self,session,key,study=False):
        import re
        if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{32}',key): raise ValueError('任务标识无效。')
        if not isinstance(session,str) or not 1<=len(session)<=256: raise ValueError('会话标识无效。')
        directory=self.root/hashlib.sha256(session.encode()).hexdigest()
        archive=directory/'studies'/(key+'.json')
        return archive if study or archive.exists() else directory/(key+'.json')
    def get(self,session,key):
        with self.lock:
            job=self.jobs.get(key)
            if job is None or job.session!=session: raise KeyError('任务不存在或不属于当前会话。')
            return job
    def status(self,session,key):
        try: return self.get(session,key).public()
        except KeyError:
            p=self.receipt(session,key)
            if not p.exists(): raise
            value=json.loads(p.read_text(encoding='utf-8'))
            return {'id':key,'kind':value.get('kind','sweep'),'status':'completed' if value['checkpoint'].get('complete') else 'interrupted','revision':0,'progress':value['checkpoint'],'result':value['checkpoint'],'error':None,'observations':[]}
    def _write_receipt(self,p,receipt):
        temporary=p.with_suffix('.tmp')
        temporary.write_text(json.dumps(receipt,ensure_ascii=False,allow_nan=False),encoding='utf-8')
        with self.lock: temporary.replace(p)
    def _read_receipt(self,p):
        with self.lock: text=p.read_text(encoding='utf-8')
        return json.loads(text)
    def persist(self,job,value):
        study=job.kind=='workbench-study'
        p=self.receipt(job.session,job.id,study);p.parent.mkdir(parents=True,exist_ok=True)
        payload={k:v for k,v in job.payload.items() if k!='resume'}
        self._write_receipt(p,dict(kind=job.kind,payload=payload,checkpoint=value))
        # The lab notebook is independent of transient sweep receipt retention.
        if study: return
        for old in sorted(p.parent.glob('*.json'),key=lambda q:q.stat().st_mtime,reverse=True)[30:]: old.unlink()
    def study_history(self,session,key=None):
        from src.communication_study import MODES, METHODS
        if key is not None:
            path=self.receipt(session,key,True)
            if not path.exists(): raise KeyError('当前会话中找不到实验记录。')
            record=self._read_receipt(path)
            payload=record['payload']
            return dict(id=key,source=payload.get('source',payload['document']),
                        favorites=payload.get('favorites',[]),imported=payload.get('imported',False),
                        settings=payload['settings'],result=record['checkpoint'])
        directory=self.receipt(session,'0'*32,True).parent
        items=[]
        for path in sorted(directory.glob('*.json'),key=lambda f:f.stat().st_mtime,reverse=True):
            record=self._read_receipt(path)
            payload,checkpoint=record['payload'],record['checkpoint']
            cfg=payload['settings']
            mode=cfg['mode']
            items.append(dict(id=path.stem,mode=mode,time=path.stat().st_mtime,
                              title=METHODS[cfg['method']] if mode=='optimize' else MODES[mode],
                              name=payload.get('source',payload['document']).get('name',''),
                              favorites=payload.get('favorites',[]),
                              completed=checkpoint.get('completed',0),total=checkpoint.get('total'),
                              complete=checkpoint['complete']))
        return {'items':items}
    @staticmethod
    def _favorites(result,indices):
        if not indices: return []
        if (not isinstance(indices,list) or result['settings']['mode']!='optimize' or
                any(type(n) is not int or not 0<=n<len(result['rows']) for n in indices)):
            raise ValueError('请选择已完成优化中的候选方案。')
        return list(dict.fromkeys(indices))
    def study_favorites(self,session,key,indices):
        path=self.receipt(session,key,True)
        with self.lock:
            if not path.exists(): raise KeyError('当前会话中找不到实验记录。')
            record=self._read_receipt(path)
            if not record['checkpoint']['complete']: raise ValueError('请等待优化完成。')
            favorites=self._favorites(record['checkpoint'],indices)
            record['payload']['favorites']=favorites
            self._write_receipt(path,record)
        return {'favorites':favorites}
    def study_import(self,session,bundle):
        from src import communication_study as study, communication_workbench_v0412 as wb
        if (not isinstance(bundle,dict) or not isinstance(bundle.get('source'),dict) or
                not isinstance(bundle.get('result'),dict) or not isinstance(bundle['result'].get('settings'),dict)):
            raise ValueError('请导入从实验或优化页导出的 JSON。')
        source,record=bundle['source'],bundle['result']
        spec=study.plan(source,settings=record['settings'])
        count=record.get('completed')
        if type(count) is not int or not 0<=count<=spec['estimated_runs']:
            raise ValueError('实验测量次数超出计划。')
        # External samples are checked against the engine. v0.6.0 has aggregate rows only.
        with self.slots:
            result=study.run(spec['document'],spec['settings'],resume=record if 'samples' in record else None,
                             restore_count=count)
        if result['completed']!=count or result['complete']!=record.get('complete'):
            raise ValueError('测量记录与实验进度不匹配。')
        payload=dict(source=source,document=spec['document'],token=wb.build_document(spec['document'])['token'],
                     settings=spec['settings'],imported=True,favorites=self._favorites(result,bundle.get('favorites')))
        job=Job(session,'workbench-study',payload)
        self.persist(job,result)
        return self.study_history(session,job.id)
    def start(self,session,kind,payload,*,checkpoint=None):
        from src import communications as c
        if kind not in ('debug','run','sweep','continuous','branches','experiments','rf-task','sweep2d','protocol','amc','classroom','classroom-stage','batch','batch-replay','target-search','pareto','scenario','classroom-recheck','branch-merge','protocol-compare','graph','workbench-run','workbench-debug','workbench-task','workbench-study'): raise ValueError('未知通信任务类型。')
        if not isinstance(payload,dict): raise ValueError('任务参数无效。')
        if kind=='workbench-study':
            from src import communication_study as study
            if 'verify_id' in payload:
                record=self.study_history(session,payload['verify_id'])
                cfg,checkpoint=record['settings'],record['result']
                index=payload.get('candidate')
                if (cfg['mode']!='optimize' or not checkpoint['complete'] or type(index) is not int or
                        not 0<=index<len(checkpoint['rows'])):
                    raise ValueError('请选择已完成优化中的一个候选方案。')
                # Keep training data, discard the old held-out trials and verify only the new choice.
                checkpoint=dict(settings=cfg,selection=index,complete=False,rows=checkpoint['rows'],
                                samples=checkpoint['samples'][:-cfg['trials']],total=checkpoint['total'],
                                completed=checkpoint['completed']-cfg['trials'])
                from src import communication_workbench_v0412 as wb
                built=wb.build_document(record['source'])
                payload=dict(document=built['document'],source=record['source'],settings=cfg,token=built['token'],
                             favorites=record['favorites'])
            else:
                spec=study.plan(payload.get('document'),settings=payload.get('settings'))
                if not isinstance(payload.get('source',payload.get('document')),dict):
                    raise ValueError('实验需要保存来源工程。')
                payload=dict(payload,settings=spec['settings'])
                if checkpoint is None:
                    payload.pop('favorites',None)
                    payload.pop('imported',None)
            payload['resume']=checkpoint
        if kind.startswith('workbench-'):
            from src import communication_workbench_v0412 as workbench
            built=workbench.build_document(payload.get('document'))
            if payload.get('token')!=built['token']: raise ValueError('工程已更新，请重新 Build。')
            if kind=='workbench-debug':
                runtime.validate_breakpoints(payload.get('breakpoints',[]), {'plan':built['nodes']})
        elif kind=='graph':
            from src import communication_graph_v0411 as graph
            built=graph.build(payload.get('graph'))
            if payload.get('token')!=built['token']: raise ValueError('可视工程已更新，请重新 Build。')
        elif kind not in ('branches','experiments','batch','classroom-recheck','branch-merge'):
            built=c.build(payload.get('program'))
            if payload.get('token')!=built['token']: raise ValueError('配置已改变，请重新 Build。')
        elif kind in ('branches','branch-merge'): studio.shared_prefix(payload.get('programs',[]))
        elif kind=='classroom-recheck':
            from src.communication_experiment_v0410 import classroom_import
            classroom_import(payload.get('submissions'))
        elif kind=='batch':
            programs=payload.get('programs',[])
            if not isinstance(programs,list) or not 1<=len(programs)<=12: raise ValueError('批量实验需要 1–12 个工程。')
            for program in programs: c.build(program)
        else:
            programs=payload.get('programs',[])
            if not isinstance(programs,list) or not 2<=len(programs)<=4: raise ValueError('自动对照需要 2–4 个方案。')
            for program in programs: c.build(program)
        if kind=='rf-task':
            from src.communication_v045 import task_programs
            task_programs(payload.get('task_id'),built['program'])
        if kind=='continuous': c.numeric(payload.get('frames',10),'多帧数量',1,c.CONFIG['max_continuous_frames'],True)
        if kind=='debug': runtime.validate_breakpoints(payload.get('breakpoints',[]),built)
        if kind=='sweep':
            from src.communication_sweep import parameter
            parameter(built['program'],payload.get('settings'))
        with self.lock:
            active=[j for j in self.jobs.values() if j.status in ('queued','running','paused')]
            if kind in ('graph','workbench-run','workbench-debug') and any(j.kind in ('graph','workbench-run','workbench-debug') and j.session==session for j in active): raise ValueError('请等待当前工程运行完成。')
            if len(active)>=c.CONFIG['max_studio_jobs']: raise ValueError('通信任务队列已满，请完成或取消已有任务。')
            # Retain bounded completed observations for paging.
            completed=sorted((j for j in self.jobs.values() if j not in active),key=lambda j:j.accessed,reverse=True)
            for j in completed[12:]: self.jobs.pop(j.id,None)
            job=Job(session,kind,payload);self.jobs[job.id]=job
            if kind=='workbench-debug': job.debug_total=len(built['nodes'])
            if kind in DURABLE:
                self.persist(job,checkpoint or {'complete':False,'not_started':True})
            self.executor.submit(self.execute,job)
        return job.public(False)
    def control(self,session,key,action):
        if action in ('resume-sweep','resume'):
            with self.lock:
                original=self.jobs.get(key)
                if original and original.status in ('queued','running','paused'): raise ValueError('请先停止正在运行的扫描。')
            p=self.receipt(session,key)
            if not p.exists(): raise KeyError('没有可续跑的扫描检查点。')
            value=json.loads(p.read_text(encoding='utf-8'));payload=value['payload'];payload['resume']=None if value['checkpoint'].get('not_started') else value['checkpoint']
            return self.start(session,value.get('kind','sweep'),payload,checkpoint=payload['resume'])
        job=self.get(session,key)
        with job.condition:
            if action=='cancel': job.cancel.set()
            elif action=='step': job.mode='step';job.permits+=1
            elif action=='continue': job.mode='run'
            elif action=='pause': job.mode='step';job.permits=0
            else: raise ValueError('未知任务控制操作。')
            job.condition.notify_all()
        return job.public(False)
    def window(self,session,key,block,offset,count,branch=None):
        from src import communications as c
        job=self.get(session,key)
        requested=block
        if isinstance(block,str) and '/' in block:
            scope,local=block.split('/',1)
            candidates=[v for v in job.contexts if getattr(v,'scope',None)==scope and local in v.values]
            if not candidates and scope=='shared': candidates=[v for v in job.contexts if local in v.values]
            if job.ctx and getattr(job.ctx,'scope',None)==scope and local in job.ctx.values: branch=None
            elif candidates: branch=job.contexts.index(candidates[-1])
            else:
                raise KeyError('该分支积木执行后即可观察。')
            block=local
        elif block=='merge':
            candidates=[v for v in job.contexts if 'merge-output' in v.values]
            if job.ctx and 'merge-output' in job.ctx.values: branch=None
            elif candidates: branch=job.contexts.index(candidates[-1])
            else: raise KeyError('汇合执行后即可观察。')
            block='merge-output'
        ctx=job.ctx if branch is None else job.contexts[c.numeric(branch,'分支序号',0,max(0,len(job.contexts)-1),True)] if job.contexts else None
        if not ctx or block not in ctx.values: raise KeyError('该积木尚未执行或数据已过期。')
        data=ctx.values[block];offset=c.numeric(offset,'窗口起点',0,max(0,len(data)-1),True);count=c.numeric(count,'窗口长度',1,1024,True)
        values=data[offset:offset+count].astype(complex);base=next(v for v in ctx.observations if v['id']==block)
        return {**base,'id':requested,'local_id':block,'offset':offset,'i':values.real.tolist(),'q':values.imag.tolist(),'plot_count':len(values)}
    def execute(self,job):
        from src import communications as c
        acquired=False
        try:
            while not job.cancel.is_set():
                if self.slots.acquire(timeout=.1): acquired=True;break
            if not acquired: raise runtime.Cancelled('任务已取消。')
            job.update(status='running')
            p=job.payload
            durable=job.kind in DURABLE
            def progress(value):
                if durable and not (job.kind=='workbench-study' and value['complete']):
                    self.persist(job,value)
                if job.kind=='workbench-study':
                    value={k:value[k] for k in ('title','completed','total','complete','phase','rows')}
                job.update(progress=value)
            if job.kind.startswith('workbench-'):
                from src import communication_workbench_v0412 as workbench
                if job.kind=='workbench-study':
                    from src import communication_study
                    result=communication_study.run(p['document'],p['settings'],progress,job.cancel,p.get('resume'))
                elif job.kind=='workbench-task':
                    result=workbench.run_task(p['document'],p.get('settings',{}),progress,job.cancel,p.get('resume'))
                else:
                    with self.lock: cache=self.graph_caches.setdefault(job.session,{})
                    result=workbench.run_document(p['document'],cache=cache,partial=p.get('partial',False),progress=None if job.kind=='workbench-debug' else progress,cancel=job.cancel,contexts=job.contexts,gate=job.gate if job.kind=='workbench-debug' else None,on_context=lambda ctx:setattr(job,'ctx',ctx))
                    result['result'].setdefault('experience',{})['job_id']=job.id
                    for obs in result.get('observations',[]): obs['job_id']=job.id
                    if result.get('graph_result'):
                        for index,entry in enumerate(result['graph_result']['branches']): entry['result']['experience'].update(job_id=job.id,branch=index)
                        result['graph_result']['merged_result']['experience']['job_id']=job.id
                    with self.lock:
                        while len(self.graph_caches)>4: self.graph_caches.pop(next(iter(self.graph_caches)))
            elif job.kind=='sweep':
                from src.communication_sweep import sweep
                result=sweep(p['program'],p['token'],p['settings'],progress,job.cancel,p.get('resume'))
            elif job.kind=='sweep2d':
                from src.communication_learning import sweep2d
                result=sweep2d(p['program'],p['token'],p['settings'],progress,job.cancel,p.get('resume'))
            elif job.kind in ('protocol','amc','protocol-compare'):
                from src import communication_protocols
                operation=communication_protocols.protocol if job.kind=='protocol' else communication_protocols.compare_ir_chase if job.kind=='protocol-compare' else communication_protocols.amc
                result=operation(c.build(p['program'])['program'],p.get('settings',{}),lambda v:job.update(progress=v),job.cancel)
            elif job.kind in ('classroom','classroom-stage','batch','target-search'):
                from src import communication_experiments as experiments
                if job.kind=='classroom': result=experiments.classroom(p['task'],p['program'],p.get('settings',{}),progress,job.cancel)
                elif job.kind=='classroom-stage': result=experiments.classroom_stage(p['submission'],p['program'],p['stage'],progress,job.cancel)
                elif job.kind=='batch': result=experiments.batch(p['programs'],p.get('settings',{}),progress,job.cancel,p.get('resume'))
                else: result=experiments.target_search(p['program'],p.get('settings',{}),progress,job.cancel,p.get('resume'))
            elif job.kind=='batch-replay' and p.get('mode')=='protocol':
                from src.communication_protocols import protocol
                result=protocol(p['program'],p.get('protocol',{}),progress,job.cancel)
            elif job.kind in ('pareto','scenario','classroom-recheck'):
                from src import communication_experiment_v0410 as advanced_experiments
                if job.kind=='pareto': result=advanced_experiments.optimize(p['program'],p.get('settings',{}),progress,job.cancel)
                elif job.kind=='scenario':
                    result=advanced_experiments.scenario(p['program'],p.get('settings',{}),progress,job.cancel,lambda observer:setattr(job,'ctx',observer))
                    if result.get('last_result'): result['last_result']['experience']['job_id']=job.id
                else: result=advanced_experiments.recheck(p['submissions'],p.get('settings',{}),progress,job.cancel)
            elif job.kind=='graph':
                from src.communication_graph_v0411 import run as run_graph
                with self.lock:
                    cache=self.graph_caches.setdefault(job.session,{})
                result=run_graph(p['graph'],p['token'],cache,p.get('partial',False),progress,job.cancel,job.contexts)
                job.ctx=job.contexts[-1];result['merged_result']['experience']['job_id']=job.id
                for index,branch in enumerate(result['branches']): branch['result']['experience'].update(job_id=job.id,branch=index)
                with self.lock:
                    # One frozen experiment per session, at most four sessions.
                    while len(self.graph_caches)>4: self.graph_caches.pop(next(iter(self.graph_caches)))
            elif job.kind=='branch-merge':
                from src.communication_flow_v0410 import merge_branches
                result=merge_branches(p['programs'],p.get('settings'),progress,job.cancel,job.contexts)
                job.ctx=job.contexts[-1];result['merged_result']['experience']['job_id']=job.id
            elif job.kind=='branches': result=studio.compare_branches(p['programs'],p.get('names'),job.cancel,lambda v:job.update(progress=v),job.contexts)
            elif job.kind=='experiments':
                from src.communication_sweep import sweep
                curves=[]
                for index,program in enumerate(p['programs']):
                    if job.cancel.is_set():break
                    built=c.build(program)
                    curve=sweep(program,built['token'],p['settings'],lambda v:job.update(progress={'index':index,'curve':v,'curves':curves}),job.cancel)
                    curve['name']=p.get('names',[])[index] if p.get('names') else f'方案 {index+1}';curves.append(curve)
                result={'curves':curves,'complete':len(curves)==len(p['programs']) and all(v['complete'] for v in curves)}
            elif job.kind=='rf-task':
                from src.communication_v045 import task_programs
                task,variants=task_programs(p.get('task_id'),p['program']);rows=[]
                built=c.build(p['program']);ctx=runtime.Observer(built,points=c.CONFIG['plot_points'],cancel=job.cancel,retain=True)
                job.ctx=ctx
                with runtime.execution(ctx): baseline=c.run(built['program'],built['token'])
                baseline['experience']={'observations':ctx.observations,'contract':1,'job_id':job.id}
                for variant in variants:
                    if job.cancel.is_set(): break
                    built=c.build(variant['program']);ctx=runtime.Observer(built,cancel=job.cancel)
                    with runtime.execution(ctx): value=c.run(built['program'],built['token'])
                    rows.append({'name':variant['name'],'program':built['program'],'result':value})
                    job.update(progress={'completed':len(rows),'total':len(variants)})
                result={'task':task,'baseline':baseline,'variants':rows,'complete':len(rows)==len(variants),'seed_policy':'各方案使用相同源种子与噪声种子；按各方案发送采样 SNR / EsN0 比较'}
            elif job.kind=='continuous': result=self.continuous(job)
            else:
                from src import communications as c
                compiled=c.build(p['program']);ctx=runtime.Observer(compiled,points=c.CONFIG['plot_points'],cancel=job.cancel,retain=True,gate=job.gate if job.kind=='debug' else None)
                job.ctx=ctx
                if job.kind=='debug': job.gate()
                with runtime.execution(ctx): result=c.run(compiled['program'],compiled['token'])
                result['experience']={'observations':ctx.observations,'contract':1,'job_id':job.id}
            if p.get('source_scope'): result['source_scope']=p['source_scope']
            if durable: self.persist(job,result)
            cancelled=job.cancel.is_set() and not (job.kind=='workbench-study' and result['complete'])
            job.update(result=result,status='cancelled' if cancelled else 'completed')
        except runtime.Cancelled as exc:
            saved=self.study_history(job.session,job.id)['result'] if job.kind=='workbench-study' else None
            job.update(status='cancelled',result=saved,error=str(exc))
        except Exception as exc: job.update(status='failed',error=str(exc))
        finally:
            if acquired: self.slots.release()
    def continuous(self,job):
        from src import communications as c
        p=job.payload;states={};rows=[];bits=errors=symbols=symbol_errors=failed=0;last=None
        for index in range(p.get('frames',10)):
            if job.cancel.is_set(): break
            candidate=copy.deepcopy(p['program']);candidate['seed']=(candidate.get('seed',42)+index)%4294967295;built=c.build(candidate)
            ctx=runtime.Observer(built,points=c.CONFIG['plot_points'],cancel=job.cancel,states=states,retain=True);ctx.frame=index
            job.ctx=ctx
            try:
                with runtime.execution(ctx): last=c.run(built['program'],built['token'])
            except runtime.Cancelled:
                break
            m=last['metrics'];bits+=m.get('bit_count',0);errors+=m.get('bit_errors',0);symbols+=m.get('symbol_count',0);symbol_errors+=m.get('symbol_errors',0);failed+=m.get('frame_errors',int(m.get('bit_errors',0)>0))
            rows.append({'frame':index+1,'ber':m.get('ber'),'rmse':m.get('rmse'),'evm_percent':m.get('evm_percent'),'state_count':len(states),'papr_db':m.get('papr_db'),'net_bit_rate':m.get('net_bit_rate'),
                'carrier':last.get('advanced',{}).get('recovery',{}).get('carrier'),'equalizer':last.get('advanced',{}).get('recovery',{}).get('equalizer')})
            last['experience']={'observations':ctx.observations,'frame':index,'contract':1,'job_id':job.id}
            job.update(progress={'completed':index+1,'total':p.get('frames',10),'frames':rows,'ber':errors/max(1,bits),'fer':failed/(index+1),'state_count':len(states)})
        return {'last':last,'frames':rows,'state_count':len(states),'bit_count':bits,'bit_errors':errors,'ber':errors/max(1,bits),'ser':symbol_errors/max(1,symbols),'fer':failed/max(1,len(rows)),'complete':len(rows)==p.get('frames',10)}
    def close(self):
        with self.lock:
            for job in self.jobs.values():
                job.cancel.set()
                with job.condition: job.condition.notify_all()
        self.executor.shutdown(wait=True,cancel_futures=True)
