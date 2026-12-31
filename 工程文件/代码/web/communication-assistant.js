/* User-reviewed experiments share the editor's document, checkpoints and job queue. */
window.createCommunicationAssistant=function(core,ctx) {
  'use strict';
  const {root,byId,get,clone}=core, esc=x=>core.esc(String(x)), el=k=>byId('ca'+k);
  const launch=byId('cmAssistant');
  const panel=document.createElement('aside');
  panel.id='caPanel';panel.className='ca-panel';panel.hidden=true;
  panel.setAttribute('aria-label','谛听实验助手');
  panel.innerHTML=`
    <header class="ca-head">
      <img src="ocean-whale.webp" alt=""><div><b>谛听实验助手</b><small>COMMUNICATION LAB</small></div>
      <button type="button" id="caWide" title="展开工作台" aria-pressed="false">展开</button>
      <button type="button" id="caFull" title="全屏" aria-pressed="false">全屏</button>
      <button type="button" id="caClose" aria-label="收起实验助手">×</button>
    </header>
    <div class="ca-nav" role="group" aria-label="助手工作页">
      <button data-page="Chat">💬 搭建</button><button data-page="Diagnose">🔍 诊断</button>
      <button data-page="Study">🧪 实验</button><button data-page="Optimize">🎯 优化</button><button id="caKnowledge">🐳 研究</button>
    </div>
    <div class="ca-context"><span id="caContext"></span><button id="caTheory">📚 原理</button><button id="caScope">📟 仪器</button></div>
    <div class="ca-scroll" id="caScroll">
      <section id="caChat">
        <div class="ca-hero" id="caHero">
          <h3>今天想验证什么？</h3>
          <p>描述你的收发链路，或选中一块积木继续提问。</p>
          <button data-query="0"><span>🧩</span> 搭建 Hamming 编码与 QPSK 链路</button>
          <button data-query="1"><span>📈</span> 比较三种调制的误码率</button>
          <button data-query="2"><span>🧭</span> 在误码约束下优化吞吐率</button>
        </div>
        <div class="ca-row"><button id="caContextTool"></button><button id="caPairNow">配对复验</button><button id="caNotebook">📖 观测档案</button><button id="caWrite">起草报告</button></div>
        <div id="caMessages" role="log"></div>
        <div id="caDraft"></div>
        <div id="caResult"></div>
        <div class="ca-row"><button id="caExplain">解释所选积木</button><button id="caRun">🔨 构建并运行</button><button id="caUndo">↶ 撤销</button><button id="caRedo">↷ 重做</button></div>
      </section>
      <section id="caDiagnose" hidden>
        <h3>沿链路定位差错</h3>
        <p>用当前工程重跑桌面仿真，逐级核对信号与判决。可加入当前观察页的板端记录。</p>
        <div class="ca-row"><button id="caInspect" class="ca-primary">诊断当前工程</button><button id="caDevice">对照板端回读</button></div>
        <div id="caEvidence"></div>
      </section>
      <section id="caResearch" hidden></section>
    </div>
    <footer>
      <div id="caStatus" role="status"></div>
      <div id="caComposer">
        <textarea id="caText" rows="2" maxlength="2000" aria-label="给实验助手的指令" placeholder="试试  把信噪比改成 2 dB"></textarea>
        <div class="ca-row"><select id="caEngine" aria-label="规划方式"><option value="local">本地规划</option><option value="model">已配置模型</option></select>
        <button id="caClear">新对话</button><button id="caSend" class="ca-primary">发送 ↑</button></div>
      </div>
    </footer>`;
  root.append(panel);
  const queries=['搭建一个采用 Hamming 编码和 QPSK 调制的通信系统，经过高斯白噪声信道，信噪比设置为 8 dB。',
    '比较 BPSK、QPSK 和 16QAM 在不同信噪比下的性能。','在误码率低于 0.001 的情况下，尽可能提高有效传输速率。'];
  const fmt=v=>Number.isFinite(v)?String(Number(v.toPrecision(5))):'—';
  let draft=null, working=false, page='Chat', lastDiagnosis=null, original='', applying=false;
  function documentNow(){
    const {program}=get(), {name,graph,graphActiveBranch,tools}=ctx.meta();
    return clone({document_schema:2,name,program,graph,graphActiveBranch,tools:tools||[]});
  }
  const identity=()=>JSON.stringify(documentNow());
  const active=()=>draft?.document || documentNow();
  const state=(text='',error=false)=>{el('Status').textContent=text;el('Status').classList.toggle('ca-error',error);};
  function buttons(busy=get().busy) {
    for (const e of panel.querySelectorAll('button,select,textarea,input')) {
      if(e.closest('.ca-head') || e.id==='caStop')continue;
      e.disabled=!!(busy||working);
    }
    el('Undo').disabled ||= byId('cmUndo').disabled;
    el('Redo').disabled ||= byId('cmRedo').disabled;
    el('Device').disabled ||= ctx.record()?.source!=='device';
    el('Run').textContent=draft?'应用并运行':'🔨 构建并运行';
  }
  function context(){
    const b=get().program.blocks.find(b=>b.id===get().selectedId);
    const selected=b ? get().definitions[b.kind]?.label : '';
    const tool=el('ContextTool');
    const channel=/awgn|offset|noise|phase_shift|attenuation|multipath|drift|delay|dropout/.test(b?.kind);
    const waveform=/filter|rrc|pulse|wave|adc|dac|oscill/.test(b?.kind);
    tool.textContent=channel?'验证信道影响':waveform?'测量当前波形':'追踪误码';
    tool.onclick=channel?()=>task(verifyCauses):waveform?()=>scope():()=>window.openCommunicationTrace();
    el('Context').textContent=(draft?'预览  ':'画布  ')+(draft?.document.program || get().program).blocks.length+' 块'+
      (selected?'   '+selected:'')+(get().result?'   已运行':'');
  }
  function open(show) {
    panel.hidden=!show;
    launch.setAttribute('aria-expanded',String(show));
    if(show){context();buttons();if(page==='Chat')el('Text').focus({preventScroll:true});}
    else launch.focus({preventScroll:true});
  }
  launch.onclick=()=>open(panel.hidden);
  el('Theory').onclick=()=>{
    const block=get().program.blocks.find(b=>b.id===get().selectedId);
    open(false);window.ditingLibrary.block(block?.kind);
  };
  el('Knowledge').onclick=()=>{open(false);window.ditingLibrary.ask(el('Text').value)};
  el('Close').onclick=()=>open(false);
  panel.addEventListener('keydown',e=>{
    if(e.key==='Escape'){e.preventDefault();if(panel.classList.contains('ca-full'))el('Full').click();else open(false);}
  });
  for(const [id,cls] of [['Wide','ca-wide'],['Full','ca-full']])el(id).onclick=()=>{
    const on=panel.classList.toggle(cls);
    el(id).setAttribute('aria-pressed',String(on));
    el(id).textContent=id==='Full'?(on?'退出全屏':'全屏'):(on?'还原':'展开');
  };
  const scope=()=>window.openCommunicationInstruments();
  byId('cmInstrumentNav').onclick=scope;
  el('Scope').onclick=scope;
  el('Notebook').onclick=()=>task(()=>window.communicationNotebook.open());
  el('Write').onclick=()=>task(()=>window.communicationNotebook.write());
  el('PairNow').onclick=()=>window.openCommunicationAnalysis('paired',{a:active()});
  function switchPage(next){
    page=next;
    el('Chat').hidden=el('Composer').hidden=page!=='Chat';
    el('Diagnose').hidden=page!=='Diagnose';
    el('Research').hidden=!['Study','Optimize'].includes(page);
    for(const btn of panel.querySelectorAll('[data-page]'))btn.setAttribute('aria-pressed',String(btn.dataset.page===page));
    el('Scroll').scrollTop=0;
    state();buttons();
  }
  async function task(fn) {
    if(working||get().busy)return;
    working=true;buttons();state('正在处理实验…');
    try {await fn();}
    catch(e){state(e.message,true);}
    finally {working=false;context();buttons();}
  }
  function log(text,user=false){
    el('Hero').hidden=true;
    const message=document.createElement('p');
    message.className=user?'ca-user':'ca-answer';
    message.textContent=text;
    el('Messages').append(message);
    while(el('Messages').children.length>24)el('Messages').firstChild.remove();
    message.scrollIntoView({block:'nearest'});
  }
  function focus(id) {
    if(!id)return;
    if(ctx.meta().graph && id.includes('/'))ctx.graphEditor?.select(id,true);
    else {
      const key=id.replace(/^linear\//,'');
      core.selectBlock(key);
      const card=[...byId('cmProgram').querySelectorAll('[data-cm-id]')].find(x=>x.dataset.cmId===key);
      if(card) {
        card.scrollIntoView({block:'center',behavior:'smooth'});
        card.classList.add('ca-mark');setTimeout(()=>card.classList.remove('ca-mark'),2600);
      }
    }
    if(panel.classList.contains('ca-full'))el('Full').click();
    if(panel.classList.contains('ca-wide'))el('Wide').click();
    if(matchMedia('(max-width:900px)').matches)open(false);
  }
  function metrics(m={}) {
    const items=[['bit_count','比特数'],['bit_errors','误码数'],['ber','误码率 BER'],['fer','误帧率 FER'],
      ['evm_percent','EVM %'],['clipped_samples','削顶次数'],['net_bit_rate','净速率 bit/s'],['rmse','均方根误差']];
    return '<dl class="ca-metrics">'+items.filter(([k])=>Number.isFinite(m[k])).map(([k,l])=>
      '<div><dt>'+l+'</dt><dd>'+fmt(m[k])+'</dd></div>').join('')+'</dl>';
  }
  const fingerprint=doc=>JSON.stringify([doc.program,doc.graph||null,doc.tools||[]]);
  function diagnosisState(){
    if(!lastDiagnosis)return;
    const doc=fingerprint(active());
    const source=doc===fingerprint(lastDiagnosis.document);
    const applied=lastDiagnosis.repair && doc===fingerprint(lastDiagnosis.repair.document);
    el('EvidenceLabel').textContent=source?(draft?'预览工程':'当前工程'):
      applied?(draft?'修复预览':'修复后工程'):'上次诊断记录';
    if(el('Fix'))el('Fix').hidden=!source;
    el('Evidence').querySelectorAll('[data-node],[data-scope]').forEach(b=>b.hidden=!source||!!draft);
    el('RepairUndo').hidden=!(applied&&!draft);
  }
  function difference(before,after,trial=false){
    const labels=[['bit_errors','误码数'],['ber','BER'],['evm_percent','EVM / %'],['fer','FER'],['net_bit_rate','净速率 / bit/s'],
      ['throughput','有效吞吐 / bit/s'],['latency_ms','帧时长 / ms'],['resources','输出数组 / B'],['clipped_samples','削顶次数'],['rmse','均方根误差']];
    return '<table class="ca-difference"><thead><tr><th>同输入复跑</th><th>'+(trial?'基准':'修复前')+'</th><th>'+(trial?'对照':'修复后')+'</th></tr></thead><tbody>'+
      labels.filter(([k])=>Number.isFinite(before[k])||Number.isFinite(after[k])).map(([k,label])=>
      '<tr><th>'+label+'</th><td>'+fmt(before[k])+'</td><td>'+fmt(after[k])+'</td></tr>').join('')+'</tbody></table>';
  }
  const measure=node=>'<button data-scope="'+esc(node)+'">接入仪器</button>';
  function clearProposal(){
    draft=null;el('Draft').replaceChildren();el('Result').replaceChildren();
    diagnosisState();study.reset();
    context();
  }
  function preview(value){
    const newProject=value.new_project || draft?.new_project;
    draft={...clone(value),new_project:newProject};original=identity();
    diagnosisState();study.reset();
    switchPage('Chat');
    const chain=draft.document.program.blocks;
    el('Draft').innerHTML=`<article class="ca-card"><h4>🧩 待应用工程  ${chain.length} 块</h4>
      <div class="ca-chain">${chain.map(b=>'<span class="ca-'+esc(get().definitions[b.kind]?.category)+'">'+esc(get().definitions[b.kind]?.label||b.kind)+'</span>').join('')}</div>
      <details><summary>查看改动  ${draft.changes.length} 项</summary><ol>${draft.changes.map(x=>'<li>'+esc(x)+'</li>').join('')}</ol></details>
      <div class="ca-row"><button id="caApplyRun" class="ca-primary">应用并运行</button><button id="caApply">仅应用</button><button id="caDiscard">放弃预览</button></div></article>`;
    el('ApplyRun').onclick=()=>task(()=>run(true));
    el('Apply').onclick=()=>task(()=>run(false));
    el('Discard').onclick=()=>{clearProposal();buttons();state('继续使用画布上的工程。');};
    el('Result').replaceChildren();
    el('Draft').scrollIntoView({block:'nearest'});
    state('可继续修改预览，应用后支持撤销。');
    context();
  }
  function guard(key){
    if(identity()!==key)throw Error('画布已更新，请基于最新工程重新规划。');
  }
  async function run(execute=true){
    const pending=draft;
    if(pending)guard(original);
    const doc=active();
    applying=true;
    core.setBusy(true);
    try{
      if(pending) {
        state('正在应用工程…');
        const meta=ctx.meta();
        const blocks=doc.program.blocks;
        function retained(group){
          const start=blocks.findIndex(b=>b.id===group.members[0]);
          return start>=0 && group.members.every((id,i)=>blocks[start+i]?.id===id) &&
            (group.exposed||[]).every(key=>{
              const [id,param]=key.split(':');
              return blocks.find(b=>b.id===id)?.params[param]!==undefined;
            });
        }
        const keep=pending.new_project?{}:{groups:meta.groups.filter(retained),branches:meta.branches,
          activeBranch:meta.activeBranch,probes:meta.probes.filter(id=>blocks.some(b=>b.id===id)),
          projectId:meta.projectId,projectVersion:meta.projectVersion};
        await ctx.restoreDocument({...keep,library:meta.library,favorites:meta.favorites,recent:meta.recent,...doc},!!pending.new_project);
        clearProposal();
        if(pending.selected_id)core.selectBlock(pending.selected_id);
        byId('cmPreset').value='';
      }
      if(pending?.repair){switchPage('Diagnose');diagnosisState();}
      if(!execute){state('工程已应用。');return;}
      state('正在构建并运行桌面实验…');
      const value=await ctx.runDocument(documentNow());
      const m=value.metrics;
      el('Result').innerHTML='<article class="ca-card"><h4>✓ 桌面仿真完成</h4>'+metrics(m)+
        '<p>随机种子 '+esc(value.seed)+'  输入标识 '+esc(value.input_hash.slice(0,10))+'</p><button id="caFromRun">检查信号与误码 →</button></article>';
      el('FromRun').onclick=()=>task(()=>diagnose(false));
      el('Result').scrollIntoView({block:'nearest'});
      state('画布与结果已同步。');
    }finally{core.setBusy(false);applying=false;}
  }
  const stages=(rows,desktop=false)=>'<div class="ca-steps">'+rows.map(r=>'<button data-node="'+esc(r.node)+'"><span>'+esc(r.label)+'</span><small>'+
    [r.count+' 点',r.errors!=null?'差错 '+r.errors:'',r.evm_percent!=null?'EVM '+fmt(r.evm_percent)+'%':'',
      r.phase_deg!=null?'相位 '+fmt(r.phase_deg)+'°':'',r.gain!=null?'增益 '+fmt(r.gain):'',
      r.observed_snr_db!=null?'样本 SNR '+fmt(r.observed_snr_db)+' dB':'',r.rmse!=null?'RMSE '+fmt(r.rmse):''].filter(Boolean).join('  ')+'</small></button>'+(desktop?measure(r.node):'')).join('')+'</div>';
  async function diagnose(device){
    const key=identity();
    switchPage('Diagnose');state('正在对照逐级输出与修复试验…');
    const reading=device?ctx.record():null;
    const record=reading && {source:reading.source,document:reading.document,reference:reading.reference,result:reading.result};
    const document=active();
    const data=await ctx.request('link-diagnose',{document,record});
    guard(key);
    showDiagnosis({...data,document});
  }
  async function verifyCauses(){
    await diagnose(false);
    if(lastDiagnosis.valid)await runCauses();
  }
  async function runCauses(){
    const key=identity();
    state('正在固定信源与种子，逐项复跑候选方案…');
    const data=lastDiagnosis;
    const causes=await ctx.request('link-causes',{document:data.document});
    guard(key);
    showDiagnosis({...data,causes});
    el('CauseRows').scrollIntoView({block:'nearest'});
    state('已完成 '+causes.rows.length+' 次对照  种子 '+causes.seed);
  }
  function causeRows(data){
    const c=data.causes;
    if(!c)return '';
    const labels={factor:'单因素',combined:'组合',repair:'收发调整'};
    return '<div id="caCauseRows"><h4>对照结果  按 '+esc(c.metric.toUpperCase())+' 降幅排序</h4><p>'+esc(c.summary)+'</p>'+
      '<small>种子 '+c.seed+'  信源 '+esc(c.input_hash.slice(0,10))+'  联合作用为组合降幅减去两项单独降幅之和</small>'+
      c.rows.map((row,i)=>'<details class="ca-card" '+(i===0?'open':'')+'><summary>'+ (i+1)+'  '+labels[row.kind]+'  '+esc(row.title)+
        '  降幅 '+fmt(row.change)+'</summary><p>'+esc(row.edits.join('  '))+
        (row.interaction!=null?'  联合作用 '+fmt(row.interaction):'')+'</p>'+difference(c.metrics,row.metrics,true)+
        '<div class="ca-row"><button data-test="'+i+'">多种子复验</button><button data-pick="'+i+'">预览'+(row.kind==='repair'?'修复':'参考条件')+'</button></div></details>').join('')+'</div>';
  }
  function showDiagnosis(data){
    lastDiagnosis=data;
    const fix=data.repair;
    el('Evidence').innerHTML='<h4><span id="caEvidenceLabel"></span>'+(data.valid?'  桌面诊断':'  连接诊断')+'</h4>'+
      (data.valid?'<div class="ca-row"><button id="caCauses">验证故障原因</button><button id="caPinDiagnosis">📌 记入手册</button></div>'+causeRows(data):'')+
      (fix?.input_hash?'':metrics(data.metrics))+(fix?'<article class="ca-card ca-repair"><h4>🛠️ '+esc(fix.title)+'</h4><p>'+
      (fix.input_hash?'同一输入复跑  '+esc(fix.input_hash.slice(0,10)):'修复方案已运行')+'</p>'+(fix.input_hash?difference(data.metrics,fix.metrics):metrics(fix.metrics))+
      '<button id="caFix" class="ca-primary">预览修复方案</button></article>':'')+
      '<button id="caRepairUndo" hidden>撤销修复</button>'+data.findings.map(f=>'<article class="ca-card ca-'+f.severity+'"><h4>'+esc(f.title)+'</h4><p>'+esc(f.detail)+'</p><p>'+esc(f.action)+
        '</p>'+(f.node?'<button data-node="'+esc(f.node)+'">定位积木 →</button>'+(data.valid?measure(f.node):''):'')+'</article>').join('')+
      (data.board?'<details open><summary>实测与电脑参考差异</summary>'+stages(data.board)+'</details>':'')+
      (data.stages.length?'<details><summary>逐级信号  '+data.stages.length+'</summary>'+stages(data.stages,true)+'</details>':'')+
      '<button id="caExportDiagnosis">导出诊断 JSON</button>';
    diagnosisState();
    if(data.valid){
      el('Causes').onclick=()=>task(runCauses);
      el('PinDiagnosis').onclick=()=>task(async()=>{
        await window.communicationNotebook.add({kind:'diagnosis',title:data.causes?'故障对照与修复代价':'逐级链路诊断',
          document:data.document,summary:data.causes?.summary||data.findings.map(f=>f.title+'  '+f.detail).join('  '),metrics:data.metrics,details:data});
        state('已记入手册。');
      });
    }
    el('RepairUndo').onclick=()=>byId('cmUndo').click();
    if(fix)el('Fix').onclick=()=>preview({document:fix.document,changes:[fix.title],repair:true});
    el('ExportDiagnosis').onclick=()=>core.download('链路诊断.json',JSON.stringify(lastDiagnosis,null,2),'application/json');
    state(data.valid?'诊断完成  '+data.findings.length+' 条观测':'请检查定位到的积木。');
  }
  el('Evidence').onclick=e=>{
    const {test,pick}=e.target.dataset;
    if(test!=null||pick!=null){
      const row=lastDiagnosis.causes.rows[test??pick];
      if(test!=null)return window.openCommunicationAnalysis('paired',{a:lastDiagnosis.document,b:row.document});
      showDiagnosis({...lastDiagnosis,repair:row});
      return preview({document:row.document,changes:[row.title,...row.edits],repair:true});
    }
    const node=e.target.closest('[data-scope]')?.dataset.scope;
    if(node)return task(async()=>{
      const key=identity();
      await ctx.runDocument(documentNow());guard(key);
      await ctx.instruments.open(node);
      state('已接入诊断信号。');
    });
    const id=e.target.closest('[data-node]')?.dataset.node;
    if(id){if(draft)state('应用预览后即可在画布定位。');else focus(id);}
  };
  const study=window.createCommunicationStudy(core,ctx,{el,active,esc,fmt,state,task,preview,switchPage,identity,guard});
  panel.querySelectorAll('[data-page]').forEach(b=>b.onclick=()=>{
    const next=b.dataset.page;
    if(['Study','Optimize'].includes(next))task(()=>study.activate(next));
    else switchPage(next);
  });
  async function submit(text){
    const key=identity();
    if(!text.trim())throw Error('请描述实验要求。');
    log(text,true);el('Text').value='';
    if(/联合验证|板端偏差|实物对照|同一采样|同一输入|时钟漂移|前端模型|固件回放|判决翻转|哪一?级.*(差异|偏差|超差)|采样.*(固件|算法)|(零误码|没有误码).*(异常|纠错)|为什么.*(没有误码|误码为零)|C\+\+.*MicroPython/i.test(text)){
      const joint=ctx.board.joint;
      log(joint.explain(text));
      const link=document.createElement('button');
      link.textContent='查看联合验证 ↗';
      link.onclick=()=>{open(false);joint.open()};
      el('Messages').append(link);link.scrollIntoView({block:'nearest'});
      state('联合验证');return;
    }
    if(/误差.*(集中|分布|最大|哪[个里些段]|位置)|残差.*(集中|分布|最大|哪[个里些段]|位置)|最大残差|高幅值误差|哪.*(误差|残差).*(高|大|集中)/.test(text)){
      const lab=ctx.instruments.identification, answer=lab.explain();
      log(answer?.text||'在系统辨识中拟合模型并冻结验证，或从观测档案恢复一次验证。');
      const link=document.createElement('button');
      link.textContent=answer?'回看误差区间':'打开系统辨识';
      link.onclick=()=>answer?lab.restore(answer.entry):lab.open();
      el('Messages').append(link);link.scrollIntoView({block:'nearest'});
      state(answer?'基于当前辨识测量':'等待辨识结果');return;
    }
    if(/系统辨识|辨识模型|功放建模|拟合功放/.test(text)){
      state('系统辨识');return ctx.instruments.identification.open();
    }
    if(/工作区间|工作范围|工作区域|灵敏度|敏感度|正交实验|交互作用|拉丁超立方|多因素研究|鲁棒性|主动追加|响应面/.test(text)){
      state('核对研究方案后开始测量。');return window.CommunicationResearch.open({prompt:text});
    }
    if(/整帧|误码地图|第\s*\d+\s*位.*(误|错|判决|恢复|译码|位置)|误纠|挽救|误码.*码字|纠错收益|置信度分析|误码分布|差异位/.test(text)){
      const bit=Number(/第\s*(\d+)\s*位/.exec(text)?.[1]);
      return window.CommunicationDepth.open({bit:bit||undefined,tab:'assistant',question:text});
    }
    if(/未知信号|自动接收|自主接收|分析.*I\/?Q|识别调制|调制识别/i.test(text)){
      const data=window.communicationCapture();
      return window.CommunicationCapture.open(data?{...data.channels[0],name:'仪器 A',sample_rate:data.sample_rate}:undefined);
    }
    if(/验证故障|故障原因|排查原因|误码率为什么高/.test(text))return verifyCauses();
    if(/配对复验|配对统计|自适应扫描|编码增益扫描/.test(text)){
      state('已打开实验设置。');
      return window.openCommunicationAnalysis(text.includes('配对')?'paired':'adaptive',{a:active()});
    }
    if(/追踪误码|误码追踪/.test(text)){state('正在定位比特。');return window.openCommunicationTrace();}
    if(/误码.*平台|BER.*平台|误码地板|误码平层|误码平坦|EVM.*(高|大|信噪比|SNR)|信噪比.*EVM|理论.*(偏|差)|偏离理论|编码增益|Hamming.*(效果|增益|改善|纠正|有用|有帮助)|两[个份组次].*(记录|实验|方案)|复验结果|生成结论|实验结论|实验报告|分析记录|根据记录|哪.*(吞吐|误码|更好)/i.test(text)){
      const answer=await window.communicationNotebook.ask(text);
      log(answer.text);
      const links=document.createElement('div');links.className='ca-row';
      const button=(label,fn)=>{const b=document.createElement('button');b.textContent=label;b.onclick=()=>task(fn);links.append(b)};
      answer.ids.forEach((id,i)=>button('图 '+(i+1)+' ↗',()=>window.communicationNotebook.open(id)));
      button('写入报告',()=>window.communicationNotebook.write(text));
      el('Messages').append(links);links.scrollIntoView({block:'nearest'});
      state('基于手册中 '+answer.ids.length+' 份记录。');return;
    }
    const res=await ctx.request('copilot',{document:active(),text,model:el('Engine').value==='model',
      selected_id:draft?.selected_id||get().selectedId});
    guard(key);log(res.reply);
    if(res.intent==='edit')preview(res);
    else if(res.intent==='diagnose')await diagnose(false);
    else if(res.intent==='run' && !draft)await run();
    else if(res.intent==='run')state('点击应用并运行，确认本次预览。');
    else if(['study','optimize'].includes(res.intent))await study.activate(res.intent==='study'?'Study':'Optimize',text);
    else {state(res.engine==='model'?'模型规划  本地解释':'本地规划');if(res.selected_id&&!draft)focus(res.selected_id);}
  }
  el('Send').onclick=()=>task(()=>submit(el('Text').value));
  el('Text').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();el('Send').click();}};
  panel.querySelectorAll('[data-query]').forEach(btn=>btn.onclick=()=>task(()=>submit(queries[Number(btn.dataset.query)])));
  el('Explain').onclick=()=>task(()=>submit('解释选中的积木'));
  el('Run').onclick=()=>task(()=>run());
  el('Inspect').onclick=()=>task(()=>diagnose(false));
  el('Device').onclick=()=>task(()=>diagnose(true));
  el('Undo').onclick=()=>byId('cmUndo').click();
  el('Redo').onclick=()=>byId('cmRedo').click();
  el('Clear').onclick=()=>{lastDiagnosis=null;el('Evidence').replaceChildren();clearProposal();el('Messages').replaceChildren();el('Hero').hidden=false;el('Text').value='';state();buttons();};
  function invalidate(){
    if(!applying && draft && original!==identity()){clearProposal();state('画布已编辑，预览已收起。');return;}
    diagnosisState();
    el('Result').replaceChildren();
    study.reset();
  }
  root.addEventListener('cm-select',context);
  switchPage('Chat');
  function quick(action){
    open(true);
    if(action==='diagnose')return task(()=>diagnose(false));
    switchPage('Chat');
    if(action==='explain')el('Explain').click();
    if(action==='example')return task(async()=>{await submit(queries[0]);if(draft){await run();core.status('Run 完成  点击积木查看本级信号。');open(false);ctx.layout.showProbe();}});
    if(action==='tune'){el('Text').value='调整选中积木的';el('Text').focus();}
  }
  return {quick,restoreDiagnosis(data){open(true);switchPage('Diagnose');showDiagnosis(data)},render(){if(!panel.hidden){context();diagnosisState();if(draft&&original!==identity())invalidate();}},buttons,invalidate,
    onResult:context,progress:study.progress};
};
