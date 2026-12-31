"""Compile a sampled PWM/ADC channel and compare the captured receiver outputs."""
from pathlib import Path

import numpy as np

from src import communication_board_dsp as dsp
from src import communication_wave_dsp as wave
from src import communication_board_online as online
from src.communication_board_hardware import TEMPLATES


def _evm(original, observed):
    a,b = np.asarray(original),np.asarray(observed)
    return 100*float(np.linalg.norm(a-b)/np.linalg.norm(a))


def result(rows, fields, trace, info, valid):
    nodes = trace['nodes']
    source = [bit for b in rows if b['kind'] in online.SOURCES for bit in nodes[b['id']]]
    sink = nodes[rows[-1]['id']]
    def values(kind):
        return nodes[next(b['id'] for b in rows if b['kind']==kind)]
    mod = next(b for b in rows if b['kind'].startswith('mod_'))
    symbols = nodes[mod['id']]
    last = next(i-1 for i,b in enumerate(rows) if b['kind'].startswith('demod_'))
    first = last-1 if rows[last]['kind']=='board_equalizer' else next(i for i,b in enumerate(rows) if b['kind']=='board_sync')
    before,after = (_evm(symbols,nodes[rows[i]['id']]) for i in (first,last))
    sps,rate = fields[5],fields[1]
    sent = wave.pairs(wave.transmit(symbols,fields))
    trace['wave'] = {**info,'samples':values('wave_link'),'sent':sent,'sps':sps,'rate':rate,
                     'evm_before':before,'evm_after':after}
    errors = [i for i,(x,y) in enumerate(zip(source,sink,strict=True),1) if x!=y]
    trace['errors'] = errors
    delivered = bool(info['locked'] and valid)
    metrics = {'expected_frames':1,'received_frames':int(delivered),'lost_frames':int(not delivered),
               'compared_bits':len(source),'bit_errors':len(errors),'ber':len(errors)/len(source),
               'fer':float(bool(errors) or not delivered),'evm_percent':after,
               'business_crc_errors':int(not valid),'delivery_rate':float(delivered),
               'sample_rate':rate*sps,'symbol_count':len(symbols),'sync_score':info['score']}
    return {'trace':trace,'metrics':metrics,'nodes':nodes,'syndromes':trace['syndromes']}


def reference(compiled, fields):
    return replay(compiled, fields, None)


def nominal_frontend(sent, fields, *, quantized=False):
    """PWM duty, RC low-pass and ADC quantization at sub-symbol instants."""
    analog, raw = 0j,[]
    swing = fields[4]/100
    alpha = np.exp(-1/(.0001*fields[1]*fields[5]))
    for z in sent:
        duty = z*swing if quantized else complex(round(z.real*swing*512),round(z.imag*swing*512))/512
        analog = duty+(analog-duty)*alpha
        raw.append(complex(round(analog.real*2048),round(analog.imag*2048))/(2048*swing))
    return raw


def replay(compiled, fields, samples):
    """Repeat reception starting at the normalized ADC, before software impairments."""
    program = compiled['program']
    steps = online.steps(program)
    start = next(i for i,s in enumerate(steps) if s[1]=='wave_link')
    stop = next(i for i,s in enumerate(steps) if s[1].startswith('demod_'))
    model = steps[start-1][1]=='tx_identified_model'
    end = start-int(model)
    rrc = steps[end-1][1]=='board_rrc'
    symbols,tx,_ = dsp.run_steps(steps[:end-int(rrc)],fields,0,1,[])
    sent = wave.transmit(symbols,fields)
    if rrc:
        tx['nodes'][steps[end-1][0]] = wave.pairs(sent)
    if model:
        from src.identification import apply_model
        prediction = apply_model(program['blocks'][end]['params'],sent,{}).tolist()
        tx['nodes'][steps[end][0]] = wave.pairs(prediction)
    if samples is None:
        raw = prediction if model else nominal_frontend(sent, fields)
    else:
        pairs = np.asarray(samples, dtype=float)
        if pairs.shape != (len(sent),2) or not np.isfinite(pairs).all():
            raise ValueError('回放需要完整的归一化 ADC 双通道样本。')
        raw = [complex(i,q) for i,q in pairs]
    nodes,_,info = wave.process_wave(steps[start:stop],fields,raw,0,dsp.random_stream(fields,0,1,2))
    sink,rx,valid = dsp.run_steps(steps[stop:],fields,0,1,nodes[steps[stop-1][0]])
    trace = {'index':1,'attempt':1,'nodes':{**tx['nodes'],**nodes,**rx['nodes']},'timings_us':{},
             'syndromes':rx['syndromes'],'viterbi':rx['viterbi']}
    bridge = steps[start][0]
    trace['endpoints'] = {
        'tx':{'index':1,'attempt':1,'nodes':{**tx['nodes'],bridge:wave.pairs(sent)},'origin':'reference'},
        'rx':{'index':1,'attempt':1,'nodes':{**nodes,**rx['nodes']},'origin':'reference'}}
    report = result(program['blocks'],fields,trace,info,valid)
    return report,trace,(1,tx['source'],sink)


