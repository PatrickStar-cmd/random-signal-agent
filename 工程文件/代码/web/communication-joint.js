/* The verification sheet owns a snapshot. Changing panes never changes its input. */
window.createCommunicationJoint=function(core,ctx,board){
  'use strict';
  const {field,request,project,deviceIds,local,history}=board;
  const $=name=>core.byId('jv'+name), sheet=field('Joint');
  const esc=x=>core.esc(String(x??'—'));
  const fmt=(v,n=4)=>Number.isFinite(v)?String(+v.toPrecision(n)):'—';
  const pct=v=>Number.isFinite(v)?fmt(100*v)+'%':'—';
  const table=(labels,rows)=>'<div class="jv-table"><table><thead><tr>'+labels.map(v=>'<th>'+esc(v)+'</th>').join('')+
    '</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
  const sources={simulation:'电脑仿真',desktop:'桌面固件',device:'板端采集',replay:'真板回放'};
  const status={pass:'一致',fail:'超差',missing:'待采集',measure:'测量',added:'新增'};
  const states={lost:'丢失',delivered:'送达',retry:'重传',duplicate:'重复',missing:'缺记录'};
  const units={bit:'位',sample:'点',symbol:'符号',byte:'字节',word:'项'};
  const titles={frame:'逐级核对',runs:'对照复验',timing:'采样校准',model:'模型复验'};
  const channel=item=>(item?.result||item?.reference)?.trace?.wave;
  const samples=item=>item?.replay_samples||channel(item)?.samples;
  const ask=body=>request('joint',body);
  const write=(name,data,type)=>core.download(name,data,type);
  const stageTitle=s=>s.unit==='sample'?'n = '+s.first:'第 '+s.first+' '+units[s.unit];
  let mode='frame',loading=false,active=null,frame=null,host,focusId='',view='I',cursor=0,sourceCase='qpsk';
  let runs=[],queue=[],lastAnswer='',baselines=[],current=null;
  function store(state){
    active=state;
    $('Files').hidden=!state;
    $('SigMF').hidden=!(state?.mode==='timing'||samples(state?.record));
  }
  function observe(item){
    current=item;
    const trace=(item?.result||item?.reference)?.trace;
    const id=item?.selection?.index||trace?.wave?.window?.index||trace?.index;
    const fixes=item?.selection?0:Object.values(trace?.syndromes||{}).flat().filter(Boolean).length;
    const hint=field('VerifyHint');
    hint.textContent=id?'第 '+id+' 帧  '+(item?.selection?'第 '+item.selection.attempt+' 次':fixes?'综合征异常 '+fixes+' 组':trace.errors?.length?'信宿误码 '+trace.errors.length+' 位':'观察节点差异'):item?'观察节点差异':'示例  双板 QPSK 单错纠正';
    if(fixes&&item.document?.program&&item.project?.steps){
      ask({op:'check',record:item}).then(({score:s})=>{
        if(item!==current||!s.trace?.changed)return;
        hint.textContent='第 '+s.frame+' 帧  判决第 '+s.trace.bit+' 位  '+(s.trace.repaired?'已纠正':'出现差异');
      }).catch(e=>{if(item===current)hint.textContent=e.message});
    }
  }
  async function job(fn){
    if(loading)return;
    loading=true;
    $('Book').inert=true;
    $('Note').textContent='正在计算…';
    try{
      await fn();
      if($('Note').textContent==='正在计算…')$('Note').textContent='';
    }catch(e){$('Note').textContent=e.message}
    finally{$('Book').inert=false;loading=false}
  }
  function enter(next){
    if(next!==mode)field('Body').scrollTop=0;
    mode=next;
    $('Frame').hidden=mode!=='frame';
    $('Measure').hidden=mode!=='model'&&mode!=='timing';
    $('Runs').hidden=mode!=='runs';
    $('Tag').textContent=titles[mode];
    $('Files').hidden=true;
    for(const b of $('Views').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.jv===mode));
  }
  async function restoreProgram(program,name,blockId){
    const doc={document_schema:2,name,program:core.clone(program)};
    await ctx.restoreDocument(doc,true);
    if(blockId)core.selectBlock(blockId);
    if(program.blocks.some(b=>b.kind==='tx_identified_model'))board.togglePanel(false);
    else {board.switchPane('Code');field('Body').scrollTop=0;}
  }
  function deviceContext(){
    const target=project();
    if(!target?.expected?.trace?.wave)throw Error('在“积木与源码”载入波形工程，再选择接收端口。');
    return {...board.payload(),online:true,settings:target.settings,...deviceIds()};
  }
  function meter(){
    if(!host)host=window.createJointMeasure({core,host:$('Measure'),ask,job,store,history,fmt,esc,table,
      record:()=>frame?.record||current,capture:()=>request('calibration',deviceContext()),restoreProgram});
    return host;
  }
  async function page(next,saved){
    if(next==='timing'||next==='model'){
      enter(next);
      await meter().open(next,saved);
    }else{
      if(!frame)await loadCase('front');
      if(next==='runs')showRuns();
      else showFrame();
    }
  }
  function summary(s){
    const f=s.first,d=s.delivery,t=s.trace;
    const gap=f?.missing?.length?'上个一致测点 '+(f.previous||'起点')+'  至 ':'';
    const short=f?gap+f.label+'  '+stageTitle(f):d.lost_frames?'丢失 '+d.lost_frames+' 帧':
      s.stages.some(x=>x.status==='missing')?'已采集部分符合阈值':'已比较测点符合阈值';
    return short+(t?.repaired?'  已纠正':'')+'　误码 '+d.errors+' / '+d.compared+'　覆盖 '+pct(d.coverage);
  }
  function use(record,score,example){
    field('Body').scrollTop=0;
    frame={mode:'frame',record,score,example,sourceCase,summary:summary(score),
      metrics:{'误码率':score.delivery.ber,'覆盖率':score.delivery.coverage,'丢帧数':score.delivery.lost_frames,
        '超差测点数':score.stages.filter(x=>x.status==='fail').length}};
    focusId=score.first?.id||score.stages.find(s=>s.kind==='wave_link')?.id||score.stages[0]?.id;
    runs=[];lastAnswer='';
    showFrame();
  }
  async function loadCase(name){
    const {record,score}=await ask({op:'demo',case:name});
    sourceCase=['front','decision','clean'].includes(name)?'qpsk':name;
    use(record,score,name);
  }
  async function verify(record,limits={},example=null){
    if(!record)throw Error('请先选取一帧或导入实验记录。');
    const {score}=await ask({op:'check',record,...limits});
    use(record,score,example);
  }
  function ladder(trace){
    if(!trace?.expected)return '';
    const pos=trace.word_position-1;
    const code=s=>Array.from(s||'').map((b,i)=>'<span'+(i===pos&&trace.changed?' class="jv-mark"':'')+'>'+esc(b)+'</span>').join('');
    return '<div class="jv-word">'+[['发送',trace.expected],['电脑重放',trace.replayed],['本次判决',trace.received],...(trace.corrected?[['纠正后',trace.corrected]]:[])]
      .map(([name,v])=>'<div><span>'+name+'</span>'+code(v)+'</div>').join('')+'</div>';
  }
  function finding(s){
    const t=s.trace,d=s.delivery,f=s.first;
    if(t?.changed){
      const where=f?.side==='front'?'采样先发生变化':f?.side==='rx'?'接收计算出现分歧':'编码位发生变化';
      return where+'，第 '+t.bit+' 位'+(t.repaired?'已纠正':'判决有差异');
    }
    if(d.lost_frames)return '交付 '+d.received_frames+' / '+d.expected_frames+' 帧，重传 '+d.retries+' 次';
    if(f)return f.label+'  '+stageTitle(f)+' 超差';
    return s.stages.some(x=>x.status==='missing')?'已采集测点通过核对':'逐级核对完成';
  }
  function traceSheet(s){
    const t=s.trace;
    if(!t)return '';
    const tags=[t.sample_start!=null?'n = '+t.sample_start+' 至 '+t.sample_end:null,t.symbol?'符号 '+t.symbol:null,
      t.word?'码字 '+t.word:null,t.syndrome!=null?'综合征 '+t.syndrome:null];
    return '<div class="jv-caption">'+tags.filter(Boolean).map(esc).join('　')+'</div>'+ladder(t)+
      (t.training_start!=null?'<small>训练 n = '+esc(t.training_start)+' 至 '+esc(t.training_end)+
      (t.influence_start!=null?'　影响区间 '+esc(t.influence_start)+' 至 '+esc(t.influence_end):'')+'</small>':'');
  }
  function stagesHTML(stages){
    return '<div class="jv-stages">'+stages.map((s,i)=>
      '<button type="button" data-stage="'+i+'" data-status="'+esc(s.status)+'" aria-pressed="'+(focusId===s.id)+'">'+
      '<span>'+esc(s.label)+'</span><small>'+esc(s.status==='fail'?stageTitle(s):s.count?s.count+' '+units[s.unit]:'')+'</small>'+
      '<b>'+esc(status[s.status])+'</b></button>').join('')+'</div>';
  }
  function attempts(d){
    if(d.expected_frames<2)return '';
    const {record,score}=frame;
    const select=record.project.online?'<div class="jv-row"><select id="jvAttempt" aria-label="核对帧与尝试">'+d.frames.filter(x=>x.status!=='missing').map(x=>
      '<option value="'+x.index+','+x.attempt+'" '+(x.index===score.frame&&x.attempt===score.attempt?'selected':'')+'>第 '+x.index+' 帧  第 '+x.attempt+' 次  '+esc(states[x.status])+'</option>').join('')+'</select></div>':'';
    return select+'<details><summary>帧记录　'+d.received_frames+' / '+d.expected_frames+' 帧</summary>'+
      table(['帧号','尝试','交付','比较位','误码'],d.frames.map(row=>[row.index,row.attempt,states[row.status]||row.status,row.compared,row.errors]))+'</details>';
  }
  function showFrame(){
    enter('frame');
    const {score:s,record:r,example}=frame,d=s.delivery,t=s.trace,f=s.first;
    sourceCase=frame.sourceCase;
    $('Cases').value=frame.sourceCase;
    store(frame);
    const tool=frame.sourceCase==='qpsk'?'<div class="jv-row jv-scenarios">'+[['clean','基准'],['front','采样反号'],['decision','判决翻转']].map(
      ([k,v])=>'<button type="button" data-case="'+k+'" aria-pressed="'+(example===k)+'">'+v+'</button>').join('')+'</div>':'';
    const signal=f&&f.missing?.length?'上次一致  '+(f.previous||'起点')+'  至  '+f.label+'  中间缺 '+f.missing.length+' 个测点':'';
    $('Frame').innerHTML=tool+'<div class="jv-caption">'+esc(r.runtime||sources[s.origin])+'　帧 '+esc(s.frame)+'　尝试 '+esc(s.attempt)+
      '　'+(d.crc==null?'':d.crc?'CRC 通过':'CRC 失败')+'</div><h4>'+esc(finding(s))+'</h4>'+
      '<p class="jv-counts"><span>误码 '+d.errors+' / '+d.compared+' 位</span><span>计划 '+d.expected+' 位</span><span>覆盖 '+pct(d.coverage)+'</span><span>缺失 '+d.missing+' 位</span></p>'+
      (d.goodput_bps!=null||d.expected_frames>1?'<p>误帧率 '+pct(d.frame_error_rate)+'　缺记录 '+d.missing_records+' 帧'+(d.goodput_bps!=null?'　有效吞吐 '+fmt(d.goodput_bps)+' bit/s':'')+'</p>':'')+
      (signal?'<p>'+esc(signal)+'</p>':'')+attempts(d)+
      '<div class="jv-pair"><div class="jv-read">'+traceSheet(s)+'<div id="jvProbe"></div></div>'+
      '<details id="jvStageList" open><summary>测点　'+s.stages.filter(x=>x.status==='fail').length+' 处超差</summary>'+stagesHTML(s.stages)+'</details></div>'+
      '<details id="jvIdentity"><summary>运行条件与阈值</summary><div class="jv-grid">'+
      '<label>绝对容差<input id="jvAbs" type="number" min="0" step="any" value="'+s.thresholds.atol+'"></label>'+
      '<label>相对容差<input id="jvRel" type="number" min="0" step="any" value="'+s.thresholds.rtol+'"></label>'+
      '<label>前端绝对容差<input id="jvFront" type="number" placeholder="只测量" min="0" step="any" value="'+esc(s.thresholds.front_atol??'')+'"></label></div>'+
      '<button type="button" data-act="score">重新核对</button>'+table(['项目','记录'],[['固件',s.artifact_id],['批次',s.batch],['运行参数',s.config_digest],['发送位',s.input_digest],['ADC 输入',s.adc_digest],
      ...Object.entries(r.project.endpoints||{}).map(([k,x])=>[k==='tx'?'发送端':'接收端',[x.board,x.language,x.artifact_id].join(' ')]),
      ...Object.entries(r.settings||{}).map(([k,v])=>[r.project.controls?.find(c=>c.key===k)?.label||k,v])])+'</details>';
    probe(s.stages.find(v=>v.id===focusId)||s.stages[0]);
    if($('Attempt'))$('Attempt').onchange=e=>{
      const [index,attempt]=e.target.value.split(',').map(Number);
      job(()=>verify({...r,selection:{index,attempt}},s.thresholds,example));
    };
  }
  function plot(s,v,k){
    if(v==='iq'){
      const pairs=[s.expected,s.actual];
      const range=Math.max(1,...pairs.flat(2).map(Math.abs));
      const at=([i,q])=>'cx="'+(110+i/range*86)+'" cy="'+(110-q/range*86)+'"';
      return '<svg class="jv-constellation" viewBox="0 0 220 220" role="img" aria-label="星座图与选中符号">'+
        '<path stroke="var(--j-rule)" d="M10 110 H210 M110 10 V210"/><g font-size="11" fill="currentColor"><text x="207" y="104">I</text><text x="116" y="14">Q</text></g>'+
        pairs.map((row,j)=>'<g '+(j?'fill="var(--j-sea)" opacity=".85"':'stroke="var(--j-ink)" fill="none"')+'>'+
          row.map(z=>'<circle '+at(z)+' r="'+(j?2:4)+'"/>').join('')+'</g>').join('')+
        '<circle '+at(s.actual[k])+' r="6" stroke-width="2" stroke="var(--j-coral)" fill="none"/></svg>';
    }
    const data=v==='delta'?[s.actual.map((z,i)=>Math.hypot(z[0]-s.expected[i]?.[0],z[1]-s.expected[i]?.[1]))]:
      [s.expected,s.actual].map(row=>row.map(z=>z[v==='Q'?1:0]));
    const n=Math.min(...data.map(a=>a.length));
    const lo=Math.max(0,Math.min(n-49,k-24)),hi=Math.min(n,lo+49);
    const scale=Math.max(1e-10,...data.flatMap(a=>a.slice(lo,hi).map(Math.abs)));
    const x=i=>13+334*(i-lo)/Math.max(hi-lo-1,1),y=v=>63-v/scale*43;
    const shift=s.unit==='sample'?0:1;
    return '<svg viewBox="0 0 360 138" class="jv-plot" role="img" aria-label="两路采样和当前游标">'+
      '<path stroke="var(--j-rule)" stroke-width=".5" d="M12 20H348M12 63H348M12 106H348"/>'+
      data.map((a,j)=>'<polyline fill="none" stroke="'+(j?'var(--j-sea)':'var(--j-ink)')+'" stroke-width="'+(j?1.8:1.4)+'" '+
      (j||v==='delta'?'':'stroke-dasharray="4 3"')+' points="'+a.slice(lo,hi).map((z,i)=>x(i+lo)+','+y(z)).join(' ')+'"/>').reverse().join('')+
      '<path stroke="var(--j-coral)" stroke-width="1.5" d="M'+x(k)+' 10V111"/>'+
      '<g fill="currentColor" font-size="10"><text x="1" y="12">'+fmt(scale,3)+'</text><text x="1" y="66">0</text><text x="1" y="116">−'+fmt(scale,3)+'</text></g>'+
      '<g fill="currentColor" font-size="12"><text x="12" y="131">'+(lo+shift)+'</text><text x="180" text-anchor="middle" y="131">'+(shift?'符号 ':'n = ')+(k+shift)+'</text><text x="348" text-anchor="end" y="131">'+(hi-1+shift)+'</text></g></svg>';
  }
  function probe(s,position){
    const target=$('Probe');
    if(!s){target.textContent='本次记录仅含帧统计';return}
    focusId=s.id;
    frame.focus=focusId;
    const {record:r,score}=frame;
    const raw=s.unit==='sample',iq=Array.isArray(s.actual?.[0])&&s.count>0;
    const axes={I:'I',Q:'Q',delta:'残差'};
    if(s.unit==='symbol')axes.iq='星座';
    if(!(view in axes))view='I';
    const count=Math.min(s.expected?.length||0,s.actual?.length||0);
    const first=s.first??(raw?score.trace?.sample_start:s.unit==='symbol'?score.trace?.symbol:score.trace?.bit)??0;
    cursor=Math.max(0,Math.min(count-1,position??(first-(raw?0:1))));
    const where=s.status==='fail'?'  '+stageTitle(s):'';
    for(const el of $('StageList').querySelectorAll('[data-stage]'))el.setAttribute('aria-pressed',String(score.stages[el.dataset.stage].id===s.id));
    const ref=s.side==='rx'&&channel(r)?'同输入重放':s.side==='front'?'标称前端':'电脑参考';
    target.innerHTML='<div class="jv-line"><strong>'+esc(s.label)+'</strong><b>'+esc(status[s.status]+where)+'</b></div>'+
      (iq?'<div class="jv-row">'+Object.entries(axes).map(([v,label])=>'<button type="button" data-axis="'+v+'">'+label+'</button>').join('')+
      '<small id="jvLegend"></small></div>':'')+
      '<div id="jvScope"></div><div id="jvValue" class="jv-caption"></div>'+
      (count>1?'<input id="jvCursor" aria-label="当前测点位置" type="range" min="0" max="'+(count-1)+'" value="'+cursor+'">':'')+
      '<p>'+(s.errors!=null?'超差 '+s.errors+' / '+s.count+'　':'')+(s.evm_percent!=null?'EVM '+fmt(s.evm_percent)+'%　':'')+
      (iq?'RMSE '+fmt(s.rmse)+'　最大误差 '+fmt(s.max_error)+'　':'')+(s.timings_us!=null?fmt(s.timings_us)+' μs':'')+'</p>'+
      (s.evm_percent!=null?'<small>按原符号顺序与'+ref+'逐点比较  共 '+s.count+' 个符号</small>':'')+
      '<div class="jv-row"><button type="button" data-act="canvas">看积木</button>'+
      (r.project.source_map?.[s.block_id]&&r.project.files?'<button type="button" data-act="source">看源码</button>':'')+
      '<button type="button" data-act="repeat">原帧复验</button></div><pre id="jvCode" hidden></pre>';
    function paint(){
      const i=cursor, a=s.expected?.[i], b=s.actual?.[i];
      frame.cursor=i;
      frame.view=view;
      for(const btn of target.querySelectorAll('[data-axis]'))btn.setAttribute('aria-pressed',String(btn.dataset.axis===view));
      $('Scope').innerHTML=iq?plot(s,view,i):'';
      if(iq)$('Legend').textContent=view==='iq'?'空心 '+ref+'　实心 本次':view==='delta'?'复数差值的幅度':'虚线 '+ref+'　实线 本次';
      const val=x=>Array.isArray(x)?x.map(v=>fmt(v,6)).join(' / '):x;
      $('Value').textContent=count?(raw?'n = '+i:'第 '+(i+1)+' '+units[s.unit])+'　'+ref+' '+val(a)+'　本次 '+val(b):'待采集';
    }
    for(const b of target.querySelectorAll('[data-axis]'))b.onclick=()=>{view=b.dataset.axis;paint()};
    if($('Cursor'))$('Cursor').oninput=e=>{cursor=+e.target.value;paint()};
    paint();
  }
  function source(s){
    const p=frame.record.project, span=p.source_map[s.block_id], file=p.files[span.file];
    if(typeof file!=='string')throw Error('请导入带源码的记录。');
    const body=s=>{
      const lines=p.files[s.file].split('\n');
      let end=s.end||s.start;
      if(end===s.start&&/^(def |static )/.test(lines[s.start-1])){
        while(end<lines.length&&end<s.start+60&&!/^(def |static |class )/.test(lines[end]))end++;
      }
      return lines.slice(s.start-1,end).join('\n');
    };
    const fn=p.algorithms?.[s.block_id];
    $('Code').textContent=span.file+'  L'+span.start+'\n'+body(span)+
      (fn?.file&&fn.start&&p.files[fn.file]?'\n\n'+fn.file+'  L'+fn.start+'\n'+body(fn):'');
    $('Code').hidden=!$('Code').hidden;
  }
  $('Frame').onclick=e=>{
    const b=e.target.closest('button');
    if(!b)return;
    const {stage,case:name,act}=b.dataset;
    if(stage!=null){
      probe(frame.score.stages[+stage]);
      $('Probe').scrollIntoView({block:'nearest'});
      return;
    }
    if(name)return job(()=>loadCase(name));
    if(!act)return;
    const s=frame.score.stages.find(x=>x.id===focusId);
    return job(async()=>{
      if(act==='score'){
        const record={...frame.record};
        if($('Front').value!=='')record.front_atol=+$('Front').value;
        else delete record.front_atol;
        return verify(record,{atol:+$('Abs').value,rtol:+$('Rel').value},frame.example);
      }
      if(act==='canvas')return restoreProgram(frame.record.document.program,frame.record.document.name||'联合验证',s.block_id);
      if(act==='source')return source(s);
      if(act==='repeat')return page('runs');
    });
  };
  const runtime=r=>r.runtime||sources[r.origin]||(r.source==='reference'?'电脑仿真':'板端采集');
  const byRole=r=>Object.entries(r.project?.preflight?.endpoints||{}).map(([role,x])=>role.toUpperCase()+' '+fmt(x.buffer_bytes)+' B').join('  ');
  function showRuns(){
    enter('runs');
    const r=frame.record,s=frame.score,w=samples(r);
    const data=r.result||r.reference;
    const out=[{title:runtime(r),score:s,ms:data.metrics.elapsed_ms,resources:byRole(r)},...runs];
    const cols=['运行','首处超差','信宿误码','覆盖','耗时 ms'];
    const rows=out.map(x=>[x.title,x.score.first?x.score.first.label+' '+stageTitle(x.score.first):x.score.stages.some(s=>s.status==='missing')?'部分核对':'通过',
      x.score.delivery.errors+' / '+x.score.delivery.compared,pct(x.score.delivery.coverage),fmt(x.ms)]);
    $('Runs').innerHTML='<h4>同一帧复验</h4><div class="jv-caption">帧 '+s.frame+'　'+(w?w.length+' 对 I/Q':'数字链路')+'　'+esc((s.adc_digest||s.input_digest||'').slice(0,12))+'</div>'+
      (w?'<div class="jv-row">'+(local?'<button type="button" data-do="cpp">桌面 C++</button><button type="button" data-do="micropython">MicroPython 源码</button><button type="button" data-do="device">真板回放</button>':'')+
      '<button type="button" data-do="canvas">用当前接收链</button></div>':'')+
      '<div class="jv-row"><button type="button" data-do="original">复算基准</button><button type="button" data-do="ab">核对 A / B</button>'+
      '<button type="button" data-do="pin">加入回归</button></div>'+
      table(cols,rows)+(lastAnswer?'<p>'+esc(lastAnswer)+'</p>':'')+
      '<details><summary>节点耗时与缓冲估算</summary>'+out.map(x=>'<p>'+esc(x.title)+'　'+esc(x.resources)+'</p>').join('')+
      table(['测点',...out.map((x,i)=>i?'复验 '+i:'基准')],s.stages.map(z=>[z.label,...out.map(x=>fmt(x.score.stages.find(k=>k.id===z.id)?.timings_us))]))+
      '<small>节点耗时单位 μs　缓冲估算按板端数据类型计算</small></details>'+
      runs.map((run,i)=>'<details><summary>'+esc(run.title)+'　'+(run.score.peer?'与基准直接比较':'节点结果')+'</summary>'+
        table(['测点','差异','最大误差'],(run.score.peer?.stages||run.score.stages).map(k=>[k.label,k.status==='missing'?'缺失':k.status==='added'?'新增':k.errors,fmt(k.max_error)]))+
        (run.record?'<button type="button" data-row="'+i+'">查看这次记录</button>':'')+'</details>').join('')+
      '<details open><summary>回归实验　'+baselines.length+'</summary><div class="jv-row"><button type="button" data-do="batch">复跑全部</button>'+
      '<button type="button" data-do="batch-now">用当前接收链复跑</button><button type="button" data-do="empty">清空列表</button></div>'+
      baselines.map((f,i)=>'<p>'+(i+1)+'　'+esc(f.summary)+'</p>').join('')+
      (queue.length?table(['基准','结果','误码','判决前 EVM'],queue):'')+'</details>';
    store({mode,frame,runs,baselines,queue,lastAnswer,summary:lastAnswer||frame.summary,metrics:frame.metrics});
  }
  async function canvasRun(f){
    return ask({op:'rerun',record:f.record,program:core.get().program,...f.score.thresholds});
  }
  async function rerun(action){
    const r=frame.record,s=frame.score,limits=s.thresholds;
    if(action==='pin'){
      if(baselines.length===12)throw Error('每组最多保存 12 条基准。');
      baselines.push(frame);queue=[];
    }else if(action==='empty'){baselines=[];queue=[];lastAnswer=''}
    else if(action==='batch'||action==='batch-now'){
      if(!baselines.length)throw Error('先将一帧加入回归。');
      queue=[];
      for(const [i,f] of baselines.entries()){
        if(action==='batch-now'&&!samples(f.record)){
          queue.push([i+1,'数字链路  选复跑全部','—','—']);
          continue;
        }
        try{
          const next=action==='batch'?await ask({op:'regression',record:f.record,...f.score.thresholds}):await canvasRun(f);
          const change=next.comparison,m=next.metrics;
          const first=change.first?.label||change.stages.find(s=>s.status==='missing'||s.status==='added')?.label;
          queue.push([i+1,first||'重现',change.delivery.errors,Number.isFinite(m.evm_percent)?fmt(m.evm_percent)+'%':'—']);
        }catch(e){queue.push([i+1,e.message,'—','—'])}
      }
      const completed=queue.filter(row=>row[2]!=='—').length;
      lastAnswer='完成 '+completed+' / '+queue.length+' 组基准复核';
    }else if(action==='canvas'||action==='original'){
      const original=action==='original',title=original?'复算基准':'当前接收链';
      const res=original?await ask({op:'regression',record:r,...limits}):await canvasRun(frame);
      const m=res.metrics,change=res.comparison;
      lastAnswer=title+'  '+(change.changed?'测点发生变化':'测点一致')+(m.evm_percent!=null?'  判决前 EVM '+fmt(m.evm_percent)+'%':'')+'  误码 '+change.delivery.errors+' / '+change.delivery.compared;
      runs.push({title,score:change,ms:m.elapsed_ms});
    }else{
      let other,comparison=r;
      if(action==='ab'){
        comparison=board.slot('A');other=board.slot('B');
        if(!comparison||!other){
          field('Compare').open=true;
          field('Compare').scrollIntoView({block:'nearest'});
          throw Error('请在 A/B 对照与历史中选择两条记录。');
        }
      }
      else if(action==='device')other=await request('adc-replay',{...deviceContext(),samples:samples(r)});
      else other=await request('desktop',{program:r.document.program,samples:samples(r),language:action});
      if(action!=='ab'&&channel(r).window)channel(other).window=core.clone(channel(r).window);
      const out=await ask({op:'check',record:other,peer:comparison,...limits});
      const diff=out.score.peer.first;
      const title=action==='ab'?'B / A':runtime(other);
      lastAnswer=title+'  '+(diff?'与基准首处差异  '+diff.label+' '+stageTitle(diff):'共有测点与基准一致');
      runs.push({title,score:out.score,record:other,ms:(other.result||other.reference).metrics.elapsed_ms,resources:byRole(other)});
    }
    if(runs.length>4)runs.shift();
    showRuns();
  }
  $('Runs').onclick=e=>{
    const b=e.target.closest('button');if(!b)return;
    if(b.dataset.row!=null){
      const r=runs[+b.dataset.row];sourceCase='current';use(r.record,r.score,null);return;
    }
    if(b.dataset.do)job(()=>rerun(b.dataset.do));
  };
  function show(){
    board.togglePanel(true);
    board.switchPane('Analysis');
    sheet.open=true;
    field('Body').scrollTop=0;
  }
  function open(){
    show();
    if(!active)return job(()=>page('frame'));
  }
  function currentFrame(){
    const item=board.currentRecord()||current;
    show();
    sourceCase='current';$('Cases').value=sourceCase;
    return job(()=>item?verify(item):choose('qpsk'));
  }
  async function choose(value){
    sourceCase=value;
    if(['model','timing'].includes(value))return page(value);
    if(value==='current')return verify(board.currentRecord()||current);
    await loadCase(value==='qpsk'?'front':value);
    if(value==='language')showRuns();
  }
  sheet.ontoggle=()=>{
    if(sheet.open&&!active)job(()=>choose('qpsk'));
  };
  field('Verify').onclick=currentFrame;
  $('Current').onclick=currentFrame;
  $('Cases').onchange=e=>job(()=>choose(e.target.value));
  $('Views').onclick=e=>{
    const b=e.target.closest('[data-jv]');
    if(!b)return;
    if(['timing','model'].includes(b.dataset.jv))$('Cases').value=b.dataset.jv;
    else $('Cases').value=frame?.sourceCase||'qpsk';
    job(()=>page(b.dataset.jv));
  };
  function explain(question=''){
    if(mode==='model'||mode==='timing')return meter().explain();
    if(!frame)return '选取一帧开发板记录，或打开双板 QPSK 单错纠正。';
    const s=frame.score,t=s.trace,d=s.delivery;
    const head=(sources[s.origin]||'记录')+'  第 '+s.frame+' 帧  第 '+s.attempt+' 次。';
    if(/漂移|时钟/.test(question))return head+'在校准页选择连续导频或双板边沿，按采集时基复验漂移。';
    if(mode==='runs'&&lastAnswer)return head+lastAnswer;
    let reason='';
    if(t?.changed){
      reason='编码位 '+t.bit+' 对应第 '+t.symbol+' 个符号'+(t.sample_start!=null?'，采样 n = '+t.sample_start+' 至 '+t.sample_end:'')+'。';
      if(t.replayed)reason+=t.replayed===t.received?'同输入重放得到相同判决，先核对前端输入。':'同输入重放与本次判决分开，先核对接收端。';
      if(t.repaired)reason+='Hamming 综合征为 '+t.syndrome+'，该位已经纠正。';
    }
    return head+frame.summary+'。'+reason+(d.lost_frames?'丢失 '+d.lost_frames+' 帧，重传 '+d.retries+' 次。':'');
  }
  function dataset(){
    if(mode==='runs')return [['环境','工程','误码','已比较','首次超差','位置'],...[frame,...runs].map(f=>[f.title||runtime(f.record),
      f.score.artifact_id,f.score.delivery.errors,f.score.delivery.compared,f.score.first?.label,f.score.first?.first]),[],['基准','结果','误码','判决前 EVM'],...queue];
    if(mode==='frame'){
      const d=frame.score.delivery;
      return [['测点','单位','状态','个数','差异数','首处','最大误差','RMSE','EVM (%)','耗时 (us)'],
        ...frame.score.stages.map(s=>[s.label,s.unit,status[s.status],s.count,s.errors,s.first,s.max_error,s.rmse,s.evm_percent,s.timings_us]),
        [],['帧号','试次','状态','比较位','误码'],...d.frames.map(f=>[f.index,f.attempt,states[f.status],f.compared,f.errors])];
    }
    const t=active.result.trace?.length?active.result.trace:active.result.anchors;
    if(!t?.length)return [['测量','数值'],...Object.entries(active.metrics)];
    return [Object.keys(t[0]),...t.map(o=>Object.values(o).map(v=>Array.isArray(v)?v.join(' '):v))];
  }
  function printReport(){
    const title='谛听  '+titles[mode],parts=[title,active.summary];
    const limits=mode==='frame'||mode==='runs'?frame.score.thresholds:null;
    const body=$(mode==='frame'?'Frame':mode==='runs'?'Runs':'Measure').cloneNode(true);
    body.querySelectorAll('button,select,input,form,label,pre[hidden],svg[hidden]').forEach(x=>x.remove());
    body.querySelectorAll('details').forEach(x=>x.open=true);
    const csv=dataset();
    const html='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>'+title+'</title><style>'+
      'body{--j-ink:#143f56;--j-muted:#496272;--j-rule:#a4b8be;--j-sea:#097a82;--j-paper:#fffef8;--j-coral:#ac4628;max-width:920px;margin:2em auto;font:15px/1.65 system-ui;color:var(--j-ink);padding:1em;overflow-wrap:anywhere}h1{font-family:serif;border-bottom:2px solid var(--j-sea)}'+
      'table{border-collapse:collapse;width:100%;font-size:13px}td,th{text-align:left;border-bottom:1px solid #cedee0;padding:5px}svg{max-width:100%;width:600px}pre{white-space:pre-wrap}summary{font-weight:bold}details{margin:16px 0}.jv-word span{margin-right:.7em}.jv-mark{background:#ffe1bf}tr,svg{break-inside:avoid}</style><h1>'+
      esc(parts[0])+'</h1><p>'+esc(parts[1])+'</p>'+
      (limits?'<p>绝对容差 '+esc(limits.atol)+'　相对容差 '+esc(limits.rtol)+'　前端容差 '+esc(limits.front_atol??'仅测量')+'</p>':'')+
      body.innerHTML+(mode==='frame'?table(csv[0],csv.slice(1,csv.findIndex(r=>!r.length))):'')+
      '<p>谛听 v0.7.1　'+esc(new Date().toLocaleString())+'</p></html>';
    write(title+'.html',html,'text/html;charset=utf-8');
  }
  $('Report').onclick=()=>job(printReport);
  $('SigMF').onclick=()=>job(async()=>{
    const payload=mode==='timing'?{input:active.input,result:active.result}:{record:active.record};
    const capture=await ask({op:'sigmf',...payload});
    write(capture.filename,Uint8Array.from(atob(capture.data),x=>x.charCodeAt(0)),'application/x-tar');
  });
  $('CSV').onclick=()=>job(()=>{
    const quote=v=>'"'+String(v??'').replaceAll('"','""')+'"';
    write(titles[mode]+'.csv','\ufeff'+dataset().map(row=>row.map(quote).join(',')).join('\r\n'),'text/csv');
  });
  $('Export').onclick=()=>job(()=>write(titles[mode]+'.json',JSON.stringify({format:'diting-joint',version:1,data:active}),'application/json'));
  $('Save').onclick=()=>job(async()=>{
    const doc=active.record?.document||active.frame?.record?.document;
    await window.communicationNotebook.add({kind:'joint',title:'联合验证  '+titles[mode],summary:active.summary,
      metrics:active.metrics,details:active,document:doc});
    $('Note').textContent='已记入实验手册';
  });
  async function recover(data){
    if(data.format==='randomsign-board-experiment'){sourceCase='current';return verify(data)}
    if(data.format==='diting-joint'&&data.version===1)data=data.data;
    if(data.mode==='timing'||data.mode==='model'){
      $('Cases').value=data.mode;await page(data.mode,data);store(data);return;
    }
    const f=data.mode==='runs'?data.frame:data;
    sourceCase=f.sourceCase;
    await verify(f.record,f.score.thresholds,f.example);
    if(f.focus){
      view=f.view||'I';
      probe(frame.score.stages.find(z=>z.id===f.focus),f.cursor);
    }
    if(data.mode==='runs'){
      baselines=data.baselines;queue=data.queue;runs=data.runs;lastAnswer=data.lastAnswer;
      showRuns();
    }
  }
  $('Import').onclick=()=>$('Input').click();
  $('Input').onchange=e=>job(async()=>{
    const file=e.target.files[0];if(!file)return;
    e.target.value='';
    await recover(JSON.parse(await file.text()));
  });
  return {open,explain,observe,restore(data){show();return job(()=>recover(data))}};
};
