/* Front-end alignment and frozen-model comparisons inside the board analysis page. */
window.createJointMeasure = function(optionsIn) {
  'use strict';
  const {core,host,ask,job,record,capture,store,restoreProgram,table,fmt,esc,history}=optionsIn;
  const get=id=>host.querySelector('[data-jm="'+id+'"]');
  const num=(x,digits=4)=>Number.isFinite(x)?fmt(x,digits):'—';
  const val=(x,unit='')=>Number.isFinite(x)?num(x)+unit:'—';
  const ratio=(n,d)=>Number.isFinite(n)&&d?n+' / '+d:'—';
  const roles=['校准','选模','复验'];
  const options=(pairs,value)=>pairs.map(([key,text])=>'<option value="'+esc(String(key))+'"'+
    (key===value?' selected':'')+'>'+esc(text)+'</option>').join('');
  const facts=rows=>'<dl class="jm-facts">'+rows.map(([k,v])=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(String(v))+'</dd></div>').join('')+'</dl>';
  const details=(title,body)=>'<details class="jm-extra"><summary>'+title+'</summary>'+body+'</details>';
  const timingSources=[['pilot','连续导频'],['frame','当前帧'],['edge','板端边沿'],['csv','配对 CSV']];
  const modelSources=[['rrc','根升余弦'],['rect','矩形脉冲'],['history','历史记录'],['json','板端 JSON'],['csv','配对 CSV']];
  let state, mode, rows, sequence=0;
  const sourceLabel=record=>({simulation:'电脑仿真',device:'板端采集',desktop:'桌面固件',replay:'板端回放'})[record?.origin] ||
    (record?.source==='board_calibration'?'板端校准':record?.source==='device'?'板端记录':'电脑参考');

  function settings(input={}) {
    const source=get('source').value;
    const rate=input.rate || input.records?.[0]?.rate || 800;
    const files=(count,ext)=>Array.from({length:count},(_,i)=>'<label>'+(count===1?'配对表格':roles[i])+
      '<input data-jm="file'+i+'" type="file" accept="'+ext+'"></label>').join('');
    let body='';
    if (source==='pilot') {
      body=details('导频参数','<div class="jv-row"><label>相对漂移 / ppm<input data-jm="ppm" type="number" step="any" min="-1000" max="1000" value="'+Number(input.ppm??100)+'"></label>'+
        '<label>采样率 / Hz<input type="number" data-jm="rate" min="1" value="'+Number(rate)+'"></label>'+
        '<label>采样点<select data-jm="count">'+options([[4096,'4096'],[236,'236']],input.count||4096)+'</select></label>'+
        '<label>噪声种子<input type="number" data-jm="seed" min="0" value="'+Number(input.seed??7071)+'"></label></div>'+
        '<small>31 音合成导频  延迟 3.25 点  增益 0.84  信噪比 30 dB</small>');
    } else if (source==='edge') {
      body='<small>双板 PWM 与 ADC  连续 4096 点  800 Hz</small>';
    } else if (source==='csv') {
      body=files(mode==='timing'?1:3,'.csv')+'<small>列序为发送 I、Q、接收 I、Q，实信号使用发送、接收两列。</small>'+
        '<div class="jv-row"><label>采样率 / Hz<input data-jm="rate" type="number" min="0" step="any" value="'+Number(rate)+'"></label>'+
        (mode==='timing'?'<label class="jm-check"><input type="checkbox" data-jm="continuous" '+(input.continuous!==false?'checked':'')+'>连续导频</label>':'')+'</div>';
    } else if (source==='json') {
      body=files(3,'.json');
    } else if (source==='history') {
      rows=history().filter(row=>(row.result||row.reference)?.trace?.wave);
      const choices=rows.map((r,i)=>[i,'#'+(i+1)+'  '+sourceLabel(r)+'  '+(r.batch || r.project?.artifact_id?.slice(0,8) || '')]);
      body=roles.map((role,i)=>'<label>'+role+'<select data-jm="batch'+i+'">'+options([['','选择一次采集'],...choices],rows[i]?i:'')+'</select></label>').join('');
    }
    get('settings').innerHTML=body;
    get('run').textContent=source==='edge'?'开始采集':mode==='timing'?'校准':'拟合并复验';
  }

  async function csv(file) {
    const rate=Number(get('rate').value);
    const text=await file.text();
    if(text.trim().split(/\r?\n/).length>200000)throw Error('每份配对 CSV 最多 20 万行。');
    const cols=window.CommunicationMeasurements.parseCSV(text,file.name,rate);
    const pair=(i,q)=>i.map((v,k)=>[v,q?.[k]||0]);
    let x,y;
    if(cols.length===2) {
      x=pair(cols[0].i,cols[0].q);
      y=pair(cols[1].i,cols[1].q);
    } else if(cols.length===4 && cols.every(c=>!c.q)) {
      x=pair(cols[0].i,cols[1].i);
      y=pair(cols[2].i,cols[3].i);
    } else throw Error('请按发送、接收顺序使用两列或四列配对采样。');
    return {x,y,rate:cols[0].sample_rate||rate,id:file.name};
  }

  async function inputs() {
    const source=get('source').value;
    if(source==='pilot')return {source:'demo',...Object.fromEntries(['ppm','count','seed','rate'].map(k=>[k,Number(get(k).value)]))};
    if(source==='frame'){
      const frame=record();
      if(!frame)throw Error('请先在数据观察中选择一帧 PWM 与 ADC 记录。');
      return {source:'board',record:frame};
    }
    if(source==='edge')return {source:'board',record:await capture()};
    if(source==='history') {
      const records=roles.map((_,i)=>rows[get('batch'+i).value]);
      if(records.some(r=>!r))throw Error('请为校准、选模与复验选择独立的波形记录。');
      return {source:'board',records};
    }
    if(source==='rrc'||source==='rect')return {source:'demo',rrc:source==='rrc'};
    const files=Array.from(host.querySelectorAll('[data-jm^="file"]'),el=>el.files[0]);
    if(files.some(f=>!f))throw Error('请为每个采集批次选择文件。');
    if(mode==='timing')return {source:'pairs',...await csv(files[0]),continuous:get('continuous').checked};
    if(source==='json')return {source:'board',records:await Promise.all(files.map(async f=>JSON.parse(await f.text())))};
    return {source:'pairs',records:await Promise.all(files.map(csv))};
  }

  // Plot every displayed sample on its original index. A gap interrupts the stroke.
  function graph(data,x,series,label,split) {
    const values=series.flatMap(s=>data.map(s.at)).filter(Number.isFinite);
    if(!values.length)return '';
    const first=x(data[0]),last=x(data.at(-1));
    let lo=Math.min(...values),hi=Math.max(...values);
    if(hi===lo){lo-=.5;hi+=.5}
    const px=v=>48+298*(v-first)/(last-first||1);
    const py=v=>16+98*(hi-v)/(hi-lo);
    const txt=(u,v,t,a='end')=>'<text fill="var(--j-muted)" font-size="11" x="'+u+'" y="'+v+'" text-anchor="'+a+'">'+esc(String(t))+'</text>';
    let body=[lo,(lo+hi)/2,hi].map(v=>'<path stroke="var(--j-rule)" d="M48 '+py(v)+'h298"/>'+txt(44,py(v)+4,num(v,3))).join('');
    body+=txt(48,133,num(first,5),'start')+txt(197,133,label,'middle')+txt(346,133,num(last,5));
    if(split>=first&&split<=last)body+='<rect fill="var(--j-sea)" opacity=".08" x="'+px(split)+'" y="15" height="100" width="'+(346-px(split))+'"/>';
    for(const [i,s] of series.entries()){
      let path='',points='',move=true;
      for(const row of data) {
        const value=s.at(row);
        if(!Number.isFinite(value)){move=true;continue}
        const u=px(x(row)).toFixed(2),v=py(value).toFixed(2);
        path+=(move?'M':'L')+u+' '+v;move=false;
        if(data.length<=16)points+='<circle cx="'+u+'" cy="'+v+'" r="3"/>';
      }
      const color='var(--j-'+['muted','sea','coral'][i]+')';
      body+='<g fill="'+color+'"><path stroke="'+color+'" stroke-width="1.4" fill="none" '+
        (i===0?'stroke-dasharray="4 2"':'')+' d="'+path+'"/>'+points+'</g>';
    }
    return '<figure class="jm-figure"><figcaption>'+series.map((s,i)=>'<span class="jm-s'+i+'">'+s.name+'</span>').join('')+
      '</figcaption><svg viewBox="0 0 360 143" role="img" aria-label="'+esc(label)+'">'+body+'</svg></figure>';
  }

  function sampleChart(r) {
    if(!r.trace.length)return;
    const timing=mode==='timing';
    const views=[['i','I 分量'],['q','Q 分量'],['residual','绝对残差']];
    if(r.adc)views.push(['counts','ADC 读数']);
    if(r.adc?.mv_per_count)views.push(['mv','电压 / mV']);
    get('sample').innerHTML='<div class="jv-row"><strong>采样对照</strong><select data-jm="axis" aria-label="查看分量">'+
      options(views,timing?'residual':'i')+'</select>'+
      '<button type="button" data-jm="csv">曲线 CSV</button></div><div data-jm="chart"></div>'+
      '<input data-jm="cursor" type="range" min="0" max="'+(r.trace.length-1)+'" value="0" aria-label="采样游标"><output data-jm="point"></output>';
    const select=get('axis'),cursor=get('cursor');
    const redraw=()=>{
      const axis=select.value==='q'?1:0;
      const diff=(p,k)=>Math.hypot(p.y[0]-p[k][0],p.y[1]-p[k][1]);
      const a=timing?'x':'nominal',b=timing?'aligned':'prediction';
      const series=['mv','counts'].includes(select.value)?['I','Q'].map((name,k)=>({name,at:p=>p[select.value][k]})):
        select.value==='residual'?[{name:timing?'原始':'标称',at:p=>diff(p,a)},{name:timing?'校准后':'选中模型',at:p=>diff(p,b)}]:
        [{name:timing?'发送':'标称',at:p=>p[a][axis]},{name:'观测',at:p=>p.y[axis]},{name:timing?'校准后':'预测',at:p=>p[b][axis]}];
      get('chart').innerHTML=graph(r.trace,p=>p.n,series,'采样序号 n',r.held_start);
      const tick=document.createElementNS('http://www.w3.org/2000/svg','path');
      tick.setAttribute('stroke','var(--j-ink)');
      get('chart').querySelector('svg').append(tick);
      cursor.oninput=()=>{
        const p=r.trace[+cursor.value];
        const col=48+298*(p.n-r.trace[0].n)/(r.trace.at(-1).n-r.trace[0].n||1);
        tick.setAttribute('d','M'+col+' 12v105');
        get('point').textContent='n = '+p.n+'  '+series.map(s=>s.name+' '+num(s.at(p))).join('  ');
      };
      cursor.oninput();
    };
    select.onchange=redraw;redraw();
    get('csv').onclick=()=>{
      const names=timing?['n','tx_i','tx_q','rx_i','rx_q','aligned_i','aligned_q','raw_error','error']:
        ['n','tx_i','tx_q','rx_i','rx_q','nominal_i','nominal_q','predicted_i','predicted_q'];
      if(r.adc)names.push('adc_i','adc_q');
      if(r.adc?.mv_per_count)names.push('mv_i','mv_q');
      const values=[names,...r.trace.map(p=>[p.n,...p.x,...p.y,...(timing?[...p.aligned,p.raw_error,p.error,...p.counts||[],...p.mv||[]]:[...p.nominal,...p.prediction])])];
      core.download(timing?'时钟与前端对照.csv':'留出帧对照.csv',values.map(row=>row.join(',')).join('\r\n'),'text/csv');
    };
  }

  function voltagePanel(input,r) {
    const adc=r.adc;
    if(!adc)return;
    const interval=(bounds,k)=>num(bounds[0][k],6)+' 至 '+num(bounds[1][k],6);
    const axes=['I','Q'];
    const form=axes.map((axis,i)=>'<fieldset><legend>'+axis+' 路</legend><div class="jv-row">'+
      ['低端计数','低端 mV','高端计数','高端 mV'].map((label,k)=>{
        const v=input.voltage?.[i]?.[k];
        return '<label>'+label+'<input type="number" step="any" required data-jm="cal'+i+k+'" value="'+
          (Number.isFinite(v)?v:'')+'"></label>';
      }).join('')+'</div></fieldset>').join('');
    get('voltage').innerHTML=details('ADC 读数与电压',
      '<p>'+esc(adc.unit)+'  0 至 '+Number(adc.full_scale)+'  '+esc(adc.order)+'  摆幅 '+val(100*adc.swing,'%')+'</p>'+
      table(['通道','基线','采集读数','电压 / mV'],axes.map((name,i)=>[name,num(adc.baseline[i],6),
        interval(adc.window,i),adc.mv_window?interval(adc.mv_window,i):'待标定']))+
      '<div class="jv-row"><button data-jm="raw" type="button">原始采样 CSV</button></div>'+
      '<small>使用当前两路各自的两组计数与实测电压做线性标定。归一化接收输入保持原值。</small>'+
      form+'<button type="button" data-jm="voltageApply">标定当前记录</button>');
    get('raw').onclick=()=>{
      const data=input.record;
      const acq=data.acquisition || (data.result||data.reference).trace.wave.acquisition;
      const header=['n','us','adc_i','adc_q'];
      if(adc.mv_per_count)header.push('mv_i','mv_q');
      const samples=acq.counts.map((point,k)=>[k+adc.valid_start,acq.timestamps_us?.[k]??'',...point,
        ...adc.mv_per_count?.map((s,i)=>point[i]*s+adc.mv_offset[i])||[]]);
      core.download('ADC 原始采样.csv',[header,...samples].map(row=>row.join(',')).join('\r\n'),'text/csv');
    };
    get('voltageApply').onclick=()=>{
      const controls=Array.from(get('voltage').querySelectorAll('input'));
      if(!controls.every(el=>el.reportValidity()))return;
      const voltage=axes.map((_,i)=>controls.slice(4*i,4*i+4).map(el=>el.valueAsNumber));
      job(async()=>{
        await run(null,{...input,voltage});
        get('voltage').querySelector('details').open=true;
        if(get('axis')){get('axis').value='mv';get('axis').onchange()}
      });
    };
  }

  function renderTiming(input,r) {
    const source=input.source==='demo'?'合成导频':input.source==='board'?sourceLabel(input.record):input.id;
    const t=r.timing;
    const valid=r.anchors.filter(p=>p.valid).length;
    const offset=r.mode==='frame'?'相对时移':'起始时移';
    let html='<p class="jm-origin">'+esc(source)+'  '+Number(r.count)+' 点  '+num(r.rate,7)+' Hz</p>'+
      facts([[offset,val(r.delay,' 点')],['相对漂移',val(r.ppm,' ppm')],['增益',val(r.gain)],['相位',val(r.phase_deg,'°')],
        ['原始 NMSE',val(r.raw_nmse,' dB')],['校准后 NMSE',val(r.aligned_nmse,' dB')]])+
      '<div data-jm="sample"></div>';
    if(r.trace.length)html+='<small>从 n = '+Number(r.held_start)+' 起复验，共比较 '+Number(r.compared)+' 点。</small>';
    html+='<div data-jm="voltage"></div>';
    if(r.note)html+='<p>'+esc(r.note)+'</p>';
    html+='<div class="jv-grid"><section><strong>采样时钟</strong>'+
      facts([['计划最大误差',val(t.max_error_us,' μs')],['本机采样率',val(t.local_hz,' Hz')],['最大间隔偏差',val(t.max_jitter_us,' μs')],
        ['超期次数',t.missed??'—'],['有效锚点',ratio(valid,r.anchors.length)],['拟合残差',val(r.rms_delay,' 点')],['末段误差',val(r.end_error,' 点')]])+
      (r.anchors.length>1?graph(r.anchors,p=>p.n,[{name:'锚点时移 / 点',at:p=>p.valid?p.delay:null}],'接收采样序号',r.held_start):'')+
      details('锚点记录',table(['序号','时移','残差',r.mode==='edge'?'间隔 μs':'相关峰'],
        r.anchors.map(p=>[num(p.n,6),p.valid?num(p.delay):'待采集',num(p.error),num(p.bracket_us??p.peak)])))+
      '</section><section><strong>模拟前端</strong>'+
      facts([['有效区间',r.valid[0]+' 至 '+(r.valid[1]-1)],['覆盖率',val(100*r.coverage,'%')],
        ['直流 I / Q',r.dc.map(x=>num(x)).join(' / ')],['增益失衡',val(r.imbalance_db,' dB')],['串扰',val(r.crosstalk_db,' dB')],
        ['残差 RMS',val(r.noise_rms)],['削顶点数',r.clipped??'—']])+
      graph(r.response,p=>p.hz,[{name:'幅频响应 / dB',at:p=>p.gain_db}],'频率 / Hz')+'</section></div>';
    get('result').innerHTML=html;
    sampleChart(r);
    voltagePanel(input,r);
    return {summary:source+'  '+offset+' '+val(r.delay,' 点')+'  相对漂移 '+val(r.ppm,' ppm')+'  校准后 NMSE '+val(r.aligned_nmse,' dB'),
      metrics:{'时移 / 点':r.delay,'漂移 / ppm':r.ppm,'增益':r.gain,'原始 NMSE / dB':r.raw_nmse,'校准后 NMSE / dB':r.aligned_nmse}};
  }

  function renderModel(input,r) {
    const chosen=r.models.find(m=>m.key===r.selected);
    const origin=input.source==='demo'?'合成 ADC':input.source==='board'?sourceLabel(input.records[2]):'配对采样';
    const results=r.models.filter(m=>m.test!=null);
    const demod=m=>[m.label,val(m.evm,'%'),m.locked==null?'—':m.locked?'锁定':'失锁',ratio(m.bit_errors,m.bits),ratio(m.payload_errors,m.payload_bits)];
    const canApply=r.params&&r.test_input.program;
    get('result').innerHTML='<p class="jm-origin">'+esc(origin)+'  '+esc(chosen.label)+'  '+Number(r.counts[2])+' 点</p>'+
      facts([['幅度基函数秩',r.rank+' / 3'],['条件数',val(r.condition)],['标称 NMSE',val(r.models[0].test,' dB')],['复验 NMSE',val(chosen.test,' dB')]])+
      '<div data-jm="sample"></div><div class="jv-row">'+(canApply?'<button type="button" data-jm="apply">带入仿真</button><button type="button" data-jm="original">载入原工程</button>':'')+
      (r.params?'<button type="button" data-jm="save">导出系数</button>':'')+'</div>'+
      '<section><strong>NMSE / dB</strong>'+table(['模型','校准','选模','复验'],r.models.map(m=>[
        (m.key===r.selected?'✓ ':'')+m.label,num(m.train),num(m.validation),m.test==null?'秩不足':num(m.test)]))+
      '<small>'+esc(r.note)+'</small></section>'+
      (r.measured.bits?'<section><strong>同一接收机</strong>'+table(['输入','EVM','同步','解调误码','信宿误码'],
        [...results.map(demod),demod({label:origin,...r.measured})])+'<small>判决前 '+Number(r.measured.symbols)+' 个符号  差错位数 / 比较位数</small></section>':'')+
      details('激励与批次',table(['批次','记录','采样率','点数'],r.batches.map((b,i)=>[roles[i],b.id,val(b.rate,' Hz'),b.count]))+
        table(['批次','PN 初态','摆幅','输入摘要'],r.batches.map((b,i)=>[roles[i],b.pn_initial??'—',b.amplitude?val(100*b.amplitude,'%'):'—',b.input_hash.slice(0,8)]))+
        table(['模型','秩','系数','条件数'],r.models.slice(1).map(m=>[m.label,m.rank,m.terms,num(m.condition)]))+
        '<small>每帧预热 '+Number(r.warmup)+' 点  校准与选模摘要 '+esc(r.identity.slice(0,12))+'</small>');
    sampleChart(r);
    if(canApply)get('original').onclick=()=>job(()=>restoreProgram(r.test_input.program,'原始波形工程'));
    if(canApply)get('apply').onclick=()=>job(async()=>{
      const program=structuredClone(r.test_input.program);
      const at=program.blocks.findIndex(b=>b.kind==='wave_link');
      if(at<1)throw Error('请选择含有波形收发的复验工程。');
      const id=core.uid();
      const existing=program.blocks[at-1].kind==='tx_identified_model'?1:0;
      program.blocks.splice(at-existing,existing,{id,kind:'tx_identified_model',params:structuredClone(r.params)});
      await restoreProgram(program,'前端模型复验',id);
    });
    if(r.params)get('save').onclick=()=>core.download('前端模型.json',JSON.stringify(r.params,null,2),'application/json');
    return {summary:origin+'  '+chosen.label+'  留出 NMSE '+val(chosen.test,' dB')+'  标称 '+val(r.models[0].test,' dB'),
      metrics:{'幅度基函数秩':r.rank,'标称 NMSE / dB':r.models[0].test,'复验 NMSE / dB':chosen.test,'EVM / %':chosen.evm}};
  }

  async function run(saved,explicit) {
    const ticket=++sequence;
    const input=explicit || (saved?saved.input:await inputs());
    const result=saved?saved.result:await ask({op:mode,...input});
    if(sequence!==ticket || !get('result'))return;
    const details=mode==='timing'?renderTiming(input,result):renderModel(input,result);
    state={mode,input,result,...details};
    if(!saved)store(state);
  }
  async function open(active,saved) {
    mode=active;state=null;
    const p=saved?.input || {};
    const source=p.source==='pairs'?'csv':mode==='timing'?(p.source==='board'?(p.record?.source==='board_calibration'?'edge':'frame'):'pilot'):
      p.source==='board'?'history':p.rrc===false?'rect':'rrc';
    host.innerHTML='<div class="jvm"><div class="jv-row"><select aria-label="数据来源" data-jm="source">'+
      options(mode==='timing'?timingSources:modelSources,source)+'</select><button data-jm="run" type="button"></button></div>'+
      '<div class="jm-options" data-jm="settings"></div><div data-jm="result"></div></div>';
    const clear=()=>{
      sequence++;
      state=null;
      store(null);
      get('result').replaceChildren();
    };
    get('source').onchange=()=>{clear();settings()};
    get('settings').onchange=clear;
    settings(p);
    get('run').onclick=()=>job(()=>run());
    await run(saved);
  }
  function explain(){
    if(!state)return '';
    const {result:r,summary}=state;
    if(mode==='timing')return summary+'。'+(r.mode==='frame'?r.note:'末段锚点的预测误差为 '+val(r.end_error,' 点')+'。'+r.note);
    return summary+'。三批按采集顺序分开，训练幅度基函数秩为 '+r.rank+' / 3。'+r.note;
  }
  return {open,explain};
};
