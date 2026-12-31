"""FastAPI workbench. Run one process: session locks are process-local."""
from __future__ import annotations
import argparse
import copy
import base64
import hashlib
import json
import math
import os
import secrets
import threading
from contextlib import asynccontextmanager
from pathlib import Path
import numpy as np
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from src.dialogue_agent import RandomSignalDialogueAgent, ConversationState
from src.signal_processing import SignalConfig, generate_random_signal
from src.preprocessing import PREPROCESS_METHODS
from src.tasks import TaskEngine, TaskConflict, TaskBusy, emit_progress
from src.limits import LIMITS
from src.data_import import inspect_data
from src import diagnostics
from src import pdf_report
from src import report_history
from src import communications
from src import communication_studio
from src.communication_jobs import Jobs as CommunicationJobs
from src.model_settings import ModelSettings, CONFIG as MODEL_CONFIG
from src.llm_client import LLMClientError
from src.experiment_compare import compare_experiments, comparison_html, comparison_svg
from src.workbench import ExperimentStore, VERSION, MAX_SAMPLES, csv_data, snapshot, report_html, export_archive, import_archive

ROOT = Path(__file__).resolve().parent
STATIC_DIR, UPLOAD_DIR, OUTPUT_DIR = ROOT / "web", ROOT / "uploads", ROOT / "outputs"
DATA_DIR = Path(os.environ.get("RS_AGENT_DATA_DIR", ROOT / "data"))
MAX_BODY = LIMITS["request_bytes"]


def truthy(value):
    return str(value or "").lower() in {"1", "true", "yes", "on"}


def sample_rate(value):
    try:
        rate = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("sample_rate must be finite and positive") from exc
    if not math.isfinite(rate) or not 0 < rate <= 192000:
        raise ValueError("sample_rate must be between 0 and 192000 Hz")
    return rate


def session_key(value):
    value = value or "default"
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        raise ValueError("session_id must contain 1–256 characters")
    return value


def experiment_name(value):
    if not isinstance(value, str) or not value.strip() or value.strip() == "Autosave" or len(value.strip()) > 120:
        raise ValueError("Experiment name must contain 1–120 characters and cannot be Autosave")
    return value.strip()


