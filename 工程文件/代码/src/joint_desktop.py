"""Run freshly generated receiver code on a local PC with a frozen ADC vector."""
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

from src import communication_board_codegen as codegen
from src import communication_board_wave as wave
from src import communication_online_ports as ports
from src.communication_online_run import merge_traces


# Only replace I/O. Neither imported sources nor uploaded executables run here.
_IO = """
static void wave_open() {}
static bool exchange(Symbols &data,unsigned,unsigned,double,unsigned &) {
    if (!std::strcmp(role,"tx")) return true;
    FILE *in = std::fopen("adc.txt","r");
    if (!in) return false;
    double i,q;
    for (auto &z:data) {
        if (std::fscanf(in,"%lf%lf",&i,&q)!=2) { std::fclose(in); return false; }
        z=IQ(i,q);
    }
    std::fclose(in);
    return true;
}
"""
_CLOCK = """
#include <chrono>
static uint64_t host_us() {
    return std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
static uint32_t clock_ms(){return uint32_t(host_us()/1000);}
"""
_PY = """
time.ticks_ms = lambda: time.monotonic_ns() // 1000000
time.ticks_diff = lambda x,y: x-y
def wave_open(): pass
def exchange(samples,count,sps,rate,swing,guard):
    if ROLE == 'tx': return samples,0,None
    with open('adc.txt') as f:
        return [complex(*map(float,row.split())) for row in f],0,None

"""


def _run(args, folder, commands='', timeout=20):
    try:
        r = subprocess.run(args,cwd=folder,input=commands,capture_output=True,timeout=timeout,
                           encoding='utf-8',errors='replace')
    except subprocess.TimeoutExpired:
        raise ValueError('桌面固件执行超时。') from None
    if r.returncode:
        raise ValueError('桌面固件运行失败  '+r.stderr[-600:])
    return r.stdout


def _endpoint(ep, root, nonce):
    source = ep['files'][ep['entry_file']]
    if ep['language']=='cpp':
        compiler = shutil.which('g++')
        if not compiler:
            raise ValueError('请安装支持 C++17 的 g++ 并加入 PATH。')
        for name,text in {'main.cpp':source.replace('return clock_ms() * 1000;', 'return uint32_t(host_us());'),
                          'wave.hpp':ep['files']['wave.hpp'], 'wave_io.hpp':_IO,
                          'pico/stdlib.h':'void stdio_init_all(){}','hardware/uart.h':'',
                          'batch_clock.hpp':_CLOCK}.items():
            path = root/name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding='utf8')
        exe = str(root/'receiver.exe')
        _run([compiler,'-std=c++17','-I.','main.cpp','-o',exe],root,timeout=60)
        args = [exe]
    else:
        marker = "if __name__ == '__main__':"
        (root/'main.py').write_text(source.replace(marker,_PY+marker),encoding='utf8')
        args = [sys.executable,'-I','-B','main.py']
    lines = ports.commands(ep,nonce)
    output = _run(args,root,'\n'.join(lines)+'\n')
    messages = iter(json.loads(row[6:]) for row in output.splitlines() if row.startswith('RS050 '))
    hello = ports._record(messages,'hello')
    ack = ports._record(messages,'configured')
    if hello['artifact_id']!=ep['artifact_id'] or ack['token']!=lines[2].split()[-1]:
        raise ValueError('请重新生成桌面固件。')
    if ep['role']=='rx':
        ports._record(messages,'ready')
    _,trace,done = ports._collect(messages,ep)
    if not trace or not done['ok']:
        raise ValueError('桌面固件缺少采样结果。')
    return trace,done


def run(program,samples,language):
    """Use Pico sources as portable desktop targets. The device entry is generated here."""
    from src.joint_validation import record
    if language not in ('cpp','micropython'):
        raise ValueError('请选择桌面固件语言。')
    target = dict(language=language,board='pico')
    p = codegen.generate(program,language,'pico',{'tx':target,'rx':target})
    if p['preflight']['medium']!='wave':
        raise ValueError('请先选择一份 PWM 与 ADC 采样。')
    data = np.asarray(samples, dtype=float)
    if data.shape!=(p['preflight']['samples'],2) or not np.isfinite(data).all():
        raise ValueError('当前工程与回放采样长度或格式不符。')
    nonce = secrets.token_hex(6)
    with TemporaryDirectory(prefix='diting-') as folder:
        root = Path(folder)
        np.savetxt(root/'adc.txt',data,fmt='%.17g')
        if 'endpoints' in p:
            tx,_ = _endpoint(p['endpoints']['tx'],root,nonce)
            rx,done = _endpoint(p['endpoints']['rx'],root,nonce)
            trace = merge_traces(tx,rx)
            info = rx['wave']
        else:
            trace,done = _endpoint(p,root,nonce)
            info = trace['wave']
    actual = wave.result(p['steps'],p['wire_config'],trace,info,done['valid'])
    actual.update(artifact_id=p['artifact_id'],status='ok' if info['locked'] else 'unlocked')
    actual['metrics']['elapsed_ms'] = done['ms']
    out = record(p,actual,origin='desktop')
    out['replay_samples'] = data.tolist()
    out['runtime'] = 'C++17  g++' if language=='cpp' else 'MicroPython 源码  CPython 模拟外设'
    return out