def adapt(files, entry, board, cpp):
    text = files[entry]
    if cpp:
        for name in ('wave.hpp','wave_io.hpp'):
            files[Path(entry).with_name(name).as_posix()] = (TEMPLATES/(name+'.in')).read_text('utf8')
        if board=='esp32s3':
            files['main/CMakeLists.txt'] = files['main/CMakeLists.txt'].replace('esp_timer)', 'esp_timer esp_adc esp_driver_ledc)')
        else:
            files['CMakeLists.txt'] = files['CMakeLists.txt'].replace('hardware_uart)','hardware_uart hardware_pwm hardware_adc)')
        text = text.replace('static bool run_steps(', '#include "wave.hpp"\nstatic bool run_steps(')
        text = text.replace('        } else if (kind == "attenuation") {',
            '        } else if (wave_step(kind, cfg, step, iq, noise)) {\n'
            '            if (!wave_ok) return false;\n        } else if (kind == "attenuation") {')
        # The sample path uses the same step table, console protocol and codecs as UART.
        # Keep only the command and DSP sections for the analog frontend.
        for begin,end in (('static int fault(', 'static Bytes unpack('),
                          ('static uint16_t word(', 'static Bytes interleave('),
                          ('                if (!port_open', '                run(nonce, cfg);')):
            text = text[:text.index(begin)]+text[text.index(end):]
        text = text[:text.index('struct Session {')]+(TEMPLATES/'wave_run.cpp.in').read_text('utf8')+text[text.index('static bool hex_field('):]
        text = text.replace('    bool port_open = false;\n','').replace('                session = nonce;',
            '                playback.clear(); replay_crc=0xffffffffu;\n'
            '                if (cfg[Probe]!=2) wave_open();\n                session = nonce;')
        text = text.replace('        } else if (!std::strcmp(command, "RUN")) {',
            '        } else if (!std::strcmp(command,"PART")) {\n'
            '            const char *key=next_field();\n'
            '            if (!key || token!=key || session!=nonce || !upload(nonce,cfg)) {\n'
            '                session.clear();\n'
            '                std::printf("RS050 {\\"type\\":\\"error\\",\\"nonce\\":\\"%s\\"}\\n",nonce);\n'
            '            }\n        } else if (!std::strcmp(command, "RUN")) {')
        text = text.replace('#include "board_uart.hpp"\n','')
        del files[Path(entry).with_name('board_uart.hpp').as_posix()]
        clock = Path(entry).with_name('batch_clock.hpp').as_posix()
        files[clock] = ''.join(line for line in files[clock].splitlines(True) if not line.startswith('static void '))
    else:
        config = text[text.index('def valid_hex('):]
        text = text[:text.index('def open_uart(')]
        text += Path(__file__).with_name('communication_wave_dsp.py').read_text('utf8').split('# The device generator')[0]
        text += (TEMPLATES/'wave.py.in').read_text('utf8')+'\n\n'
        config = config.replace('            session = nonce',
            '            playback.clear()\n            crc = 0xffffffff\n'
            '            if cfg[26]!=2:\n                wave_open()\n            session = nonce')
        config = config.replace("        elif command == 'RUN':",
            "        elif command == 'PART':\n"
            "            if cfg is None or cfg[26]!=2 or len(fields)!=5 or nonce!=session or fields[2]!=token:\n"
            "                send(nonce,'error')\n                continue\n"
            "            try:\n                crc = upload(nonce,cfg,crc,fields)\n"
            "            except ValueError:\n                cfg=None\n                send(nonce,'error')\n"
            "        elif command == 'RUN':")
        config = config.replace("            if ROLE != 'single' and port is None:\n                port = open_uart()\n",'')
        text += config
    files[entry] = text