class BodyLimit:
    """Bound actual bytes before parsing, including chunked bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT"):
            return await self.app(scope, receive, send)
        try:
            length = int(dict(scope["headers"]).get(b"content-length", b"0"))
            if length < 0:
                raise ValueError()
        except ValueError:
            return await JSONResponse({"error": "Invalid Content-Length"}, 400)(scope, receive, send)
        limit = LIMITS["experiment_package_bytes"] if scope["path"] in ("/api/experiments/import","/api/knowledge/import","/api/capstone/import","/api/capstone/save","/api/capstone/export","/api/capstone/check","/api/capstone/classroom") else MAX_BODY
        if length > limit:
            return await JSONResponse({"error": f"Request exceeds {limit} byte limit"}, 413)(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            if size > limit:
                return await JSONResponse({"error": f"Request exceeds {limit} byte limit"}, 413)(scope, receive, send)
            if not message.get("more_body"):
                break
        consumed = False
        async def bounded_receive():
            nonlocal consumed
            if not consumed:
                consumed = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()
        await self.app(scope, bounded_receive, send)


def create_app(agent=None, data_dir=None, static_dir=None, upload_dir=None, output_dir=None):
    agent = agent or RandomSignalDialogueAgent()
    store = ExperimentStore(Path(data_dir or DATA_DIR))
    engine = TaskEngine(agent, store)
    model_settings = ModelSettings(store.root, agent.llm)
    agent.model_settings = model_settings
    static, uploads, outputs = Path(static_dir or STATIC_DIR), Path(upload_dir or UPLOAD_DIR), Path(output_dir or OUTPUT_DIR)

    @asynccontextmanager
    async def lifespan(app):
        yield
        await run_in_threadpool(communication_jobs.close)
        await run_in_threadpool(engine.close)

    app = FastAPI(title="Random Signal Agent", version=VERSION, lifespan=lifespan)
    app.add_middleware(BodyLimit)
    app.state.agent, app.state.store, app.state.engine = agent, store, engine
    communication_slots = threading.BoundedSemaphore(communications.CONFIG['concurrent_runs'])
    from src.communication_notebook import Notebook
    communication_notebook=Notebook(store.root)
    communication_projects=communication_studio.ProjectStore(store.root)
    communication_jobs=CommunicationJobs(store.root,communication_slots)
    app.state.communication_jobs=communication_jobs
    from src.knowledge import Library
    library=Library(store,communication_projects,communication_notebook,communication_jobs)

    @app.exception_handler(ValueError)
    async def bad_request(request, exc):
        status = 409 if isinstance(exc, TaskConflict) else 429 if isinstance(exc, TaskBusy) else 400
        return JSONResponse({"error": str(exc)}, status_code=status)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=404)

    @app.middleware("http")
    async def response_headers(request, call_next):
        result = await call_next(request)
        result.headers["Cache-Control"] = "no-store"
        result.headers["X-Content-Type-Options"] = "nosniff"
        return result

    async def body(request):
        try:
            value = json.loads(await request.body())
        except (ValueError, UnicodeError) as exc:
            raise ValueError("Invalid JSON request") from exc
        if not isinstance(value, dict):
            raise ValueError("JSON body must be an object")
        return value

    def result_response(result):
        return JSONResponse(result, status_code=400 if "error" in result else 200)

    def locked(session, operation):
        with engine.session_lock(session):
            engine.load_session(session)
            return operation()

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": VERSION, "llm": agent.llm.status(),
                "limits": {"body_bytes": MAX_BODY, "samples": MAX_SAMPLES, **LIMITS}}

    @app.get("/api/tasks")
    def tasks(session_id: str):
        return {"tasks": engine.list(session_key(session_id))}

    @app.get('/api/communications/catalog')
    def communication_catalog():
        from src import communication_learning
        return {**communications.catalog(), 'learning': communication_learning.catalog()}

    @app.post('/api/capstone/{operation}')
    async def capstone_action(operation: str, request: Request):
        from src.capstone import handle
        if operation=='import':
            async with request.form(max_files=1,max_fields=1) as form:
                session=session_key(form.get('session_id'))
                if not getattr(form.get('file'),'filename',None):
                    raise ValueError('请选择综合设计项目 ZIP。')
                payload=dict(data=await form['file'].read())
        else:
            payload=await body(request)
            session=session_key(payload.get('session_id'))
        result=await run_in_threadpool(handle,library,session,operation,payload)
        if operation=='export':
            data,mime=result
            return Response(data,media_type=mime)
        return result

    @app.post('/api/knowledge/{operation}')
    async def knowledge(operation: str, request: Request):
        if operation in ('import','material'):
            async with request.form(max_files=1,max_fields=4,max_part_size=MAX_BODY) as form:
                session=session_key(form.get('session_id'))
                file=form.get('file')
                if not getattr(file,'filename',None):
                    raise ValueError('请选择导入文件。')
                data=await file.read()
                if operation=='import':
                    return await run_in_threadpool(library.import_bundle,session,data)
                payload=dict(data=data,file=file.filename,project=form.get('project',''),ocr=form.get('ocr')=='1')
        else:
            payload=await body(request)
            session=session_key(payload.get('session_id'))
        client=None
        if operation in ('ask','digest') and payload.get('model') is True:
            client=model_settings.client(session)
            if not client.configured:
                raise ValueError('请在模型与设置中连接模型，或使用本地研究助手。')
        try:
            result=await run_in_threadpool(library.handle,session,operation,payload,client)
        except LLMClientError as exc:
            raise ValueError(str(exc)) from exc
        if operation in ('original','export'):
            data,mime=result
            return Response(data,media_type=mime)
        return result

    @app.post('/api/communications/{action}')
    async def communication_action(action: str, request: Request):
        if action in ('copilot','link-diagnose','study-plan','instruments','bit-trace','lab-analysis','lab-notes','lab-report','link-causes',
                      'depth','research','capture','training','identify','ocean'):
            if request.headers.get('content-type','').split(';')[0]!='application/json':
                raise ValueError('实验工具使用 JSON 请求。')
            payload=await body(request)
            session=session_key(payload.get('session_id'))
            document=payload.get('document')
            if action=='identify':
                from src import identification
                return await run_in_threadpool(identification.run,payload)
            if action=='ocean':
                from src import ocean_replay
                return await run_in_threadpool(ocean_replay.run,payload)
            if action=='training':
                from src import communication_training
                return await run_in_threadpool(communication_training.run,payload,store.root)
            if action=='lab-notes':
                return await run_in_threadpool(communication_notebook.handle,session,payload)
            if action=='lab-report':
                data,mime=await run_in_threadpool(communication_notebook.export,session,payload)
                return Response(data,media_type=mime)
            if action=='depth':
                from src import communication_depth
                return await run_in_threadpool(communication_depth.run,payload)
            if action=='research':
                from src import communication_research
                return await run_in_threadpool(communication_research.run,payload)
            if action=='capture':
                from src import communication_capture
                return await run_in_threadpool(communication_capture.run,payload)
            if action=='bit-trace':
                from src import communication_bit_trace
                return await run_in_threadpool(communication_bit_trace.trace,payload)
            if action=='lab-analysis':
                from src import communication_analysis
                return await run_in_threadpool(communication_analysis.analyze,payload)
            if action=='link-causes':
                from src.communication_link_diagnosis import causes
                return await run_in_threadpool(causes,document)
            if action=='instruments':
                from src import communication_instruments as instruments
                return await run_in_threadpool(locked,session,lambda:instruments.measure(
                    payload,agent.get_session(session),communication_jobs,session))
            if action=='link-diagnose':
                from src.communication_link_diagnosis import diagnose
                return await run_in_threadpool(diagnose,document,payload.get('record'))
            if action=='study-plan':
                from src import communication_study
                return await run_in_threadpool(communication_study.plan,document,payload.get('text',''),payload.get('settings'))
            from src import communication_copilot
            from src.llm_client import LLMClientError
            client=model_settings.client(session) if payload.get('model') is True else None
            if client is not None and not client.configured:
                raise ValueError('请在模型与设置中连接模型，或选择本地规划。')
            try:
                return await run_in_threadpool(communication_copilot.plan,document,payload.get('text'),payload.get('selected_id'),client)
            except LLMClientError as exc:
                raise ValueError(str(exc)) from exc
        if action.startswith('board-'):
            from src.communication_board_api import dispatch
            if request.headers.get('content-type', '').split(';')[0] != 'application/json':
                raise ValueError('开发板操作使用 JSON 请求。')
            return await dispatch(action[6:], request, await body(request))
        learning_actions = {'learning-resolve', 'learning-diff', 'learning-check', 'learning-export', 'learning-explain'}
        if action in learning_actions:
            if request.headers.get('content-type', '').split(';')[0] != 'application/json':
                raise ValueError('通信实验请求须使用 JSON。')
            payload = await body(request)
            session_key(payload.get('session_id'))
            from src import communication_learning as learning
            if action == 'learning-resolve':
                return await run_in_threadpool(learning.resolve_program, payload.get('program'), payload.get('variables'), payload.get('bindings'))
            if action == 'learning-diff':
                return await run_in_threadpool(learning.difference, payload.get('before'), payload.get('after'))
            if action == 'learning-check':
                return await run_in_threadpool(learning.check, payload.get('program'), payload.get('result'), payload.get('challenge_id'), payload.get('goals'))
            if action == 'learning-export':
                return await run_in_threadpool(learning.export_python, payload.get('program'), payload.get('variables'), payload.get('bindings'))
            return await run_in_threadpool(learning.explain, payload.get('algorithm'), payload.get('seed', 42), payload.get('snr_db', 2), payload.get('scheme', 'qpsk'))
        extension_actions={'subproject-create','subproject-insert','subproject-update','subproject-validate','classroom-validate','classroom-submission-validate','iq-import','iq-export'}
        if action in extension_actions:
            if request.headers.get('content-type','').split(';')[0]!='application/json': raise ValueError('通信实验请求须使用 JSON。')
            payload=await body(request);session=session_key(payload.get('session_id'))
            from src import communication_subprojects as modules, communication_iq as iq
            if action=='subproject-create': return await run_in_threadpool(modules.create,payload.get('program'),payload.get('block_ids'),payload.get('name'),payload.get('parameters'))
            if action=='subproject-insert': return await run_in_threadpool(modules.insert,payload.get('program'),payload.get('definition'),payload.get('instance_id'),payload.get('parameters'),payload.get('index'))
            if action=='subproject-update': return await run_in_threadpool(modules.update,payload.get('program'),payload.get('definition'),payload.get('instance'),payload.get('parameters'))
            if action=='subproject-validate': return await run_in_threadpool(modules.validate,payload.get('definition'))
            if action=='classroom-validate':
                from src.communication_experiments import validate_assignment
                return await run_in_threadpool(validate_assignment,payload.get('task'))
            if action=='classroom-submission-validate':
                from src.communication_experiments import validate_submission
                return await run_in_threadpool(validate_submission,payload.get('submission'))
            if action=='iq-import': return await run_in_threadpool(iq.import_recording,payload.get('data'),payload.get('metadata'),payload.get('name','录波'),payload.get('datatype','cf32_le'),payload.get('sample_rate',8000),segment=payload.get('segment',0))
            job=communication_jobs.get(session,payload.get('id'));bid=payload.get('block_id')
            if job.ctx is None or bid not in job.ctx.values: raise ValueError('选择本次运行中已记录的复采样观察点。')
            observation=next(o for o in job.ctx.observations if o['id']==bid)
            return await run_in_threadpool(iq.export_recording,job.ctx.values[bid],observation['sample_rate'],job.ctx.compiled['program'],bid,observation['domain'])
        studio_actions={'study-history','study-import','study-favorites','workbench-build','workbench-diagnose','workbench-restore','delivery-courses','delivery-course','delivery-diff','delivery-record','delivery-restore','delivery-export','delivery-import','graph-build','graph-create','graph-export','v0410-inspect','v0410-classroom','describe','receiver','pair','document-check','project-list','project-save','project-load','job-start','job-status','job-control','window','report-preview','report-pdf'}
        if action in studio_actions:
            if request.headers.get('content-type','').split(';')[0]!='application/json': raise ValueError('通信实验请求须使用 JSON。')
            payload=await body(request);session=session_key(payload.get('session_id'))
            if action.startswith('workbench-'):
                from src import communication_workbench_v0412 as workbench
                if action=='workbench-restore': return {'document':await run_in_threadpool(workbench.restore_trial,payload.get('task'),payload.get('index'))}
                operation=workbench.build_document if action=='workbench-build' else workbench.diagnose
                return await run_in_threadpool(operation,payload.get('document'))
            if action.startswith('delivery-'):
                import base64
                from src import communication_delivery_v0412 as delivery
                if action=='delivery-courses': return {'courses':delivery.courses()}
                if action=='delivery-course': return await run_in_threadpool(delivery.course,payload.get('id'))
                if action=='delivery-diff': return await run_in_threadpool(delivery.compare,payload.get('before'),payload.get('after'))
                if action=='delivery-record': return await run_in_threadpool(delivery.record,payload.get('document'),payload.get('name'))
                if action=='delivery-restore': return await run_in_threadpool(delivery.restore_record,payload.get('record'))
                if action=='delivery-import': return await run_in_threadpool(delivery.import_bundle,base64.b64decode(payload.get('data',''),validate=True))
                return await run_in_threadpool(delivery.export_bundle,payload.get('document'))
            if action.startswith('graph-'):
                from src import communication_graph_v0411 as graph
                if action=='graph-create':
                    value=await run_in_threadpool(graph.from_programs,payload['programs'],payload.get('names'),payload.get('domain','llr')) if 'programs' in payload else graph.demo(payload.get('demo','equalizer'))
                    return {'graph':value}
                if action=='graph-export': return {'filename':'可视接线实验.py','code':await run_in_threadpool(graph.python_export,payload.get('graph'))}
                return await run_in_threadpool(graph.build,payload.get('graph'))
            if action=='v0410-inspect':
                from src.communication_experiment_v0410 import inspect_run
                return await run_in_threadpool(inspect_run,payload.get('program'),payload.get('result'))
            if action=='v0410-classroom':
                from src.communication_experiment_v0410 import classroom_import
                return await run_in_threadpool(classroom_import,payload.get('submissions'))
            if action=='describe': return await run_in_threadpool(communication_studio.describe,payload.get('program'))
            if action=='document-check': return {'document':await run_in_threadpool(communication_studio.validate_document,payload.get('document'))}
            if action in ('receiver','pair'):
                operation=communication_studio.complete_receiver if action=='receiver' else communication_studio.pair_parameters
                return {'program':await run_in_threadpool(operation,payload.get('program'))}
            if action=='project-list': return {'projects':await run_in_threadpool(communication_projects.listing,session)}
            if action=='project-load': return await run_in_threadpool(communication_projects.load,session,payload.get('id'),payload.get('version'))
            if action=='project-save': return await run_in_threadpool(communication_projects.save,session,payload.get('document'),payload.get('id'),payload.get('version'))
            if action=='study-history':
                return await run_in_threadpool(communication_jobs.study_history,session,payload.get('id'))
            if action=='study-favorites':
                return await run_in_threadpool(communication_jobs.study_favorites,session,payload.get('id'),payload.get('favorites'))
            if action=='study-import':
                return await run_in_threadpool(communication_jobs.study_import,session,payload.get('bundle'))
            if action=='job-start': return communication_jobs.start(session,payload.get('kind'),payload.get('payload'))
            if action=='job-status': return communication_jobs.status(session,payload.get('id'))
            if action=='job-control': return communication_jobs.control(session,payload.get('id'),payload.get('control'))
            if action=='window': return communication_jobs.window(session,payload.get('id'),payload.get('block_id'),payload.get('offset',0),payload.get('count',256),payload.get('branch'))
            from src import communication_report
            if action=='report-preview':
                facts=await run_in_threadpool(communication_report.facts,payload.get('document'))
                return {k:facts[k] for k in ('summary','sections','app_version','materials','selected_materials','conclusion')}
            pdf=await run_in_threadpool(communication_report.render,payload.get('document'))
            return Response(pdf,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="communication-experiment.pdf"'})
        if action not in ('validate', 'build', 'run', 'sweep'):
            raise ValueError('未知通信实验操作。')
        if request.headers.get('content-type', '').split(';')[0] != 'application/json':
            raise ValueError('通信实验请求须使用 JSON。')
        payload = await body(request)
        if set(payload) - ({'program', 'token', 'settings'} if action == 'sweep' else {'program', 'token'} if action == 'run' else {'program'}):
            raise ValueError('通信实验请求包含未知字段。')
        if action == 'build':
            return await run_in_threadpool(communications.build, payload.get('program'))
        if action == 'validate':
            return {'program': communications.normalize(payload.get('program'), draft=True)}
        def simulate():
            if not communication_slots.acquire(blocking=False):
                raise TaskBusy('通信仿真正在运行，请稍后重试。')
            try:
                if action == 'sweep':
                    from src.communication_sweep import sweep
                    return sweep(payload.get('program'), payload.get('token'), payload.get('settings'))
                return communications.run(payload.get('program'), payload.get('token'))
            finally:
                communication_slots.release()
        return await run_in_threadpool(simulate)

    @app.get('/api/board/firmware/{build_id}')
    def board_firmware(build_id: str, request: Request):
        from src.communication_board_api import local_device_request
        from src.communication_board_device import firmware_path
        if not local_device_request(request):
            return JSONResponse({'error': '请在本机工作台下载已构建固件。'}, 403)
        binary = firmware_path(build_id)
        return FileResponse(binary, media_type='application/octet-stream', filename=binary.name)

    @app.get('/api/model/settings')
    def model_status(session_id: str):
        return {'settings':model_settings.public(session_key(session_id)), 'providers':MODEL_CONFIG['providers']}

    @app.post('/api/model/{action}')
    async def configure_model(action: str, request: Request):
        # JSON and same-origin requests protect browser users from cross-site configuration changes.
        origin=request.headers.get('origin')
        if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
            return JSONResponse({'error':'模型配置仅支持同源请求。'},status_code=403)
        if request.headers.get('content-type','').split(';')[0]!='application/json':raise ValueError('模型配置需要 JSON 请求。')
        payload=await body(request);session=session_key(payload.get('session_id'))
        if action not in ('models','test','save','disable','clear'):raise ValueError('未知的模型配置操作。')
        if set(payload)-{'session_id','configuration'}:raise ValueError('未知的模型配置请求字段。')
        configuration=payload.get('configuration',{})
        def operation():
            try:
                if action=='models':return model_settings.models(session,configuration)
                if action=='test':return model_settings.test(session,configuration)
                if action=='save':return {'settings':model_settings.save(session,configuration)}
                if action=='disable':return {'settings':model_settings.disable(session)}
                return {'settings':model_settings.clear(session)}
            except LLMClientError as exc:raise ValueError(str(exc)) from None
        # Configuration bodies/keys are never put in durable task payloads or experiment snapshots.
        return await run_in_threadpool(lambda: locked(session,operation))

    @app.post("/api/tasks/{key}/cancel")
    async def cancel_task(key: str, request: Request):
        payload = await body(request)
        return await run_in_threadpool(engine.cancel, key, session_key(payload.get('session_id')))

    @app.get("/api/state")
    def state(session_id: str = "default"):
        session = session_key(session_id)
        return locked(session, lambda: {"state": agent.serialize_state(agent.get_session(session))})

    @app.get("/api/tasks/{key}")
    def task_status(key: str, session_id: str):
        return engine.status(key, session_id)

    @app.get("/api/tasks/{key}/events")
    def task_events(key: str, session_id: str):
        engine.status(key, session_id)
        def events():
            for event in engine.stream(key, session_id):
                yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    async def chat_request(request, streaming=False):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        message = payload.get("message")
        if not isinstance(message, str) or not message.strip() or len(message) > 16000:
            raise ValueError("message must contain 1–16000 characters")
        key = engine.submit(session, payload.get("request_id"), {**payload, "operation": "chat"},
                            lambda: agent.chat(session, message, tool_library=payload.get("tool_library"), agent_mode=truthy(payload.get("agent_mode"))))
        if streaming:
            def events():
                for event in engine.stream(key, session):
                    yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
                yield "data: [DONE]\n\n"
            return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Task-ID": key, "X-Accel-Buffering": "no"})
        response = result_response(await run_in_threadpool(engine.wait, key, session))
        response.headers["X-Task-ID"] = key
        return response

    @app.post("/api/chat")
    async def chat(request: Request):
        return await chat_request(request)

    @app.post("/api/chat/stream")
    async def stream(request: Request):
        return await chat_request(request, True)

    async def run_task(payload, operation_name, operation):
        session = session_key(payload.get("session_id"))
        key = engine.submit(session, payload.get("request_id"), {**payload, "operation": operation_name}, operation,
                            cancellable=operation_name in ('experiment','upload','microphone','stop','import-data','diagnose','inject','reveal','verify','adopt','demo'))
        if payload.get("respond_async"):
            return JSONResponse({"task_id": key, "status": "accepted"}, status_code=202)
        return result_response(await run_in_threadpool(engine.wait, key, session))

    async def import_fields(request):
        async with request.form(max_files=1, max_fields=6, max_part_size=MAX_BODY) as form:
            session = session_key(form.get('session_id'))
            file = form.get('file')
            if file is None or not getattr(file, 'filename', None):
                raise ValueError('CSV/TXT file is required')
            name = Path(file.filename.replace('\\', '/')).name[:240]
            if Path(name).suffix.lower() not in ('.csv', '.txt'):
                raise ValueError('Upload CSV or TXT signal samples')
            raw = await file.read(MAX_BODY+1)
            options = json.loads(str(form.get('options', '{}')))
            return session, name, raw, options, form.get('token'), form.get('request_id')

    @app.post('/api/data/preview')
    async def preview_data(request: Request):
        _, name, raw, options, _, _ = await import_fields(request)
        preview, _ = await run_in_threadpool(inspect_data, raw, options)
        return {**preview, 'file_name': name}

    @app.post('/api/data/import')
    async def import_data(request: Request):
        session, name, raw, options, token, request_id = await import_fields(request)
        payload = {'session_id':session,'request_id':request_id,'file_sha256':hashlib.sha256(raw).hexdigest(),
                   'name':name,'options':options,'token':token}
        def operation():
            emit_progress('load_signal_file', 'running')
            preview, bundle = inspect_data(raw, options)
            if not preview['valid']:
                raise ValueError(f"数据校验失败：{preview['issues'][0]}")
            if token != preview['token']:
                raise ValueError('文件或列设置已改变，请重新预览并确认。')
            bundle.source = 'file/' + name
            current = ConversationState(session_id=session, bundle=bundle)
            current.acquisition_plan = {'channel':'uploaded_file','channel_label':'文件导入','file_name':name,
                'file_sha256':preview['file_sha256'],'mapping':preview['mapping']}
            reply = f"已导入 {name}：{preview['rows']} 个采样点，{preview['sample_rate']:.6g} Hz。可继续比较处理方法。"
            current.messages.append({'role':'assistant','content':reply})
            current.tool_calls.append({'tool':'load_signal_file','status':'success','arguments':current.acquisition_plan})
            agent.sessions[session] = current
            emit_progress('load_signal_file','success')
            return {'reply':reply,'state':agent.serialize_state(current)}
        return await run_task(payload, 'import-data', operation)

    @app.post('/api/prediction')
    async def prediction(request: Request):
        from src.prediction import experiment
        payload = await body(request)
        session = session_key(payload.get('session_id'))
        return await run_in_threadpool(locked, session, lambda: experiment(payload, agent.get_session(session)))

    @app.post('/api/experiments/compare')
    async def compare(request: Request):
        payload = await body(request)
        if payload.get('format', 'json') not in ('json', 'html'):
            raise ValueError('Comparison format must be json or html')
        data = await run_in_threadpool(compare_experiments, store, session_key(payload.get('session_id')), payload.get('ids'))
        if payload.get('format') == 'html':
            return Response(comparison_html(data), media_type='text/html',
                            headers={'Content-Disposition':'attachment; filename="comparison.html"'})
        return {**data, 'waveform_svg':comparison_svg(data,'waveform'), 'spectrum_svg':comparison_svg(data,'spectrum')}

    @app.get('/api/storage')
    def storage():
        return store.storage_preview()

    @app.post('/api/diagnostics/{action}')
    async def diagnostic_action(action: str, request: Request):
        payload = await body(request)
        session = session_key(payload.get('session_id'))
        if action not in ('analyze','inject','reveal','verify','adopt','demo'):
            raise ValueError('Unknown diagnostic action')
        def operation():
            state = agent.get_session(session)
            emit_progress('diagnostic_' + action, 'running')
            if action == 'demo':
                state.bundle = generate_random_signal(SignalConfig(sample_rate=200,duration=8,base_frequency=8,
                    amplitude=1,noise_std=.025,impulse_probability=0,seed=42,waveform='sine',noise_model='gaussian'))
                state.diagnostic_lab = {}
                state.acquisition_plan = None
                diagnostics.inject(state,[{'kind':'narrowband','start':2.4,'end':3.5,'strength':1.8,'frequency':38},
                    {'kind':'dropout','start':5.5,'end':5.85,'strength':1},
                    {'kind':'impulse','start':6.7,'end':7.1,'strength':4}],42,payload.get('blind',False))
                result = diagnostics.diagnose_state(state)
            elif action == 'analyze':
                result = diagnostics.diagnose_state(state, payload.get('options'))
            elif action == 'inject':
                diagnostics.inject(state, payload.get('faults'), payload.get('seed',42), payload.get('blind',False))
                result = diagnostics.diagnose_state(state)
            elif action == 'reveal': result = diagnostics.reveal(state)
            elif action == 'verify': result = diagnostics.verify(state, payload.get('event_id'), payload.get('token'))
            else: result = diagnostics.adopt(state)
            return {'diagnostics':result,'state':agent.serialize_state(state)}
        return await run_task(payload, 'diagnose' if action=='analyze' else action, operation)

    @app.get('/api/diagnostics/view')
    def diagnostic_view(session_id: str, format: str = 'json'):
        def operation():
            state = agent.get_session(session_id)
            lab = diagnostics.lab_for(state)
            params = {k:v for k,v in lab.get('analysis',{}).get('parameters',{}).items() if k!='effective_window'}
            data = diagnostics.analyze(state, params)
            if format == 'html':
                return Response(diagnostics.report_html(data, diagnostics.public_lab(state)),media_type='text/html',
                                headers={'Content-Disposition':'attachment; filename="diagnostics.html"'})
            if format != 'json': raise ValueError('Unknown diagnostic report format')
            return {'diagnostics':data,'lab':diagnostics.public_lab(state)}
        return locked(session_key(session_id),operation)

    @app.post('/api/storage/cleanup')
    async def cleanup(request: Request):
        payload = await body(request)
        if payload.get('confirm') is not True:
            raise ValueError('请先预览并确认清理范围。')
        return await run_in_threadpool(store.storage_cleanup, payload.get('token'))

    @app.post("/api/upload")
    async def upload(request: Request):
        async with request.form(max_files=1, max_fields=8, max_part_size=MAX_BODY) as form:
            rate = sample_rate(form.get("sample_rate", 200))
            session = session_key(form.get("session_id"))
            file = form.get("file")
            if file is None or not getattr(file, "filename", None):
                raise ValueError("file is required")
            name = Path(file.filename.replace("\\", "/")).name
            if Path(name).suffix.lower() not in (".csv", ".txt"):
                raise ValueError("Upload CSV or TXT signal samples")
            raw = await file.read(MAX_BODY + 1)
            library = json.loads(str(form.get("tool_library", "{}")))
            agent_mode = truthy(form.get("agent_mode"))
            payload = {"session_id": session, "request_id": form.get("request_id"), "sample_rate": rate,
                       "file_sha256": hashlib.sha256(raw).hexdigest(), "tool_library": library, "agent_mode": agent_mode}
        def operation():
            uploads.mkdir(parents=True, exist_ok=True)
            target = uploads / (secrets.token_hex(16) + "_" + name)
            target.write_bytes(raw)
            try:
                return agent.use_uploaded_file(session, str(target), sample_rate=rate, tool_library=library, agent_mode=agent_mode)
            except Exception:
                target.unlink(missing_ok=True)
                raise
        return await run_task(payload, "upload", operation)

    @app.post("/api/microphone")
    async def microphone(request: Request):
        payload = await body(request)
        session, rate = session_key(payload.get("session_id")), sample_rate(payload.get("sample_rate"))
        samples = payload.get("samples")
        if not isinstance(samples, list):
            try:
                raw = base64.b64decode(payload.get("pcm16", ""), validate=True)
                samples = np.frombuffer(raw, dtype="<i2").astype(float) / 32768
            except Exception as exc:
                raise ValueError("Invalid pcm16 microphone payload") from exc
        samples = np.asarray(samples, dtype=float)
        if samples.ndim != 1 or not 1 <= len(samples) <= MAX_SAMPLES or not np.isfinite(samples).all():
            raise ValueError(f"Provide 1–{MAX_SAMPLES} finite samples")
        return await run_task(payload, "microphone", lambda: agent.use_microphone_samples(session, samples.tolist(), sample_rate=rate))

    @app.post("/api/realtime/stop")
    async def stop(request: Request):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        count = payload.get("sample_count")
        if count is not None and (not isinstance(count, int) or not 1 <= count <= MAX_SAMPLES):
            raise ValueError("Invalid sample_count")
        return await run_task(payload, "stop", lambda: agent.stop_realtime_acquisition(session, sample_count=count,
                              tool_library=payload.get("tool_library"), agent_mode=truthy(payload.get("agent_mode"))))

    @app.post("/api/experiment/run")
    async def run_experiment(request: Request):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        goal, template = payload.get("goal", "waveform"), payload.get("template", "sine")
        if goal not in ("denoise", "waveform", "transient") or template not in ("sine", "impulse", "ar", "current"):
            raise ValueError("Unknown template or comparison goal")
        config = payload.get("config", {})
        if not isinstance(config, dict) or set(config) - {"sample_rate", "duration", "base_frequency", "amplitude", "noise_std", "seed", "ar_coefficient", "impulse_probability"}:
            raise ValueError("Unknown signal parameter")
        if "sample_rate" in config:
            config["sample_rate"] = sample_rate(config["sample_rate"])
        for field, value in config.items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{field} must be a finite number")
        def operation():
            state = agent.get_session(session)
            if template != "current":
                emit_progress("acquire_signal", "running")
                bundle = generate_random_signal(SignalConfig(**config, waveform="ar_process" if template == "ar" else "sine",
                    noise_model="gaussian_impulse" if template == "impulse" else "gaussian"))
                state = ConversationState(session_id=session, bundle=bundle)
                agent.sessions[session] = state
                emit_progress("acquire_signal", "success")
            if state.bundle is None:
                raise ValueError("Upload or generate a signal first")
            state.comparison_goal = goal
            agent._update_tool_library(state, payload.get("tool_library"))
            calls = []
            reply = agent._call_tool(calls, "compare_preprocess_methods", agent._compare_preprocess_methods,
                                     state, list(PREPROCESS_METHODS), "", "manual")
            state.tool_calls.extend(calls)
            state.messages.append({"role": "assistant", "content": reply})
            return {"reply": reply, "state": agent.serialize_state(state), "tool_calls": calls}
        return await run_task(payload, "experiment", operation)

    @app.get("/api/experiments")
    def experiments(session_id: str):
        return {"experiments": store.list(session_key(session_id))}

    @app.post("/api/experiments/save")
    async def save(request: Request):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        name = experiment_name(payload.get("name", "Untitled experiment"))
        def operation():
            state = agent.get_session(session)
            if state.bundle is None:
                raise ValueError("Generate or upload a signal first")
            return {"id": store.save(state, name)}
        return await run_task(payload, "save", operation)

    @app.post("/api/experiments/open")
    async def open_experiment(request: Request):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        def operation():
            state = store.load(str(payload.get("id")), session)
            agent.sessions[session] = state
            return {"state": agent.serialize_state(state)}
        return await run_task(payload, "open", operation)

    @app.post("/api/experiments/duplicate")
    async def duplicate(request: Request):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        name = experiment_name(payload.get("name", "Experiment copy"))
        def operation():
            source = store.load(str(payload.get("id")), session)
            return {"id": store.save(source, name)}
        return await run_task(payload, "duplicate", operation)

    @app.post("/api/experiments/rename")
    async def rename(request: Request):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        name = experiment_name(payload.get("name"))
        def operation():
            key = str(payload.get("id"))
            store.rename(key, session, name)
            return {"id": key, "name": name}
        return await run_task(payload, "rename", operation)

    @app.post("/api/experiments/delete")
    async def delete(request: Request):
        payload = await body(request)
        session = session_key(payload.get("session_id"))
        def operation():
            key = str(payload.get("id"))
            store.delete(key, session)
            return {"id": key, "deleted": True}
        return await run_task(payload, "delete", operation)

    @app.get('/api/reports/history')
    def report_results(session_id: str):
        return report_history.listing(store, session_key(session_id))

    @app.get('/api/reports/plot/{kind}/{key}')
    def report_plot(kind: str, key: str, session_id: str):
        svg = report_history.plot(store, session_key(session_id), kind, key)
        return Response(svg, media_type='image/svg+xml')

    @app.post('/api/reports/{action}')
    async def analysis_report(action: str, request: Request):
        if action not in ('preview', 'pdf'):
            raise ValueError('未知报告操作。')
        if request.headers.get('content-type','').split(';')[0] != 'application/json':
            raise ValueError('报告请求须使用 JSON。')
        payload = await body(request)
        if set(payload) - {'session_id','options','token','selection'}:
            raise ValueError('报告请求包含未知字段。')
        session = session_key(payload.get('session_id'))
        preferences = pdf_report.options(payload.get('options'))
        def prepare():
            if 'selection' in payload:
                try:
                    return report_history.collection(store, session, payload['selection'], preferences)
                except KeyError as exc:
                    raise TaskConflict('已选结果不可用，请刷新历史列表后重新选择。') from exc
            frozen = locked(session, lambda: copy.deepcopy(agent.get_session(session)))
            return pdf_report.build(frozen, preferences)
        facts = await run_in_threadpool(prepare)
        if action == 'preview':
            return pdf_report.preview(facts)
        token = payload.get('token')
        if not isinstance(token,str) or not secrets.compare_digest(token, facts['token']):
            raise TaskConflict('实验或报告设置已变化，请重新预览后下载。')
        raw = await run_in_threadpool(pdf_report.render, facts)
        return Response(raw, media_type='application/pdf',
                        headers={'Content-Disposition':'attachment; filename="signal-analysis.pdf"'})

    @app.get("/api/experiments/export")
    def export(session_id: str, format: str = "zip", name: str = "Experiment"):
        def operation():
            state = agent.get_session(session_id)
            lab = diagnostics.lab_for(state)
            if lab.get('blind') and not lab.get('revealed'):
                raise ValueError('请先揭晓盲测再导出完整实验；诊断报告可在盲测中导出。')
            formats = {"zip": (lambda: export_archive(state, name), "application/zip"),
                       "csv": (lambda: csv_data(state), "text/csv"),
                       "html": (lambda: report_html(state, name), "text/html"),
                       "json": (lambda: snapshot(state)[0], "application/json")}
            if format not in formats:
                raise ValueError("Unknown export format")
            build, mime = formats[format]
            return Response(build(), media_type=mime, headers={"Content-Disposition": f'attachment; filename="experiment.{format}"'})
        return locked(session_key(session_id), operation)

    @app.post("/api/experiments/import")
    async def import_experiment(request: Request):
        async with request.form(max_files=1, max_fields=3, max_part_size=LIMITS["experiment_package_bytes"]) as form:
            session = session_key(form.get("session_id"))
            file = form.get("file")
            if file is None or not hasattr(file, "read"):
                raise ValueError("Experiment ZIP is required")
            raw = await file.read(LIMITS["experiment_package_bytes"] + 1)
            payload = {"session_id": session, "request_id": form.get("request_id"), "sha256": hashlib.sha256(raw).hexdigest()}
        def operation():
            try:
                state = import_archive(raw, session)
            except Exception as exc:
                raise ValueError(f"Invalid experiment package: {exc}") from exc
            agent.sessions[session] = state
            key = store.save(state, "Imported experiment")
            return {"id": key, "state": agent.serialize_state(state)}
        return await run_task(payload, "import", operation)

    @app.get("/{path:path}")
    def files(path: str):
        if "\x00" in path or "\\" in path:
            raise KeyError("Not found")
        if path in ("", "chat", "index.html"):
            return FileResponse(static / "chat.html")
        root = outputs if path.startswith("outputs/") else static
        target = (root / (path[8:] if path.startswith("outputs/") else path)).resolve()
        if root.resolve() not in target.parents or not target.is_file():
            raise KeyError("Not found")
        return FileResponse(target)

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(create_app(), host=args.host, port=args.port, limit_concurrency=32)


if __name__ == "__main__":
    main()
