"""Verify an extracted release in a fresh venv, including the real startup script."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='Defaults to the archive named by config/release.json')
    args = parser.parse_args()
    config = json.loads((ROOT / 'config/release.json').read_text(encoding='utf-8'))
    archive = (args.archive or ROOT / 'outputs/release' / f"{config['name']}-v{config['version']}-deploy.zip").resolve()
    output = ROOT / 'outputs/release'
    output.mkdir(parents=True, exist_ok=True)
    log_dir = ROOT / 'logs/release'
    log_dir.mkdir(parents=True, exist_ok=True)
    debug = ROOT / 'debug/release'
    debug.mkdir(parents=True, exist_ok=True)
    (debug / 'note.md').write_text('Temporary extraction and clean environment for release validation.\n', encoding='utf-8')
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    checksum = archive.parent / 'SHA256SUMS.txt'
    if checksum.exists():
        assert f'{digest}  {archive.name}' in checksum.read_text(encoding='utf-8')
    temp = tempfile.TemporaryDirectory(prefix='verify-', dir=debug)
    extracted = Path(temp.name).resolve()
    extracted.relative_to(debug.resolve())
    process = None
    report = {'status': 'failed', 'platform': platform.system(), 'python': platform.python_version(),
              'archive': archive.name, 'sha256': digest}
    try:
        with zipfile.ZipFile(archive) as package:
            for member in package.namelist():
                (extracted / member).resolve().relative_to(extracted)
                parts = Path(member).parts
                assert not any(part in ('.git', '.venv', 'uploads', 'outputs', 'logs', 'debug') for part in parts)
                assert not Path(member).name.endswith(('.env', '.pyc'))
            package.extractall(extracted)
        manifest_file, = extracted.glob('*/RELEASE.json')
        manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
        report['commit'] = manifest['commit']
        report['version'] = manifest['version']
        code = manifest_file.parent / manifest['runtime_path']
        assert (code / 'server.py').is_file()
        assert (code / 'web/background.jpg').is_file()
        assert manifest['version'] == json.loads((code / 'config/release.json').read_text(encoding='utf-8'))['version']
        assert (code / 'web/ocean-whale.webp').is_file()
        assert (code / 'web/ocean-waves.svg').is_file()
        assert (code / 'web/communications.js').is_file()
        assert (code / 'web/communications.css').is_file()
        assert (code / 'web/communication-experience.js').is_file()
        assert (code / 'web/communication-analysis.js').is_file()
        for name in ('communication-joint','communication-joint-measure'):
            for ext in ('js','css'):
                assert (code / 'web' / f'{name}.{ext}').is_file()
        assert (code / 'docs/joint-v071.md').is_file()
        assert (code / 'web/communication-layout.js').is_file()
        assert (code / 'web/communication-layout.css').is_file()
        assert (code / 'web/communication-learning.js').is_file()
        assert (code / 'web/communication-learning.css').is_file()
        for name in ('communication-spatial.js','communication-experiments.js','communication-experiments.css','communication-report.js','communication-report.css','communication-waveform.js'):
            assert (code / 'web' / name).is_file()
        assert (code / 'src/communication_rf.py').is_file()
        assert (code / 'src/communication_v045.py').is_file()
        assert (code / 'config/communications.json').is_file()
        assert (code / 'src/analog_modulation.py').is_file()
        assert (code / 'src/baseband.py').is_file()
        assert (code / 'src/receiver_recovery.py').is_file()
        for name in ('advanced_communications','communication_catalog','communication_codecs','communication_dsp','communication_sweep','communication_runtime','communication_studio','communication_jobs','communication_algorithms','communication_report','communication_business','communication_wireless','communication_learning','communication_protocols','communication_subprojects','communication_spatial','communication_iq','communication_experiments'):
            assert (code / 'src' / (name+'.py')).is_file()
        assert (code / 'docs/communications-v048.md').is_file()
        assert (code / 'docs/communications-v049.md').is_file()
        assert (code / 'docs/communications-v0410.md').is_file()
        assert (code / 'docs/communications-v0411.md').is_file()
        assert (code / 'docs/communications-v0412.md').is_file()
        assert (code / 'docs/communications-v050.md').is_file()
        assert (code / 'docs/communications-v051.md').is_file()
        assert (code / 'docs/communications-v052.md').is_file()
        assert (code / 'docs/communications-v053.md').is_file()
        assert (code / 'src/communication_board_batch.py').is_file()
        assert (code / 'docs/communications-v054.md').is_file()
        assert (code / 'docs/communications-v055.md').is_file()
        assert (code / 'docs/communications-v056.md').is_file()
        assert (code / 'docs/communications-v060.md').is_file()
        assert (code / 'docs/communications-v061.md').is_file()
        assert (code / 'docs/communications-v062.md').is_file()
        assert (code / 'docs/communications-v063.md').is_file()
        assert (code / 'docs/communications-v064.md').is_file()
        assert (code / 'docs/knowledge-v065.md').is_file()
        for name in ('knowledge','knowledge-atlas','knowledge-evidence','knowledge-studies'):
            for ext in ('js','css'):
                assert (code / 'web' / f'{name}.{ext}').is_file()
        for name in ('v066','missions','classroom','rigs'):
            assert (code / 'docs' / f'capstone-{name}.md').is_file()
        for name in ('center','portfolio'):
            assert (code / 'web' / f'communication-{name}.js').is_file()
        for name in ('capstone','capstone-class','rigs','training','training-teacher'):
            for ext in ('js','css'):
                assert (code / 'web' / f'communication-{name}.{ext}').is_file()
        for name in ('research','capture','depth','instruments-v063'):
            for ext in ('js','css'):
                assert (code / 'web' / ('communication-'+name+'.'+ext)).is_file()
        assert (code / 'web/ocean-lab.css').is_file()
        for name in ('sea.js','sea.css','reef.svg','atlas.svg','whale.js','whale.css','manual.js','manual.css','study.css','assistant.js','study.js','assistant.css','instruments.js','instruments.css',
                     'notebook.js','notebook.css','trace.js','trace.css','adaptive.js','adaptive.css','measurements.js'):
            assert (code / 'web' / ('communication-'+name)).is_file()
        for name in ('copilot','copilot_local','link_diagnosis','study','study_search','instruments',
                     'bit_trace','analysis','measurements','notebook','conclusions'):
            assert (code / 'src' / ('communication_'+name+'.py')).is_file()
        assert (code / 'web/communication-board-hardware.js').is_file()
        for name in ('workspace','experiments'):
            assert (code / 'web' / ('communication-board-'+name+'.js')).is_file()
        for name in ('hardware','platforms','wave','radio','autonomous','workspace'):
            assert (code / 'src' / ('communication_board_'+name+'.py')).is_file()
        assert (code / 'src/communication_wave_dsp.py').is_file()
        for name in ('auto_run.cpp','auto_run.py','auto_arduino.cpp','radio_ble_pico.hpp','radio_ble_esp.hpp',
                     'radio_udp_pico.hpp','radio_udp_esp.hpp','radio_provision.py','radio_ble_live.py','radio_udp_live.py',
                     'radio_udp.hpp','radio_ble.hpp','radio_lwipopts.h','radio_btstack_config.h',
                     'wave.hpp','wave_io.hpp','wave_run.cpp','wave.py','radio_ble.py','radio_udp.py',
                     'radio_udp.md','radio_ble.md','radio_serial.md','radio_stream.py','radio_upload_wifi.py',
                     'arduino_port.hpp','arduino_port.cpp'):
            assert (code / 'src/board_templates' / (name+'.in')).is_file()
        assert (code / 'web/communication-board-lab.js').is_file()
        for name in ('communication_board_dsp', 'communication_board_online', 'communication_online_ports', 'communication_online_run'):
            assert (code / 'src' / (name + '.py')).is_file()
        for template in ('online.cpp', 'online.py', 'batch.cpp', 'batch.py', 'batch_clock.hpp', 'esp_console.hpp', 'esp_uart.hpp', 'esp_loopback.cpp', 'pico_uart.hpp', 'link.cpp', 'link.py'):
            assert (code / 'src/board_templates' / (template + '.in')).is_file()
        for name in ('communication_workbench_v0412.py','communication_delivery_v0412.py'):
            assert (code / 'src' / name).is_file()
        for name in ('communication-scratch-v0412.css','communication-workbench-v0412.js','communication-workbench-plots-v0412.js','communication-workbench-v0412.css','communication-delivery-v0412.js','communication-delivery-v0412.css'):
            assert (code / 'web' / name).is_file()
        for name in ('communication_graph_v0411','communication_segments','communication_sensing_v0411'):
            assert (code / 'src' / (name+'.py')).is_file()
        for name in ('communication-graph-model-v0411.js','communication-graph-v0411.js','communication-graph-v0411.css'):
            assert (code / 'web' / name).is_file()
        for name in ('communication_receiver_v0410','communication_framing_v0410','communication_turbo','communication_experiment_v0410','communication_flow_v0410','communication_isac_v0410'):
            assert (code / 'src' / (name+'.py')).is_file()
        for name in ('receiver','framing','experiment','flow','views'):
            assert (code / 'web' / ('communication-'+name+'-v0410.js')).is_file()
        for name in ('communication_receiver_v049','communication_array_v049','communication_waveform_v049','communication_polar','communication_report_materials'):
            assert (code / ('src/'+name+'.py')).is_file()
        for name in ('communication_hopping.py', 'communication_ofdma.py'):
            assert (code / 'src' / name).is_file()
        for suite in ('test_communications_business', 'test_communications_wireless', 'test_communications_learning'):
            assert (code / 'scripts' / (suite + '.py')).is_file()
        for script in ('test_communications_alignment.js', 'test_communications_learning_ui.js', 'verify_communications_ui.js'):
            assert (code / 'scripts' / script).is_file()
        assert (code / 'config/model-providers.json').is_file()
        assert (code / 'assets/fonts/NotoSansSC-Regular.ttf').stat().st_size > 1000000
        assert (code / 'assets/fonts/OFL.txt').is_file()
        assert (code / 'config/report.json').is_file()
        assert (manifest_file.parent / 'LICENSE').is_file()
        env = os.environ.copy()
        env.update({'RS_AGENT_LLM_ENABLED': '0', 'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1'})
        with (log_dir / 'latest.log').open('w', encoding='utf-8') as log:
            def run(command):
                log.write('\nCOMMAND: ' + ' '.join(map(str, command)) + '\n')
                log.flush()
                subprocess.run(list(map(str, command)), cwd=code, env=env, stdout=log,
                               stderr=subprocess.STDOUT, check=True, timeout=300)
            run([sys.executable, '-m', 'venv', '.venv'])
            bin_dir = code / '.venv' / ('Scripts' if os.name == 'nt' else 'bin')
            python = bin_dir / ('python.exe' if os.name == 'nt' else 'python')
            run([python, '-m', 'pip', 'install', '-r', 'requirements-test.txt'])
            run([python, '-m', 'pip', 'check'])
            run([python, 'scripts/test_regressions.py'])
            run([python, 'scripts/verify_reproduction.py'])
            run([python, 'scripts/test_workbench.py'])
            run([python, 'scripts/test_studio.py'])
            run([python, 'scripts/test_diagnostics.py'])
            run([python, 'scripts/test_model_settings.py'])
            run([python, 'scripts/test_pdf_report.py'])
            run([python, 'scripts/test_report_history.py'])
            run([python, 'scripts/test_communications.py'])
            for suite in ('prediction', 'identification', 'capture_v070', 'ocean_replay'):
                run([python, 'scripts/test_'+suite+'.py'])
            run([python, '-m', 'unittest', 'discover', '-s', 'scripts', '-p', 'test_capstone*.py'])
            run([python, '-m', 'unittest', 'discover', '-s', 'scripts', '-p', 'test_knowledge*.py'])
            run([python, '-m', 'unittest', 'discover', '-s', 'scripts', '-p', 'test_communication_board*.py'])
            run([python, '-m', 'unittest', 'scripts.test_joint_validation', 'scripts.test_joint_calibration',
                 'scripts.test_joint_desktop', 'scripts.test_joint_recording', 'scripts.test_communication_wave_capture'])
            for name in ('copilot', 'link_diagnosis', 'study', 'instruments', 'bit_trace', 'analysis', 'measurements', 'notebook',
                         'research', 'instruments_v063', 'depth', 'capture', 'faults', 'training'):
                run([python, 'scripts/test_communication_'+name+'.py'])
            run([python, 'scripts/test_communications_advanced.py'])
            run([python, 'scripts/test_communications_experience.py'])
            run([python, 'scripts/test_communications_rf.py'])
            run([python, 'scripts/test_communications_business.py'])
            run([python, 'scripts/test_communications_wireless.py'])
            run([python, 'scripts/test_communications_learning.py'])
            for suite in ('closedloop','spatial','iq','experiments','v048_integration'):
                run([python, 'scripts/test_communications_'+suite+'.py'])
            for suite in sorted([*(code / 'scripts').glob('test_communications_*v049*.py'),*(code / 'scripts').glob('test_communications_*v0410*.py'),*(code / 'scripts').glob('test_communications_*v0411*.py'),*(code / 'scripts').glob('test_communications_*v0412*.py')]):
                run([python, str(suite)])
            run([python, 'scripts/benchmark_algorithms.py'])
            report['benchmark'] = json.loads((code / 'outputs/benchmark/summary.json').read_text(encoding='utf-8'))
            env['PATH'] = str(bin_dir) + os.pathsep + env.get('PATH', '')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            env['RS_AGENT_HOST'] = '127.0.0.1'
            env['RS_AGENT_PORT'] = str(port)
            server_log = (log_dir / 'server.log').open('w', encoding='utf-8')
            try:
                if os.name == 'nt':
                    command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                               '-File', 'scripts/start_server.ps1', '-HostName', '127.0.0.1', '-Port', str(port)]
                    options = {'creationflags': subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
                else:
                    command = ['bash', 'scripts/start_server.sh']
                    options = {'start_new_session': True}
                process = subprocess.Popen(command, cwd=code, env=env, stdout=server_log,
                                           stderr=subprocess.STDOUT, **options)
                run([python, 'scripts/smoke_deployment.py', '--base-url', f'http://127.0.0.1:{port}'])
                report['numpy'] = subprocess.check_output([str(python), '-c', 'import numpy; print(numpy.__version__)'], env=env, text=True).strip()
                report['status'] = 'passed'
                report['checks'] = ['archive_contents', 'sha256', 'fresh_venv_install', 'pip_check',
                                    'regression_suite', 'integration_suite', 'workbench_roundtrip', 'numerical_benchmark', 'real_startup_script',
                                    'health', 'application_version', 'web_assets', 'ocean_ui_assets', 'model_settings_api',
                                    'model_settings_acceptance', 'pdf_report_acceptance', 'report_history_acceptance', 'studio_acceptance', 'agent_pipeline', 'sse', 'csv_upload',
                                    'synthetic_audio_download', 'diagnostic_acceptance', 'communication_lab_acceptance',
                                    'communication_advanced_acceptance', 'communication_performance_sweep', 'communication_experience_acceptance', 'communication_rf_acceptance',
                                    'communication_business_acceptance', 'communication_wireless_acceptance', 'communication_learning_acceptance','communication_closedloop_acceptance','communication_spatial_acceptance',
                                    'communication_iq_acceptance','communication_experiments_acceptance','communication_v048_integration',
                                    'communication_v049_receiver','communication_v049_waveform','communication_v049_iq_roundtrip',
                                    'communication_v049_experiments','communication_v049_integration',
                                    'communication_v0410_receiver','communication_v0410_framing','communication_v0410_turbo','communication_v0410_harq',
                                    'communication_v0410_iq','communication_v0410_experiment','communication_v0410_flow_isac','communication_v0410_integration',
                                    'communication_v0411_graph','communication_v0411_segments','communication_v0411_cfar','communication_v0411_exports',
                                    'communication_v0412_workbench','communication_v0412_tools','communication_v0412_courses',
                                    'communication_v0412_delivery','communication_v0412_report','communication_v0412_integration',
                                    'board_source_export','board_host_reference','board_device_protocol',
                                    'communication_copilot','link_diagnosis','study_plan','workbench_study','virtual_instruments',
                                    'measurement_views','bit_trace','link_causes','lab_analysis','lab_notes','lab_report',
                                    'research','instruments_v063','depth','capture','faults','training','knowledge','capstone',
                                    'prediction','identification','capture_v070','ocean_replay',
                                    'joint_validation','joint_calibration','joint_desktop','joint_recording','wave_capture']
            finally:
                if process is not None and process.poll() is None:
                    if os.name == 'nt':
                        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], stdout=log, stderr=log, check=False)
                    else:
                        os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=15)
                server_log.close()
    finally:
        (output / f'verification-{platform.system().lower()}.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temp.cleanup()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
