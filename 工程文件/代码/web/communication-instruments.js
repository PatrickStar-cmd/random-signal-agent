/* The porthole, assistant and bench resolve the same scoped output and reference. */
window.CommunicationMeasurements=(()=>{
  'use strict';
  // Graph Run returns one complete projection per branch. Keep only the
  // common prefix, each receiver's own nodes and the actual merged tail.
  function observations(current,{graph,graphResult}) {
    if(!graph || !graphResult || !current.length || current[0].scope)return current;
    const rows=[];
    function collect(scope,blocks,{experience},branch){
      const ids=new Set(blocks.map(b=>b.id));
      for(const o of experience.observations)if(ids.has(o.id)){
        rows.push({...o,id:scope==='merge'?'merge':scope+'/'+o.id,local_id:o.id,scope,branch,job_id:experience.job_id});
      }
    }
    collect('shared',graph.prefix,graphResult.branches[0].result,0);
    graph.branches.forEach((lane,i)=>collect(lane.id,lane.blocks,graphResult.branches[i].result,i));
    collect('merge',[{id:'merge-output'}],graphResult.merged_result,graph.branches.length);
    collect('tail',graph.tail,graphResult.merged_result,graph.branches.length);
    return rows;
  }
  function outputs(rows,id,meta={}) {
    if(!id)return {};
    const local=id.replace(/^linear\//,'');
    const matches=rows.filter(o=>o.count && (o.job_id || o.i?.length));
    const direct=matches.filter(o=>o.id===local || o.id==='linear/'+local);
    const a=direct.length===1?direct[0]:direct.find(o=>o.branch===meta.activeBranch) ||
      matches.find(o=>o.id===meta.graphActiveBranch+'/'+id) ||
      matches.find(o=>(o.scope==='shared' || o.scope==='tail') && o.local_id===id);
    if(!a)return {};
    // A branch can use its own upstream nodes and the common transmitter.
    const candidates=rows.slice(0,rows.indexOf(a)).filter(o=>o.count===a.count && o.domain===a.domain &&
      o.sample_rate===a.sample_rate && (o.job_id || o.i?.length) &&
      (o.scope==='shared' || (o.scope===a.scope && o.branch===a.branch)));
    const source=candidates.find(o=>/^(mod_|random_bits|pn_bits|bit_pattern|text|image_bits|audio_bits)/.test(o.kind));
    const b=source || candidates.findLast(o=>/^(tx_|board_rrc|interleave)|(_encode|_mod)$/.test(o.kind)) || candidates.at(-1);
    return {a,b};
  }

  // The samples stay rectangular and numeric. The first row also carries the
  // original channel labels, rates and decision settings for reopening a capture.
  function csv(data,{scheme,sps,phase,frame_size}) {
    const keys=data.channels.map((s,i)=>String.fromCharCode(65+i));
    const header=['index',...(data.sample_rate?['seconds']:[]),...keys.flatMap(k=>[k+'_I',k+'_Q']),'diting'];
    const metadata=encodeURIComponent(JSON.stringify({sample_rate:data.sample_rate,scheme,sps,phase,frame_size,
      channels:data.channels.map(({label,sample_rate})=>({label,sample_rate}))}));
    const lines=[header.join(',')];
    for(let i=0;i<data.count;i++){
      const index=data.offset+i;
      lines.push([index,...(data.sample_rate?[data.start_time==null?index/data.sample_rate:data.start_time+i/data.sample_rate]:[]),
        ...data.channels.flatMap(s=>[s.i[i],s.q[i]]),i===0?metadata:''].join(','));
    }
    return lines.join('\n');
  }

  function parseCSV(text,name,defaultRate) {
    const lines=text.trim().split(/\r?\n/).filter(s=>s.trim());
    if(!lines.length)throw Error('请导入有采样值的表格。');
    const cells=line=>line.trim().split(/[,;\t]/.test(line)?/[,;\t]/:/\s+/).map(x=>x.trim());
    const first=cells(lines[0]);
    const header=first.some(v=>!Number.isFinite(Number(v)));
    const index=header && /^(index|序号|采样序号)$/i.test(first[0]);
    const time=header && /^(time|t|seconds|时间)(\s*\(?s\)?|_s|（秒）)?$/i.test(first[Number(index)]);
    const native=index && first.at(-1)==='diting';
    if(native)first.pop();
    let meta;
    const table=lines.slice(Number(header),200000+Number(header)).map((line,k)=>{
      const row=cells(line);
      if(native){
        const raw=row.pop();
        if(!k)meta=JSON.parse(decodeURIComponent(raw));
      }
      if(row.length!==first.length || row.some(v=>!v || !Number.isFinite(Number(v))))throw Error('请按列填写完整数值。');
      return row.map(Number);
    });
    if(!table.length || (table.length<2 && !native))throw Error('请选择至少两行数值的信号列。');
    const origin=index?table[0][0]:0;
    if(index && (!Number.isSafeInteger(origin) || table.some((r,i)=>r[0]!==origin+i)))throw Error('请使用连续递增的采样序号。');
    let rate=native?meta.sample_rate:index?null:defaultRate;
    let startTime;
    if(time){
      const col=Number(index);
      startTime=table[0][col];
      const dt=native?1/rate:table[1][col]-startTime;
      if(!(dt>0 && Number.isFinite(dt)) || table.some((row,i)=>Math.abs(row[col]-startTime-i*dt)>dt*.01))
        throw Error('请使用等间隔递增的秒时间列。');
      if(!native)rate=1/dt;
      if(startTime===origin/rate)startTime=undefined;
    }
    const sources=[];
    for(let col=Number(index)+Number(time);col<first.length && sources.length<4;col++){
      const k=sources.length;
      const pair=header && /(^|_)I$/i.test(first[col]) && first[col+1]?.toUpperCase()===first[col].toUpperCase().replace(/I$/,'Q');
      const title=pair?first[col].replace(/(^|_)I$/i,''):first[col];
      const channel=meta?.channels[k];
      sources.push({source:'data',i:table.map(row=>row[col]),q:pair?table.map(row=>row[col+1]):undefined,
        origin,startTime,sample_rate:rate,originalRate:channel?.sample_rate,count:table.length,
        label:channel?.label || (header && title?title:name+' '+(k+1)),group:'表格导入',
        scheme:meta?.scheme,sps:meta?.sps,phase:meta?.phase,frame:meta?.frame_size});
      if(pair)col++;
    }
    if(!sources.length || (native && sources.length!==meta.channels.length))throw Error('请核对表格信号通道。');
    return sources;
  }
  return {observations,outputs,csv,parseCSV};
})();

/* A capture is shared by all instruments, including CSV and JSON exports. */
window.createCommunicationInstruments = function(core,ctx) {
  'use strict';
  const {byId,esc,get,download}=core;
  const {outputs,csv,parseCSV}=window.CommunicationMeasurements;
  const station=window.CommunicationStation;
  const readRows=()=>window.CommunicationMeasurements.observations(ctx.observations(),ctx.meta());
  function selected(id,rows=readRows()) {
    const key=id || (ctx.graphEditor?.active() && ctx.graphEditor.selectedKey()) || get().selectedId;
    return outputs(rows,key,ctx.meta());
  }
  const $=id=>byId('ci'+id);
  const dialog=document.createElement('dialog');
  dialog.id='cmInstrumentDialog';
  dialog.setAttribute('aria-labelledby','ciHeading');
  const tools=[
    ['scope','〰️','数字示波器'],['spectrum','📶','频谱分析仪'],['constellation','✨','星座分析仪'],['eye','👁️','眼图分析仪'],
    ['errors','📉','误码率测试仪'],['generator','🎛️','信号发生器'],['correlation','🔗','相关分析仪'],['timefreq','🌊','时频分析仪'],
    ...window.CommunicationBench.tools,...station.tools
  ];
  const option=items=>Object.entries(items).map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join('');
  const input=(id,label,value,min,max,step='any')=>'<label>'+label+'<input type="number" id="ci'+id+'" min="'+min+'" max="'+max+
    '" step="'+step+'" value="'+value+'" required></label>';
  const select=(id,label,items)=>'<label>'+label+'<select id="ci'+id+'">'+option(items)+'</select></label>';
  const channels=['A','B','C','D'];
  const colors=['#16618a','#07847d','#bf6635','#ac468c'];
  const formats={qpsk:'QPSK',bpsk:'BPSK',qam16:'16-QAM',psk8:'8PSK',qam64:'64-QAM',bits:'0 / 1 比特'};
  const settings=select('Scheme','判决方式',{...formats,analog:'模拟波形'})+input('Sps','每符号采样',8,1,256,1)+input('Phase','判决点  从 0 起',4,0,7,1)+
    input('Frame','每帧位数',64,1,65536,1)+select('Trigger','A 路 I 触发',{free:'自由',rising:'上升沿',falling:'下降沿',clip:'幅度越限',residual:'A/B 残差越限',decision:'判决差错',loss:'同步失锁'})+
    input('Level','触发电平',0,-1e9,1e9)+input('Offset','起始点',0,0,262143,1)+input('Count','窗口点数',1024,1,8192,1)+input('Pre','触发前点数',100,0,8191,1)+input('Post','触发后点数',250,0,8191,1);
  const generator=select('Shape','波形',{...formats,uart:'UART 串口',rs1:'RS1 丢包与重传',sine:'正弦波',square:'方波',chirp:'线性扫频  1 秒',dual:'双音',noise:'高斯噪声'})+
    input('Rate','采样率 / Hz',4096,.001,1e9)+input('Amplitude','幅度',1,0,1e6)+input('Angle','相位 / °',0,-360,360)+
    input('Frequency','波形频率 / Hz',128,0,5e8)+input('Frequency2','第二频率 / Hz',1024,0,5e8)+
    input('SNR','信噪比 / dB',14,-40,120)+input('Seed','随机种子',42,0,2147483647,1)+input('Cfo','载波频偏 / Hz',0,-5e8,5e8)+
    '<label>串口文本<input type="text" maxlength="100" id="ciUART" value="Diting"></label>';
  const controls={
    ...window.CommunicationBench.controls(select),
    ...station.controls(select),
    scope:select('Axis','分量',{i:'I',q:'Q',both:'I 与 Q',magnitude:'幅度'})+
      '<button type="button" id="ciZoom">测量选区</button><button type="button" id="ciReset">还原</button>',
    spectrum:select('Spectral','显示',{psd:'Welch 功率谱',fft:'FFT 幅度谱'}),
    correlation:select('Cross','显示',{lag:'互相关',csd:'互功率谱',coherence:'相干系数'}),
    timefreq:select('Transform','显示',{stft:'STFT',morlet:'Morlet 小波',waterfall:'瀑布图'})
  };
  const extras={
    ...window.CommunicationBench.extras(input,select),
    ...station.extras(input,select),
    constellation:'<details><summary>判决分组与聚类中心</summary><div id="ciGroups"></div></details>',
    generator:'<div class="ci-fields">'+generator+'</div><p>采样信噪比设为 120 dB 关闭加噪。数字波形使用采集设置中的每符号采样点数。</p>'+
      '<button id="ciApply" type="button" class="ci-primary">接入 A 输出与 B 参考</button>'
  };
  const card=([key,emoji,label])=>'<section class="ci-card" data-ci-card="'+key+'"><div class="ci-card-title"><h3>'+emoji+' '+label+'</h3>'+
    (controls[key]||'')+'</div>'+(key==='generator'?'':'<canvas id="ciPlot-'+key+'" aria-label="'+label+'"></canvas>'+
    '<div class="ci-readout" id="ciInfo-'+key+'"></div>')+(extras[key]||'')+'</section>';
  dialog.innerHTML='<div class="ci-shell"><div class="ci-title"><h2 id="ciHeading">📟 虚拟仪器</h2>'+
    '<button type="button" id="ciFreeze" aria-pressed="false">冻结采样</button><button type="button" id="ciCSV">导出采样</button><button type="button" id="ciJSON">导出测量</button>'+
    '<button type="button" id="ciFull">全屏</button><button id="ciClose" type="button" autofocus>关闭</button></div>'+
    '<div class="ci-main"><div class="ci-strip">'+channels.map(k=>select('Source'+k,k+(k==='B'?' 参考':''),{})).join('')+
    '<button type="button" id="ciRun" class="ci-primary">▶ 同步测量</button></div>'+
    '<div class="ci-toolbar"><details id="ciSettings"><summary>⚙️ 采集设置</summary><div class="ci-fields">'+settings+'</div><div class="ci-prefs"><button type="button" id="ciSaveSetup">保存配置</button><button type="button" id="ciLoadSetup">应用已存配置</button></div></details>'+
    '<details id="ciImport"><summary>📥 多通道导入</summary><div class="ci-files">'+input('ImportRate','表格采样率 / Hz',4096,.001,1e9)+
    '<label>CSV / TXT 或音频<input type="file" id="ciFile" accept=".csv,.txt,audio/*"></label></div>'+
    '<p>支持序号、时间（秒）和相邻的 I/Q 列。保留前 4 路，每路最多 200000 点。仪器 CSV 自动恢复采样率和判决设置。</p></details>'+
    '<button type="button" id="ciRefresh">刷新来源</button><button type="button" id="ciEvent">截取事件</button><button type="button" id="ciIdentify">系统辨识</button><output id="ciStatus" role="status"></output></div>'+
    station.bar(select,tools)+
    '<div id="ciLegend"></div><div class="ci-linked"><div class="ci-cursors">'+['P','Q'].map(k=>'<label>游标 '+k+'<input type="range" id="ciCursor'+k+'" min="0" max="1" step="1"></label>').join('')+'</div>'+
    '<output id="ciRange"></output><button type="button" id="ciLinkedZoom">同步放大</button><button type="button" id="ciLinkedReset">还原</button>'+
    select('PinView','图表',Object.fromEntries(tools.filter(t=>t[0]!=='generator').map(([key,,label])=>[key,label])))+
    '<button type="button" id="ciRemember" class="ci-primary">📌 记入手册</button></div><div id="ciGrid">'+tools.map(card).join('')+'</div></div></div>';
  document.body.append(dialog);
  let sources=new Map(), imports=[], snapshot, capture, prior, pending=false, selection='P';
  const fmt=(v,unit='')=>Number.isFinite(v)?Number(v.toPrecision(5))+unit:'—';
  const num=id=>$(id).valueAsNumber;
  const status=(text,error=false)=>{$('Status').textContent=text;$('Status').classList.toggle('ci-error',error);};
  const jobName=b=>b.kind?.replace(/^mod_|^demod_/,'');
  const analogSteps=['board_rrc','wave_link','board_dc','board_agc','board_iq','board_fir','board_match','board_clock','board_frame'];
  function addBoard(record) {
    if(!record)return;
    for(const [group,source,prefix] of [['板端实测',record.result,'device'],['板端参考',record.reference,'board']]) {
      const trace=source?.trace || source;
      if(!trace?.nodes)continue;
      const steps=record.project?.steps || [];
      const wave=trace.wave,scheme=jobName(steps.find(s=>s.kind?.startsWith('mod_')) || {});
      for(const step of steps) {
        const list=trace.nodes[step.id];
        if(!list?.length)continue;
        const pairs=Array.isArray(list[0]), samples=analogSteps.includes(step.kind);
        const rate=wave && pairs ? samples ? wave.measured_sample_rate || wave.rate*wave.sps : wave.measured_symbol_rate || wave.rate : null;
        sources.set(prefix+':'+step.id,{source:'data',group,label:step.label || step.kind,
          i:pairs?list.map(x=>x[0]):list,q:pairs?list.map(x=>x[1]):undefined,sample_rate:rate,
          sps:samples?wave?.sps || 1:1,scheme:pairs?scheme:'bits',count:list.length});
      }
    }
  }
  function fillSources() {
    const grouped=new Map();
    for(const [key,s] of sources) {
      if(!grouped.has(s.group))grouped.set(s.group,{});
      grouped.get(s.group)[key]=s.label+(s.count?'  '+s.count+' 点':'');
    }
    const options=[...grouped.entries()].map(([k,v])=>'<optgroup label="'+esc(k)+'">'+option(v)+'</optgroup>').join('');
    for(const k of channels) {
      const control=$('Source'+k), previous=control.value;
      control.innerHTML=(k==='A'?'':'<option value="">关闭</option>')+options;
      if(sources.has(previous))control.value=previous;
    }
  }
  const setSps=value=>{
    $('Sps').value=value;
    $('Phase').max=value-1;
    $('Phase').value=Math.floor(value/2);
  };
  function sourceChanged() {
    const s=sources.get($('SourceA').value);
    $('Scheme').value=s.scheme in formats?s.scheme:'analog';
    setSps(s.sps || 1);
    if(s.phase!=null)$('Phase').value=s.phase;
    if(s.frame!=null)$('Frame').value=s.frame;
    $('Offset').value=0;
    prior=null;
  }
  function pair(a,b='') {
    channels.forEach((k,i)=>$('Source'+k).value=[a,b,'',''][i]);
    sourceChanged();
  }
  async function refresh(selectActive=false,id) {
    const remote=await ctx.request('instruments',{mode:'sources'});
    sources=new Map([
      ['generator',{source:'generator',group:'信号发生器',label:'发生器输出',sps:num('Sps'),scheme:$('Shape').value}],
      ['ideal',{source:'generator',group:'信号发生器',label:'发生器参考',reference:true,sps:num('Sps'),scheme:$('Shape').value}]
    ]);
    const current=get(),scheme=current.result?.constellation?.scheme;
    const observations=readRows();
    for(const [index,o] of observations.entries()) {
      if(!o.count)continue;
      const rate=o.sample_rate, sps=rate&&o.symbol_rate ? Math.round(rate/o.symbol_rate) : 1;
      const branch=ctx.meta().graph?.branches.find(b=>b.id===o.scope);
      const spec={group:'积木输出',label:(branch?branch.name+' ':'')+o.label,count:o.count,sample_rate:rate,sps:Math.max(1,Math.min(256,sps)),
        scheme:o.domain==='比特'?'bits':o.domain?.includes('复') || o.kind?.startsWith('mod_') ? scheme : null};
      if(o.job_id)sources.set('node:'+index,{...spec,source:'job',id:o.job_id,block_id:o.id,branch:o.branch});
      else if(o.i?.length)sources.set('node:'+index,{...spec,source:'data',i:o.i,q:o.q,count:o.i.length});
    }
    const sink=current.result?.sink;
    if(sink?.values?.length) {
      for(const [key,label] of [['values','接收'],['reference','发送']]) {
        if(sink[key]?.length)sources.set(key,{source:'data',group:'信宿对照',label:label+'信号',i:sink[key],
          count:sink[key].length,sample_rate:sink.sample_rate,scheme:sink.kind==='analog'?null:'bits'});
      }
    }
    addBoard(ctx.record());
    for(const s of remote.sources)sources.set('session:'+s.key,{...s,group:'信号工作台'});
    imports.forEach((s,i)=>sources.set('file:'+i,s));
    fillSources();
    if(selectActive) {
      const {a,b}=selected(id,observations);
      if(a)pair('node:'+observations.indexOf(a),b?'node:'+observations.indexOf(b):'');
      else if(id)throw Error('请先运行该积木，再接入仪器。');
      else if(sources.has('values'))pair('values',sources.has('reference')?'reference':'');
      else pair('generator','ideal');
    }
    return observations;
  }
  function descriptor(key) {
    const s=sources.get(key);
    if(s.source==='data')return {source:'data',label:s.label,i:s.i,q:s.q,sample_rate:s.sample_rate};
    return s;
  }
  function requestBody() {
    const selected=channels.map(k=>$('Source'+k).value);
    if(selected.slice(1).some((k,i)=>k && !selected[i]))throw Error('请按 A、B、C、D 依次接入通道。');
    const specs=selected.filter(Boolean).map(descriptor);
    for(const panel of [$('Settings'),...['logic','channel'].map(key=>dialog.querySelector('[data-ci-card="'+key+'"]')),...(specs.some(s=>s.source==='generator')?[dialog.querySelector('[data-ci-card="generator"]')]:[])]) {
      const bad=panel.querySelector('input:invalid');
      if(bad){panel.open=true;panel.hidden=false;bad.reportValidity();throw Error('请核对采集和发生器参数。');}
    }
    const config=window.CommunicationBench.settings($);
    config.analysis.protocol=$('Protocol').value;
    return {...config,channels:specs,count:num('Count'),offset:num('Offset'),sps:num('Sps'),phase:num('Phase'),frame_size:num('Frame'),
      trigger:$('Trigger').value,level:num('Level'),scheme:$('Scheme').value,transform:$('Transform').value,
      generator:{kind:$('Shape').value,sample_rate:num('Rate'),frequency:num('Frequency'),frequency2:num('Frequency2'),
        amplitude:num('Amplitude'),phase:num('Angle'),sps:num('Sps'),snr:num('SNR'),seed:num('Seed'),offset_hz:num('Cfo'),text:$('UART').value,parity:$('Parity').value}};
  }
  async function measure({anchor}={}) {
    if(pending)return;
    const input=requestBody();
    pending=true;
    dialog.querySelectorAll('input,select,button').forEach(el=>{if(el!==$('Close'))el.disabled=true;});
    status('正在同步测量…');
    try {
      // A clipped event can lose its leading edge or preceding lock window.
      // Keep the original marker when measuring its selected neighborhood.
      const anchored=Number.isInteger(anchor)&&input.trigger!=='free';
      const data=await ctx.request('instruments',anchored?{...input,trigger:'free'}:input);
      if(anchored)data.trigger=anchor<data.count?anchor:null;
      capture=input;measuredSetup=setup();measuredDocument=retainDocument();
      const source=sources.get($('SourceA').value);
      if(source.origin!=null){
        data.offset+=source.origin;
        if(source.startTime!=null && data.sample_rate)data.start_time=source.startTime+input.offset/data.sample_rate;
      }
      data.channels.forEach((s,i)=>{
        const src=sources.get($('Source'+channels[i]).value);
        if(src.originalRate!==undefined)s.sample_rate=src.originalRate;
      });
      desk.archive(snapshot,data);
      snapshot=data;
      const n=data.count;
      for(const name of ['P','Q'])$('Cursor'+name).max=n-1;
      $('CursorP').value=data.trigger || 0;
      $('CursorQ').value=Math.min(n-1,num('CursorP')+Math.floor(n/2));
      if(num('CursorP')===num('CursorQ'))$('CursorQ').value=0;
      $('Legend').innerHTML=data.channels.map((s,k)=>{
        const source=data.alignment?.channels[k];
        const rate=source?'  原采样率 '+fmt(source.original_hz,' Hz')+'  原谱峰 '+fmt(source.peak_hz,' Hz'):
          s.sample_rate?'  '+fmt(s.sample_rate,' Hz'):'';
        return '<span style="--channel:'+colors[k]+'"><b>'+channels[k]+'</b>'+esc(s.label)+'  RMS '+fmt(s.rms)+rate+'</span>';
      }).join('');
      const trigger=input.trigger==='free'?'自由触发':data.trigger==null?'等待触发':'触发点 '+(data.offset+data.trigger);
      const axis=data.alignment?'对齐至 '+fmt(data.sample_rate,' Hz')+'  公共带宽 '+fmt(data.alignment.common_band_hz,' Hz'):
        data.sample_rate?fmt(data.sample_rate,' Hz'):'按序号对齐';
      status(n+' 点  '+axis+'  '+trigger);
      render();
    } finally {
      pending=false;
      dialog.querySelectorAll('input,select,button').forEach(el=>el.disabled=false);
      $('Reset').disabled=$('LinkedReset').disabled=!prior;
      lockSources();
    }
  }
  const act=fn=>async(...args)=>{try{await fn(...args);}catch(error){status(error.message,true);}};
  // Freeze aligned samples instead of holding on to transient queue/job IDs.
  const setupKey='diting.bench.062';
  let frozen=null, measuredSetup, measuredDocument=null;
  const labels=Object.fromEntries(tools.map(([key,,name])=>[key,name]));
  function setup() {
    return {
      fields:Object.fromEntries([...dialog.querySelectorAll('select,input[type=number],input[type=text]')]
        .filter(e=>!/^ci(Source|Import|Pin)/.test(e.id)).map(e=>[e.id,e.value])),
      visible:tools.filter(([key])=>!dialog.querySelector('[data-ci-card="'+key+'"]').hidden).map(([key])=>key),
      cursors:[num('CursorP'),num('CursorQ')],view:$('PinView').value,layout:desk.layout()
    };
  }
  function measurementSetup(){
    const config=setup();
    for(const [id,value] of Object.entries(measuredSetup.fields)){
      if(!/Plot$/.test(id) && !['ciAxis','ciSpectral','ciCross','ciLayout','ciMath','ciScale','ciPersistence','ciDecay','ciNote','ciBaseline','ciMarker','ciMathGain','ciJump'].includes(id))
        config.fields[id]=value;
    }
    return config;
  }
  function applySetup(config) {
    for(const [id,value] of Object.entries(config.fields)){
      const field=dialog.querySelector('#'+CSS.escape(id));
      if(field?.matches('select,input[type=number],input[type=text]'))field.value=value;
    }
    $('Phase').max=num('Sps')-1;
    const decision=$('Scheme').value;
    $('Shape').onchange();
    $('Scheme').value=decision;
    for(const b of dialog.querySelectorAll('[data-ci-tool]')){
      const on=config.visible.includes(b.dataset.ciTool);
      dialog.querySelector('[data-ci-card="'+b.dataset.ciTool+'"]').hidden=!on;
      b.setAttribute('aria-pressed',String(on));
    }
    $('PinView').value=config.view;
    desk.restore(config.layout);
  }
  function setCursors(config){
    $('CursorP').value=config.cursors[0];$('CursorQ').value=config.cursors[1];render();
  }
  function freezeData() {
    return {csv:csv(snapshot,capture),anchor:snapshot.trigger,config:measurementSetup(),source:capture.channels.map(({i,q,...spec})=>spec)};
  }
  function retainDocument(){
    if(frozen)return frozen.document;
    const keys=channels.map(k=>$('Source'+k).value);
    if(keys.some(k=>/^board:|^device:/.test(k)))return ctx.record()?.document || null;
    if(!keys.some(k=>/^node:|^values$|^reference$/.test(k)))return null;
    return window.communicationNotebook.snapshot();
  }
  function attach(data,doc){
    frozen={...data,document:doc};
    const rows=parseCSV(data.csv,'实验手册');
    rows.forEach((s,i)=>sources.set('frozen:'+i,{...s,group:'冻结采样'}));
    fillSources();
    channels.forEach((k,i)=>$('Source'+k).value=i<rows.length?'frozen:'+i:'');
    applySetup(data.config);
    $('Offset').value=0;
    $('Count').value=rows[0].count;
    $('Freeze').setAttribute('aria-pressed','true');$('Freeze').textContent='解除冻结';
    prior=null;
  }
  function release(){
    frozen=null;
    $('Freeze').setAttribute('aria-pressed','false');$('Freeze').textContent='冻结采样';
    for(const k of [...sources.keys()])if(k.startsWith('frozen:'))sources.delete(k);
    prior=null;
  }
  function lockSources(){
    for(const k of channels)$('Source'+k).disabled=!!frozen;
    for(const id of ['Apply','File','Refresh'])$(id).disabled=!!frozen;
  }
  $('SaveSetup').onclick=act(()=>{
    localStorage.setItem(setupKey,JSON.stringify(setup()));
    status('已保存显示、采集、触发与分析设置。');
  });
  $('LoadSetup').onclick=act(async()=>{
    const config=JSON.parse(localStorage.getItem(setupKey));
    if(!config)throw Error('请先保存一次仪器设置。');
    applySetup(config);
    await measure();setCursors(config);
  });
  $('Freeze').onclick=act(async()=>{
    if(frozen){
      const live=frozen.live;release();
      await refresh(true);
      if(live){applySetup(live.config);channels.forEach((k,i)=>$('Source'+k).value=live.keys[i]);}
      await measure(live);if(live)setCursors(live.config);
      return;
    }
    const data=freezeData();
    data.live={anchor:data.anchor,config:data.config,keys:channels.map(k=>$('Source'+k).value)};
    attach(data,measuredDocument);await measure(data);setCursors(data.config);
    status('采样已冻结  可放大、切换仪器或记入手册。');
  });
  const identification=window.createCommunicationIdentification(core,ctx,dialog);
  $('Identify').onclick=()=>identification.open();
  window.restoreCommunicationInstrument=async(details,doc=null)=>{
    if(details.identification)return identification.restore(details.identification);
    if(!dialog.open)dialog.showModal();
    release();await refresh();
    attach(details,doc);await measure(details);setCursors(details.config);
    dialog.querySelector('[data-ci-card="'+CSS.escape(details.config.view)+'"]').scrollIntoView({block:'center'});
  };
  $('Remember').onclick=act(async()=>{
    const key=$('PinView').value;
    const card=dialog.querySelector('[data-ci-card="'+key+'"]');
    const canvas=$('Plot-'+key);
    if(card.hidden||canvas.hidden)throw Error('请在已显示的仪器中选择有效图表。');
    const metrics={count:snapshot.count,offset:snapshot.offset,sample_rate:snapshot.sample_rate,
      ber:snapshot.errors?.ber,bit_errors:snapshot.errors?.bit_errors,evm_percent:snapshot.constellation?.evm,
      peak_hz:snapshot.spectrum.peak_hz,bandwidth_hz:snapshot.spectrum.bandwidth,
      cursor_p:snapshot.offset+num('CursorP'),cursor_q:snapshot.offset+num('CursorQ')};
    const details=freezeData();
    const readout=$('Info-'+key).textContent;
    const info=snapshot.channels.map((ch,i)=>channels[i]+' '+ch.label).join('  ');
    const extra={
      modulation:{'符号速率':snapshot.modulation?.baud,'载波频偏':snapshot.modulation?.frequency,'初相 / °':snapshot.modulation?.phase_deg},
      channel:{'峰值抽头':snapshot.channel?.peak,'时延扩展':snapshot.channel?.rms_delay},
      sync:{'锁定占比':snapshot.sync?.lock_ratio,'失锁次数':snapshot.sync?.losses.length},
      noise:{'标准差':snapshot.noise?.sigma,'去均值功率':snapshot.noise?.power},
      logic:{'UART 帧数':snapshot.logic.frames.length,'UART 异常帧数':snapshot.logic.frames.filter(f=>!f.stop||!f.parity).length},
      filter:{'直流增益 / dB':snapshot.filter.gain_db[0],'峰值增益 / dB':Math.max(...snapshot.filter.gain_db)}
    };
    Object.assign(metrics,extra[key],station.metrics(snapshot)[key]);
    const summary=[info,snapshot.count+' 点',readout,$('Range').textContent,$('Note').value].filter(Boolean).join('  ');
    await window.communicationNotebook.add({kind:'instrument',title:labels[key]+'  '+snapshot.channels[0].label,
      summary,document:measuredDocument,details,
      metrics:Object.fromEntries(Object.entries(metrics).filter(([,v])=>Number.isFinite(v))),
      image:canvas.toDataURL('image/png')});
    status('已记入实验手册  '+labels[key]);
  });
  $('Run').onclick=act(measure);
  $('Refresh').onclick=act(async()=>{await refresh();await measure();});
  $('Apply').onclick=act(async()=>{
    const s=sources.get('generator');
    s.scheme=['uart','rs1'].includes($('Shape').value)?'bits':$('Shape').value;
    s.sps=num('Sps');
    if($('Shape').value==='rs1'){
      const size=new TextEncoder().encode($('UART').value).length;
      const width=$('Parity').value==='none'?10:11;
      $('Count').value=Math.min(8192,(4*(9+size)*width+3)*s.sps);
      $('Protocol').value='rs1';$('Baud').value=0;
    } else if($('Shape').value==='uart')$('Protocol').value='uart';
    pair('generator','ideal');
    await measure();
  });
  $('SourceA').onchange=sourceChanged;
  $('Sps').onchange=()=>setSps(num('Sps'));
  $('Shape').onchange=event=>{
    const kind=$('Shape').value;
    $('Frequency').parentNode.hidden=!['sine','dual','chirp','square'].includes(kind);
    $('Frequency2').parentNode.hidden=!['dual','chirp'].includes(kind);
    $('Cfo').parentNode.hidden=!(kind in formats) || kind==='bits';
    $('UART').parentNode.hidden=!['uart','rs1'].includes(kind);
    if(kind==='rs1' && event)$('SNR').value=120;
    $('Scheme').value=['uart','rs1'].includes(kind)?'bits':kind in formats?kind:'analog';
  };
  $('Shape').onchange();
  $('Event').onclick=act(async()=>{
    if(capture.trigger==='free'||snapshot.trigger==null)throw Error('请先选择触发条件并在窗口中捕获事件。');
    $('CursorP').value=Math.max(0,snapshot.trigger-num('Pre'));
    $('CursorQ').value=Math.min(snapshot.count-1,snapshot.trigger+num('Post'));
    await zoom();
  });
  async function zoom(){
    const [p,q]=[num('CursorP'),num('CursorQ')].sort((a,b)=>a-b);
    if(p===q)throw Error('请拉开两个游标。');
    prior ||= {count:capture.count,start:capture.offset,phase:capture.phase,anchor:snapshot.trigger};
    const anchor=capture.trigger===$('Trigger').value && snapshot.trigger!=null &&
      snapshot.trigger>=p && snapshot.trigger<=q ? snapshot.trigger-p : null;
    $('Count').value=q-p+1;
    $('Offset').value=capture.offset+p;
    const oldPhase=capture.phase, sps=capture.sps;
    $('Phase').value=((oldPhase-p)%sps+sps)%sps;
    await measure({anchor});
  }
  $('Zoom').onclick=$('LinkedZoom').onclick=act(zoom);
  $('Reset').onclick=$('LinkedReset').onclick=act(async()=>{
    $('Count').value=prior.count;
    $('Offset').value=prior.start;$('Phase').value=prior.phase;
    const {anchor}=prior;
    prior=null;
    await measure({anchor});
  });
  $('CSV').onclick=()=>download('同步采样.csv',csv(snapshot,capture),'text/csv');
  $('JSON').onclick=()=>{
    const options={...capture,channels:capture.channels.map(({i,q,...meta})=>meta)};
    download('虚拟仪器测量.json',JSON.stringify({options,measurements:snapshot,cursors:[num('CursorP'),num('CursorQ')]}),'application/json');
  };
  async function importFile(file) {
    if(file.size>16777216)throw Error('请选择 16 MiB 以内的信号文件。');
    if(/\.(csv|txt)$/i.test(file.name)) {
      return parseCSV(await file.text(),file.name,num('ImportRate'));
    }
    const audio=new AudioContext();
    try {
      const buffer=await audio.decodeAudioData(await file.arrayBuffer());
      const count=Math.min(200000,buffer.length);
      return Array.from({length:Math.min(4,buffer.numberOfChannels)},(_,i)=>({source:'data',group:'音频导入',
        i:Array.from(buffer.getChannelData(i).subarray(0,count)),sample_rate:buffer.sampleRate,count,label:file.name+' '+(i+1)}));
    } finally {await audio.close();}
  }
  $('File').onchange=act(async()=>{
    const file=$('File').files[0];
    if(!file)return;
    imports=await importFile(file);
    $('File').value='';
    await refresh();
    pair('file:0');
    $('Count').value=Math.min(8192,imports[0].count);
    imports.forEach((s,k)=>$('Source'+channels[k]).value='file:'+k);
    $('Import').open=false;
    await measure();
  });

  function graph(key,xlim,ylim,xUnit,yUnit) {
    const canvas=$('Plot-'+key);
    const width=canvas.clientWidth, height=canvas.clientHeight, scale=Math.min(devicePixelRatio,2);
    canvas.width=width*scale;
    canvas.height=height*scale;
    const c=canvas.getContext('2d');
    c.scale(scale,scale);c.fillStyle='#f4fbfc';c.fillRect(0,0,width,height);
    const x0=55,x1=width-24,y0=20,y1=height-32;
    const [xmin,xmax]=xlim, [ymin,ymax]=ylim;
    const x=v=>x0+(x1-x0)*(v-xmin)/(xmax-xmin||1);
    const y=v=>y1-(y1-y0)*(v-ymin)/(ymax-ymin||1);
    const label=v=>Number(v.toPrecision(3));
    c.font='11px system-ui';
    c.fillStyle='#43617d';
    c.lineWidth=1;
    c.beginPath();
    for(let i=0;i<=4;i++) {
      const yy=y1-(y1-y0)*i/4;
      c.moveTo(x0,yy);c.lineTo(x1,yy);
      c.textAlign='right';
      c.fillText(label(ymin+(ymax-ymin)*i/4),x0-5,yy+4,48);
      if(width<365 && i%2)continue;
      const xx=x0+(x1-x0)*i/4;
      c.moveTo(xx,y0);c.lineTo(xx,y1);
      c.textAlign='center';
      c.fillText(label(xmin+(xmax-xmin)*i/4),xx,y1+15,44);
    }
    c.strokeStyle='#cedff2';c.stroke();
    const left=['scope','sync','logic','timefreq','protocol'].includes(key);
    c.textAlign=left?'right':'left';c.fillText(yUnit,left?x0-6:x0,12,left?x0-6:x1-x0);
    c.textAlign='right';c.fillText(xUnit,x1,height-2);
    function path(xv,yv,color=colors[0],stroke=1.4) {
      c.beginPath();c.lineWidth=stroke;c.strokeStyle=color;
      yv.forEach((v,i)=>{
        if(v===null)return;
        if(i && yv[i-1]===null)c.moveTo(x(xv?xv[i]:i),y(v));
        else c.lineTo(x(xv?xv[i]:i),y(v));
      });
      c.stroke();
    }
    function dot(a,b,size,color) {
      c.beginPath();c.arc(x(a),y(b),size,0,Math.PI*2);c.fillStyle=color;c.fill();
    }
    return {x,y,x0,x1,y0,y1,c,path,dot};
  }
  function range(values) {
    const a=Math.min(...values), b=Math.max(...values), pad=(b-a)*.06 || .1;
    return [a-pad,b+pad];
  }
  const info=(key,text)=>$('Info-'+key).textContent=text;
  const pct=n=>n==null?'—':fmt(n*100,'%');
  const time=i=>snapshot.start_time==null?(snapshot.offset+i)/(snapshot.sample_rate||1):snapshot.start_time+i/snapshot.sample_rate;
  const timeUnit=()=>snapshot.sample_rate?'时间 / s':'采样序号';
  function link(key,v,vertical=false){
    const end=snapshot.count-1;
    const marks=[['P',num('CursorP')],['Q',num('CursorQ')]];
    if(capture.trigger!=='free'&&snapshot.trigger!=null)marks.push(['T',snapshot.trigger]);
    const at=n=>Math.max(0,Math.min(1,n/(end||1)));
    const labels=[];
    for(const [name,index] of marks){
      const fraction=at(index);
      const x=v.x0+fraction*(v.x1-v.x0);
      const y=v.y1-fraction*(v.y1-v.y0);
      const c=v.c;
      c.save();c.beginPath();c.lineWidth=1.3;c.strokeStyle=c.fillStyle=name==='T'?'#de701e':'#b13b73';
      let place=vertical?y:x;
      const step=place<(vertical?v.y1:v.x1)-15?11:-11;
      while(labels.some(a=>Math.abs(a-place)<10))place+=step;
      labels.push(place);
      c.textAlign='center';
      if(vertical){c.moveTo(v.x0,y);c.lineTo(v.x1,y);c.fillText(name,v.x1+13,place);}
      else{c.moveTo(x,v.y0);c.lineTo(x,v.y1);c.fillText(name,place,12);}
      c.stroke();c.restore();
    }
    $('Plot-'+key).onclick=e=>{
      const f=vertical?(v.y1-e.offsetY)/(v.y1-v.y0):(e.offsetX-v.x0)/(v.x1-v.x0);
      $('Cursor'+selection).value=Math.round(Math.max(0,Math.min(1,f))*end);
      selection=selection==='P'?'Q':'P';
      render();
    };
  }
  function scope() {
    const data=snapshot, p=num('CursorP'), q=num('CursorQ');
    const mode=$('Axis').value;
    const list=data.channels.map(s=>mode==='magnitude'?s.i.map((v,k)=>Math.hypot(v,s.q[k])):mode==='q'?s.q:s.i);
    const overlay=desk.overlay(data,mode);
    const auto=Math.max(...data.channels.map(s=>s.peak),...overlay.map(s=>s.max))*1.07 || 1;
    const peak=num('Scale')>0?num('Scale'):auto;
    const x=list[0].map((_,i)=>time(i));
    const ymin=mode==='magnitude' && !overlay.length?0:-peak;
    const view=graph('scope',[x[0],x.at(-1) || time(1)],[ymin,peak],data.sample_rate?'时间 / s':'采样序号','幅度');
    const {c}=view;
    c.save();c.beginPath();c.rect(view.x0,view.y0,view.x1-view.x0,view.y1-view.y0);c.clip();
    desk.history(view,x,mode);
    list.forEach((row,k)=>{
      view.path(x,row,colors[k],k===0?1.8:1.25);
      if(mode==='both') {
        c.setLineDash([3,3]);view.path(x,data.channels[k].q,colors[k]);c.setLineDash([]);
      }
    });
    for(const row of overlay)view.path(x,row.values,row.color,1.8);
    c.restore();
    link('scope',view);
    for(const i of [p,q])view.dot(time(i),list[0][i],3,'#b13b73');
    const delta=data.sample_rate?fmt((q-p)/data.sample_rate,' s'):fmt(q-p,' 点');
    info('scope','P → Q  Δ '+delta+'    '+list.map((row,i)=>channels[i]+'  '+fmt(row[p])+' → '+fmt(row[q])+'  Δ '+fmt(row[q]-row[p])).join('    ')+
      (mode==='both'?'    实线 I  虚线 Q':'')+'\n'+desk.scopeSummary(data,overlay,peak));

  }
  function spectrum() {
    const data=snapshot.spectrum, psd=$('Spectral').value==='psd';
    const unit=snapshot.sample_rate?'Hz':'周 / 点';
    const x=psd?data.psd_hz:data.fft_hz;
    const values=psd?data.psd_db:data.fft;
    const view=graph('spectrum',[x[0],x.at(-1)],range(values),'频率 / '+unit,psd?'功率谱密度 / dB':'幅度');
    if(data.band) {
      const [lo,hi]=data.band.map(view.x);
      view.c.fillStyle='#9edfd95c';view.c.fillRect(lo,view.y0,hi-lo,view.y1-view.y0);
    }
    view.path(x,values,colors[1]);
    desk.spectrum(view,x,values,unit);
    info('spectrum','峰值频率 '+fmt(data.peak_hz,' '+unit)+'    99% 占用带宽 '+fmt(data.bandwidth,' '+unit));
  }
  function constellation() {
    const d=snapshot.constellation;
    const r=Math.max(1.3,...d.i.map(Math.abs),...d.q.map(Math.abs))*1.1;
    const aspect=Math.max(1,($('Plot-constellation').clientWidth-79)/($('Plot-constellation').clientHeight-52));
    const view=graph('constellation',[-r*aspect,r*aspect],[-r,r],'I','Q');
    d.i.forEach((v,i)=>view.dot(v,d.q[i],1.8,'#5c5cd07a'));
    for(const k of ['P','Q']){
      const pos=Math.round((num('Cursor'+k)-capture.phase)/capture.sps);
      if(pos>=0 && pos<d.i.length){
        view.dot(d.i[pos],d.q[pos],3.5,'#b13b73');
        view.c.fillStyle='#89355f';view.c.fillText(k,view.x(d.i[pos])+14,view.y(d.q[pos])-6);
      }
    }
    for(const g of d.groups) {
      const [a,b]=g.ideal;
      view.c.strokeStyle='#07847d';view.c.lineWidth=1.6;
      view.c.strokeRect(view.x(a)-4,view.y(b)-4,8,8);
      if(g.center)view.dot(...g.center,2.6,'#cc6024');
    }
    info('constellation','EVM '+fmt(d.evm,'%')+'  '+(d.reference==='B'?'B 路判决参考':'最近理想点参考')+
      '    '+d.symbols+' 个符号    绿框 理想点    橙点 聚类中心');
    $('Groups').innerHTML='<table><thead><tr><th>判决</th><th>数量</th><th>中心 I</th><th>中心 Q</th></tr></thead><tbody>'+
      d.groups.map(g=>'<tr><td>'+esc(g.bits)+'</td><td>'+g.count+'</td><td>'+fmt(g.center?.[0])+'</td><td>'+fmt(g.center?.[1])+'</td></tr>').join('')+'</tbody></table>';
  }
  function eye() {
    const d=snapshot.eye, view=graph('eye',[0,2],range(d.traces.flat()),'符号周期 / UI','I 幅度');
    const t=d.traces[0].map((_,i)=>i/capture.sps);
    for(const row of d.traces)view.path(t,row,'#5862bc3c',1);
    view.path([0,2],[d.threshold,d.threshold],'#cd6c33');
    info('eye','眼高 '+fmt(d.height)+'    眼宽 '+fmt(d.width_ui,' UI')+'    过零抖动 '+fmt(d.jitter_ui,' UI')+'    '+d.crossings+' 次跨越');
  }
  function errors() {
    const d=snapshot.errors;
    const frames=d.frame_counts, v=graph('errors',[0,frames.length || d.bits],[0,Math.max(1,...frames)],
      frames.length?'帧序号':'比特序号',frames.length?'帧内误码数':'误码位置');
    const width=(v.x1-v.x0)/(frames.length || d.bits);
    if(frames.length) {
      frames.forEach((count,i)=>{
        v.c.fillStyle=count?'#cd6b42':'#63beb6';
        const h=Math.max(3,v.y1-v.y(count));
        v.c.fillRect(v.x(i),v.y1-h,Math.max(1,width-1),h);
      });
    } else {
      d.wrong_bits.forEach(i=>v.path([i,i],[0,1],'#cd6b42'));
    }
    const ci=a=>a?'  ['+a.map(pct).join(', ')+']':'';
    info('errors','BER '+pct(d.ber)+ci(d.ber_ci)+'  '+d.bit_errors+' / '+d.bits+' 位\nFER '+pct(d.fer)+ci(d.fer_ci)+
      '  '+d.frame_errors+' / '+d.frames+' 完整帧    95% Wilson 区间');
  }
  function correlation() {
    const d=snapshot.correlation, mode=$('Cross').value;
    const x=mode==='lag'?d.lags:d.hz;
    const y=mode==='lag'?d.amplitude:mode==='csd'?d.csd_db:d.coherence;
    const label=mode==='lag'?'归一化幅度':mode==='csd'?'互功率谱密度 / dB':'相干系数';
    const view=graph('correlation',[x[0],x.at(-1)],mode==='csd'?range(y):[0,1.05],
      mode==='lag'?'时延 / 点':snapshot.sample_rate?'频率 / Hz':'周 / 点',label);
    view.path(x,y,colors[1]);
    info('correlation','A 相对 B 时延 '+d.lag+' 点'+(snapshot.sample_rate?'  '+fmt(d.lag/snapshot.sample_rate,' s'):'')+'    相关峰 '+fmt(d.peak));
  }
  function timefreq() {
    const d=snapshot.timefreq, a=d.db, waterfall=d.method==='waterfall';
    const timeline=[time(0),time(snapshot.count-1)],frames=d.samples;
    const freq=d.hz,log=d.method==='morlet';
    const view=graph('timefreq',waterfall?[freq[0],freq.at(-1)]:timeline,
      waterfall?timeline:[freq[0],freq.at(-1)],
      waterfall?(snapshot.sample_rate?'频率 / Hz':'周 / 点'):(snapshot.sample_rate?'时间 / s':'样本'),
      waterfall?(snapshot.sample_rate?'时间 / s':'样本'):(snapshot.sample_rate?'频率 / Hz':'周 / 点'));
    const max=Math.max(...a.flat());
    const c=view.c;
    const axis=(v,n)=>n===1?.5:v/(n-1);
    const width=view.x1-view.x0,height=view.y1-view.y0;
    // Place spectral columns at their actual STFT window centers.
    const boundaries=frames.map((t,j)=>j?(frames[j-1]+t)/2/(snapshot.count-1):0);
    boundaries.push(1);
    for(let k=0;k<freq.length;k++) {
      for(let j=0;j<frames.length;j++) {
        const z=Math.max(0,Math.min(1,(a[k][j]-max+65)/65));
        c.fillStyle='hsl('+(239-204*z)+' 72% '+(21+48*z)+'%)';
        const f=log?(freq[k]-freq[0])/(freq.at(-1)-freq[0]):axis(k,freq.length);
        const dt=boundaries[j+1]-boundaries[j];
        const dx=waterfall?width/freq.length:width*dt;
        const dy=waterfall?height*dt:log?
          height*(freq[k]-freq[Math.max(0,k-1)])/(freq.at(-1)-freq[0]):height/freq.length;
        const y=waterfall?view.y1-boundaries[j+1]*height:view.y1-(log?f*height:(k+1)*dy);
        c.fillRect(view.x0+(waterfall?dx*k:width*boundaries[j]),Math.max(view.y0,y),dx+.5,dy+.75);
      }
    }
    link('timefreq',view,waterfall);
    info('timefreq','峰值 '+fmt(max,' dB')+'    深蓝 → 金色  '+fmt(max-65,' dB')+' → '+fmt(max,' dB')+'    '+frames.length+' 个时刻');
  }
  const desk=station.install({$,dialog,render,measure,act,fmt,status,labels,
    snap:()=>snapshot,source:()=>sources.get($('SourceA').value),frozen:()=>!!frozen});
  const plots={scope,spectrum,constellation,eye,errors,correlation,timefreq,
    ...station.plots({$,graph,range,fmt,info,pct,colors,snap:()=>snapshot,time,timeUnit,link}),
    ...window.CommunicationBench.plots({$,graph,range,fmt,info,pct,colors,formats,snap:()=>snapshot,time,timeUnit,link})};
  const empty={
    ...station.empty,
    modulation:'请选择数字调制判决，至少采集 8 个变化的符号。',
    channel:'A 接收、B 发送，至少采集 8 点变化的参考信号。',
    noise:'使用 A 路或 A − B 的 I 分量，请采集至少 8 点有变化的噪声。',
    sync:'请将同一时钟的接收与发送参考分别接到 A 和 B，至少采集 16 点。',
    eye:'选择每符号至少 2 个采样点且包含 3 个完整符号的信号。',
    errors:'请将接收数据接入 A、对应的发送参考接入 B，并选择判决方式。',
    constellation:'请选择调制方式，确保窗口包含判决采样点。',correlation:'接入 A 和 B 两路有变化的信号，各取至少 16 点。',timefreq:'时频分析需要至少 8 个采样点。'};
  function render() {
    if(!snapshot || !dialog.open)return;
    const p=num('CursorP'),q=num('CursorQ');
    $('Range').textContent='P '+(snapshot.offset+p)+'   Q '+(snapshot.offset+q)+'   Δ '+(snapshot.sample_rate?fmt((q-p)/snapshot.sample_rate,' s'):fmt(q-p,' 点'));
    for(const [key,draw] of Object.entries(plots)) {
      const canvas=$('Plot-'+key);
      if(canvas.closest('section').hidden)continue;
      const missing=empty[key] && !snapshot[key];
      canvas.hidden=!!missing;
      if(key==='constellation')$('Groups').parentNode.hidden=!!missing;
      if(missing)info(key,empty[key]);else draw();
      desk.decorate(key,missing);
    }
  }
  for(const id of ['CursorP','CursorQ'])$(id).oninput=render;
  for(const id of ['Axis','Spectral','Cross','ChannelPlot','NoisePlot','SyncPlot','FilterPlot'])$(id).onchange=render;
  for(const id of ['Fit','Decode','Response'])$(id).onclick=act(measure);
  $('FromChannel').onclick=act(async()=>{
    if(!snapshot.channel)throw Error('请先接入 B 路并估计信道。');
    $('Numerator').value=snapshot.channel.i.map(v=>Number(v.toPrecision(7))).join(' ');
    $('Denominator').value='1';await measure();
  });
  for(const card of dialog.querySelectorAll('[data-ci-card]')){
    const key=card.dataset.ciCard;
    if(key!=='generator')card.addEventListener('click',()=>{
      if($('PinView').value!==key){$('PinView').value=key;if($('Note').value)render();}
    });
  }
  $('Transform').onchange=act(measure);
  dialog.querySelectorAll('[data-ci-tool]').forEach(button=>{
    button.onclick=()=>{
      const card=dialog.querySelector('[data-ci-card="'+button.dataset.ciTool+'"]');
      card.hidden=!card.hidden;
      button.setAttribute('aria-pressed',String(!card.hidden));
      if(card.hidden&&$('PinView').value===button.dataset.ciTool)$('PinView').value=Object.keys(plots).find(k=>!$('Plot-'+k).closest('section').hidden)||'scope';
      render();
    };
  });
  $('Full').onclick=()=>{
    $('Full').textContent=dialog.classList.toggle('ci-full')?'还原':'全屏';
    render();
  };
  $('Close').onclick=()=>dialog.close();
  new ResizeObserver(render).observe($('Grid'));
  const open=act(async id=>{
    if(!dialog.open)dialog.showModal();
    if(pending)return;
    release();
    await refresh(true,typeof id==='string'?id:undefined);
    await measure();
  });
  byId('cmInstruments').onclick=open;
  window.openCommunicationInstruments=open;
  window.openChannelSounder=async(outputId,referenceId)=>{
    const {taps,spacing}=get().program.blocks.find(b=>b.id===outputId).params;
    release();
    const rows=await refresh();
    const node=id=>{
      const row=selected(id,rows).a;
      if(!row)throw Error('请先运行多径链路，采集信道输入与输出。');
      return 'node:'+rows.indexOf(row);
    };
    pair(node(outputId),node(referenceId));
    $('Taps').value=Math.min(32,1+(taps.split(',').length-1)*spacing);
    $('Trigger').value='free';
    $('Count').value=Math.min(8192,sources.get($('SourceA').value).count);
    $('SounderPlot').value='pdp';
    if(!dialog.open)dialog.showModal();
    await measure();
    desk.jump('sounder');
  };
  window.communicationCapture=()=>snapshot?structuredClone({channels:snapshot.channels,sample_rate:snapshot.sample_rate,
    offset:snapshot.offset,count:snapshot.count,frozen:!!frozen}):null;
  window.receiveCommunicationCapture=async({sample_rate,channels:rows,scheme='analog',sps=1,phase})=>{
    if(!rows?.length || rows.length>4)throw Error('请传入一至四路采样。');
    if(pending)throw Error('请等待本次测量结束。');
    imports=rows.map((row,index)=>({source:'data',group:'实验采样',label:row.label || '通道 '+channels[index],
      i:row.i,q:row.q,count:row.i.length,sample_rate:row.sample_rate??sample_rate,sps,phase,scheme}));
    if(!dialog.open)dialog.showModal();
    release();await refresh();pair('file:0');
    imports.forEach((s,k)=>$('Source'+channels[k]).value='file:'+k);
    $('Trigger').value='free';$('Count').value=Math.min(8192,imports[0].count);
    await measure();
    desk.jump('scope');
  };
  const whale=window.createCommunicationWhale?.(core,{...ctx,selected,open});
  return {open,measure,refresh,selected,identification,observe:()=>whale?.observe()};
};
