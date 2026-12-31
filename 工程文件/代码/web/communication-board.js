/* Keep hardware operations tied to the exact generated program and selected USB device. */
window.createCommunicationBoard = function (core, ctx) {
  'use strict';
  const {root, byId, get, esc} = core;
  const panel = byId('cmBoardPanel');
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.id = 'cmBoardOpen';
  toggle.textContent = '🔌 开发板';
  toggle.setAttribute('aria-controls', panel.id);
  toggle.setAttribute('aria-expanded', 'false');
  byId('cmRun').after(toggle);

  const field = id => byId('cmBoard' + id);
  const hardware = window.createCommunicationBoardHardware(core,field);
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  let generated = null, build = null, measured = null, inventory = null;
  let generation = 0, refreshId = 0, timer = 0, signature = '', working = false, pending = false;
  let issueIds = [], currentFile = '', probeId = '';
  const roles = ['tx','rx'];
  const roleName = {tx:'发送端', rx:'接收端'};
  const builds = {tx:null, rx:null};
  const panes = ['Code','Device','Live','Observe','Analysis'];
  const scroll = {};
  let pane = 'Code', playback = null, online = false;
  let firmware = '', previousArtifact = '', synced = '', lastContext = null;
  let boundDevices = '';
  let batchIndex = 0, focusTimeline = false;
  let joint;
  const paired = hardware.pair;
  const choice = (role = '') => ({language:field(role+'Language').value, board:field(role+'Target').value});
  const target = () => paired() ? {targets:{tx:choice('tx'), rx:choice('rx')}} : choice();
  const isCpp = () => choice().language === 'cpp';
  const isEsp = board => board === 'esp32s3';
  const serialFlash = board => isEsp(board) || hardware.platform(board);
  const statusName = {ok:'通过', timeout:'接收超时', crc_error:'CRC 错误', sequence_error:'序号不匹配',
    length_error:'有效位数不匹配', frame_error:'帧头错误'};
  const pins = board => ({esp32s3:['GPIO17','GPIO18'],nucleo_f446re:['D8 (PA9)','D2 (PA10)'],
    arduino_nano_esp32:['D8 (GPIO17)','D9 (GPIO18)']}[board] || ['GP0','GP1']);
  function setupHint(c) {
    if (c.board==='nucleo_f446re') return '连接板载 ST-LINK USB，选择虚拟串口。PlatformIO 通过 ST-LINK 烧录。';
    if (c.board==='arduino_nano_esp32') return '连接原生 USB CDC 串口，保留 Arduino 原厂引导。PlatformIO 通过 DFU 烧录。';
    if (isEsp(c.board)) return c.language === 'cpp' ? '从 ESP-IDF 终端启动工作台。选择 USB 转 UART 端口写入 BIN。' :
      '安装 ESP32_GENERIC_S3 解释器后，通过固件控制台对应的 USB 串口上传 main.py。';
    return c.language === 'cpp' ? '按住 BOOTSEL 接入 USB，选择启动盘写入 UF2，再选择运行态串口。' :
      '首次安装时按住 BOOTSEL 接入 USB，将本板的 MicroPython UF2 复制到 RPI-RP2 盘。';
  }
  const cardFor = id => id === 'graph' ? root.querySelector('.cm-scratch-parallel') :
    [...byId('cmProgram').querySelectorAll('[data-cm-id]')].find(el => el.dataset.cmId === id);
  const device = (role = '') => inventory?.devices.find(d => d.id === field(role+'Device').value);
  function accepts(d, board) {
    if (!d) return false;
    if (d.kind === 'bootsel') return !serialFlash(board);
    if (hardware.platform(board)) return d.kind==='serial' && d.family===board;
    return d.kind === 'serial' && (!d.family || d.family === (isEsp(board) ? 'esp32s3' : 'pico'));
  }
  function writable(d, c, firmware) {
    return accepts(d, c.board) && (c.language === 'cpp' ?
      (firmware || hardware.platform(c.board)) && d.kind === (serialFlash(c.board) ? 'serial' : 'bootsel') : d.kind === 'serial');
  }
  const status = message => {field('Status').textContent = message;};
  const nameFor = id => get().definitions[get().program?.blocks.find(b => b.id === id)?.kind]?.label || id;
  const deviceIds = () => paired() ?
    {device_ids:Object.fromEntries(roles.map(role=>[role,device(role)?.id || '']))} : {device_id:device()?.id || ''};
  const currentProject = () => playback && pane==='Observe' ? playback.project : generated;
  const currentMeasurement = () => playback && pane==='Observe' ? playback.result : measured;
  const settingsKey = settings => JSON.stringify(Object.entries(settings).sort(([a],[b])=>a.localeCompare(b)));
  const presetGroups = [
    ['独立运行','board_auto_'], ['波形处理','board_scope_'], ['无线发现','board_wifi_'], ['蓝牙监测','board_ble_'],
    ['实物通信','board_hw_'], ['在线实验','board_live_'], ['双板收发','board_link_'], ['单板实验','board_']
  ];
  const presets = Object.entries(get().catalog?.presets || {});
  field('Preset').innerHTML = presetGroups.map(([label,prefix],index) => {
    const matches = presets.filter(([key])=>key.startsWith(prefix) &&
      !presetGroups.slice(0,index).some(([,other])=>key.startsWith(other)));
    return matches.length ? '<optgroup label="'+label+'">'+matches.map(([key,p])=>
      '<option value="'+esc(key)+'">'+esc(p.label)+'</option>').join('')+'</optgroup>' : '';
  }).join('');

  function autonomous() {
    const trigger=field('Trigger').value;
    return trigger ? {autonomous:{trigger,period_ms:Number(field('Period').value || 1000)}} : {};
  }
  function payload() {
    const {document_schema, name, program, graph, tools} = ctx.documentValue();
    return {document: {document_schema, name, program, graph, tools}, ...target(), ...autonomous(), ...(online ? {online:true} : {})};
  }
  async function request(action, data, binary = false) {
    const response = await fetch('/api/communications/board-' + action, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
    });
    if (!response.ok) {
      const info = await response.json();
      const error = new Error(info.error || '开发板请求失败（HTTP ' + response.status + '）');
      error.blockIds = info.block_ids || [];
      throw error;
    }
    return binary ? response.blob() : response.json();
  }
  function issues(ids) {
    issueIds = ids;
    root.querySelectorAll('.cm-board-issue').forEach(el => el.classList.remove('cm-board-issue'));
    for (const id of ids) cardFor(id)?.classList.add('cm-board-issue');
    field('Issues').innerHTML = ids.map(id => '<button type="button" data-board-issue="' + esc(id) + '">定位 ' +
      esc(id === 'graph' ? '并行接收' : nameFor(id)) + '</button>').join('');
  }
  function report(error) {
    status(error.message);
    issues(ctx.meta().graph && !generated ? ['graph'] : (error.blockIds || []));
  }
  function buttons() {
    const locked = working || get().busy;
    toggle.disabled = locked;
    for (const id of ['Language','Target','Load','Preset','File','Generate','Device','Refresh']) field(id).disabled = locked;
    field('Refresh').disabled = locked || !local;
    field('Export').disabled = locked || !generated;
    field('Generate').disabled = locked || pending || get().program.blocks.some(b=>b.kind==='tx_identified_model');
    const pair = paired();
    const targets = pane==='Code' || pane==='Device';
    field('SingleTargets').hidden = !targets || pair;
    field('SingleDevice').hidden = pair;
    field('PairTargets').hidden = !targets || !pair;
    field('Presets').hidden = pane!=='Code';
    field('DeployActions').hidden = pane!=='Device';
    field('Diagram').hidden = pane!=='Device' || !generated || !field('Diagram').innerHTML;
    field('Auto').hidden = pane!=='Code' || !hardware.standalone();
    field('Trigger').disabled = locked || get().program.blocks.some(b=>b.kind==='board_button');
    field('Period').disabled = locked;
    field('PeriodWrap').hidden = field('Trigger').value!=='periodic';
    field('AutoGuide').hidden = !targets || !generated?.autonomous;
    field('Preflight').hidden = !targets || !generated?.preflight;
    field('Capture').hidden = !generated?.online || !hardware.wave();
    field('Log').hidden=!generated?.autonomous || !field('Log').innerHTML;
    field('Hardware').hidden = pane!=='Device' || !generated?.hardware;
    hardware.showSettings(pane==='Code');
    field('Language').disabled=locked || hardware.locked('');
    field('CodeActions').hidden = !generated;
    field('ToLive').hidden = !pair && !generated?.online;
    field('Basis').hidden = !generated || !!(pane==='Observe' && playback);
    field('Check').hidden = !generated?.online;
    field('Check').disabled = locked || !local || !generated?.online;
    field('Build').hidden = pair || !isCpp();
    field('Deploy').hidden = pair;
    field('Build').disabled = locked || !local || !generated || pair;
    field('Deploy').disabled = locked || !local || !generated || !writable(device(), choice(), build);
    deploymentLabels('',build);
    field('Firmware').hidden = pair || !build;
    field('CppSetup').hidden = pair || !isCpp();
    field('MicroSetup').hidden = pair || isCpp();
    field('CppHint').textContent = field('MicroHint').textContent = setupHint(choice());
    field('FirmwareHelp').href = 'https://micropython.org/download/' +
      ({pico:'RPI_PICO',pico_w:'RPI_PICO_W',esp32s3:'ESP32_GENERIC_S3'}[choice().board]) + '/';
    field('Measure').textContent = generated?.hardware?.medium==='wave' ? '采集并回读' : pair ? '运行双板实验' : '运行并回读';
    const ready = role => device(role)?.kind === 'serial' && accepts(device(role), choice(role).board);
    field('Measure').disabled = locked || !local || !generated || (pair ?
      !roles.every(ready) || device('tx')?.id === device('rx')?.id : !ready(''));
    if (pair) for (const role of roles) {
      const c = choice(role), cpp = c.language === 'cpp';
      for (const name of ['Target','Language','Device']) field(role+name).disabled = locked;
      field(role+'Language').disabled = locked || hardware.locked(role);
      field(role+'DevicePane').hidden = pane!=='Device';
      field(role+'Export').hidden = pane==='Device';
      field(role+'Export').disabled = locked || !generated;
      field(role+'Build').hidden = !cpp;
      field(role+'Build').disabled = locked || !local || !generated;
      field(role+'Deploy').disabled = locked || !local || !generated || device('tx')?.id===device('rx')?.id || !writable(device(role), c, builds[role]);
      deploymentLabels(role,builds[role]);
      field(role+'Firmware').hidden = !builds[role];
      field(role+'Setup').textContent = setupHint(c);
    }
    const auto=!!generated?.autonomous;
    field('Check').hidden ||= auto;
    field('Check').textContent = hardware.radio() ? '发现配对与自检' : '连接自检';
    field('Measure').hidden = auto;
    field('Records').hidden = !auto;
    field('Records').disabled = field('Measure').disabled;
    field('CaptureRef').disabled=locked || !generated?.online;
    field('CaptureRun').disabled=field('Measure').disabled;
    const replay=playback && pane==='Observe';
    workspace.endpoints(!replay && pane!=='Analysis',locked,local);
    lab.buttons(locked || auto, !field('Measure').disabled);
    field('ToLive').hidden ||= auto;
  }
  function deploymentLabels(role,built) {
    const c=choice(role), platform=hardware.platform(c.board);
    field(role+'Build').textContent=platform?'PlatformIO 编译':'编译固件';
    field(role+'Deploy').textContent=c.language!=='cpp'?'上传程序':platform && !built?'编译并烧录':'烧录固件';
  }
  function sampleText(samples, iq) {
    const limit = iq ? 8 : 64;
    const shown = samples.slice(0, limit);
    const text = iq ? shown.map(([i,q]) => '(' + i.toFixed(4) + ', ' + q.toFixed(4) + ')').join(' ') : shown.join(' ');
    return samples.length > limit ? text + ' …（共 ' + samples.length + ' 个）' : text;
  }
  function drawSymbols(reference, actual, index) {
    const scale = 73 / Math.max(1,...reference.concat(actual || []).flat().map(Math.abs));
    const x = i => 100 + i * scale, y = q => 87 - q * scale;
    const dots = (samples, color, radius, fill) => {
      const seen = new Set();
      return samples.map(([i,q]) => {
        const key = x(i).toFixed(1) + ',' + y(q).toFixed(1);
        if (seen.has(key)) return '';
        seen.add(key);
        return '<circle cx="' + x(i) + '" cy="' + y(q) + '" r="' + radius + '" stroke="' + color + '" stroke-width="2" fill="' + fill + '"/>';
      }).join('');
    };
    field('Scatter').innerHTML = '<path d="M12 87H188 M100 9V165" fill="none" stroke="#a0b9cc"/><text x="184" y="82">I</text><text x="106" y="15">Q</text>' +
      dots(reference, '#7455ad', 4, 'none') + dots(actual || [], '#19796f', 2, '#19796f') +
      dots([reference[index] || actual?.[index]].filter(Boolean), '#c57429', 7, 'none') +
      '<text x="12" y="180" xml:space="preserve">紫圈 电脑参考' + (actual ? '  绿点 板端' : '') + '  橙圈 当前符号</text>';
  }
  function decodedText(bits) {
    const bytes = new Uint8Array(bits.length / 8);
    bits.forEach((bit, index) => {bytes[index >> 3] |= bit << (7 - index % 8);});
    return new TextDecoder('utf-8', {ignoreBOM:true}).decode(bytes);
  }
  function inspectNode(step, index, result, previous) {
    const values = result?.nodes?.[step.id];
    if (!values?.length) return currentMeasurement() ? '本次未收到样本' : '待板端实测';
    if (Array.isArray(values[0])) {
      if (!values[index]) return '当前序号无样本';
      const [i,q] = values[index];
      const decision = step.kind==='mod_qpsk' || (!currentProject()?.online && step.format==='iq')
        ? '  判决比特 ' + Number(i < 0) + Number(q < 0) : '';
      return 'I = ' + i.toFixed(6) + '  Q = ' + q.toFixed(6) + decision;
    }
    if (step.kind === 'hamming_decode') {
      const word = previous && result.nodes[previous.id]?.slice(7 * index, 7 * index + 7);
      const syndrome = result.syndromes?.[step.id]?.[index];
      if (!word || syndrome === undefined) return '等待码字回读';
      const data = values.slice(4 * index, 4 * index + 4);
      return '收到 ' + word.join('') + '  综合征 ' + syndrome + (syndrome ? '  纠正第 ' + syndrome + ' 位' : '  原样通过') + '  数据 ' + data.join('');
    }
    if (step.kind === 'conv_decode') {
      const costs = result.viterbi?.[step.id]?.[index];
      return costs ? '状态 00 / 01 / 10 / 11 的路径度量  '+costs.join(' / ') : '当前记录未采集路径度量';
    }
    if (step.kind === 'bit_flip' && previous && result.nodes[previous.id]) {
      const start = (step.codeword - 1) * 7;
      return '码字 ' + step.codeword + '  第 ' + step.position + ' 位  ' +
        result.nodes[previous.id].slice(start, start + 7).join('') + ' → ' + values.slice(start, start + 7).join('');
    }
    return decodedText(values);
  }
  function viewOutput(result, project) {
    if (!result) return null;
    if (result.trace?.nodes) return result.trace;
    if (project.online && result.frames) return null;
    return result;
  }
  function probe() {
    const project = currentProject(), actual = currentMeasurement();
    const id = playback && pane==='Observe' ? field('ReplayNode').value : get().selectedId;
    const steps = project?.steps || [], position = steps.findIndex(s=>s.id===id);
    const step = steps[position], previous = steps[position-1];
    field('Probe').hidden = !step || !['Code','Device','Observe'].includes(pane);
    if (field('Probe').hidden) return;
    const referenceData = project.batch_reference || project.expected;
    const reference = viewOutput(referenceData,project);
    const measuredData = viewOutput(actual,project);
    const visible = field('BatchSource').value==='device' ? measuredData : reference;
    const shown = visible || reference || measuredData;
    const online = !!project.online;
    const trace = shown?.wave?.window?.index || shown?.index;
    const title = trace ? ' 第 '+trace+' 帧 第 '+shown.attempt+' 次' : project.batch_config && !online ? ' 首帧' : '';
    field('NodeTitle').textContent = (step.label || step.kind || id)+title+' 输出';
    const sample = reference?.nodes?.[id], output = measuredData?.nodes?.[id];
    const values = shown?.nodes?.[id] || sample || output || [];
    const iq = Array.isArray(values[0]);
    const framesDiffer = reference?.index && measuredData?.index &&
      (reference.index!==measuredData.index || reference.attempt!==measuredData.attempt);
    const origin = (trace, list) => list?.length ?
      (framesDiffer?'第 '+trace.index+' 帧 第 '+trace.attempt+' 次  ':'')+sampleText(list,Array.isArray(list[0])) : '当前记录未采集';
    field('Expected').textContent = origin(reference,sample);
    field('Actual').textContent = output?.length ? origin(measuredData,output) : actual ? '本次未收到样本' : '待板端实测';
    const input = previous && shown?.nodes?.[previous.id];
    field('InputTitle').hidden = field('NodeInput').hidden = !online || !input?.length;
    if (input?.length) field('NodeInput').textContent = sampleText(input,Array.isArray(input[0]));
    field('ProbeActions').hidden = !online;
    field('Prior').disabled = !previous;
    field('Next').disabled = !steps[position+1];
    field('LocateTrace').disabled = !project.source_map?.[id] || !project.files;
    field('ReplayCode').hidden = true;
    const sources = steps.filter(b=>['text','pn_bits','random_bits','bit_pattern'].includes(b.kind));
    const text = step.kind==='text' || (step.kind==='sink' && sources.length && sources.every(b=>b.kind==='text'));
    const hamming = step.kind==='hamming_decode', viterbi = step.kind==='conv_decode';
    const count = hamming ? shown?.syndromes?.[id]?.length : viterbi ? shown?.viterbi?.[id]?.length : iq ? values.length : 1;
    if (probeId!==id) field('Index').value=1;
    probeId=id;
    const index=Math.max(1,Math.min(count || 1,Math.trunc(Number(field('Index').value)) || 1))-1;
    field('Index').max=count || 1;
    field('Index').value=index+1;
    field('Symbols').hidden = !iq || step.kind==='wave_link';
    if (!field('Symbols').hidden) drawSymbols(sample || [],output,index);
    field('IndexLabel').hidden = !count || !(iq || hamming || viterbi);
    field('IndexName').textContent = (hamming?'码字序号':viterbi?'译码步数':step.kind==='wave_link'?'第几个采样点':'符号序号')+'（共 '+(count||0)+'）';
    field('Observation').hidden = !(iq || hamming || viterbi || text || step.kind==='bit_flip');
    if (!field('Observation').hidden) {
      field('ObservationTitle').textContent = '电脑参考  '+(step.kind==='wave_link'?'采样坐标':iq?'星座坐标':hamming?'译码过程':viterbi?'Viterbi 路径度量':text?'UTF-8 文字':'软件注错');
      field('ReferenceDetail').textContent = inspectNode(step,index,reference,previous);
      field('MeasuredDetail').textContent = inspectNode(step,index,measuredData,previous);
    }
  }
  function inspectBlock(id) {
    if (playback && pane==='Observe') {
      field('ReplayNode').value=id;
      probe();
    } else core.selectBlock(id);
    field('Probe').scrollIntoView({block:'nearest'});
  }
  function neighbor(direction) {
    const steps=currentProject().steps;
    const id=playback && pane==='Observe'?field('ReplayNode').value:get().selectedId;
    const next=steps[steps.findIndex(s=>s.id===id)+direction];
    if (next) inspectBlock(next.id);
  }
  field('Prior').onclick=()=>neighbor(-1);
  field('Next').onclick=()=>neighbor(1);
  field('ReplayNode').onchange=probe;
  field('LocateTrace').onclick=()=>{
    if (playback && pane==='Observe') {
      const range=playback.project.source_map[field('ReplayNode').value];
      const file=playback.project.files[range.file];
      field('ReplayCode').textContent=range.file+'\n'+file.split('\n').slice(range.start-1,range.end).join('\n');
      field('ReplayCode').hidden=false;
    } else {
      switchPane('Code');
      selectSource(true);
      field('Code').scrollIntoView({block:'nearest'});
    }
  };
  field('Index').onchange = probe;
  function showMeasurement() {
    showBatch();
    field('Result').hidden = !measured;
    const frame = measured?.frame;
    field('Frame').hidden = !frame;
    if (frame) {
      const check = frame.crc_ok === null ? '待完整收帧' : frame.crc_ok ? '通过' : '错误';
      const seq = frame.rx_sequence != null && frame.rx_sequence !== frame.sequence ? '  收到帧 '+frame.rx_sequence : '';
      const checksum = frame.crc16 == null ? '' : '  0x'+frame.crc16.toString(16).toUpperCase().padStart(4,'0');
      field('Frame').innerHTML = '<strong>帧 ' + esc(String(frame.sequence)+seq) + '  ' + esc(statusName[frame.status]) +
        '  CRC ' + check + esc(checksum) + '</strong><p>发送  ' + esc(sampleText(frame.sent, false)) +
        '</p><p>接收  ' + (frame.received ? esc(sampleText(frame.received, false)) : '本帧未交付') + '</p>';
    }
    if (measured) {
      const m = measured.metrics;
      const metrics = [
        ['收到帧数', m.received_frames + ' / ' + m.expected_frames],
        ['丢帧数', String(m.lost_frames)],
        ['误比特 / 比较位数', m.compared_bits ? m.bit_errors + ' / ' + m.compared_bits : '无可比较数据'],
        ['误码率 BER', m.compared_bits ? (100 * m.ber).toPrecision(4) + '%' : '无可比较数据']
      ];
      field('Metrics').innerHTML = metrics.map(([k,v]) => '<div><dt>' + esc(k) + '</dt><dd>' + esc(v) + '</dd></div>').join('');
    }
    probe();
  }
  const eventNames = {source:'生成信源', send:'发送 DATA', flip:'翻转一位后发送 DATA', drop_data:'丢弃 DATA',
    received:'收到 DATA，CRC 通过', crc_error:'CRC 错误', deliver:'交付信宿', duplicate:'识别重复帧',
    ack_sent:'回送 ACK', drop_ack:'丢弃 ACK', acked:'收到匹配的 ACK', timeout:'等待 ACK 超时', exhausted:'重传次数耗尽',
    biz_error:'业务 CRC 校验失败'};
  function batchData() {
    const actual = currentMeasurement();
    return field('BatchSource').value==='device' && actual?.frames ? actual : currentProject()?.batch_reference;
  }
  function showBatch() {
    const project = currentProject(), actual = currentMeasurement();
    if (pane==='Observe') joint.observe(currentRecord());
    const offline = !!playback && pane==='Observe';
    field('ReplayBanner').hidden = !offline;
    field('ReplayNodes').hidden = !offline || !project.steps?.length;
    field('ReplayParams').hidden = !offline || !Object.keys(playback.settings || {}).length;
    field('ReplayProgram').hidden = !offline || !playback.document;
    field('Pack').disabled=field('Report').disabled=field('PinA').disabled=field('PinB').disabled=!project;
    field('Trace').hidden = field('ReplayMetrics').hidden = true;
    field('WaveCompare').hidden=true;
    field('ObserveHint').textContent = !project ? '载入开发板示例，或导入实验记录。' : '';
    const data = batchData();
    field('Batch').hidden = !data;
    if (!data) {
      const compare=!!(actual?.trace?.wave && project?.expected?.trace?.wave);
      field('WaveCompare').hidden=!compare;
      field('WaveSource').value=field('BatchSource').value;
      const selected=compare && field('WaveSource').value==='reference' ? project.expected : actual || project?.expected;
      if (project?.online) lab.drawTrace(project,selected);
      const m = selected?.metrics;
      if (m) {
        field('ReplayMetrics').hidden = false;
        field('ReplayMetrics').innerHTML = '<div><dt>比较位数</dt><dd>'+esc(String(m.compared_bits ?? '—'))+
          '</dd></div><div><dt>误码率 BER</dt><dd>'+(m.ber==null?'无可比较位':(m.ber*100).toPrecision(4)+'%')+'</dd></div>';
      }
      if (focusTimeline && selected?.trace?.wave) {
        focusTimeline=false;
        field('Wave').scrollIntoView({block:'start'});
      }
      return;
    }
    const selector = field('BatchSource');
    selector.querySelector('option[value=device]').disabled = !actual?.frames;
    selector.disabled = !actual?.frames || !project.batch_reference;
    if (!actual?.frames) selector.value = 'reference';
    const m = data.metrics, rate = v => v==null?'—':(100*v).toFixed(2)+'%';
    const stats = [['首次交付率',rate(m.first_success_rate)],['最终交付率',rate(m.delivery_rate)],
      ['交付帧',m.received_frames+' / '+m.expected_frames],['发送尝试 / 重传',m.attempts+' / '+m.retransmissions],
      ['CRC 错误 / 重复帧',m.crc_errors+' / '+m.duplicates],['确认帧 / 耗尽帧',m.confirmed_frames+' / '+m.exhausted_frames],
      ['误比特 / 比较位数',m.bit_errors+' / '+m.compared_bits],['交付 BER',m.ber == null ? '无可比较位' : rate(m.ber)],
      [data === actual ? '实测有效吞吐率' : '参考有效吞吐率',m.goodput_bps == null ? '待计时' : Number(m.goodput_bps).toFixed(1)+' bit/s']];
    if (project.online || 'fer' in m) {
      stats.push(['误帧率 FER',m.fer==null?'—':rate(m.fer)],
        ['平均重传次数',m.expected_frames?(m.retransmissions/m.expected_frames).toFixed(3)+' 次/帧':'—'],
        ['平均 ACK 往返时间',m.ack_ms==null?'—':Number(m.ack_ms).toFixed(2)+' ms'],
        ['探针帧 EVM',m.evm_percent==null?'—':Number(m.evm_percent).toFixed(3)+'%'],
        ['业务 CRC 错误',m.business_crc_errors ?? '—']);
    }
    field('BatchMetrics').innerHTML = stats.map(([k,v])=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(String(v))+'</dd></div>').join('');
    batchIndex = Math.min(batchIndex, data.frames.length-1);
    field('BatchGrid').innerHTML = data.frames.map((row,i) => {
      const state = !row.delivered ? 'lost' : row.attempts>1 ? 'retried' : faulty(row) ? 'damaged' : 'delivered';
      const label = '第 '+row.index+' 帧  '+(!row.delivered?'丢帧':row.attempts>1?'交付，发生重传':faulty(row)?'已交付，有异常':'首次交付');
      return '<button type="button" data-batch-index="'+i+'" class="'+state+'" aria-pressed="'+(i===batchIndex)+
        '" aria-label="'+esc(label)+'" title="'+esc(label)+'">'+row.index+'</button>';
    }).join('');
    const row = data.frames[batchIndex];
    field('BatchSelected').textContent = '第 '+row.index+' 帧  序号 '+row.sequence+'  尝试 '+row.attempts+' 次  '+
      (row.delivered?'已交付':'丢帧')+(project.batch_config?.arq ? (row.confirmed?'  已确认':'  确认超时') : '');
    field('BatchEvents').innerHTML = row.events.map(e=>'<li><span>'+(e.role==='tx'?'发送端':'接收端')+
      (e.attempt?'  第 '+Number(e.attempt)+' 次':'')+'</span> '+esc(eventNames[e.event] || e.event)+
      ' <small>'+Number(e.ms).toFixed(1)+' ms'+(e.rtt_ms==null?'':'  往返 '+Number(e.rtt_ms).toFixed(1)+' ms')+'</small></li>').join('');
    field('FirstIssue').disabled = !data.frames.some(faulty);
    field('TraceFrame').hidden = !data.trace;
    field('Pins').hidden = !project.online || offline;
    lab.drawTrace(project,data,row);
    if (focusTimeline) {
      focusTimeline = false;
      field('Batch').scrollIntoView({block:'start'});
      field('BatchGrid').querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
    }
  }
  field('BatchGrid').onclick = e => {
    const button = e.target.closest('[data-batch-index]');
    if (!button) return;
    batchIndex = Number(button.dataset.batchIndex);
    showBatch();
    field('BatchGrid').querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
  };
  function faulty(row) {
    return !row.delivered || row.attempts>1 || row.bit_errors>0 || row.anomaly ||
      (row.source_hex && row.sink_hex && row.sink_hex!==row.source_hex) ||
      row.events.some(e=>['flip','crc_error','drop_data','drop_ack','timeout','exhausted','biz_error'].includes(e.event));
  }
  function jumpFrame(index) {
    if (index<0) return;
    batchIndex=index;
    showBatch();
    field('BatchGrid').querySelector('[aria-pressed=true]')?.focus();
  }
  field('FirstIssue').onclick = () => jumpFrame(batchData().frames.findIndex(faulty));
  field('TraceFrame').onclick = () => jumpFrame(batchData().frames.findIndex(r=>r.index===batchData().trace.index));
  field('Pins').onclick = () => lab.chooseTrace(batchData().frames[batchIndex].index);
  field('BatchSource').onchange = () => {showBatch(); probe();};
  field('WaveSource').onchange = () => {
    field('BatchSource').value=field('WaveSource').value;
    showBatch();
    probe();
  };
  field('BatchCsv').onclick = () => {
    const data = batchData();
    if (!data) return;
    const rows = [['记录来源','逻辑帧','线上序号','尝试次数','首次交付尝试','交付','确认','信源HEX','信宿HEX','收发事件']];
    for (const f of data.frames) rows.push([data===currentMeasurement()?'板端回读':'电脑参考',f.index,f.sequence,f.attempts,
      f.delivery_attempt || '',Number(f.delivered),Number(f.confirmed),f.source_hex,f.sink_hex || '',
      f.events.map(e=>[e.role,e.attempt,e.event,Number(e.ms).toFixed(1)+'ms'].join(' ')).join(' | ')]);
    core.download('双板逐帧记录-'+(data===currentMeasurement()?'实测':'参考')+'.csv','\uFEFF'+rows.map(r=>r.join(',')).join('\r\n')+'\r\n','text/csv');
  };
  function showFile() {
    const role = currentFile.split('/')[0], ep = generated.endpoints?.[role];
    const map = ep ? ep.source_map : generated.source_map;
    const path = ep ? currentFile.slice(role.length+1) : currentFile;
    const ranges = Object.entries(map).filter(([,r]) => r.file === path);
    const owners = new Map();
    const teaching=field('Edition').value==='teaching';
    for (const [id,r] of ranges) for (let n = r.start; n <= r.end; n++) owners.set(n,id);
    field('File').value = currentFile;
    field('Code').innerHTML = workspace.syntax(currentFile,generated.files[currentFile]).map((line,i) => {
      const id = owners.get(i + 1);
      const attrs = id ? ' data-board-block="' + esc(id) + '" role="button" tabindex="' +
        (map[id].start === i + 1 ? '0' : '-1') + '" title="定位 ' + esc(nameFor(id)) + '"' : '';
      const info=id && map[id].start===i+1 && teaching && generated.algorithms?.[id];
      const comment=info ? '<div class="cm-board-comment">'+esc(nameFor(id))+'  '+esc(info.description)+'</div>' : '';
      return comment+'<div class="cm-board-line" data-line="'+(i+1)+'"' + attrs + '><span aria-hidden="true">' + (i + 1) +
        '</span><code>' + (line || ' ') + '</code></div>';
    }).join('');
  }
  function selectSource(scroll, follow = true) {
    if (!generated) return;
    workspace.signature();
    const id = get().selectedId, role = currentFile.split('/')[0];
    const inRole = generated.endpoints?.[role]?.source_map[id];
    const range = inRole ? {file:role+'/'+inRole.file} : generated.source_map[id];
    if (follow && range && range.file !== currentFile) {currentFile = range.file; showFile();}
    let first;
    for (const el of field('Code').querySelectorAll('[data-board-block]')) {
      const on = el.dataset.boardBlock === id;
      if (follow) el.classList.remove('found');
      el.classList.toggle('selected', on);
      if (on && !first) first = el;
    }
    if (first && scroll) field('Code').scrollTop = Math.max(0, first.offsetTop - field('Code').clientHeight / 3);
    probe();
  }
  function locate(id) {
    const card = cardFor(id);
    if (!card) return;
    if (id !== 'graph') {
      const group = card.closest('.cm-group');
      if (group) group.open = true;
      core.selectBlock(id);
    }
    card.scrollIntoView({block:'nearest', inline:'nearest'});
  }
  field('Issues').onclick = e => {const el = e.target.closest('[data-board-issue]'); if (el) locate(el.dataset.boardIssue);};
  field('Code').onclick = e => {const el = e.target.closest('[data-board-block]'); if (el) locate(el.dataset.boardBlock);};
  field('Code').onkeydown = e => {
    if (['Enter',' '].includes(e.key) && e.target.dataset.boardBlock) {e.preventDefault(); locate(e.target.dataset.boardBlock);}
  };
  function openFile(file) {
    currentFile=file;
    showFile();
    selectSource(false,false);
  }
  field('File').onchange = () => openFile(field('File').value);
  root.addEventListener('cm-select', () => {if (!panel.hidden) selectSource(true);});
  async function generate() {
    clearProject();
    const id = ++generation;
    pending = true;
    status('正在生成源码…');
    buttons();
    try {
      const body = payload();
      const value = await request('generate', body);
      if (id !== generation) return;
      generated = value;
      lastContext = body;
      if (generated.online) lastContext.online = true;
      workspace.files(generated);
      workspace.resources(generated);
      const auto=value.autonomous;
      if(auto) {
        field('AutoGuide').textContent=[auto.group?'实验组 '+auto.group:'',...Object.values(auto.pins || {}),
          ...[auto.guide].flat()].filter(Boolean).join('  ');
      }
      lab.attach(generated);
      if (auto || !generated.online) parameterState({});
      if (!previousArtifact) previousArtifact = generated.artifact_id;
      issues([]);
      currentFile = generated.entry_file;
      field('File').innerHTML = Object.keys(generated.files).map(file =>
        '<option value="' + esc(file) + '">' + esc(file) + '</option>').join('');
      field('Source').hidden = false;
      showFile();
      showBatch();
      selectSource(true);
      hardware.guide(generated.hardware);
      if (generated.hardware) {
        field('Wiring').textContent='';
      } else if (generated.endpoints) {
        field('Wiring').textContent = '发送端 '+pins(choice('tx').board)[0]+'（TX）接接收端 '+pins(choice('rx').board)[1]+
          '（RX），两板 GND 相连。两路 USB 分别连接电脑。';
        if (generated.batch_config?.arq || generated.online) field('Wiring').textContent += ' ACK 回线从接收端 '+
          pins(choice('rx').board)[0]+'（TX）接发送端 '+pins(choice('tx').board)[1]+'（RX）。';
      } else if (generated.experiment === 'uart') {
        const [tx,rx] = pins(choice().board);
        field('Wiring').textContent = '用跳线连接 '+tx+'（TX）与 '+rx+'（RX）。USB 用于部署和回读结果。';
      } else {
        field('Wiring').textContent = '用数据线连接 USB。' + (generated.online ? '整条链路' :
          generated.experiment === 'qpsk' ? 'QPSK 的 I/Q 分量' : 'BPSK 符号') + '在板内计算。';
      }
      const hostTools = generated.host_tools?.length;
      status('已生成 ' + generated.steps.length + ' 块积木的源码' +
        (hostTools ? '  ' + hostTools + ' 个分析工具在电脑端运行' : ''));
    } catch (error) {
      if (id === generation) report(error);
    } finally {
      if (id === generation) {pending = false; buttons();}
    }
  }
  function clearProject() {
    clearTimeout(timer);
    generation++;
    pending = false;
    generated = build = measured = playback = lastContext = null;
    lab.attach(null);
    field('Log').innerHTML='';
    field('Captures').hidden=true;
    field('Radio').hidden=true;
    workspace.resources(null);
    field('Checks').hidden=true;
    field('CheckStatus').textContent='';
    batchIndex = 0;
    field('BatchSource').value = 'reference';
    builds.tx = builds.rx = null;
    probeId = '';
    field('Source').hidden = true;
    field('Firmware').removeAttribute('href');
    field('Wiring').textContent = '';
    hardware.guide(null);
    issues([]);
    showMeasurement();
    buttons();
  }
  function render() {
    if (panel.hidden) return;
    if (hardware.normalize() && inventory) fillDevices();
    const kinds=get().program.blocks.map(b=>b.kind);
    if(!hardware.standalone())field('Trigger').value='';
    else if(kinds.includes('board_button'))field('Trigger').value='button';
    else if(kinds.includes('board_led') && !field('Trigger').value)field('Trigger').value='boot';
    const g = ctx.meta().graph;
    const next = JSON.stringify([target(), autonomous(), get().program, !!g, ctx.meta().tools, online]);
    if (signature !== next) {
      signature = next;
      clearProject();
      status('正在检查当前积木链路…');
      if (get().program?.blocks.every(b=>b.kind==='sink')) status('载入开发板示例，或从积木工坊添加信源。');
      else if (kinds.includes('tx_identified_model')) status('辨识模型用于电脑仿真。回到模型复验，选“载入原工程”继续采集。');
      else timer = setTimeout(generate, 250);
    } else if (issueIds.length) {
      for (const id of issueIds) cardFor(id)?.classList.add('cm-board-issue');
    }
  }
  function invalidate() {if (!panel.hidden) render(); else if (generated || pending) {signature = ''; clearProject();}}
  function switchPane(name) {
    const focusContent=focusTimeline;
    scroll[pane]=field('Body').scrollTop;
    pane = name;
    for (const key of panes) {
      field(key+'Pane').hidden = key!==name;
      field(key+'Tab').setAttribute('aria-pressed',String(key===name));
    }
    if (name==='Device' && !inventory) refresh();
    buttons();
    if (name==='Observe') showBatch();
    if (name==='Code' && generated) selectSource(true);
    else probe();
    field('Body').scrollTop=scroll[name] || 0;
    if (!panel.hidden && !focusContent && matchMedia('(max-width:1000px)').matches) panel.scrollIntoView({block:'start'});
  }
  function togglePanel(open) {
    panel.hidden = !open;
    workspace.resize(open);
    root.classList.toggle('cm-board-open', open);
    toggle.setAttribute('aria-expanded', String(open));
    if (open) {
      if (root.dataset.mobilePane !== 'chain') root.querySelector('[data-mobile="chain"]')?.click();
      render();
      if (matchMedia('(max-width:1000px)').matches) panel.scrollIntoView({block:'start'});
    } else {
      clearTimeout(timer);
      if (!generated) signature = '';
      toggle.focus();
    }
  }
  toggle.onclick = () => togglePanel(panel.hidden);
  field('TimelineLink').onclick = () => {
    focusTimeline = true;
    togglePanel(true);
    playback = null;
    switchPane('Observe');
    field('BatchSource').value = 'reference';
    showBatch();
  };
  field('Close').onclick = () => {focusTimeline = false; togglePanel(false);};
  field('Period').onchange = field('Trigger').onchange = field('Language').onchange = render;
  field('Target').onchange = changedTarget;
  function changedTarget() {
    hardware.normalize();
    if (inventory) fillDevices();
    render();
    buttons();
  }
  root.addEventListener('cm-preset-loaded',event=>{
    hardware.preset(event.detail);
    const auto=get().catalog.presets[event.detail]?.autonomous;
    field('Trigger').value=auto?.trigger || '';
    field('Period').value=auto?.period_ms || 1000;
    changedTarget();
  });
  for (const role of roles) {
    field(role+'Target').onchange = changedTarget;
    field(role+'Language').onchange = render;
    field(role+'Device').onchange = ()=>{workspace.remember(role);deviceChanged();};
    field(role+'Build').onclick = () => compileBoard(role);
    field(role+'Deploy').onclick = () => deployBoard(role);
    field(role+'Export').onclick = () => exportProject(role);
  }
  for (const name of panes) field(name+'Tab').onclick = () => switchPane(name);
  field('ToLive').onclick = () => switchPane('Live');
  field('ToObserve').onclick = () => switchPane('Observe');
  field('ToSweep').onclick = () => switchPane('Analysis');
  field('Enable').onclick = () => {
    online = true;
    render();
  };
  field('Load').onclick = async () => {
    const preset = byId('cmPreset');
    preset.value = field('Preset').value;
    const old = get().program;
    await preset.onchange({target:preset});
    if (old===get().program) return;
    online = false;
    render();
  };
  field('Generate').onclick = generate;
  async function refresh() {
    if (!local) {
      field('Tools').textContent = '在连接开发板的电脑上打开本地工作台即可访问 USB。';
      return;
    }
    const id = ++refreshId;
    try {
      const value = await request('devices', {});
      if (id !== refreshId) return;
      inventory = value;
      fillDevices();
      const labels = {sdk:'Pico SDK', esp_idf:'ESP-IDF', platformio:'PlatformIO', cmake:'CMake', ninja:'Ninja', compiler:'Arm 编译器', mpremote:'mpremote', serial:'pyserial'};
      field('Tools').textContent = '已就绪工具  ' + (Object.keys(labels).filter(k => inventory.tools[k]).map(k => labels[k]).join(' / ') || '无');
    } catch (error) {
      if (id !== refreshId) return;
      inventory = null;
      for (const role of ['', ...roles]) field(role+'Device').innerHTML = '<option value="">设备列表读取失败</option>';
      field('Tools').textContent = error.message;
    }
    deviceChanged();
  }
  function fillDevices() {
    for (const role of ['', ...roles]) {
      const select = field(role+'Device'), previous = select.value;
      const available = inventory.devices.filter(d => accepts(d, choice(role).board));
      select.innerHTML = '<option value="">'+(available.length ? '请选择设备' : '未发现对应设备')+'</option>'+
        available.map(d => '<option value="'+esc(d.id)+'">'+esc(d.label)+'</option>').join('');
      select.value = available.some(d => d.id === previous) ? previous : workspace.reconnect(role,available);
    }
  }
  function deviceChanged() {
    field('Checks').hidden=true;
    field('CheckStatus').textContent='';
    if (boundDevices && boundDevices!==JSON.stringify(deviceIds())) {
      firmware=synced=boundDevices='';
      if (generated) {
        previousArtifact=generated.artifact_id;
        parameterState(lab.draft());
      }
    }
    if (measured && (paired() ? roles.some(role => measured.device_ids?.[role] !== device(role)?.id) :
        (measured.device_id || measured.device_ids?.single) !== device()?.id)) {
      measured = null;
      synced='';
      showMeasurement();
      status('已切换设备  运行并回读可查看本设备的结果');
    }
    buttons();
  }
  field('Device').onchange = ()=>{workspace.remember('');deviceChanged();};
  field('Refresh').onclick = refresh;
  field('Reconnect').onclick=async()=>{
    await refresh();
    if(generated?.autonomous && !field('Records').disabled) await field('Records').onclick();
    else if(!field('Check').hidden && !field('Measure').disabled) await field('Check').onclick();
    else status('端口已刷新  请核对设备和角色');
  };
  async function operation(label, action) {
    if (working || get().busy || !generated) return;
    working = true;
    core.setBusy(true);
    status(label);
    try {await action();}
    catch (error) {report(error);}
    finally {working = false; core.setBusy(false); buttons();}
  }
  const rolePayload = role => ({...payload(),...(generated?.online?{online:true,settings:generated.settings}:{}),...(role?{role}:{})});
  function exportProject(role) {
    return operation('正在打包源码…', async () => {
      const blob = await request('export', {...rolePayload(role),teaching:field('Edition').value==='teaching'}, true);
      const item = generated.endpoints?.[role] || generated;
      const parts = item.endpoints ? ['dual-uart'] : [item.experiment,item.board,item.language];
      core.download([...parts,role || '',(item.artifact_id || '').slice(0,8)].filter(Boolean).join('-')+'.zip', blob, 'application/zip');
      status('源码工程已导出');
    });
  }
  field('Export').onclick = () => exportProject('');
  function firmwareLink(role,result) {
    const link = field(role+'Firmware');
    link.href = '/api/board/firmware/'+encodeURIComponent(result.build_id);
    link.download = result.filename;
    link.textContent = serialFlash(choice(role).board) ? '下载 BIN' : '下载 UF2';
  }
  async function compileFirmware(role) {
    if (role) builds[role] = null; else build = null;
    const result = await request('build', rolePayload(role));
    if (role) builds[role] = result; else build = result;
    firmwareLink(role,result);
    return result;
  }
  function compileBoard(role) {
    return operation('正在编译'+(roleName[role] || '开发板')+'固件…', async () => {
      const result = await compileFirmware(role);
      status((roleName[role] || '')+(result.cached?'已复用固件  ':'固件编译通过  ')+result.size+' 字节');
    });
  }
  field('Build').onclick = () => compileBoard('');
  async function writeEndpoint(role,d) {
    if (device(role)?.id!==d.id) throw Error('目标端口已改变，请重新核对。');
    status('正在向 '+d.label+' 写入程序…');
    await request('deploy',{...rolePayload(role),device_id:d.id,build_id:(role?builds[role]:build)?.build_id});
    workspace.mark(role,false);
    synced=firmware='';
    previousArtifact=generated.artifact_id;
    parameterState(lab.draft());
    measured=null;
    showMeasurement();
  }
  function deployBoard(role) {
    const selected=device(role);
    if (!selected || field(role+'Deploy').disabled) return;
    const verb=choice(role).language==='cpp'?'写入固件并替换当前程序':'上传并替换 main.py';
    if (!window.confirm('向 '+(roleName[role] || '')+' '+selected.label+' '+verb+'？'))return;
    return operation('准备写入程序…',async()=>{
      if(hardware.platform(choice(role).board) && !(role?builds[role]:build))await compileFirmware(role);
      await writeEndpoint(role,selected);
      await refresh();
      status('程序已写入  请核对运行态串口');
    });
  }
  field('Deploy').onclick=()=>deployBoard('');
  async function buildRoles(list) {
    const lines=[];
    for (const role of list) {
      if(choice(role).language!=='cpp')continue;
      status('正在构建'+roleName[role]+'固件…');
      const result=await compileFirmware(role);
      lines.push(roleName[role]+' '+(result.cached?'已复用  ':'')+result.size+' 字节');
    }
    status(lines.join('  '));
  }
  async function verifyWrites(wait) {
    for(let attempt=1;attempt<=4;attempt++) {
      if(wait || attempt>1) {
        status('等待设备重启并核对端口  '+attempt+' / 4');
        await new Promise(resolve=>setTimeout(resolve,750));
        await refresh();
      }
      if(roles.some(r=>device(r)?.kind!=='serial') || device('tx').id===device('rx').id) continue;
      try {
        if(generated.autonomous) return await readRecords();
        if(!generated.online) return status('程序已写入  请点击运行双板实验');
        if(await checkPorts() || attempt===4)return;
      } catch(error) {
        if(attempt===4)throw error;
      }
    }
    status('程序已写入  请核对两个运行态串口，再重新连接');
  }
  field('AllBuild').onclick=()=>operation('构建双端工程…',()=>buildRoles(roles));
  field('AllDeploy').onclick=()=>{
    if(field('AllDeploy').disabled)return;
    const pending=workspace.updates().reverse();
    const targets={tx:device('tx'),rx:device('rx')};
    for(const role of pending) {
      if(!writable(targets[role],choice(role),true)) {
        status(roleName[role]+'  '+setupHint(choice(role)));
        return;
      }
    }
    const plan=pending.map(role=>roleName[role]+'  '+targets[role].label+'  '+generated.endpoints[role].artifact_id.slice(0,8));
    if(plan.length && !window.confirm('将替换以下开发板的程序，确认写入？\n'+plan.join('\n')))return;
    return operation('正在检查两端程序…',async()=>{
      await buildRoles(pending);
      try {
        for (const role of pending) await writeEndpoint(role,targets[role]);
      } catch(error) {
        await refresh();
        throw error;
      }
      await verifyWrites(pending.length);
    });
  };
  function renderRadio(info) {
    field('Radio').hidden=!info;
    if(!info)return;
    const metric=(n,suffix='')=>Number.isFinite(n)?Number(n.toPrecision(5))+suffix:'待测';
    const rows=roles.map(role=>{
      const d=info[role];
      return '<p>'+roleName[role]+'  '+(d.connected?'已连接':'待连接')+'  '+esc(String(d.peer || ''))+
        '  RSSI '+metric(d.rssi_dbm,' dBm')+'  重连 '+metric(d.reconnects,' 次')+'</p>';
    });
    field('Radio').innerHTML='<strong>📶 '+esc(String(info.medium))+'  实验组 '+esc(String(info.group))+'</strong>'+
      rows.join('')+'丢包 '+metric(info.loss_rate==null?null:100*info.loss_rate,'%')+'  确认时延 '+metric(info.ack_ms,' ms')+
      '  P95 '+metric(info.p95_ms,' ms')+'  吞吐率 '+metric(info.goodput_bps,' bit/s');
  }
  async function readRecords() {
    const summary=await request('records',{...payload(),...deviceIds()});
    field('Log').innerHTML=Object.entries(summary.endpoints).map(([role,v])=>{
      const state={waiting:'待触发',armed:'已就绪',running:'运行中',done:'完成'}[v.state];
      return '<strong>'+ (roleName[role] || '单板')+'  '+state+'  累计 '+Number(v.total)+' 组</strong>'+
        v.records.map(r=>'<p>#'+Number(r.seq)+'  '+Number(r.ms)+' ms  '+Number(r.frames)+' 帧  '+(r.ok?'通过':'异常')+
        '  错误 '+Number(r.errors)+'  重传 '+Number(r.retries)+'  重复 '+Number(r.duplicates)+'  '+esc(String(r.last_hex || ''))+'</p>').join('');
    }).join('');
    workspace.roles().forEach(r=>workspace.mark(r,true));
    status('独立运行记录已读取');
  }
  field('Records').onclick=()=>operation('读取板端记录…',readRecords);
  function parameterState(settings) {
    if (!generated) return;
    const artifact = generated.artifact_id;
    if (generated.autonomous) {
      field('Basis').textContent='独立运行  实验参数随固件写入';
      field('Basis').dataset.state='ready';
      return;
    }
    const changed = !!(firmware || previousArtifact) && (firmware || previousArtifact)!==artifact;
    const matched = artifact && firmware===artifact && synced===settingsKey(settings);
    const state = changed ? '需要重新烧录' : matched ? '已同步' : generated.online ? '可在线修改' : '固定参数';
    const memory = Object.entries(generated.memory_bytes || {}).map(([role,size])=>
      (roleName[role] || '单板')+' '+(size/1024).toFixed(1)+' KiB').join('  ');
    field('Basis').textContent = state+(memory?'  数据缓冲估算  '+memory:'');
    field('Basis').dataset.state = changed ? 'changed' : matched ? 'synced' : 'ready';
    field('ParamStatus').textContent = state+(matched?'  板端已确认当前参数':changed?
      '  工程结构或目标已改变':'  运行时发送当前设置');
  }
  function synchronized(settings,draft=settings) {
    workspace.roles().forEach(r=>workspace.mark(r,true));
    firmware=generated.artifact_id;
    boundDevices=JSON.stringify(deviceIds());
    synced=settingsKey(settings);
    parameterState(draft);
  }
  async function checkPorts() {
    field('Checks').hidden = true;
    field('CheckStatus').textContent = '';
    const check = await request('check',{...payload(),...deviceIds(),...(generated.online?{online:true,settings:lab.settings()}:{})});
    field('Checks').innerHTML = check.checks.map(c=>
      '<li class="'+(c.ok?'pass':'attention')+'"><strong>'+(c.ok?'✓ ':'! ')+esc(c.label)+'</strong> '+esc(c.detail || '')+'</li>').join('');
    field('Checks').hidden=false;
    field('CheckStatus').textContent=check.ok?'自检通过':'请查看自检结果';
    status(field('CheckStatus').textContent);
    renderRadio(check.radio);
    if (check.ok) synchronized(lab.settings());
    return check.ok;
  }
  field('Check').onclick=()=>operation('正在检查环境和连接…',checkPorts);
  function currentRecord() {
    if (playback && pane==='Observe') return selectedRecord(playback.record);
    if (!generated || !lastContext) return null;
    const useMeasured = field('BatchSource').value==='device' || (!generated.online && !generated.batch_reference);
    return selectedRecord(lab.record(generated,useMeasured?measured:null,lastContext));
  }
  function selectedRecord(item) {
    const data=item.result||item.reference;
    const row=data?.frames?.[batchIndex];
    if(!item.project?.online||!row||row.index===data.trace?.index)return item;
    return {...item,selection:{index:row.index,attempt:row.delivery_attempt||row.attempts}};
  }
  function openReplay(item,fromCapture=false) {
    field('Captures').hidden=!fromCapture;
    const data = item.result || item.reference;
    const nodes = data?.trace?.nodes || data?.nodes || {};
    let steps = item.project?.steps;
    if (!steps?.length) steps = Object.keys(nodes).map(id=>({id,label:id}));
    const project = {...item.project,steps,expected:item.reference || {nodes:{}},
      batch_reference:item.reference?.frames?item.reference:null,online:!!item.project?.online || !!data.trace};
    playback = {...item,project,record:item};
    field('ReplayTitle').textContent='离线回放  '+(item.runtime||({simulation:'电脑仿真',desktop:'桌面固件',replay:'真板回放'})[item.origin]||(item.source==='device'?'板端回读':'电脑参考'));
    field('ReplayNode').innerHTML=steps.map(s=>'<option value="'+esc(s.id)+'">'+esc(s.label || s.id)+'</option>').join('');
    field('ReplayValues').innerHTML=Object.entries(item.settings || {}).map(([key,value])=>{
      const spec=project.controls?.find(c=>c.key===key);
      const label=spec?.choices?.find(c=>c.value===value)?.label ?? value;
      return '<div><dt>'+esc(spec?.label || key)+'</dt><dd>'+esc(String(label))+'</dd></div>';
    }).join('');
    field('BatchSource').value=item.source;
    batchIndex=0;
    scroll.Observe=0;
    switchPane('Observe');
    status('已载入实验记录  离线回放');
  }
  field('ExitReplay').onclick=()=>{
    field('Captures').hidden=true;
    playback=null;
    batchIndex=0;
    field('BatchSource').value=measured?.frames?'device':'reference';
    switchPane('Observe');
    status('已返回当前工程');
  };
  async function runLive(useDevice) {
    const settings=lab.settings();
    const body={...payload(),online:true,settings};
    const value=await request('generate',body);
    if (value.artifact_id!==generated.artifact_id) throw Error('参数改变了固件，请重新生成并部署。');
    const actual=useDevice ? await request('run',{...body,...deviceIds()}) : null;
    field('Captures').hidden=true;
    playback=null;
    generated=value;
    lastContext=body;
    measured=actual;
    experiments.remember(lab.record(value,actual,body));
    renderRadio(actual?.radio);
    batchIndex=0;
    field('BatchSource').value=actual?'device':'reference';
    if (actual) synchronized(settings);
    else parameterState(settings);
    const result=actual || value.batch_reference || value.expected;
    const m=result.metrics;
    if (result.trace?.index) batchIndex=Math.max(0,result.trace.index-1);
    showMeasurement();
    scroll.Observe=0;
    switchPane('Observe');
    status((useDevice?'板端回读':'电脑参考')+'  交付 '+m.received_frames+' / '+m.expected_frames+' 帧'+
      (m.retransmissions==null?'':'  重传 '+m.retransmissions+' 次'));
  }
  field('Reference').onclick=()=>operation('正在生成电脑参考…',()=>runLive(false));
  field('LiveRun').onclick=()=>operation('正在等待板端回读…',()=>runLive(true));
  field('Measure').onclick = () => operation('正在等待板端回读…', async () => {
    if (generated.online) return runLive(true);
    measured = playback = null;
    showMeasurement();
    measured = await request('run', {...payload(), ...deviceIds()});
    synchronized({});
    experiments.remember(lab.record(generated,measured,lastContext));
    if (measured.frames) field('BatchSource').value = 'device';
    showMeasurement();
    if (measured.frames) {
      switchPane('Observe');
      status('批次完成  交付 '+measured.metrics.received_frames+' / '+measured.metrics.expected_frames+
        ' 帧  重传 '+measured.metrics.retransmissions+' 次'+(measured.status==='idle'?'  接收端空闲超时':''));
      return;
    }
    const message = measured.status === 'ok' ?
      (measured.matches_reference ? '板端实测完成  各节点与电脑参考一致' : '板端实测完成  请对照节点数据') :
      'UART '+(statusName[measured.status] || measured.status)+'  已记录丢帧';
    status(message);
  });
  field('ResultSave').onclick = () => {
    if (measured) core.download('开发板实测.json', JSON.stringify(measured,null,2), 'application/json');
  };
  const workspace=window.createCommunicationBoardWorkspace(core,{
    field,hardware,device,choice,pins,switchPane,selectSource,openFile,project:()=>generated
  });
  const lab = window.createCommunicationBoardLab(core,{
    field, status, request, operation, payload, switchPane, buttons, paired, parameterState, synchronized,
    blockName:nameFor, project:()=>generated, ids:deviceIds, inspectBlock, openReplay, currentRecord, drawWave:data=>hardware.drawWave(data,currentProject()?.expected?.trace?.wave,currentMeasurement()?.trace?.wave),
    importBatch:value=>experiments.importBatch(value)
  });
  const experiments=window.createCommunicationBoardExperiments(core,{
    field,lab,currentRecord,openReplay,operation,request,payload,synchronized,status,switchPane,
    project:()=>generated,deviceIds
  });
  joint=window.createCommunicationJoint(core,ctx,{
    field,request,currentRecord:()=>playback?selectedRecord(playback.record):currentRecord(),
    project:()=>generated,deviceIds,payload,switchPane,togglePanel,local,
    history:experiments.history,slot:experiments.slot
  });
  return {render, invalidate, buttons, joint, currentRecord, replay(item){togglePanel(true);openReplay(item);}, replaceProgram(){online=false;previousArtifact='';field('Trigger').value='';}};
};
