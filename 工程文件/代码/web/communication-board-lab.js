/* Online controls and experiment records share one set of parameter definitions from the generator. */
window.createCommunicationBoardLab = function (core, board) {
  'use strict';
  const {esc} = core;
  const {field, status, request, switchPane, operation} = board;
  const linkMetrics = [
    ['ber', '误码率 BER', '%', m => m.ber],
    ['fer', '误帧率 FER', '%', m => m.fer],
    ['first_success_rate', '首次交付率', '%', m => m.first_success_rate],
    ['delivery_rate', '最终交付率', '%', m => m.delivery_rate],
    ['avg_retries', '平均重传次数', '次/帧', m => m.expected_frames ? m.retransmissions / m.expected_frames : null],
    ['goodput_bps', '有效吞吐率', 'bit/s', m => m.goodput_bps],
    ['ack_ms', '平均确认往返时间', 'ms', m => m.ack_ms],
    ['evm_percent', '误差矢量幅度 EVM', '%', m => m.evm_percent]
  ];
  const waveMetrics = [
    ['evm_percent','校正后 EVM','%',m=>m.evm_percent],
    ['evm_before','校正前 EVM','%',(_,w)=>w?.evm_before],
    ['sync_score','同步相关值','',m=>m.sync_score],
    ['frequency_hz','估计频偏','Hz',(_,w)=>w?.frequency_hz],
    ['phase_deg','估计相偏','°',(_,w)=>w?.phase_deg],
    ['gain','估计增益','倍',(_,w)=>w?.gain],
    ['clipped','削顶采样数','点',(_,w)=>w?.clipped],
    ...linkMetrics.filter(([key])=>['ber','fer','delivery_rate'].includes(key))
  ];
  let metrics;
  const modeNames = {reference:'电脑参考',device:'板端回读'};
  const controlsPanel = field('Controls');
  let controls = [], defaults = {}, draft = {}, active = false;
  let sweep = null, running = false, stopping = false;
  const valueText = v => v == null ? '—' : String(Number(v.toPrecision(6)));
  const observation = (metric, result) => {
    const v = metric[3](result.metrics,result.trace?.wave);
    if (!Number.isFinite(v)) return null;
    return metric[2]==='%' && !metric[0].startsWith('evm_') ? Number((100*v).toPrecision(12)) : v;
  };
  const missing = text => {throw Error(text);};
  const option = (value, label, selected = false) => '<option value="'+esc(String(value))+'"'+
    (selected?' selected':'')+'>'+esc(String(label))+'</option>';
  const input = (spec, value) => {
    const attr = ' data-runtime="'+esc(spec.key)+'"';
    if (spec.type === 'select') {
      return '<select'+attr+'>'+spec.choices.map(c=>option(c.value,c.label,c.value===value)).join('')+'</select>';
    }
    if (spec.type === 'text') {
      return '<input type="text"'+attr+' value="'+esc(String(value))+'" autocomplete="off">';
    }
    return '<input type="number"'+attr+' value="'+esc(String(value))+'" min="'+Number(spec.min)+'" max="'+
      Number(spec.max)+'" step="'+(spec.step || 'any')+'" required>';
  };
  function renderControls() {
    const groups = new Map();
    for (const spec of controls) {
      if (spec.key === 'trace_frame') continue;
      const title = spec.block_id ? board.blockName(spec.block_id) : '实验参数';
      if (!groups.has(title)) groups.set(title,[]);
      groups.get(title).push('<label>'+esc(spec.label)+input(spec,draft[spec.key])+'</label>');
    }
    const trace = controls.find(c=>c.key==='trace_frame');
    let mode = '';
    if (trace) {
      const frame = draft.trace_frame;
      mode = '<div class="cm-board-fields cm-board-mode"><label>采集模式<select id="cmBoardTraceMode">'+
        option('auto','调试  首个异常帧',frame===0)+option('manual','调试  指定帧',frame>0)+
        option('performance','性能  汇总统计',frame<0)+'</select></label><label id="cmBoardTracePick"'+
        (frame>0?'':' hidden')+'>指定帧号<input type="number" id="cmBoardTraceAt" min="1" max="'+
        Number(draft.frames||1)+'" step="1" value="'+(frame>0?frame:1)+'"></label></div>';
    }
    controlsPanel.innerHTML = mode + [...groups].map(([title,items])=>
      '<details class="cm-board-group" open><summary>'+esc(title)+'</summary><div class="cm-board-fields">'+
      items.join('')+'</div></details>').join('');
    if (trace) {
      field('TraceMode').onchange = () => {
        const mode = field('TraceMode').value;
        field('TracePick').hidden = mode!=='manual';
        draft.trace_frame = mode==='manual' ? Number(field('TraceAt').value) : mode==='performance' ? -1 : 0;
        changed();
      };
      field('TraceAt').oninput = () => {draft.trace_frame = Number(field('TraceAt').value); changed();};
    }
  }
  controlsPanel.oninput = event => {
    const el = event.target;
    const spec = controls.find(c=>c.key===el.dataset.runtime);
    if (!spec) return;
    draft[spec.key] = spec.type==='number' ? el.value===''?null:Number(el.value) : spec.type==='select' ?
      spec.choices.find(c=>String(c.value)===el.value).value : el.value;
    if (spec.key==='frames' && controls.some(c=>c.key==='trace_frame')) field('TraceAt').max = draft.frames;
    changed();
  };
  function changed() {
    board.parameterState(draft);
    updateHint();
  }
  function validate(spec,value) {
    if (spec.type==='select' && !spec.choices.some(c=>c.value===value)) {
      throw Error(spec.label+' 可选值 '+spec.choices.map(c=>c.value).join('，'));
    }
    if (spec.type==='number' && (!Number.isFinite(value) || value < spec.min || value > spec.max ||
      (spec.step && Math.abs((value-spec.min)/spec.step - Math.round((value-spec.min)/spec.step)) > 1e-6))) {
      throw Error(spec.label+' 请填写 '+spec.min+' 至 '+spec.max+(spec.step?'，步长 '+spec.step:''));
    }
    if (spec.key==='trace_frame' && (value>draft.frames || value<1 && field('TraceMode').value==='manual')) {
      throw Error('指定调试帧须在本次发送帧数以内。');
    }
  }
  function settings() {
    for (const spec of controls) validate(spec,draft[spec.key]);
    return {...draft};
  }
  function chooseTrace(index) {
    draft.trace_frame = index;
    renderControls();
    changed();
    switchPane('Live');
  }
  field('LiveReset').onclick = () => {
    draft = {...defaults};
    renderControls();
    changed();
  };
  const sweepControl = () => controls.find(c=>c.key===field('SweepKey').value);
  function updateHint() {
    const spec = sweepControl();
    if (!spec) return;
    const frames = controls.some(c=>c.key==='frames') && spec.key!=='frames';
    field('SweepFramesLabel').hidden = !frames;
    const range = spec.choices ? spec.choices.map(c=>String(c.value)===String(c.label)?c.value:c.value+' '+c.label).join('，') :
      '取值 '+spec.min+' 至 '+spec.max+(spec.step?'  步长 '+spec.step:'');
    const capture = draft.trace_frame;
    field('SweepHint').textContent = range+(capture==null?'':capture<0?'  性能模式，汇总帧统计':
      capture===0?'  调试模式，采集首个异常帧':'  调试模式，每组采集第 '+capture+' 帧');
  }
  function defaultSweep() {
    const c = sweepControl();
    if (!c) return;
    let values;
    if (c.type==='select') values = c.choices.map(item=>item.value);
    else if (c.key==='echo') values = [0,.1,.2,.3,.35,.4,.5,.6,.7,.8];
    else if (c.key==='frequency_hz') values = [-1,-.75,-.5,-.25,0,.25,.5,.75,1];
    else if (c.key==='rate') values = [20,30,40,50,60,70,80,90,100];
    else if (c.key==='amplitude') values = [20,30,40,50,60,70,75];
    else if (c.key==='snr') values = Array.from({length:11},(_,i)=>2*i);
    else if (c.key==='retries') values = [0,1,2,3];
    else if (c.key==='frames') values = [1,10,50,100];
    else {
      const step = Number(c.step) || 1;
      const start = Math.min(Math.max(c.min,c.value-step*2),Math.max(c.min,c.max-step*4));
      values = Array.from({length:5},(_,i)=>Number((start+i*step).toPrecision(10)));
    }
    field('SweepValues').value = values.filter(v=>c.choices || v>=c.min && v<=c.max).join(', ');
    updateHint();
  }
  field('SweepKey').onchange = defaultSweep;
  field('SweepSource').onchange = board.buttons;
  function attach(project) {
    active = !!project?.online && !project.autonomous;
    controls = active ? project.controls || [] : [];
    defaults = Object.fromEntries(controls.map(c=>[c.key,c.value]));
    draft = {...defaults};
    sweep = null;
    field('Runtime').hidden = !active;
    field('LiveStart').hidden = active;
    field('LiveHint').textContent = project?.autonomous ?
      '独立运行参数随固件写入。请在积木与源码中修改配置，在部署与连接中读取运行记录。' : board.paired() ? '启用后，可在同一套在线固件上切换实验参数。' :
      '载入实物通信示例，或拼接板间 UART、PWM 与 ADC 信道。';
    field('Enable').hidden = !!project?.autonomous || !board.paired();
    field('SweepReport').hidden = true;
    field('SweepSetup').open = true;
    field('SweepPlan').textContent = '扫描设置';
    field('SweepStatus').textContent = active ? '' : '在在线实验中启用调参，或载入在线实验示例。';
    const choices = controls.filter(c=>c.type==='number' && c.key!=='trace_frame' && c.max>c.min ||
      c.type==='select' && c.choices.length>1 && c.choices.every(item=>Number.isFinite(item.value)));
    field('SweepSetup').hidden = !choices.length;
    if (!active) return;
    renderControls();
    const preferred = project.hardware?.medium==='wave' ?
      [project.steps.some(s=>s.kind==='board_equalizer')?'echo':project.steps.some(s=>s.kind==='board_carrier')?'frequency_hz':'sps'] :
      ['snr','phase','attenuation','burst_len','precision','retries'];
    const key = preferred.map(k=>choices.find(c=>c.key===k)).find(Boolean) || choices[0];
    field('SweepKey').innerHTML = choices.map(c=>option(c.key,c.label,c===key)).join('');
    if (key) field('SweepKey').value = key.key;
    field('SweepFrames').value = 100;
    defaultSweep();
    changed();
  }
  function buttons(locked, connected) {
    field('Reference').disabled = locked || !active;
    field('LiveRun').disabled = locked || !active || !connected;
    field('Enable').disabled = locked || !board.paired();
    field('SweepStart').disabled = locked || !active || (field('SweepSource').value==='device' && !connected);
    const bound = !locked && sweep && !sweep.imported && (sweep.source==='reference' || connected);
    field('SweepRetry').hidden = !sweep?.rows.some(r=>r.state==='failed') || !!sweep.imported;
    field('SweepResume').hidden = !sweep?.rows.some(r=>r.state==='pending') || !!sweep.imported;
    field('SweepRetry').disabled = field('SweepResume').disabled = !bound;
  }
  const recordName = 'randomsign-board-experiment';
  function record(project, actual, context, includeSource = true) {
    const keys = ['artifact_id','board','language','experiment','steps','entry_file','source_map','batch_config','online','controls','hardware','preflight','algorithms','autonomous','wire_config'];
    const info = Object.fromEntries(keys.filter(k=>k in project).map(k=>[k,project[k]]));
    if (includeSource) info.files = project.files;
    if (project.endpoints) info.endpoints = Object.fromEntries(Object.entries(project.endpoints).map(([role,ep])=>
      [role,{artifact_id:ep.artifact_id,board:ep.board,language:ep.language}]));
    const reference = project.batch_reference || project.expected;
    const doc = project.program ? {document_schema:2,...context.document,program:project.program} : context.document;
    return {format:recordName, version:1, source:actual?'device':'reference', project:info,
      ...context, document:doc, settings:project.settings || context.settings || Object.fromEntries((project.controls||[]).map(c=>[c.key,c.value])),
      reference, result:actual || undefined};
  }
  function downloadJSON(title, value) {
    core.download(title+'.json',JSON.stringify(value,null,2)+'\n','application/json');
  }
  function validateRecord(item) {
    const data = item.source==='device' ? item.result : item.reference;
    if (!data || !(data.metrics || data.nodes) || !['device','reference'].includes(item.source)) missing('请选择开发板实验记录。');
    for (const part of [item.result,item.reference].filter(Boolean)) {
      if (part.frames && (!part.metrics || !Array.isArray(part.frames) || !part.frames.length || !part.frames.every(f=>
        Number.isInteger(f.index) && Number.isInteger(f.sequence) && Array.isArray(f.events) &&
        f.events.every(e=>typeof e.event==='string')))) missing('逐帧记录缺少序号或事件。');
      if (part.trace && (!part.trace.nodes || !Number.isInteger(part.trace.index) ||
          !Object.values(part.trace.timings_us || {}).every(Number.isFinite) ||
          ![part.trace.errors || [],part.trace.injected_errors || [],...Object.values(part.trace.syndromes || {})]
            .every(a=>Array.isArray(a) && a.every(Number.isInteger)) ||
          !Object.values(part.trace.viterbi || {}).every(paths=>Array.isArray(paths) &&
            paths.every(row=>Array.isArray(row) && row.length===4)))) missing('探针记录格式有误。');
      const wave=part.trace?.wave;
      if (wave && (![wave.sent,wave.samples,wave.taps || []].every(list=>Array.isArray(list) &&
         list.every(point=>Array.isArray(point) && point.length===2 && point.every(Number.isFinite))) ||
         !Number.isFinite(wave.sps) || !Number.isFinite(wave.rate))) missing('采样波形格式有误。');
      for (const list of Object.values(part.trace?.nodes || part.nodes || {})) {
        if (!Array.isArray(list) || !list.every(v=>Array.isArray(list[0]) ?
          Array.isArray(v) && v.length===2 && v.every(Number.isFinite) : Number.isFinite(v))) missing('节点数据格式有误。');
      }
    }
    if (item.project?.steps && (!Array.isArray(item.project.steps) ||
        !item.project.steps.every(s=>typeof s.id==='string' && (!s.kind || typeof s.kind==='string')))) missing('积木列表格式有误。');
    return item;
  }
  function readRecord(value) {
    if (value?.format===recordName && value.version===1) return validateRecord(value);
    if (value?.uart?.batch) {
      const steps = value.program?.blocks?.map(({id,kind})=>({id,kind,label:core.get().definitions[kind]?.label || id}));
      return validateRecord(record({online:!!value.uart.batch.trace,steps,program:value.program,batch_reference:value.uart.batch},null,{}));
    }
    if (value?.metrics) {
      const isDevice = !!(value.device_ids || value.device_id || value.nonce || value.artifact_id);
      return validateRecord({format:recordName,version:1,source:isDevice?'device':'reference',
        project:{artifact_id:value.artifact_id},document:value.program && {document_schema:2,program:value.program},
        [isDevice?'result':'reference']:value});
    }
    if (value?.batch_reference || value?.expected?.nodes) return validateRecord(record(value,null,{}));
    missing('请选择实验 JSON、测量 JSON 或扫描记录。');
  }
  field('AnalysisReplay').onclick = field('Replay').onclick = () => field('ReplayFile').click();
  field('ReplayFile').onchange = async event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    try {
      const value = JSON.parse(await file.text());
      if(value?.format==='randomsign-board-capture' && value.version===1) {
        if(!Array.isArray(value.rows) || !value.rows.length || value.rows.length>100) missing('请选择 1 至 100 帧波形。');
        for (const item of value.rows) {
          validateRecord(item);
          if(!(item.result || item.reference).trace?.wave) missing('波形记录缺少采样数据。');
        }
        board.importBatch(value);
      } else if (value?.format==='randomsign-board-sweep' && value.version===1) {
        if (!Array.isArray(value.rows) || !value.rows.length) missing('扫描记录没有实验组。');
        for (const row of value.rows) {
          if (!Number.isFinite(row.value) || !['ok','failed','pending'].includes(row.state)) missing('扫描组格式有误。');
          if (row.state==='ok') {
            const run = validateRecord(row.record);
            if (!(run.result || run.reference).metrics) missing('实验组缺少统计数据。');
          }
        }
        sweep = {...value,imported:true};
        field('SweepSetup').open = false;
        switchPane('Analysis');
        drawSweep();
        status('已导入扫描记录  离线回放');
        board.buttons();
      } else board.openReplay(readRecord(value));
    } catch (error) {
      status('回放读取失败  '+error.message);
    }
  };
  field('Pack').onclick = () => {
    const item = board.currentRecord();
    if (item) downloadJSON('开发板实验记录',item);
  };
  field('ReplayProgram').onclick = () => {
    const doc = board.currentRecord()?.document;
    if (doc) downloadJSON('实验源工程',doc);
  };

  function prepareSweep() {
    const spec = sweepControl();
    if (!spec) missing('请选择可扫描的数值参数。');
    const values = field('SweepValues').value.trim().split(/[,，\s]+/).filter(Boolean).map(Number);
    if (!values.length) missing('请填写一组或多组参数值。');
    values.forEach(v=>validate(spec,v));
    const base = settings();
    if (!field('SweepFramesLabel').hidden) {
      const n = Number(field('SweepFrames').value);
      validate(controls.find(c=>c.key==='frames'),n);
      base.frames = n;
    }
    const body = board.payload();
    return {format:'randomsign-board-sweep', version:1, source:field('SweepSource').value,
      key:spec.key, label:spec.label, medium:board.project().hardware?.medium, request:body, settings:base, files:board.project().files,
      rows:values.map(value=>({value,state:'pending'}))};
  }
  function drawCurve(metric) {
    const rows = [...sweep.rows].sort((a,b)=>a.value-b.value);
    const compare = metric===waveMetrics[0];
    const values = m=>rows.map(row=>row.state==='ok' ? observation(m,row.record.result || row.record.reference) : null);
    const samples = values(metric), before = compare ? values(waveMetrics[1]) : [];
    const valid = [...samples,...before].filter(Number.isFinite);
    const chart = field('Chart');
    chart.hidden = !valid.length;
    const description=compare?'紫线 校正前 EVM  绿线 校正后 EVM':metric[1];
    field('ChartNote').textContent = valid.length ? sweep.label+'  '+description+(metric[2]?'（'+metric[2]+'）':'')+
      '  '+samples.filter(Number.isFinite).length+' 个有效点' :
      '当前指标暂无有效测量。';
    if (!valid.length) return;
    const low = Math.min(0,...valid), high = Math.max(0,...valid) || 1;
    const first = rows[0].value, span = rows.at(-1).value-first;
    const x = i => 62 + 270 * (span ? (rows[i].value-first)/span : .5);
    const y = v => 152 - (v-low)*128/(high-low);
    let plot = '';
    for (let i=0;i<4;i++) {
      const v = low + (high-low)*i/3;
      plot += '<line x1="62" x2="332" y1="'+y(v)+'" y2="'+y(v)+'" stroke="#c1d8e6"/>'+
        '<text x="56" y="'+(y(v)+4)+'" text-anchor="end">'+valueText(v)+'</text>';
    }
    let labeled = -Infinity;
    for (const i of rows.keys()) {
      const label = valueText(rows[i].value);
      if (x(i)-labeled>=Math.max(42,label.length*8) && (x(i)<=290 || i===rows.length-1)) {
        labeled = x(i);
        plot += '<text x="'+x(i)+'" y="173" text-anchor="middle">'+label+'</text>';
      }
    }
    function series(list,m,color) {
      let path='', gap=true, dots='';
      for (const [i,v] of list.entries()) {
        if (v==null) {gap=true;continue;}
        path+=(gap?'M':' L')+x(i)+' '+y(v);
        gap=false;
        const tip=valueText(rows[i].value)+'  '+m[1]+'  '+valueText(v)+' '+m[2];
        dots+='<circle cx="'+x(i)+'" cy="'+y(v)+'" r="4" fill="'+color+'" stroke="white" stroke-width="1.5">'+
          '<title>'+esc(tip)+'</title></circle>';
      }
      return '<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2.5"/>'+dots;
    }
    chart.innerHTML=plot+(compare?series(before,waveMetrics[1],'#8675b8'):'')+series(samples,metric,'#197f86');
  }
  function drawSweep() {
    if (!sweep) return;
    const options=sweep.medium==='wave'?waveMetrics:linkMetrics;
    if (metrics!==options) {
      metrics=options;
      field('Curve').innerHTML=metrics.map(([key,label,unit])=>option(key,label+'  '+unit)).join('');
    }
    const rows=sweep.rows, metric=metrics.find(m=>m[0]===field('Curve').value) || metrics[0];
    const done=rows.filter(r=>r.state==='ok').length, failed=rows.filter(r=>r.state==='failed').length;
    const source = (sweep.imported?'离线回放  ':'') + modeNames[sweep.source];
    const frames = sweep.settings?.frames;
    field('SweepStatus').textContent = source+'  完成 '+done+' / '+rows.length+'  失败 '+failed+
      (frames && sweep.key!=='frames'?'  每组 '+frames+' 帧':'')+
      (running ? stopping?'  本组结束后停止':'  正在运行' : rows.some(r=>r.state==='pending')?'  已停止':'');
    field('SweepReport').hidden = false;
    field('SweepJSON').disabled = field('SweepCsv').disabled = running;
    drawCurve(metric);
    field('SweepRows').innerHTML = rows.map((row,i)=>{
      const result = row.state==='ok' && (row.record.result || row.record.reference);
      const metricValue = result ? observation(metric,result) : null;
      const state = row.state==='failed' ? row.error : row.state==='pending' ? '等待运行' :
        metricValue==null ? '无有效值' : valueText(metricValue)+' '+metric[2];
      return '<div class="cm-board-sweep-row" data-state="'+esc(row.state)+'"><span>'+
        esc(sweep.label)+' '+valueText(row.value)+'</span><strong>'+esc(state)+'</strong>'+
        (result?'<button type="button" data-replay-row="'+i+'">回放</button>':'')+'</div>';
    }).join('');
  }
  field('Curve').onchange = drawSweep;
  field('SweepRows').onclick = event => {
    const row = event.target.closest('[data-replay-row]');
    if (!row || running) return;
    const item = sweep.rows[Number(row.dataset.replayRow)].record;
    board.openReplay({...item,project:{...item.project,files:sweep.files}});
  };
  field('SweepJSON').onclick = () => downloadJSON('板端参数扫描',sweep);
  field('SweepCsv').onclick = () => {
    const rows = [['来源','参数','参数值','状态',...metrics.map(m=>m[1]+(m[2]?'（'+m[2]+'）':'')),'错误信息']];
    for (const row of sweep.rows) {
      const result = row.state==='ok' && (row.record.result || row.record.reference);
      rows.push([modeNames[sweep.source],sweep.label,row.value,row.state,
        ...metrics.map(m=>result ? observation(m,result) : null),row.error || '']);
    }
    const cell = value => {
      let text = String(value??'');
      if (typeof value==='string' && /^[=+@-]/.test(text)) text="'"+text;
      return '"'+text.replace(/"/g,'""')+'"';
    };
    core.download('板端参数扫描.csv','\uFEFF'+rows.map(r=>r.map(cell).join(',')).join('\r\n')+'\r\n','text/csv');
  };
  async function runSweep(state) {
    if (!state) sweep = prepareSweep();
    const selected = sweep.rows.filter(r=>r.state===(state || 'pending'));
    const device = sweep.source==='device';
    const ids = device ? board.ids() : {};
    field('SweepSetup').open=false;
    field('SweepPlan').textContent='扫描设置  '+sweep.label;
    field('Body').scrollTop=0;
    stopping=false;
    running=true;
    field('Task').hidden=false;
    field('TaskBar').max=selected.length;
    field('TaskBar').value=0;
    field('Stop').disabled=false;
    status('');
    try {
      for (const [i,row] of selected.entries()) {
        if (stopping) break;
        field('TaskTitle').textContent = '参数扫描  第 '+(i+1)+' / '+selected.length+' 组';
        const body = {...sweep.request,online:true,settings:{...sweep.settings,[sweep.key]:row.value}};
        try {
          const project = await request('generate',body);
          if (project.artifact_id!==board.project().artifact_id) missing('该参数改变了固件，请重新生成并部署。');
          const actual = device ? await request('run',{...body,...ids}) : null;
          if (actual) board.synchronized(body.settings,draft);
          row.record = record(project,actual,body,false);
          row.state='ok';
          delete row.error;
        } catch (error) {
          row.state='failed';
          row.error=error.message;
        }
        field('TaskBar').value=i+1;
        drawSweep();
      }
    } finally {
      running=false;
      field('Task').hidden=true;
      drawSweep();
      status('');
    }
  }
  field('Stop').onclick = () => {
    stopping=true;
    field('Stop').disabled=true;
    field('TaskTitle').textContent='本组结束后停止';
    drawSweep();
  };
  field('SweepStart').onclick = () => operation('正在准备扫描…',()=>runSweep());
  field('SweepRetry').onclick = () => operation('正在重跑失败组…',()=>runSweep('failed'));
  field('SweepResume').onclick = () => operation('正在继续扫描…',()=>runSweep('pending'));
  // Re-map the captured hard decisions with the same Gray levels as the board.
  function decisionPoints(scheme, bits) {
    const width = {bpsk:1,dbpsk:1,qpsk:2,dqpsk:2,qam16:4}[scheme];
    if (!width) return [];
    const axis = [1/Math.SQRT2,-1/Math.SQRT2];
    const levels = [-3,-1,3,1].map(v=>v/Math.sqrt(10));
    const diff = [[1,0],[0,1],[0,-1],[-1,0]];
    const result = [];
    for (let i=0;i+width<=bits.length;i+=width) {
      const [a,b,c,d] = bits.slice(i,i+width);
      if (scheme==='qam16') result.push([levels[2*a+b],levels[2*c+d]]);
      else if (scheme==='dqpsk') result.push(diff[2*a+b]);
      else if (scheme==='qpsk') result.push([axis[a],axis[b]]);
      else result.push([a?-1:1,0]);
    }
    return result;
  }
  function scatterPlots(steps,nodes) {
    const mod = steps.find(s=>s.kind?.startsWith('mod_'));
    const index = steps.findIndex(s=>s.kind?.startsWith('demod_'));
    if (!mod || index<1) return '';
    const scheme = mod.kind.slice(4);
    const samples = [
      ['发射点',nodes[mod.id] || [],'#7455ad'],
      [steps.some(s=>s.kind==='wave_link')?'解调前':'扰动后',nodes[steps[index-1].id] || [],'#19796f'],
      [scheme.startsWith('d')?'差分判决点':'判决点',decisionPoints(scheme,nodes[steps[index].id] || []),'#c57429']
    ];
    let max = 1;
    for (const [,points] of samples) for (const [i,q] of points) max = Math.max(max,Math.abs(i),Math.abs(q));
    const scale = 43/max;
    return samples.map(([label,points,color])=>{
      const dots = new Set(points.map(([i,q])=>'<circle cx="'+(50+scale*i).toFixed(2)+'" cy="'+(50-scale*q).toFixed(2)+'" r="2.2"/>'));
      return '<figure><svg viewBox="0 0 100 100" role="img" aria-label="'+label+'  横轴 I  纵轴 Q">'+
        '<path d="M4 50H96M50 4V96" stroke="#acc8dc"/><g fill="'+color+'">'+[...dots].join('')+'</g></svg>'+
        '<figcaption>'+label+' '+points.length+'</figcaption></figure>';
    }).join('');
  }
  const sampleStages=new Set(['wave_link','board_rrc','board_frame','board_clock','board_dc','board_iq','board_agc','board_fir','board_match']);
  function deviation(reference,values,label) {
    if(!values?.length || reference?.length!==values.length)return '';
    if(!Array.isArray(values[0])) {
      const wrong=values.reduce((n,v,i)=>n+Number(v!==reference[i]),0);
      return '  '+label+'差错 '+wrong+' / '+values.length;
    }
    let power=0, error=0;
    for(let k=0;k<values.length;k++) {
      const [i,q]=reference[k];
      power+=i*i+q*q;
      error+=(values[k][0]-i)**2+(values[k][1]-q)**2;
    }
    return power>0?'  '+label+' EVM '+valueText(100*Math.sqrt(error/power))+'%':'';
  }
  function drawTrace(project,data,row) {
    const trace = data?.trace || (project.online && !data?.frames ? data : null);
    if (!project.online && !trace) return;
    board.drawWave(trace?.wave);
    field('Trace').hidden = false;
    field('TraceScatter').hidden = true;
    field('TraceErrors').textContent = field('TraceSteps').textContent = field('TraceDetail').textContent = '';
    if (!trace?.nodes) {
      field('TraceTitle').textContent = '本次记录仅含帧统计';
      return;
    }
    const at = trace.index ? '  第 '+(trace.wave?.window?.index || trace.index)+' 帧  第 '+trace.attempt+' 次' : '';
    field('TraceTitle').textContent = '积木探针'+at;
    const bits = trace.errors;
    const target = data.frames?.find(f=>f.index===trace.index);
    const injected = trace.injected_errors?.length ? '注入误码位置  '+trace.injected_errors.join('，')+'  ' : '';
    field('TraceErrors').textContent = injected+(bits?.length ? '信宿错误位（从 1 起）  '+bits.join('，') :
      target && !target.delivered ? '该帧未交付' : Array.isArray(bits) ? '信宿错误位  0' : '');
    const steps = project.steps;
    const split = steps.findIndex(s=>s.kind==='uart_link' || s.kind==='wave_link' && project.endpoints);
    const modulation = steps.find(s=>s.kind?.startsWith('mod_'));
    const reference = (project.batch_reference || project.expected)?.trace;
    const comparable = reference && reference!==trace && reference.index===trace.index && reference.attempt===trace.attempt;
    field('TraceSteps').innerHTML = steps.map((step,i)=>{
      const time = trace.timings_us?.[step.id], count = trace.nodes[step.id]?.length;
      const role = split<0||split===i?'':i<split?'发送端  ':'接收端  ';
      const values=trace.nodes[step.id];
      const symbolStage=modulation && step!==modulation && !sampleStages.has(step.kind) && Array.isArray(values?.[0]);
      const diff=(symbolStage?deviation(trace.nodes[modulation.id],values,'发射'):'')+
        (comparable?deviation(reference.nodes[step.id],values,'参考'):'');
      const samples = count==null?'未采集':count+(sampleStages.has(step.kind)?' 采样点':Array.isArray(trace.nodes[step.id][0])?' 符号':' 位');
      return '<button type="button" data-trace-id="'+esc(step.id)+'"><span>'+role+esc(step.label||step.id)+'</span>'+
        '<span>'+samples+diff+(time==null?'':'  '+valueText(time)+' μs')+'</span></button>';
    }).join('');
    const details = [];
    if (row && row.index!==trace.index) details.push('当前时间线为第 '+row.index+' 帧，探针记录为第 '+trace.index+' 帧。');
    for (const list of Object.values(trace.syndromes || {})) {
      details.push('Hamming 综合征  '+list.join(' '));
    }
    for (const paths of Object.values(trace.viterbi || {})) {
      details.push('Viterbi 共 '+paths.length+' 步，点击译码积木逐步查看四个状态的路径度量。');
    }
    field('TraceDetail').textContent = details.join('  ');
    const plots = scatterPlots(steps,trace.nodes);
    field('TraceScatter').hidden = !plots;
    field('TracePlots').innerHTML = plots;
  }
  field('TraceSteps').onclick = event => {
    const el = event.target.closest('[data-trace-id]');
    if (el) board.inspectBlock(el.dataset.traceId);
  };
  return {attach,buttons,settings,record,chooseTrace,drawTrace,draft:()=>draft};
};
