"""Source export and local-device operations for the communication workbench."""
from io import BytesIO
import json
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from src import communication_board_codegen as codegen, communication_online_ports as ports


def local_device_request(request):
    hosts = {'127.0.0.1', '::1', 'localhost'}
    origin = request.headers.get('origin')
    return (request.client is not None and request.client.host in hosts
            and request.url.hostname in hosts
            and (not origin or origin == str(request.base_url).rstrip('/')))


def _export_files(generated,teaching=False):
    files = codegen.workspace.annotated(generated) if teaching else dict(generated['files'])
    metadata = {name: generated[name] for name in ('artifact_id', 'board', 'language', 'experiment', 'source_map', 'steps', 'expected')}
    esp = generated['board'] == codegen.ESP32
    if generated['language'] == 'micropython':
        setup = '安装所选板型的官方 MicroPython 固件，上传 main.py 并重启。'
    elif esp:
        setup = '从 ESP-IDF 终端运行 idf.py build 和 idf.py -p PORT flash。使用 USB 转 UART 接口作为控制台。'
    else:
        setup = '配置 Pico SDK 后执行 cmake -S . -B build -G Ninja 和 cmake --build build。将 build/randomsign_board.uf2 写入 BOOTSEL 盘。'
    pins = 'GPIO17 TX / GPIO18 RX' if esp else 'GP0 TX / GP1 RX'
    role = generated.get('role')
    if role and role != 'single':
        metadata['role'] = role
        guide = '板间 UART 使用发送端 TX 接接收端 RX 并共地，两端分别使用 USB 部署与回读。接收端先运行，出现 ready 后启动发送端。两个端点使用相同十六进制运行标识，末四位为帧序号。'
    elif generated['experiment'] == 'uart':
        guide = '用跳线连接本板 TX 与 RX。USB 用于部署与回读。'
    else:
        guide = '在板内计算符号，USB 回传各积木输出。'
    if 'batch_config' in generated:
        metadata['batch_config'] = generated['batch_config']
        guide += ' 单次 RUN 连续收发整批 DATA。等待确认模式还需接收端 TX 接发送端 RX，ACK 通过板间 UART 回传。'
    manual = [f"RUN {generated['artifact_id']} 0001"]
    if generated.get('online'):
        metadata.update({k:generated[k] for k in ('online','role','wire_config','program','controls','settings') if k in generated})
        manual = ports.commands(generated,'000000000001')
        guide += ' 逐行发送，依次核对 hello、configured 和运行回读。双向自检需交叉连接 TX 与 RX 并共地。'
    if generated.get('hardware'):
        hardware = metadata['hardware'] = generated['hardware']
        pins = hardware['pins'][role]
        guide = ' '.join(hardware['guide'])
        if generated['board'] in codegen.live.hw.PLATFORM_BOARDS:
            setup = '安装 PlatformIO Core，在工程根目录运行 pio run 构建，使用工作台选择设备并部署。'
        if role in ('tx','rx'):
            guide += ' 两端先 HELLO，依次发送 RX CFG 和 TX CFG。RX RUN 出现 ready 后再执行 TX RUN。'
    if generated.get('autonomous'):
        metadata['autonomous'] = generated['autonomous']
        guide = ' '.join(metadata['autonomous']['guide'])
        manual = ['LOG 000000000001']
    metadata.update({k:generated[k] for k in ('algorithms','preflight') if k in generated})
    files['experiment.json'] = json.dumps(metadata, ensure_ascii=False, indent=2) + '\n'
    files['README.txt'] = '\n'.join([f"RandomSign  {generated['board']}  {generated['language']}  {role or generated['experiment']}",
                                    setup, pins, guide, '手动运行命令', *manual, ''])
    return files


def source_zip(generated,teaching=False):
    if 'endpoints' in generated:
        files = {role+'/'+name: content for role, ep in generated['endpoints'].items()
                 for name, content in _export_files(ep,teaching).items()}
        files['experiment.json'] = json.dumps({k: generated[k] for k in ('artifact_id','experiment','source_map','steps','frame','expected','bridge','batch_config','batch_reference','online','program','controls','settings','wire_config','memory_bytes','hardware','algorithms','preflight','autonomous') if k in generated},
                                              ensure_ascii=False, indent=2) + '\n'
        files['README.txt'] = '分别打开 tx 和 rx 目录。按两端 README 接线，在工作台点击运行双板实验。\n'
        if generated.get('hardware'):
            files['README.txt'] = '分别打开 tx 和 rx 目录。'+' '.join(generated['hardware']['guide'])+'\n'
        if generated.get('autonomous'):
            files['README.txt'] = '分别打开 tx 和 rx 目录。'+' '.join(generated['autonomous']['guide'])+'\n'
        label = 'dual-'+generated.get('hardware',{}).get('medium','uart')
    else:
        files = _export_files(generated,teaching)
        label = '-'.join((generated['board'], generated['experiment'], generated['language']))
    if teaching:
        label+='-teaching'
    output = BytesIO()
    with ZipFile(output, 'w') as archive:
        for name, contents in sorted(files.items()):
            archive.writestr(ZipInfo(name), contents.encode('utf-8'), compress_type=ZIP_DEFLATED)
    return Response(output.getvalue(), media_type='application/zip', headers={
        'Content-Disposition': f'attachment; filename="randomsign-{label}-{generated["artifact_id"][:8]}.zip"'
    })


