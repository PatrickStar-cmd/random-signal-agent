window.createCapstone=function(core,lab){
  'use strict';
  const {root,byId,get,clone}=core,esc=t=>core.esc(String(t??'')), $=s=>byId('cp'+s);
  const option=(key,title,v)=>`<option value="${esc(key)}" ${v===key?'selected':''}>${esc(title)}</option>`;
  const button=(key,text,id='',cls='')=>`<button type="button" data-cp="${key}" data-id="${esc(id)}" class="${cls}">${esc(text)}</button>`;
  const num=x=>typeof x==='number'?Number(x.toPrecision(6)):x;
  const nav=detail=>window.dispatchEvent(new CustomEvent('workspace-navigate',{detail}));
  const id=()=>crypto.randomUUID?.()||core.uid();
  const make=(tag,key,html)=>{const e=document.createElement(tag);e.id='cp'+key;e.innerHTML=html;return e};
  const bar=make('div','Bar',`<button type="button" id="cpHome">🧭 实验中心</button>
    <button type="button" id="cpRig">📟 联合仪器</button><button type="button" id="cpResume" hidden></button>
    <button type="button" id="cpBook" hidden>📖 项目手册</button><span id="cpMsg" role="status"></span>
    <button type="button" id="cpRetry" hidden>恢复待保存项目</button><button type="button" id="cpReturn" hidden></button>`);
  root.querySelector('.cm-command-status').append(bar);
  const layout=make('label','Layout','画布布局 <select id="cpWidth"><option value="standard">标准</option><option value="build">宽画布</option><option value="inspect">宽测量区</option></select>');
  root.querySelector('.cm-global-menu .cm-menu-body').append(layout);
  function resize(value){
    root.dataset.scene=$('Width').value=value;
    window.dispatchEvent(new Event('resize'));
  }
  $('Width').onchange=e=>{resize(e.target.value);localStorage.setItem(key()+'-width',e.target.value);changed()};
  const side=root.querySelector('.cm-side-tabs');
  const tab=make('button','Tab','🧭 任务');tab.type='button';tab.dataset.side='task';tab.hidden=true;side.prepend(tab);
  const sheet=make('section','Sheet','');sheet.hidden=true;side.after(sheet);
  const small=matchMedia('(max-width:1000px)');
  const phone=make('dialog','Phone','<button type="button" id="cpPhoneDone">返回画布</button>');root.append(phone);
  $('PhoneDone').onclick=()=>phone.close();
  phone.onclose=()=>{side.after(sheet);lab.layout.showProbe()};
  function reveal(){
    if(!project)return;
    if(small.matches){phone.append(sheet);sheet.hidden=false;if(!phone.open)phone.showModal()}
    else lab.layout.side('task');
  }
  const key=()=>`diting-66-${lab.session()}`;
  const tell=(s,bad=false)=>{$('Msg').textContent=s;$('Msg').classList.toggle('cp-error',bad)};
  function error(e){
    const out=[...document.querySelectorAll('dialog[open] [data-cp-error]')].at(-1)||(!byId('capstonePanel').hidden?$('Notice'):null);
    if(out)out.textContent=e.message;
    tell(e.message,true);
    if($('State'))$('State').textContent=e.message;
  }
  async function task(fn){try{return await fn()}catch(e){error(e)}}
  async function api(op,data={}){
    const form=data instanceof FormData;
    if(form)data.set('session_id',lab.session());
    const response=await fetch('/api/capstone/'+op,{method:'POST',headers:form?{}:{'Content-Type':'application/json'},
      body:form?data:JSON.stringify({...data,session_id:lab.session()})});
    if(!response.ok)throw Error((await response.json()).error||response.statusText);
    return op==='export'?response.blob():response.json();
  }
  let project,course,rigs,desk,center,book,ready,returning,session,dirty,timer,saving=Promise.resolve(),loading=false,running=false;
  const ordered=v=>Array.isArray(v)?v.map(ordered):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,ordered(v[k])])):v;
  function stamp(doc){
    const {blocks,seed,sample_rate,sample_count,symbol_rate}=doc.program;
    const value=JSON.stringify(ordered([blocks.map(b=>[b.kind,b.params,b.id]),seed,sample_rate,sample_count,symbol_rate,doc.graph||{},doc.tools||[]]));
    let a=0,b=1;
    for(let i=0;i<value.length;i++){a=Math.imul(a^value.charCodeAt(i),16777619);b=Math.imul(b+value.charCodeAt(i),65599)}
    return (a>>>0).toString(36)+'-'+(b>>>0).toString(36);
  }
  function compact(doc){
    const {result,graphResult,workbenchResult,sweeps,comparisons,jobReceipts,projectId,projectVersion,...keep}=doc;
    return keep;
  }
  const current=()=>compact(lab.documentValue());
  const mission=()=>course.missions.find(m=>m.id===project?.mission);
  function snapshot(){
    project.document=current();
    project.layout={width:$('Width').value,selected:get().selectedId,side:side.querySelector('[aria-pressed=true]')?.dataset.side,
      scroll:byId('cmProgram').scrollTop,x:byId('cmProgram').scrollLeft,analysis:root.querySelector('[data-analysis][aria-selected=true]')?.dataset.analysis,
      collapsed:root.querySelector('.cm-dock-body').hidden};
    project.rigState=rigs.snapshot();
  }
  function changed(){
    if(!project||loading||session!==lab.session())return;
    dirty=true;
    clearTimeout(timer);
    timer=setTimeout(()=>task(async()=>{await flush();renderReadings()}),480);
  }
  function keepDraft(data){
    try{sessionStorage.setItem(key()+'-pending',JSON.stringify(data))}
    catch{tell('请保留页面，恢复连接后重试。',true)}
  }
  async function flush(force=false){
    clearTimeout(timer);
    if(!project||session!==lab.session()||!dirty&&!force)return saving;
    snapshot();
    const data=structuredClone(project);dirty=false;
    const run=async()=>{
      try{
        const header=await api('save',{project:data});
        if(project?.id===header.id){
          project.updated=header.updated;
          if(!dirty)sessionStorage.removeItem(key()+'-pending');
          localStorage.setItem(key(),header.id);
          $('Retry').hidden=true;
          if($('Saved'))$('Saved').textContent='已保存 '+new Date(header.updated).toLocaleTimeString();
        }
      }catch(e){dirty=true;keepDraft(data);$('Retry').hidden=false;throw e}
    };
    const result=saving.then(run);
    saving=result.catch(error);return result;
  }
  async function suspend(){
    if(!project)return;
    if(running)throw Error('请等待本轮测量完成。');
    await flush(true);project=null;rigs.restore();
    if(phone.open)phone.close();lab.layout.showProbe();render();
  }
  async function restore(doc){
    if(get().busy)throw Error('请等待当前运行结束。');
    loading=true;
    try{await lab.restoreDocument(clone(doc),true)}
    finally{loading=false}
  }
  async function activate(value){
    await suspend();
    nav('communications');
    await restore(value.document);
    session=lab.session();project=value;
    const s=value.layout||{};
    resize(s.width||'standard');
    rigs.restore(value.rigState);
    for(const row of project.evidence)row.stamp=stamp(row.document);
    if(s.selected&&get().program.blocks.some(b=>b.id===s.selected))core.selectBlock(s.selected);
    if(s.analysis)lab.layout.analysis(s.analysis);
    if(s.collapsed!==undefined&&root.querySelector('.cm-dock-body').hidden!==s.collapsed)byId('cmAnalysisCollapse').click();
    render();
    if(s.side&&s.side!=='task'&&!small.matches)lab.layout.side(s.side);
    else reveal();
    requestAnimationFrame(()=>{byId('cmProgram').scrollTop=s.scroll||0;byId('cmProgram').scrollLeft=s.x||0});
    await flush(true);tell('已载入 '+project.title);
  }
  async function resume(id){
    await flush();
    return activate(await api('get',{id}));
  }
  async function start({mission:mid='',title,goal,mode='guided',document,assignment,rule,steps}){
    const m=course.missions.find(m=>m.id===mid);
    const doc=document||(await api('mission',{mission:mid,action:'start'})).document;
    return activate({id:id(),mission:mid,title:title||m.title,goal:goal||m.goal,step:0,mode,scenario:'normal',
      design:'baseline',document:compact(doc),steps:steps||m?.steps||course.defaultSteps,notes:Array(5).fill(''),
      assignment,rule,evidence:[],checkpoints:[],completed:[],questions:[],log:[],created:new Date().toISOString()});
  }
  const assign=t=>start({...t,assignment:t,mode:'exam'});
  function blocked(){
    if(!project?.assignment)return false;
    const issues=desk.restrictions(current());
    if(issues.length){error(Error(issues.join('  ')));return true}
    return false;
  }
  function log(text){project.log.push({text,step:project.step,created:new Date().toISOString()});changed()}
  function checkpoint(name){
    log('检查点  '+name);
    project.checkpoints.push({name,document:current(),step:project.step,scenario:project.scenario,
      design:project.design,id:id(),created:new Date().toISOString()});
    changed();
  }
  function statusOf(r,tag=stamp(current())){
    if(['training','note'].includes(r.kind))return '外部记录';
    if(project.baseline===r.id)return '历史对照基线';
    if(tag!==r.stamp||r.scenario!==project.scenario)return '待复测';
    return r.kind==='verify'?'独立复验结果':'当前结果';
  }
  async function collect(data){
    if(!project)return;
    const doc=compact(data.document||current());
    const row={id:id(),created:new Date().toISOString(),step:project.step,kind:'rig',details:{},metrics:{},...data,
      document:doc,stamp:stamp(doc),scenario:data.scenario||project.scenario};
    if(row.kind==='instrument')row.kind='rig';
    project.evidence.push(row);log(row.title+'  '+row.summary);
    if(row.kind==='measure'&&!project.baseline)project.baseline=row.id;
    await flush(true);
    renderReadings();tell('已记录 '+row.title);
    return row;
  }
  function renderReadings(){
    if(!project||!$('Readings'))return;
    const tag=stamp(current()),rows=project.evidence;
    const r=rows.at(-1);
    const fields={ber:'BER',throughput:'有效吞吐率',evm_percent:'EVM (%)',latency_ms:'时延 (ms)',bit_errors:'误码数'};
    $('Readings').innerHTML=r?`<small>记录 ${rows.length}　${statusOf(r,tag)}</small><strong>${esc(r.title)}</strong>
      <p>${esc(r.summary)}</p>`+Object.entries(r.metrics).filter(([k])=>fields[k]).map(([k,v])=>`<div class="cp-line"><span>${fields[k]}</span><b>${k==='ber'?(v*100).toFixed(3)+'%':num(v)}</b></div>`).join('')+
      (r.details.checks||[]).map(c=>`<div class="cp-check ${c.passed?'':'cp-warn'}">${c.passed?'✓':'○'} ${esc(c.label)}　${esc(num(c.actual))}　${esc(c.target)}</div>`).join(''):'<small>测量后在这里核对指标</small>';
    const old=rows.filter(r=>statusOf(r,tag)==='待复测').length;
    $('Count').textContent=`证据 ${rows.length} 份${old?'　待复测 '+old+' 份':''}`;
    if($('Target')){
      const selected=$('Target').value;
      $('Target').innerHTML=get().program.blocks.map((b,i)=>option(b.id,`${i+1}  ${get().definitions[b.kind].label}`,selected||get().selectedId)).join('');
    }
  }


  function render(){
    tab.hidden=$('Book').hidden=!project;
    $('Resume').hidden=!project&&!localStorage.getItem(key());
    $('Resume').textContent=project?`🧭 ${project.step+1}/5  ${course.steps[project.step]}`:'继续上次项目';
    if(!project){sheet.replaceChildren();return}
    const p=project,m=mission(),s=p.step;
    const mode=p.assignment?.mode||p.mode;
    const level=p.assignment?.hints??{guided:4,independent:3,design:2,exam:0}[mode];
    sheet.innerHTML=`<div class="cp-top"><b>${esc(course.modes[mode])}</b><span>${s+1} / 5</span></div>
      <h3>${esc(p.title)}</h3><p>${esc(p.goal)}</p>
      <div class="cp-steps">${p.steps.map((t,i)=>button('step',(p.completed.includes(i)?'✓ ':'')+(i+1),i,i===s?'cp-go':'')).join('')}</div>
      <h4>${course.steps[s]}</h4><p>${esc(p.steps[s])}</p>
      <textarea id="cpNotes" maxlength="3500" aria-label="本阶段记录" rows="2" placeholder="${['写下预测','记录设计依据','记录观察和差异','解释优化取舍','写下结论和适用条件'][s]}">${esc(p.notes[s])}</textarea>
      <div class="cp-row">${button('advance',s===4?'检查并整理':'完成此步 →','','cp-go')}${button('checkpoint','保存检查点')}</div>
      ${m?`<h4>工况与验收</h4><p>${esc(m.objective)}</p>
        <select id="cpScenario" aria-label="实验工况">${m.scenarios.map(v=>option(v.id,v.label,p.scenario)).join('')}</select>
        <p id="cpConditions">${esc(m.scenarios.find(v=>v.id===p.scenario).description)}</p>
        ${p.assignment?'':`<div class="cp-row"><select id="cpDesign" aria-label="参考方案">${m.designs.map(v=>option(v.id,v.label,p.design)).join('')}</select>${button('design','载入方案')}</div>`}`:
        `<p>${p.rule?.metric?esc(p.rule.metric+' '+p.rule.op+' '+p.rule.value):'依据工程内的验收条件逐项测量'}</p>`}
      <div class="cp-row">${button('measure','▶ 测量当前方案','','cp-go')}${button('verify','独立复验')}</div>
      <div class="cp-row">${button('rig','📟 联合仪器')}${button('book','📖 方案与证据')}</div>
      ${p.mission==='04'&&!p.assignment?button('ocean','🌊 水声信道'):''}
      ${p.assignment?`<div class="cp-row">${button('submit','课堂提交')}${button('inspect','查看批注')}</div>`:''}
      <div id="cpState" role="status"></div><div id="cpReadings"></div>
      <div class="cp-row"><select id="cpTarget" aria-label="定位积木"></select>${button('locate','定位')}</div>
      ${level?`<div class="cp-row"><select id="cpLevel" aria-label="提示层级">${['观察方向','原理提示','操作建议','完整讲解'].slice(0,level).map((v,i)=>option(i+1,v,1)).join('')}</select>${button('coach','🐳 指导')}</div>`:''}
      <div id="cpCoach"></div><small id="cpCount"></small><small id="cpSaved"></small>
      <div class="cp-row">${button('finish','保存并返回实验中心')}</div>`;
    $('Notes').oninput=e=>{p.notes[s]=e.target.value;changed()};
    if(m)$('Scenario').onchange=e=>{
      p.scenario=e.target.value;$('Conditions').textContent=m.scenarios.find(v=>v.id===p.scenario).description;
      changed();renderReadings();
    };
    renderReadings();
  }
  async function measure(action){
    if(!project||running||loading||blocked())return;
    running=true;
    const owner=project,doc=current(),scenario=project.scenario;
    $('State').textContent=action==='verify'?'独立工况复验中…':'正在测量…';
    sheet.inert=true;
    try{
      const result=await api('mission',{action,mission:owner.mission,document:doc,scenario,rule:owner.rule});
      if(owner!==project)return;
      const label=mission()?.designs.find(d=>d.id===owner.design)?.label||'画布';
      const condition=mission()?.scenarios.find(s=>s.id===scenario)?.label||'自定义工程';
      const title=label+'  '+(action==='verify'?'独立工况复验':'测量  '+condition);
      await collect({title,kind:action,summary:result.summary,metrics:result.metrics,details:result,document:doc,scenario,design:owner.design});
      $('State').textContent=result.passed?'本次条件通过':'对照未达标项继续调整';
      if(!sheet.hidden)$('State').scrollIntoView({block:'nearest'});
    }finally{running=false;sheet.inert=false}
  }
  async function coach(){
    const level=+$('Level').value;
    const p=await api('coach',{level,project:{...project,document:current(),checkpoints:[],rigState:null,
      evidence:project.evidence.map(({image,details,...r})=>({...r,details:{input_hash:details.input_hash,checks:details.checks}}))}});
    if(!p.limit)return;
    project.questions.push({step:project.step,question:p.question,advice:p.advice});changed();
    $('Coach').innerHTML=`<h4>谛听实验指导</h4><p>${esc(p.advice)}</p>${p.diagnostics.map(s=>`<p>${esc(s)}</p>`).join('')}
      <h4>答辩追问</h4><p>${esc(p.question)}</p><div class="cp-row">${p.nodes.map(k=>button('node',course.nodes[k],k)).join('')}</div>
      <h4>针对性练习</h4>${p.resources.map(r=>button('practice',r.title,r.type+'/'+r.key)).join('')}`;
  }
  function goStep(i){
    project.step=i;log('进入 '+course.steps[i]);render();changed();sheet.scrollTop=0;
  }
  sheet.addEventListener('click',e=>task(async()=>{
    const b=e.target.closest('[data-cp]');if(!b)return;
    const k=b.dataset.id;
    switch(b.dataset.cp){
      case 'step':return goStep(+k);
      case 'advance':{
        const p=project;
        if(!p.notes[p.step].trim())throw Error('先写下本阶段的观察或判断。');
        if(!p.completed.includes(p.step))p.completed.push(p.step);
        if(p.step<4)return goStep(p.step+1);
        changed();render();return book.open('report');
      }
      case 'checkpoint':checkpoint(course.steps[project.step]+' '+(project.checkpoints.length+1));tell('已保存检查点');break;
      case 'design':{
        const design=$('Design').value;
        const data=await api('mission',{action:'start',mission:project.mission,design});
        checkpoint('载入方案前  '+course.steps[project.step]);
        await restore(data.document);project.design=design;changed();render();reveal();break;
      }
      case 'measure':case 'verify':return measure(b.dataset.cp);
      case 'coach':return coach();
      case 'book':return book.open();
      case 'submit':return desk.submit();
      case 'inspect':return desk.inspect();
      case 'node':if(phone.open)phone.close();return window.ditingLibrary.graph(k);
      case 'practice':if(phone.open)phone.close();return center.focus(k);
      case 'locate':{
        const block=$('Target').value;
        if(phone.open)phone.close();core.selectBlock(block);
        byId('cmProgram').querySelector(`[data-cm-id="${CSS.escape(block)}"]`)?.scrollIntoView({block:'center'});
        return lab.layout.edit();
      }
      case 'rig':return rigs.open(mission()?.rig||'system',{document:current()});
      case 'ocean':return window.ditingOcean.open();
      case 'finish':await suspend();nav('center');break;
    }
  }));
  const ctx={api,option,button,esc,id,task,error,tell,nav,project:()=>project,mission,assign,current,compact,stamp,
    start,resume,flush,changed,statusOf,checkpoint,log,restore,refresh:render,reveal,collect,suspend,
    teacher:()=>desk,rigLab:()=>rigs,session:lab.session};
  async function initialize(){
    course=await api('catalog');Object.assign(ctx,course);
    desk=window.createCapstoneClass(core,lab,ctx);
    rigs=window.createCommunicationRigs(core,lab,ctx);
    window.ditingRigs=rigs;
    book=window.createCapstonePortfolio(core,lab,ctx);
    window.ditingOcean=window.createOceanReplay(ctx);
    center=window.createExperimentCenter(core,lab,ctx);
    render();
  }
  async function ensure(){if(!ready)ready=initialize().catch(e=>{ready=null;throw e});return ready}
  function visit(){if(!byId('capstonePanel').hidden)task(async()=>{await ensure();await flush();await center.show()})}
  new MutationObserver(visit).observe(byId('capstonePanel'),{attributes:true,attributeFilter:['hidden']});
  $('Home').onclick=()=>nav('center');
  $('Resume').onclick=()=>task(async()=>{await ensure();if(project)reveal();else await resume(localStorage.getItem(key()))});
  $('Rig').onclick=()=>task(async()=>{await ensure();return project?rigs.open(mission()?.rig||'system',{document:current()}):rigs.open('modulation')});
  $('Book').onclick=()=>task(()=>book.open());
  $('Retry').onclick=()=>task(async()=>{
    await ensure();
    const pending=JSON.parse(sessionStorage.getItem(key()+'-pending')||'null');
    if(project)await flush(true);
    else if(pending)await activate(pending);
    tell('项目已恢复并保存');
  });
  $('Return').onclick=()=>task(async()=>{
    const {original,pid,state,recordId,index}=returning;
    if(pid)await resume(pid);else await restore(original);
    $('Return').hidden=true;returning=null;
    await window.ditingLibrary.returnPoint(state,recordId,index);
  });
  root.addEventListener('cm-draft-change',changed);
  root.addEventListener('cm-select',changed);
  root.addEventListener('cm-primary-run',()=>{if(project&&!loading)task(()=>measure('measure'))});
  side.addEventListener('click',changed);
  const canvas=byId('cmProgram');
  canvas.addEventListener('scroll',changed,{passive:true});
  root.addEventListener('click',e=>{if(e.target.closest('[data-analysis],#cmAnalysisCollapse'))changed()});
  window.addEventListener('pagehide',()=>{if(project&&dirty){snapshot();keepDraft(project)}});
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&project)task(()=>flush())});
  document.addEventListener('keydown',e=>{
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!document.querySelector('dialog[open]')){
      e.preventDefault();nav('center');task(async()=>{await ensure();center.search()});
    }
  });
  window.ditingCapstone={ensure,active:()=>!!project,collect,blocked,suspend,
    async leaveStudy(state,recordId,index){
      returning={state:structuredClone(state),recordId,index,original:lab.documentValue(),pid:project?.id};
      await suspend();
      $('Return').textContent=`← 返回专题 ${state.topic==='current'?'当前工程':state.topic}  第 ${index+1} 个测点`;$('Return').hidden=false;
    }};
  return {ready(){
    resize(localStorage.getItem(key()+'-width')||'standard');
    $('Retry').hidden=!sessionStorage.getItem(key()+'-pending');
    if(localStorage.getItem(key())){$('Resume').hidden=false;$('Resume').textContent='继续上次项目'}
    visit();
  }};
};
