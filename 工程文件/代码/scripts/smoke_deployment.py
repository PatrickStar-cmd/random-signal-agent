"""Check a running deployment using synthetic signals and a fresh session."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]


def check(base_url):
    config = json.loads((ROOT / 'config/deployment-check.json').read_text(encoding='utf-8'))
    base_url = base_url.rstrip('/')
    def request(path, payload=None, data=None, content_type='application/json'):
        if payload is not None:
            data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(base_url + path, data=data, headers={'Content-Type': content_type})
        with urllib.request.urlopen(req, timeout=config['request_timeout']) as response:
            return response.read()
    deadline = time.monotonic() + config['startup_timeout']
    while True:
        try:
            health = json.loads(request('/api/health'))
            assert health['status'] == 'ok'
            break
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)
    assert b'<html' in request('/').lower()
    release = json.loads((ROOT / 'config/release.json').read_text(encoding='utf-8'))
    assert health['version'] == release['version'], 'Running application version differs from this package'
    for asset in ('ocean-whale.webp', 'ocean-waves.svg', 'ocean.css', 'ocean.js', 'app.js', 'diagnostics.js',
                  'communications.css', 'communications.js', 'communication-experience.js',
                  'communication-assistant.css', 'communication-assistant.js', 'communication-study.js',
                  'communication-instruments.css', 'communication-instruments.js', 'communication-measurements.js',
                  'communication-trace.js', 'communication-trace.css', 'communication-adaptive.js', 'communication-adaptive.css',
                  'communication-notebook.js', 'communication-notebook.css',
                  'prediction.js', 'prediction.css', 'communication-identification.js', 'communication-identification.css',
                  'communication-ocean.js', 'communication-ocean.css',
                  'model-settings.css', 'model-settings.js', 'report.js'):
        delivered = request('/' + asset)
        assert delivered == (ROOT / 'web' / asset).read_bytes(), f'Missing or stale packaged asset: {asset}'
    artwork = request('/ocean-whale.webp')
    assert artwork[:4] == b'RIFF' and artwork[8:12] == b'WEBP'
    assert len(request('/background.jpg')) > 100
    communication_catalog = json.loads(request('/api/communications/catalog'))
    compiled = json.loads(request('/api/communications/build', {'program': communication_catalog['presets']['text']['program']}))
    transmission = json.loads(request('/api/communications/run', {'program': compiled['program'], 'token': compiled['token']}))
    assert transmission['sink']['count'] > 0
    assert transmission['text']['sent'] == transmission['text']['received']
    for scheme in ('am', 'dsb', 'ssb', 'vsb', 'fm', 'pm'):
        program = communication_catalog['presets']['analog_' + scheme]['program']
        compiled = json.loads(request('/api/communications/build', {'program': program}))
        analog = json.loads(request('/api/communications/run', {'program': compiled['program'], 'token': compiled['token']}))
        assert analog['transport'] == 'analog' and math.isfinite(analog['metrics']['rmse'])
        assert analog['sink']['count'] == program['sample_count'] and analog['analog']['spectrum']['frequency_hz']
    baseband_presets = [key for key in communication_catalog['presets'] if key.startswith('line_') or key in ('pam4', 'baseband_isi')]
    assert len(baseband_presets) == 12
    for key in baseband_presets:
        program = communication_catalog['presets'][key]['program']
        compiled = json.loads(request('/api/communications/build', {'program': program}))
        baseband = json.loads(request('/api/communications/run', {'program': compiled['program'], 'token': compiled['token']}))
        assert baseband['transport'] == 'baseband' and math.isfinite(baseband['metrics']['level_rmse'])
        assert baseband['metrics']['ber'] < .05 and baseband['baseband']['eye']['traces']
        assert baseband['constellation'] is None and baseband['sink']['count'] > 0
    recovery_presets = [key for key in communication_catalog['presets'] if key.startswith('recovery_')]
    assert len(recovery_presets) == 7
    for key in recovery_presets:
        compiled = json.loads(request('/api/communications/build', {'program':communication_catalog['presets'][key]['program']}))
        recovered = json.loads(request('/api/communications/run', {'program':compiled['program'],'token':compiled['token']}))
        assert recovered['metrics']['ber'] < .01 and recovered['baseband']['recovery']['frame_symbols'] > 0
        assert math.isfinite(recovered['metrics']['level_rmse'])
    for key in ('crc_scramble','soft_viterbi','ldpc','digital_gmsk','complete_receiver','complex_nlms','blind_cma','fading_rayleigh','ofdm'):
        compiled = json.loads(request('/api/communications/build', {'program':communication_catalog['presets'][key]['program']}))
        received = json.loads(request('/api/communications/run', {'program':compiled['program'],'token':compiled['token']}))
        assert received['transport']=='advanced' and received['metrics']['ber']<.02
        assert received['sink']['count']>0
    for preset in ('board_bpsk', 'board_uart', 'board_text_uart', 'board_pn', 'board_hamming_fault', 'board_qpsk'):
        document = {'document_schema': 2, 'program': communication_catalog['presets'][preset]['program']}
        for language, board in [('cpp', 'pico'), ('micropython', 'pico_w'), ('cpp', 'esp32s3'), ('micropython', 'esp32s3')]:
            payload = {'document': document, 'language': language, 'board': board}
            output = json.loads(request('/api/communications/board-generate', payload))
            assert len(output['source_map']) == len(document['program']['blocks'])
            assert output['expected']['metrics']['bit_errors'] == 0
            assert request('/api/communications/board-export', payload).startswith(b'PK')
    for preset in ('board_link_text', 'board_link_pn', 'board_link_hamming', 'board_link_batch', 'board_link_arq'):
        payload = {'document': communication_catalog['presets'][preset]['program'],
                   'targets': {'tx': {'board': 'pico', 'language': 'cpp'},
                               'rx': {'board': 'esp32s3', 'language': 'micropython'}}}
        pair = json.loads(request('/api/communications/board-generate', payload))
        if preset in ('board_link_batch', 'board_link_arq'):
            m = pair['batch_reference']['metrics']
            expected = (110,100,12700) if preset == 'board_link_arq' else (100,90,11430)
            assert (m['data_transmissions'],m['received_frames'],m['compared_bits']) == expected
            assert m['crc_errors'] == 10 and len(pair['batch_reference']['frames']) == 100
        assert set(pair['endpoints']) == {'tx', 'rx'} and pair['expected']['metrics']['ber'] == 0
        assert request('/api/communications/board-export', payload).startswith(b'PK')
    assert len(communication_catalog['board_kinds']) == 49
    live = [p['program'] for key,p in communication_catalog['presets'].items() if key.startswith('board_live_')]
    assert len(live) == 12
    for program in live:
        payload = {'document':program,'targets':{'tx':{'board':'pico_w','language':'micropython'},
                                                'rx':{'board':'esp32s3','language':'cpp'}}}
        pair = json.loads(request('/api/communications/board-generate',payload))
        assert pair['online'] and len(pair['source_map']) == len(program['blocks'])
        assert pair['batch_reference']['trace']['index'] == 1
        assert request('/api/communications/board-export',payload).startswith(b'PK')
    hardware = [p for k,p in communication_catalog['presets'].items() if k.startswith('board_hw_')]
    assert len(hardware)==10
    for example in hardware:
        payload = {'document':example['program'],**example.get('target',{}),'targets':example.get('targets')}
        result = json.loads(request('/api/communications/board-generate',payload))
        assert result['hardware']['guide'] and result['expected']['metrics']['ber']==0
        assert request('/api/communications/board-export',payload).startswith(b'PK')
    studio = [p for k,p in communication_catalog['presets'].items() if k.startswith(('board_auto_', 'board_scope_', 'board_wifi_', 'board_ble_'))]
    assert len(studio)==10
    for example in studio:
        payload = {'document':example['program'],**example.get('target',{}),'targets':example.get('targets'),
                   'autonomous':example.get('autonomous'),'teaching':True}
        result = json.loads(request('/api/communications/board-generate',payload))
        assert result['preflight']['endpoints'] and result['algorithms'] and result['expected']['metrics']['ber']==0
        assert request('/api/communications/board-export',payload).startswith(b'PK')
    program=communication_catalog['presets']['soft_viterbi']['program']
    compiled=json.loads(request('/api/communications/build',{'program':program}))
    scanned=json.loads(request('/api/communications/sweep',{'program':compiled['program'],'token':compiled['token'],'settings':{'block_id':'block-3','start':0,'stop':2,'step':2,'frames':2,'target_errors':100}}))
    assert scanned['complete'] and len(scanned['points'])==2 and scanned['confidence']==.95
    session = 'deployment-' + uuid.uuid4().hex

    def lab(endpoint, **params):
        return json.loads(request('/api/communications/'+endpoint, {'session_id':session, **params}))

    prediction=json.loads(request('/api/prediction',dict(session_id=session,orders=[1,8],count=16,reveal=True)))
    assert len(prediction['actual'])==32 and 'test' in prediction['rows'][1]
    fit=lab('identify',source='demo')
    verified=lab('identify',source='demo',op='verify',identity=fit['identity'],model=fit['models'][fit['selected']])
    assert verified['test'] < -35 and verified['program']['blocks'][3]['kind']=='tx_identified_model'
    ocean=lab('ocean')
    assert len(ocean['frames'])==10 and len(ocean['receivers'])==2
    blind=lab('capture',demo='qpsk',reference='01'*1024)
    assert blind['evaluation']=='independent' and blind['grade']['expected']==2048

    def training(op, **fields):
        return lab('training', action=op, **fields)

    exercise = training('create', config={'case_id':'02', 'seed':42, 'mode':'practice'})
    task = exercise['task']
    assert 'faults' not in task and 'seed' not in task and 'solution' not in task
    repaired = [{'kind':'rx_frequency'}]
    observation = training('measure', task=task, blocks=repaired)
    assert observation['metrics']['crc_rate'] == 1 and 'ber' not in observation['metrics']
    answer = dict(blocks=repaired, guesses=[dict(id='frequency',location='channel')],
                  evidence=[dict(instrument='phase',frame=1,blocks=[])])
    review = training('submit', **exercise, answer=answer)['review']
    assert review['passed'] and review['validation']['passed'] == 2

    def run_job(kind, **payload):
        job=lab('job-start',kind=kind,payload=payload)
        deadline=time.monotonic()+30
        while True:
            value=lab('job-status',id=job['id'])
            if value['status'] in ('completed','failed','cancelled'):break
            assert time.monotonic()<deadline;time.sleep(.05)
        assert value['status']=='completed',value
        return value

    draft=lab('copilot',document={'document_schema':2,'program':communication_catalog['presets']['digital']['program']},
              model=False,text='搭建 Hamming 编码与 QPSK 调制的通信系统，高斯白噪声信道，信噪比设置为 8 dB。')
    blocks=draft['document']['program']['blocks']
    assert draft['intent']=='edit' and draft['engine']=='local' and blocks[3]['params']['esn0_db']==8
    assert [b['kind'] for b in blocks]==['random_bits','hamming_encode','mod_qpsk','awgn','demod_qpsk','hamming_decode','sink']
    diagnosis=lab('link-diagnose',document=draft['document'])
    assert diagnosis['valid'] and diagnosis['token']==draft['token']
    assert len(diagnosis['stages'])==len(blocks) and diagnosis['metrics']['bit_count']>0
    assert all(diagnosis['metrics'][k]>0 for k in ('resources','throughput','latency_ms'))
    instruments=lab('instruments',channels=[{'source':'generator'},{'source':'generator','reference':True}],
                    generator={'kind':'qpsk','snr':120,'sps':8},scheme='qpsk',sps=8,count=256)
    assert instruments['count']==256 and instruments['correlation']['lag']==0
    assert instruments['errors']['bits']==64 and instruments['errors']['ber']==0
    assert all(instruments[k] for k in ('spectrum','constellation','eye','timefreq'))
    assert all(instruments[k] for k in ('modulation','channel','sync','logic','filter'))
    noise=lab('instruments',channels=[{'source':'generator'}],generator={'kind':'noise','snr':120})
    assert noise['noise']['best']=='gaussian'
    trace=lab('bit-trace',document=draft['document'],bit=5)
    assert trace['bit']==5 and len(trace['stages'])==len(blocks) and trace['symbol']
    causes=lab('link-causes',document=draft['document'])
    assert any(r['kind']=='factor' for r in causes['rows'])
    assert all(r['input_hash']==causes['input_hash'] for r in causes['rows'])
    pair=lab('lab-analysis',mode='paired',a=draft['document'],b=draft['document'],trials=3,seed=42)
    assert pair['matched']==3 and pair['summaries']['delta']['ci']==[0,0]
    note=lab('lab-notes',op='add',item={'kind':'trace','title':'逐位追踪部署验收','document':draft['document'],
        'details':{'bit':trace['bit']},'metrics':causes['metrics']})
    lab('lab-notes',op='edit',id=note['id'],note='核对第 5 位',bookmark=True)
    chapter=lab('lab-notes',op='draft',ids=[note['id']])
    assert chapter['answer'] and chapter['sections']
    report=request('/api/communications/lab-report',{'session_id':session,'format':'html','ids':[note['id']],
                   'title':'通信实验部署验收','sections':chapter['sections']}).decode()
    assert '通信实验部署验收' in report and '核对第 5 位' in report and chapter['sections'][0]['title'] in report
    study=lab('study-plan',document=draft['document'],text='比较 BPSK、QPSK 和 16QAM 在不同信噪比下的性能。',
              settings={'trials':1,'db_values':[0,6]})
    assert study['settings']['mode']=='compare' and study['estimated_runs']==6
    built=lab('workbench-build',document=study['document'])
    experiment=run_job('workbench-study',document=study['document'],token=built['token'],settings=study['settings'])['result']
    assert experiment['complete'] and experiment['completed']==len(experiment['rows'])==6
    assert all(0<=r['metrics']['ber']<=1 and 0<=r['metrics']['theory_ber']<=1 for r in experiment['rows'])

    key=lab('study-history')['items'][0]['id']
    saved=lab('study-history',id=key)
    assert saved['result']['samples']==experiment['samples']
    restored=lab('study-import',bundle=saved)
    assert restored['id']!=key and restored['result']['rows']==experiment['rows']

    for key in ('agc_soft','resample_receiver','fractional_equalizer','ofdm_cfo_tracking','burst_interleave'):
        compiled=json.loads(request('/api/communications/build',{'program':communication_catalog['presets'][key]['program']}))
        value=run_job('run',program=compiled['program'],token=compiled['token'])
        assert value['result']['metrics']['ber']<.02
        assert len(value['observations'])==len(compiled['program']['blocks'])
    project={'document_schema':2,'name':'通信部署验收','program':compiled['program'],'result':value['result']}
    saved_project=json.loads(request('/api/communications/project-save',{'session_id':session,'document':project}))
    assert request('/api/communications/report-pdf',{'session_id':session,'document':project}).startswith(b'%PDF')
    model_setup = json.loads(request(f'/api/model/settings?session_id={session}'))
    assert {provider['id'] for provider in model_setup['providers']} == {'openai', 'deepseek', 'custom'}
    assert 'api_key' not in model_setup['settings'] and model_setup['settings']['source'] == 'environment'
    message = (f"采集一段 {config['duration']} 秒、采样率 {config['sample_rate']}Hz、主频 {config['frequency']}Hz "
               f"的正弦信号加高斯噪声，随机种子 {config['seed']}")
    result = json.loads(request('/api/chat', {'session_id': session, 'message': message, 'agent_mode': True}))
    assert result['state']['has_processed'] and result['state']['has_summary']
    assert result['state']['signal']['sample_count'] == config['sample_rate'] * config['duration']
    report_payload = {'session_id':session,'options':{'title':'部署验收分析报告','edition':'brief'}}
    report_preview = json.loads(request('/api/reports/preview',report_payload))
    pdf = request('/api/reports/pdf',{**report_payload,'token':report_preview['token']})
    assert pdf.startswith(b'%PDF-') and len(pdf)>10000
    history = json.loads(request(f'/api/reports/history?session_id={session}'))['history']
    assert len(history)==1 and not history[0]['locked']
    assert request(f'/api/reports/plot/history/{history[0]["id"]}?session_id={session}').startswith(b'<svg')
    selected = {**report_payload,'selection':[{'kind':'history','id':history[0]['id']}]}
    multi_preview = json.loads(request('/api/reports/preview',selected))
    assert multi_preview['group_count']==1
    assert request('/api/reports/pdf',{**selected,'token':multi_preview['token']}).startswith(b'%PDF-')
    stream = request('/api/chat/stream', {'session_id': session, 'message': '分析时域和频域特征'}).decode('utf-8')
    assert 'data: [DONE]' in stream
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith('data: {')]
    assert events and not any(event.get('event') == 'error' for event in events)
    samples = '\n'.join(f'{i/config["sample_rate"]},{math.sin(2*math.pi*config["frequency"]*i/config["sample_rate"])}' for i in range(100))
    boundary = 'deploycheck'
    upload = (f'--{boundary}\r\nContent-Disposition: form-data; name="session_id"\r\n\r\n{session}-upload\r\n'
              f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="sample.csv"\r\n'
              f'Content-Type: text/csv\r\n\r\n{samples}\r\n--{boundary}--\r\n').encode('utf-8')
    uploaded = json.loads(request('/api/upload', data=upload, content_type=f'multipart/form-data; boundary={boundary}'))
    assert uploaded['state']['signal']['sample_count'] == 100
    audio_samples = [0.2*math.sin(2*math.pi*440*i/8000) for i in range(4000)]
    audio = json.loads(request('/api/microphone', {'session_id': session+'-audio', 'sample_rate': 8000,
                                                  'samples': audio_samples}))['state']['audio_result']
    assert len(request(audio['denoised_url'])) > 44
    saved = json.loads(request('/api/experiments/save', {'session_id':session,'name':'Deployment acceptance'}))
    data = request(f'/api/experiments/export?session_id={session}&format=csv')
    package = request(f'/api/experiments/export?session_id={session}&format=zip')
    assert package.startswith(b'PK') and len(data.splitlines()) == config['sample_rate'] * config['duration'] + 1
    renamed = json.loads(request('/api/experiments/rename',{'session_id':session,'id':saved['id'],'name':'Deployment   renamed'}))
    assert renamed['name']=='Deployment   renamed'
    copied = json.loads(request('/api/experiments/duplicate',{'session_id':session,'id':saved['id'],'name':'Temporary copy'}))
    compare_payload={'session_id':session,'ids':[saved['id'],copied['id']]}
    comparison=json.loads(request('/api/experiments/compare',compare_payload))
    assert comparison['score_comparable'] and len(comparison['experiments'])==2
    report=request('/api/experiments/compare',{**compare_payload,'format':'html'})
    assert report.startswith(b'<!doctype html>') and report.count(b'<svg')==2
    deletion = {'session_id':session,'id':copied['id'],'request_id':'delete-check'}
    assert json.loads(request('/api/experiments/delete',deletion))['deleted']
    assert json.loads(request('/api/experiments/delete',deletion))['deleted']
    remaining = json.loads(request(f'/api/experiments?session_id={session}'))['experiments']
    assert [e['id'] for e in remaining]==[saved['id']] and remaining[0]['name']=='Deployment   renamed'
    assert data==request(f'/api/experiments/export?session_id={session}&format=csv')
    mapped='time_ms,unused,value\n'+'\n'.join(f'{i*5},label,{math.sin(i)}' for i in range(50))
    def mapped_form(token=None):
        fields={'session_id':session+'-mapped','options':json.dumps({'signal_column':2,'time_column':0,'time_unit':'ms'})}
        if token:fields['token']=token
        parts=[f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n' for key,value in fields.items()]
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="mapped.csv"\r\nContent-Type: text/csv\r\n\r\n{mapped}\r\n--{boundary}--\r\n')
        return ''.join(parts).encode()
    preview=json.loads(request('/api/data/preview',data=mapped_form(),content_type=f'multipart/form-data; boundary={boundary}'))
    assert preview['valid'] and preview['rows']==50 and abs(preview['sample_rate']-200)<1e-8
    imported=json.loads(request('/api/data/import',data=mapped_form(preview['token']),content_type=f'multipart/form-data; boundary={boundary}'))
    assert imported['state']['signal']['sample_count']==50
    tasks=json.loads(request(f'/api/tasks?session_id={session}'))['tasks']
    assert tasks and all('result' not in task for task in tasks)
    assert not json.loads(request(f'/api/tasks/{tasks[0]["task_id"]}/cancel',{'session_id':session}))['cancel_requested']
    storage=json.loads(request('/api/storage'));assert 'reclaimable_bytes' in storage and 'token' in storage
    diagnostic_session=session+'-diagnostic'
    def diagnostic(action,**extra):
        return json.loads(request('/api/diagnostics/'+action,{'session_id':diagnostic_session,**extra}))
    demo=diagnostic('demo',blind=True);assert 'truth' not in demo['state']['diagnostic_lab']
    event=next(e for e in demo['diagnostics']['events'] if e['kind']=='narrowband')
    trial=diagnostic('verify',event_id=event['id'],token=demo['diagnostics']['token'])
    assert trial['diagnostics']['metrics']['after_rmse'] is None
    assert trial['diagnostics']['metrics']['after_band_energy']<trial['diagnostics']['metrics']['before_band_energy']
    adopted=diagnostic('adopt');assert adopted['state']['preprocess']['method']=='diagnostic_trial'
    revealed=diagnostic('reveal');assert revealed['state']['diagnostic_lab']['revealed']
    assert 'evaluation' in revealed['state']['diagnostic_lab']
    assert request(f'/api/diagnostics/view?session_id={diagnostic_session}&format=html').startswith(b'<!doctype html>')
    assert request(f'/api/experiments/export?session_id={diagnostic_session}&format=zip').startswith(b'PK')
    def library(action, **data):
        return json.loads(request('/api/knowledge/'+action, dict(session_id=session, **data)))
    def integrated(op, **fields):
        return json.loads(request('/api/capstone/'+op, dict(session_id=session, **fields)))
    course=integrated('catalog')
    assert len(course['missions'])==len(course['rigs'])==6
    assert len(course['stages'])==7 and len(course['modes'])==4
    launch=integrated('mission',action='start',mission='02')
    reading=integrated('mission',action='measure',mission='02',document=launch['document'])
    assert 0 <= reading['metrics']['ber'] <= 1 and reading['checks']
    atlas=library('catalog')
    assert len(atlas['atlas']['nodes'])>=120 and len(atlas['atlas']['blocks'])==254 and len(atlas['topics'])==12
    index=library('sync')
    assert {'project','experiment','study'}.issubset({i['kind'] for i in index['items']})
    assert library('ask',query='QPSK')['nodes']
    record=library('save',record=dict(kind='journal',title='QPSK 调制实验',tags=['通信/调制']))
    assert record['id'] in {r['id'] for r in library('search',query='QPSK',tag='通信')['items']}
    return {'status': 'passed', 'session_id':session, 'saved_experiment':saved['id'], 'csv_sha256':hashlib.sha256(data).hexdigest(),
            'diagnostic_session':diagnostic_session,'report_history_id':history[0]['id'],'communication_project_id':saved_project['id'],
            'study_id':restored['id'],'lab_note_id':note['id'],
            'checks': ['health', 'application_version', 'web_assets', 'ocean_ui_assets', 'communications_lab', 'blind_training', 'knowledge', 'capstone',
                       'rolling_prediction', 'system_identification', 'independent_receiver', 'ocean_replay',
                       'measurement_views', 'bit_trace', 'link_causes', 'lab_analysis', 'lab_notes', 'lab_report',
                       'communication_copilot', 'link_diagnosis', 'virtual_instruments', 'study_plan', 'workbench_study', 'diagnostic_costs', 'study_history', 'study_import',
                       'dual_uart_100_frames_and_arq', 'baseband_12_presets', 'recovery_7_presets', 'model_settings_api', 'pdf_report', 'report_history', 'agent_pipeline', 'sse', 'csv_upload', 'synthetic_audio_download', 'experiment_save', 'full_data_export', 'snapshot_rename_duplicate_delete', 'delete_retry', 'shared_data_preserved', 'mapped_import', 'snapshot_comparison_report', 'task_list_cancel_endpoint', 'storage_preview', 'diagnostic_blind_trial_reveal_export']}


def check_persistence(base_url, previous):
    deadline=time.monotonic()+60
    while True:
        try:
            with urllib.request.urlopen(base_url+'/api/health',timeout=3) as response:
                assert json.load(response)['status']=='ok'
            break
        except OSError:
            if time.monotonic()>deadline:raise
            time.sleep(1)
    session=previous['session_id']
    with urllib.request.urlopen(base_url+f'/api/experiments/export?session_id={session}&format=csv',timeout=15) as response:
        assert hashlib.sha256(response.read()).hexdigest()==previous['csv_sha256']
    with urllib.request.urlopen(base_url+f'/api/experiments?session_id={session}',timeout=15) as response:
        assert any(e['id']==previous['saved_experiment'] for e in json.load(response)['experiments'])
    previous['checks'].append('restart_persistence')
    with urllib.request.urlopen(base_url+f'/api/diagnostics/view?session_id={previous["diagnostic_session"]}',timeout=30) as response:
        diagnostic=json.load(response);assert diagnostic['lab']['revealed'] and diagnostic['lab']['verification']
    previous['checks'].append('diagnostic_restart_persistence')
    with urllib.request.urlopen(base_url+f'/api/reports/history?session_id={session}',timeout=15) as response:
        assert any(e['id']==previous['report_history_id'] for e in json.load(response)['history'])
    previous['checks'].append('report_history_restart_persistence')
    req=urllib.request.Request(base_url+'/api/communications/project-load',data=json.dumps({'session_id':session,'id':previous['communication_project_id']}).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:assert json.load(response)['document']['result']['metrics']['ber']<.02
    previous['checks'].append('communication_project_restart_persistence')
    req=urllib.request.Request(base_url+'/api/communications/study-history',
        data=json.dumps({'session_id':session,'id':previous['study_id']}).encode(),
        headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:
        study=json.load(response)
        assert study['imported'] and study['result']['complete'] and len(study['result']['samples'])==6
    previous['checks'].append('study_restart_persistence')
    req=urllib.request.Request(base_url+'/api/communications/lab-notes',
        data=json.dumps({'session_id':session,'op':'get','id':previous['lab_note_id']}).encode(),
        headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=15) as response:
        item=json.load(response)
        assert item['bookmark'] and item['note']=='核对第 5 位' and item['details']['bit']==5
        assert item['document']['program']['blocks'][2]['kind']=='mod_qpsk'
    previous['checks'].append('lab_notes_restart_persistence')
    return previous


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    parser.add_argument('--check-persistence', action='store_true')
    args = parser.parse_args()
    log = ROOT / 'logs/deployment/latest.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = check_persistence(args.base_url,json.loads(log.read_text(encoding='utf-8'))) if args.check_persistence else check(args.base_url)
        message = json.dumps(result, ensure_ascii=False, indent=2)
        log.write_text(message + '\n', encoding='utf-8')
        print(message)
    except Exception as exc:
        log.write_text(f'FAILED: {type(exc).__name__}: {exc}\n', encoding='utf-8')
        raise


if __name__ == '__main__':
    main()