async def dispatch(action, request, payload):
    if action=='joint':
        from src.joint_lab import analyze
        return await run_in_threadpool(analyze,payload)
    if action not in ('generate', 'export', 'devices', 'build', 'deploy', 'run', 'check','records',
                      'desktop','adc-replay','calibration'):
        raise ValueError('请选择有效的开发板操作。')
    if action not in ('generate', 'export') and not local_device_request(request):
        return JSONResponse({'error': '请在连接开发板的电脑上通过 localhost 或 127.0.0.1 打开工作台。'}, 403)
    from src import communication_board_device as device
    if action=='desktop':
        from src.joint_desktop import run
        return await run_in_threadpool(run,payload.get('program'),payload.get('samples'),payload.get('language'))
    if action == 'devices':
        return await run_in_threadpool(device.devices)
    try:
        generated = await run_in_threadpool(codegen.generate, payload.get('document'), payload.get('language', 'cpp'), payload.get('board', 'pico'), payload.get('targets'),
                                            payload.get('online',False), payload.get('settings'),payload.get('autonomous'))
    except codegen.BoardCodeError as exc:
        return JSONResponse({'error': str(exc), 'block_ids': exc.block_ids}, 400)
    capture = payload.get('capture')
    if capture is not None:
        if generated['preflight']['medium']!='wave':
            raise ValueError('采样窗口需要 PWM 与 ADC 波形实验。')
        codegen.workspace.capture_window(generated['expected']['trace']['wave'],capture)
    if action == 'generate':
        return generated
    ids = payload.get('device_ids') if 'endpoints' in generated else {'single':payload.get('device_id')}
    if action in ('calibration','adc-replay'):
        if generated['preflight']['medium']!='wave':
            raise ValueError('请选择 PWM 与 ADC 实验并部署对应工程。')
        if action=='calibration':
            return await run_in_threadpool(ports.measure,generated,ids,calibrate=True)
        from src.joint_validation import record
        samples = payload.get('samples')
        if not isinstance(samples,list) or len(samples)!=generated['preflight']['samples']:
            raise ValueError('请选择与当前工程长度相同的 ADC 记录。')
        actual = await run_in_threadpool(ports.measure,generated,ids,replay=samples)
        return {**record(generated,actual,origin='replay'),'replay_samples':samples}
    if action=='records' or (generated.get('autonomous') and action in ('check','run')):
        if not generated.get('autonomous'):
            raise ValueError('请先选择独立运行实验。')
        result = await run_in_threadpool(codegen.live.aut.read_records,generated,ids)
        if action=='check':
            return {'ok':True,'checks':[{'label':'独立固件握手','ok':True,'detail':'已核对运行标识'}]}
        return result
    if action in ('run','check') and generated.get('online'):
        result = await run_in_threadpool(ports.measure,generated,ids,action=='check')
        if capture is not None and action=='run':
            codegen.workspace.capture_window(result['trace']['wave'],capture)
        return result
    if action == 'check':
        raise ValueError('请先生成在线实验固件。')
    if 'endpoints' in generated:
        if action == 'run':
            from src import communication_board_pair
            return await run_in_threadpool(communication_board_pair.measure, generated, payload.get('device_ids'))
        role = payload.get('role')
        if role is not None or action in ('build', 'deploy'):
            if role not in ('tx', 'rx'):
                raise ValueError('请选择发送端或接收端。')
            generated = generated['endpoints'][role]
    if action == 'export':
        return await run_in_threadpool(source_zip, generated, payload.get('teaching',False))
    if action == 'build':
        return await run_in_threadpool(device.build_firmware, generated)
    if action == 'deploy':
        return await run_in_threadpool(device.deploy, generated, payload.get('device_id'), payload.get('build_id'))
    return await run_in_threadpool(device.measure, generated, payload.get('device_id'))
