/* The training desk operates on a recorded signal. It never replaces the open project. */
window.createCommunicationTraining = function(core, lab) {
  'use strict';
  const esc=v=>core.esc(String(v??'')), clone=structuredClone;
  const api=(action,fields={})=>lab.request('training',{action,...fields});
  const download=(name,obj)=>core.download(name,typeof obj==='string'?obj:JSON.stringify(obj),
    name.endsWith('.json')?'application/json':name.endsWith('.html')?'text/html':'text/plain');
  const read=async file=>JSON.parse(await file.text());
  const fmt=v=>Number.isFinite(v)?String(+v.toPrecision(4)):'—', pct=v=>Number.isFinite(v)?fmt(v*100)+'%':'—';
  const levels=['','入门','进阶','综合','挑战'], modes={guide:'引导练习',practice:'自主实训',exam:'课堂考核'};
  const places={tx:'发送端',channel:'传输环境',rx:'接收端'};
  const scores={diagnosis:'定位',evidence:'取证',control:'对照',repair:'维修',validation:'复验',reflection:'反思'};
  const opts=(obj,v)=>Object.entries(obj).map(([k,t])=>`<option value="${esc(k)}" ${String(v)===k?'selected':''}>${esc(t)}</option>`).join('');
  const button=(op,text,cls='')=>`<button type="button" class="${cls}" data-do="${op}">${text}</button>`;
  const minsec=s=>[Math.floor(s/60),s%60].map(n=>String(n).padStart(2,'0')).join(':');
  const box=document.createElement('dialog'),menu=document.createElement('details');
  const el=id=>box.querySelector('#tr'+id),all=sel=>[...box.querySelectorAll(sel)];
  let cat,blocks,faults,tools,choice,active,teacherReady=false,view='Library',tab='Notes',drag;
  let busy=false,revision=0,trial,base,recorded,startTime;
  const pages={Library:'实训题库',Desk:'维修画布',Archive:'我的实训',Review:'实验复盘',Teacher:'教师工作台'};
  menu.className='cm-command-menu tr-menu';
  menu.innerHTML=`<summary id="cmTrainingOpen">🐙 实训</summary><div class="cm-menu-body">
    ${Object.entries({Blind:'🐙 故障盲测',Desk:'🔧 系统维修',Library:'📚 实训题库',Archive:'📖 我的实训',Teacher:'🎓 教师工作台'}).map(([k,t])=>`<button type="button" id="trGo${k}" data-open="${k}">${t}</button>`).join('')}</div>`;
  core.root.querySelector('.cm-command-main').append(menu);
  box.id='cmTraining';box.setAttribute('aria-label','通信故障盲测与教学实训');
  box.innerHTML=`<div class="tr-top"><strong>🐙 通信实训</strong><nav>${Object.entries(pages).map(([k,t])=>button('go'+k,t)).join('')}</nav>
    <span id="trTime"></span>${button('Close','返回')}</div>
    <div id="trState" role="status" hidden></div>
    ${Object.keys(pages).map(k=>`<div id="tr${k}" class="tr-page" hidden></div>`).join('')}`;
  core.root.append(box);
  function status(text,bad=false){
    el('State').hidden=!text;el('State').textContent=text;el('State').classList.toggle('tr-error',bad);
  }
  function error(e){status(e.message||String(e),true)}
  async function run(fn){
    if(busy)return;
    status('');busy=true;box.setAttribute('aria-busy','true');
    try{await fn()}catch(e){error(e)}
    finally{busy=false;box.removeAttribute('aria-busy')}
  }
  // Store public work and completed reviews per browser. Teacher keys stay in files.
  let db;
  async function records(method,...args){
    if(!db)db=await new Promise((resolve,reject)=>{
      const req=indexedDB.open('diting-training',1);
      req.onupgradeneeded=()=>req.result.createObjectStore('sessions',{keyPath:'id'});
      req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);
    });
    return new Promise((resolve,reject)=>{
      const tx=db.transaction('sessions',method==='put'?'readwrite':'readonly');
      const req=tx.objectStore('sessions')[method](...args);
      tx.oncomplete=()=>resolve(req.result);tx.onabort=()=>reject(tx.error);
    });
  }
  function save(){
    if(!active||active.preview)return;
    active.updated=Date.now();return records('put',active);
  }
  function tick(){
    if(view==='Desk'&&active&&box.open){
      active.answer.elapsed=Math.floor((Date.now()-startTime)/1000);
      el('Time').textContent=minsec(active.answer.elapsed);
    }else el('Time').textContent='';
  }
  let timer;
  box.onclose=()=>{clearInterval(timer);save()?.catch(error)};
  async function show(page){
    if(!cat){
      cat=await api('catalog');
      blocks=Object.fromEntries(cat.blocks.map(b=>[b.kind,b]));
      faults=Object.fromEntries(cat.faults.map(f=>[f.id,f]));
      tools=Object.fromEntries(cat.instruments.map(i=>[i.id,i.name]));
      choice=cat.cases[0];library();
    }
    if(!box.open){box.showModal();timer=setInterval(tick,1000)}
    if(view==='Desk'){tick();await save()}
    if(page==='Blind'){page='Library';selectCase('random')}
    if(page==='Desk'&&!active){page='Library';selectCase('05')}
    view=page;
    for(const k of Object.keys(pages)){
      el(k).hidden=k!==page;
      const btn=box.querySelector(`[data-do="go${k}"]`);
      btn.setAttribute('aria-pressed',k===page);
      btn.hidden=(k==='Review'&&!active?.review)||(k==='Desk'&&!active);
    }
    if(page==='Teacher'&&!teacherReady){
      window.CommTrainingTeacher.mount(el('Teacher'),{catalog:cat,api,program:()=>clone(core.get().program),
        preview:task=>run(()=>begin({task,preview:true})),download,read,esc,report,error,chart,status});
      teacherReady=true;
    }
    if(page==='Archive')await archive();
    if(page==='Desk'){
      startTime=Date.now()-1000*active.answer.elapsed;
      desk();await measure();
    }
    if(page==='Review')review();
    tick();
  }
  menu.onclick=e=>{
    const k=e.target.closest('[data-open]')?.dataset.open;
    if(k){menu.open=false;run(()=>show(k))}
  };
  function library(){
    el('Library').innerHTML=`<div class="tr-index"><aside><h3>实训目录</h3>
      ${[...cat.cases,{id:'random',title:'随机盲测'}].map(c=>button('pick'+c.id,`<b>${c.id==='random'?'？':esc(c.id)}</b>${esc(c.title)}`)).join('')}</aside>
      <article class="tr-sheet"><div id="trBrief"></div>
      <div class="tr-row"><label>模式 <select id="trMode">${opts({guide:modes.guide,practice:modes.practice})}</select></label>
        <label>难度 <select id="trLevel">${opts({1:'入门',2:'进阶',3:'综合',4:'挑战'})}</select></label>
        <label>姓名 <input id="trStudent" placeholder="自习" maxlength="40" size="10"></label></div>
      <div class="tr-row">${button('Start','领取任务 →','tr-go')}${button('Import','导入课堂题包')}<input type="file" id="trFile" accept=".json" hidden></div>
      <p class="tr-caption">引导练习可随时查看参考解法。自主实训提交后揭晓。课堂考核使用教师发放的题包。</p></article></div>`;
    selectCase(choice.id);
  }
  function selectCase(id){
    choice=cat.cases.find(c=>c.id===id)||{id:'random',title:'随机盲测',description:'接收站发来一段采样，请你独立判断链路状态。',goal:'通过对照实验找出异常环节，检查接收效果并给出处理意见。'};
    const c=choice;
    el('Level').disabled=!!c.level;el('Level').value=c.level||2;
    el('Mode').value=c.level?'guide':'practice';
    for(const b of all('.tr-index aside button'))b.setAttribute('aria-pressed',b.dataset.do==='pick'+id);
    el('Brief').innerHTML=`<div class="tr-sea-title"><span>谛听通信实验室　/　实训 ${esc(c.id==='random'?'？':c.id)}</span><h2>${esc(c.title)}</h2></div>
      <p>${esc(c.description)}</p><h4>本次任务</h4><p>${esc(c.goal)}</p>
      <h4>观测与维修</h4><p>${esc(c.instruments?.map(k=>tools[k]).join('、')||'自主选择测量仪器')}　→　标记故障　→　拼接接收机　→　独立复验</p>`;
  }
  async function begin({task,token,preview=false},caseId){
    const old=!preview&&await records('get',task.id);
    if(old)return resume(old);
    const answer={student:el('Student').value.trim()||(task.mode==='exam'?'':'自习'),guesses:[],blocks:clone(task.initial),evidence:[],control:'',reflection:'',history:[],elapsed:0,hints:0,attempts:0};
    const preferred=caseId&&task.mode==='guide'?choice.instruments?.[0]:null;
    await resume({id:task.id,task,token,preview,caseId,answer,plans:[],tips:[],frame:0,
      tool:preferred|| (task.instruments.includes('constellation')?'constellation':task.instruments[0])});
  }
  async function resume(row){
    if(view==='Desk')await save();
    active=row;tab='Notes';trial=base=recorded=null;revision++;
    view='';await show('Desk');
    if(!row.answer.history.length)log('领取任务',true);
    await save();
  }
  function log(event,snapshot=false){
    const a=active.answer;
    a.history.push({time:a.elapsed,event,...(snapshot?{blocks:clone(a.blocks)}:{})});
    if(a.history.length>300)a.history.shift();
  }


  function desk(){
    const {task,answer:a}=active;
    el('Desk').innerHTML=`<div class="tr-mission"><b>${esc(task.title)}</b> ${levels[task.level]}　${modes[task.mode]}${active.preview?' 预览':''}
      <span>${esc(task.goal)}</span>${button('Reset','恢复原链路')}${button('Plan','保存方案','tr-go')}</div>
      <div class="tr-grid">
        <div class="tr-ocean">
          <aside><h4>🧩 维修积木</h4><div id="trParts"></div></aside>
          <section><div class="tr-row"><b>接收机维修区</b><small>拖动拼接或点选添加</small></div>
          <div id="trChain"></div></section>
        </div>
        <div class="tr-bench"><div class="tr-row"><select id="trTool" aria-label="仪器">${opts(Object.fromEntries(task.instruments.map(k=>[k,tools[k]])),active.tool)}</select>
          <select id="trFrame" aria-label="测量帧">${opts(Object.fromEntries(Array.from({length:task.frames+1},(_,i)=>[i,i?'第 '+i+' 帧':'整段'])),active.frame)}</select>
          <label><input type="checkbox" id="trCompare" ${active.compare?'checked':''}>叠加原始</label>
          ${button('Pin','📌 保存证据','tr-go')}</div>
          <div id="trPlot"></div><div id="trStats"></div></div>
        <div class="tr-paper"><div class="tr-row"><b>📖 实训手册</b><input id="trName" aria-label="姓名" maxlength="40" value="${esc(a.student)}" placeholder="姓名">
          ${task.hints?button('Hint','💡 提示'):''}</div>
          <div id="trTips"></div><nav>${Object.entries({Notes:'诊断',Evidence:'取证',Plans:'对照',Send:'提交'}).map(([k,v])=>button('tab'+k,v)).join('')}</nav>
          <div id="trPage"></div></div>
      </div>`;
    el('Name').oninput=e=>{a.student=e.target.value};
    el('Name').onchange=()=>save()?.catch(error);
    el('Tool').onchange=e=>{active.tool=e.target.value;log('切换至'+tools[active.tool]);plot()};
    el('Frame').onchange=e=>{active.frame=+e.target.value;log(frameName(active.frame)+'测量');measure().catch(error)};
    el('Compare').onchange=e=>{active.compare=e.target.checked;plot()};
    chain();page(tab);hints();
  }
  function hints(){
    const b=box.querySelector('[data-do="Hint"]');
    if(b){b.disabled=active.answer.hints>=active.task.hints;b.textContent=`💡 ${active.answer.hints} / ${active.task.hints}`}
    el('Tips').innerHTML=active.tips.map((t,i)=>`<details ${i===active.tips.length-1?'open':''}><summary>🐬 提示 ${i+1}</summary>${esc(t)}</details>`).join('');
  }
  const label=b=>blocks[b.kind].label;
  const chainText=list=>list.map(label).join(' → ')||'保持基础接收机';
  const frameName=i=>i?`第 ${i} 帧`:'整段';
  const metric=m=>`EVM ${fmt(m.evm_percent)}%　同步 ${pct(m.lock_rate)}　CRC ${pct(m.crc_rate)}`;
  function chain(){
    const {task,answer:a}=active;
    const flagged=where=>a.guesses.some(g=>g.location===where)?' tr-suspect':'';
    const brick=(loc,title)=>`<div class="tr-brick tr-${loc}${flagged(loc)}"><button data-place="${loc}" title="在此处标记故障">${title}</button></div>`;
    el('Parts').innerHTML=task.allowed_blocks.map(k=>`<button class="tr-part" data-kind="${k}" draggable="true" ${a.blocks.some(b=>b.kind===k)?'disabled':''}>${esc(blocks[k].label)}</button>`).join('')||'<small>本题只需观测与诊断</small>';
    el('Chain').innerHTML=brick('tx','📡 '+esc(task.scheme.toUpperCase())+' 发送端')+brick('channel','🌊 未知传输环境')+
      `<div id="trSlots" class="${trial?.metrics.crc_rate===1?'tr-clear':''}">${a.blocks.map(({kind,params},i)=>{
        const free=task.allowed_blocks.includes(kind);
        return `<div class="tr-brick tr-edit" data-index="${i}" draggable="${free}">
          <div><strong>${esc(blocks[kind].label)}</strong>${free?button('up'+i,'↑')+button('down'+i,'↓')+button('del'+i,'移除'):' 🔒'}</div>
          ${Object.entries(blocks[kind].params).map(([k,p])=>{
            const locked=!free||task.locked_params.includes(kind+'.'+k),v=params[k]??p.value;
            const attr=`data-param="${k}" ${locked?'disabled':''}`;
            if(['algorithm','dfe'].includes(k))return `<label>${k==='dfe'?'判决反馈':'算法'}<select ${attr}>${opts(k==='dfe'?['关','开']:['LMS','NLMS','RLS'],v)}</select></label>`;
            return `<label>${esc(p.label)}<input type="number" ${attr} min="${p.min}" max="${p.max}" step="${p.step}" value="${+v}"></label>`;
          }).join('')}</div>`;
      }).join('')}<div class="tr-slot" data-index="${a.blocks.length}">＋ 接入积木</div></div>`+
      brick('rx','🎧 解调与译码')+'<div class="tr-brick tr-sink">信宿</div>';
    el('Slots').onchange=e=>{
      const input=e.target;
      if(!input.dataset.param)return;
      if(!input.value||!input.checkValidity()){input.reportValidity();return}
      const list=clone(a.blocks), b=list[+input.closest('[data-index]').dataset.index];
      b.params[input.dataset.param]=+input.value;
      change(list,`调整${label(b)} ${input.dataset.param} 为 ${input.value}`).catch(error);
    };
    const ocean=box.querySelector('.tr-ocean');
    ocean.ondragstart=e=>{
      const b=e.target.closest('[draggable=true]');
      if(!b||busy){e.preventDefault();return}
      drag=b.dataset.kind||Number(b.dataset.index);
      e.dataTransfer.setData('text/plain',String(drag));
    };
    const slots=el('Slots');
    slots.ondragover=e=>{
      if(drag==null)return;e.preventDefault();
      all('.tr-drop').forEach(x=>x.classList.remove('tr-drop'));
      e.target.closest('[data-index]')?.classList.add('tr-drop');
    };
    ocean.ondragend=()=>{drag=null;all('.tr-drop').forEach(x=>x.classList.remove('tr-drop'))};
    slots.ondrop=e=>{
      e.preventDefault();
      if(drag==null)return;
      const target=Number(e.target.closest('[data-index]')?.dataset.index??a.blocks.length),src=drag;
      drag=null;run(()=>insert(src,typeof src==='number'&&src<target?target-1:target));
    };
  }
  async function insert(src,index){
    const a=active.answer, list=clone(a.blocks);
    let block;
    if(typeof src==='number')block=list.splice(src,1)[0];
    else{
      if(list.some(b=>b.kind===src))return;
      const init=active.task.initial.find(b=>b.kind===src);
      block={kind:src,params:Object.fromEntries(Object.entries(blocks[src].params).map(([k,p])=>[k,init?.params[k]??p.value]))};
    }
    list.splice(Math.max(0,index),0,block);
    await change(list,(typeof src==='number'?'移动':'接入')+label(block));
  }
  async function change(list,event){
    active.answer.blocks=list;log(event,true);trial=null;chain();
    await measure();await save();
  }
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  async function measure(){
    const r=++revision,{task,answer:a,frame}=active;
    const key=task.id+'/'+frame;
    trial=null;el('Plot').textContent='正在测量…';el('Stats').textContent='';
    const take=blocks=>api('measure',{task,blocks,frame});
    const initial=recorded===key?base:await take(task.initial);
    const result=same(task.initial,a.blocks)?initial:await take(a.blocks);
    if(r!==revision)return;
    recorded=key;base=initial;trial=result;
    el('Slots').classList.toggle('tr-clear',trial.metrics.crc_rate===1);plot();
  }
  // Both traces share axes and the same frame. Preserve the I/Q aspect ratio.
  function chart(p,q){
    if(!p)return '';
    const series=q?[q,p]:[p], scatter=p.type==='scatter',square=p.id==='constellation';
    const points=series.map(s=>s.y.map((y,i)=>[s.x[i],y]).filter(([x,y])=>Number.isFinite(x)&&Number.isFinite(y)));
    const both=points.flat();if(!both.length)return '<p>请选择有数据的帧</p>';
    let x0=Infinity,x1=-Infinity,y0=Infinity,y1=-Infinity;
    for(const [x,y] of both){x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y)}
    if(square){x1=y1=Math.max(1,x1,y1,-x0,-y0)*1.08;x0=y0=-x1}
    if(y0===y1){y0--;y1++}
    if(x0===x1)x1++;
    const w=square?196:462,h=196,X=x=>+(56+w*(x-x0)/(x1-x0)).toFixed(2),Y=y=>+(13+h*(y1-y)/(y1-y0)).toFixed(2);
    let svg=`<svg viewBox="0 0 ${w+84} 250" role="img" aria-label="${esc(p.name)}" font-size="12" fill="#305968" data-limits="${[x0,x1,y0,y1,w].join(',')}">`;
    for(let i=0;i<=4;i++){
      const x=56+i*w/4,y=13+i*h/4;
      svg+=`<path stroke="#cfe0de" d="M${x} 13v${h}M56 ${y}h${w}"/><text text-anchor="middle" x="${x}" y="225">${fmt(x0+(x1-x0)*i/4)}</text><text text-anchor="end" x="51" y="${y+4}">${fmt(y1-(y1-y0)*i/4)}</text>`;
    }
    points.forEach((pts,i)=>{
      const c=i===points.length-1?'#046899':'#cb7335';
      svg+=scatter?`<path d="${pts.map(([x,y])=>`M${X(x)} ${Y(y)}h.1`).join('')}" stroke="${c}" opacity=".72" stroke-linecap="round" stroke-width="3"/>`:
        `<path fill="none" stroke="${c}" stroke-width="1.55" d="${pts.map(([x,y],j)=>(!j||j%series[i].stride===0?'M':'L')+X(x)+','+Y(y)).join('')}"/>`;
    });
    return svg+`<text x="${56+w/2}" text-anchor="middle" y="244">${esc(p.xlabel)}　/　${esc(p.ylabel)}</text></svg>`;
  }
  function plot(){
    if(!trial)return;
    const {tool,frame,compare}=active;
    const at=d=>frame?d.frames[frame-1]:d.metrics;
    const p=d=>d.plots.find(item=>item.id===tool);
    el('Plot').innerHTML=chart(p(trial),compare?p(base):null);
    const svg=el('Plot').querySelector('svg');
    if(svg){
      const [x0,x1,y0,y1,w]=svg.dataset.limits.split(',').map(Number);
      svg.onpointermove=e=>{
        const pt=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
        const x=x0+(pt.x-56)*(x1-x0)/w,y=y1-(pt.y-13)*(y1-y0)/196;
        el('Plot').dataset.cursor=x>=x0&&x<=x1&&y>=y0&&y<=y1?`x ${fmt(x)}　y ${fmt(y)}`:'';
      };
      svg.onpointerleave=()=>{el('Plot').dataset.cursor=''};
    }
    const m=at(trial),extra={quality:'天线端 EVM '+fmt(m.antenna_evm)+'%',phase:'频偏 '+fmt(m.frequency_hz)+' Hz  相位 '+fmt(m.phase_deg)+'°',syndrome:'非零综合征 '+m.syndromes,sync:'相关峰 '+fmt(m.peak)};
    el('Stats').innerHTML=`<b>当前</b> ${metric(m)}　${extra[tool]||''}${compare?`<br><em>原始</em> ${metric(at(base))}`:''}`;
    if(tab==='Plans')comparisons();
  }


  function page(key){
    tab=key;
    const {answer:a,task,plans}=active;
    const off=task.max_attempts&&a.attempts>=task.max_attempts;
    const markup={
      Notes:()=>`<h4>故障假设</h4><p>在链路上点选怀疑的环节，或直接添加判断。可同时记录多种故障。</p>
        <div class="tr-row">${button('Guess','＋ 标记故障')}${button('Normal','链路正常')}</div>
        ${a.guesses.map((g,i)=>g.id==='normal'?'<p>已标记为正常链路</p>':`<fieldset data-guess="${i}">
          <legend>假设 ${i+1}</legend><div class="tr-row">
          <select data-g="id" aria-label="故障类型">${opts({'':'选择故障',...Object.fromEntries(cat.faults.map(f=>[f.id,f.name]))},g.id)}</select>
          <select data-g="location" aria-label="位置">${opts(places,g.location)}</select>${button('forget'+i,'移除')}</div>
          <div class="tr-row">第 <input type="number" min="1" max="${task.frames}" data-g="start" aria-label="起始帧" value="${+g.start}"> 至
          <input type="number" min="1" max="${task.frames}" data-g="end" aria-label="结束帧" value="${+g.end}"> 帧</div>
          置信度 <input type="number" min="0" max="100" data-g="confidence" value="${+g.confidence}"> %</fieldset>`).join('')}
        <h4>排查记录</h4>${timeline(a.history.slice(-5))}`,
      Evidence:()=>`<h4>仪器证据 ${a.evidence.length} / 32</h4>
        <p>固定接收链比较不同帧，或在同一段采样上改变一项处理，再次取证。</p>
        ${a.evidence.map((e,i)=>`<details ${i===a.evidence.length-1?'open':''}><summary>${i+1}　${esc(tools[e.instrument])}　${frameName(e.frame)}</summary>
          <small>${esc(chainText(e.blocks))}　${metric(e.metrics)}</small>${chart(e.plot)}
          <label>测量记录<textarea data-item="${i}" data-field="note" maxlength="2000" placeholder="观察到的波形与读数">${esc(e.note)}</textarea></label>
          <label>支持或排除的判断<textarea data-item="${i}" data-field="claim" maxlength="2000">${esc(e.claim)}</textarea></label>
          ${button('restore'+i,'恢复测量')}${button('discard'+i,'移除')}</details>`).join('')}`,
      Plans:()=>`<h4>接收机对照</h4><p>保存当前接收机，再改变一个参数或一块积木。所有方案使用相同的接收采样。</p>
        <div id="trCompareList"></div>
        <label>对照结论<textarea data-field="control" maxlength="4000" placeholder="改变了什么？哪些读数支持你的判断？">${esc(a.control)}</textarea></label>`,
      Send:()=>`<h4>提交诊断</h4><p>${esc(guesses(a))}</p><p>已保存 ${a.evidence.length} 条证据，${plans.length} 个方案。<br>${esc(chainText(a.blocks))}</p>
        <label>对照结论<textarea data-field="control" maxlength="4000">${esc(a.control)}</textarea></label>
        <label>总结与反思<textarea data-field="reflection" maxlength="4000" placeholder="解释原因、处理决策与验证结果">${esc(a.reflection)}</textarea></label>
        <p>${Object.entries(scores).map(([k,t])=>t+' '+task.weights[k]).join('　')}</p>
        <p>提交 ${a.attempts}${task.max_attempts?' / '+task.max_attempts:''} 次　${active.token?'提交后自动复验':'导出提交文件，交给教师评阅'}</p>
        <div class="tr-row">${off?'':button('Submit',active.token?'提交并复验':'生成提交文件','tr-go')}
        ${active.submission?button('Export','下载提交文件'):''}
        ${active.token&&task.mode==='guide'?button('Reveal','揭晓与讲解'):''}
        ${active.token?'':button('Feedback','导入教师评阅')}</div>`
    };
    el('Page').innerHTML=markup[key]();
    for(const b of all('.tr-paper nav button'))b.setAttribute('aria-pressed',b.dataset.do==='tab'+key);
    if(tab==='Plans')comparisons();
    el('Page').oninput=e=>{
      const {item,field,g}=e.target.dataset;
      if(field)(item==null?a:a.evidence[+item])[field]=e.target.value;
      if(g){
        const row=a.guesses[+e.target.closest('fieldset').dataset.guess];
        row[g]=e.target.type==='number'?+e.target.value:e.target.value;
        chain();
      }
    };
    el('Page').onchange=e=>{
      if(e.target.dataset.g)log('修改假设 '+guesses(a));
      save()?.catch(error);
    };
  }
  function comparisons(){
    if(!el('CompareList')||!trial)return;
    const list=[{name:'原始',metrics:base.metrics},{name:'当前',metrics:trial.metrics},...active.plans];
    el('CompareList').innerHTML=list.map((p,i)=>`<p><strong>${esc(p.name)}</strong> ${p.blocks?esc(chainText(p.blocks)):''}<br>${metric(p.metrics)}
      ${i>1?button('use'+(i-2),'载入')+button('remove'+(i-2),'移除'):''}</p>`).join('');
  }
  function guesses(a){
    return a.guesses.map(g=>g.id==='normal'?'链路正常':`${places[g.location]} ${faults[g.id]?.name||'待选择'} 第 ${g.start} 至 ${g.end} 帧 置信度 ${g.confidence}%`).join('，')||'尚待诊断';
  }
  function timeline(history,interactive=false){
    return `<ol class="tr-history">${history.map((h,i)=>`<li><time>${minsec(+h.time)}</time> ${esc(h.event)}
      ${interactive&&h.blocks?button('replay'+i,'回放'):''}${h.blocks?`<small>${esc(chainText(h.blocks))}</small>`:''}</li>`).join('')}</ol>`;
  }
  function metricTable(rows){
    return `<table><thead><tr><th>接收链</th><th>BER</th><th>误码</th><th>EVM</th><th>CRC 通过</th></tr></thead>
      <tbody>${rows.map(([name,m])=>`<tr><th>${esc(name)}</th><td>${pct(m.ber)}</td><td>${+m.bit_errors} / ${+m.bit_count}</td><td>${fmt(m.evm_percent)}%</td><td>${pct(m.crc_rate)}</td></tr>`).join('')}</tbody></table>`;
  }
  const describe=list=>list.map(b=>`${label(b)} ${Object.entries(b.params).map(([k,v])=>{
    if(k==='algorithm')return ['LMS','NLMS','RLS'][v];
    if(k==='dfe')return v?'开启判决反馈':'关闭判决反馈';
    return blocks[b.kind].params[k].label+' '+v;
  }).join('，')}`).join(' → ')||'保留基础接收机';
  function spread(r,interactive=false){
    const {answer:a,validation:v}=r;
    return `<section class="tr-sheet"><small>谛听　/　通信实训　${esc(r.student)}　${minsec(a.elapsed)}</small>
      <h2>${fmt(r.score)} 分　${r.passed?'定位与复验通过':'复盘本次排查'}</h2>
      <p>${Object.entries(scores).map(([k,t])=>`${t} ${fmt(r.scores[k])}/${+r.weights[k]}`).join('　')}</p>
      <h4>我的判断</h4><p>${esc(a.guesses.length?guesses(a):'链路正常')}</p>
      <h4>我的接收链</h4><p>${esc(describe(a.blocks))}</p>
      <h4>取证记录</h4>
      ${a.evidence.map((e,i)=>`<div class="tr-proof"><b>${i+1}　${esc(tools[e.instrument])}　${frameName(+e.frame)}</b>
        <p>${esc(chainText(e.blocks))}<br>${metric(e.metrics)}</p>${chart(e.plot)}
        <p>${esc(e.note)}　${esc(e.claim)}</p></div>`).join('')||'本次记录 0 条'}
      <h4>对照与反思</h4><p>${esc(a.control)}</p><p>${esc(a.reflection)}</p></section>
      <section class="tr-sheet"><small>参考记录　/　${esc(r.id)}</small>
      <h2>故障揭晓</h2>${r.faults.map(f=>`<p><strong>${esc(faults[f.id].name)}</strong>　${fmt(f.value)} ${esc(faults[f.id].unit)}
        <br>${places[faults[f.id].location]}　第 ${+f.start} 至 ${+f.end} 帧　${esc(faults[f.id].symptom)}</p>`).join('')||'正常链路'}
      <h4>参考接收链</h4><p>${esc(describe(r.solution))}</p>
      ${metricTable([['原始',r.baseline],['我的',r.repaired],['参考',r.reference]])}
      <h4>独立复验 ${+v.passed} / ${+v.total}</h4>
      ${metricTable(v.trials.flatMap((t,i)=>[[`${i+1} 原始`,t.baseline],[`${i+1} ${t.passed?'通过':'待改善'}`,t.repaired]]))}
      <h4>讲解与建议</h4><p>${esc(r.feedback)}</p>${r.comment?`<h4>教师评语</h4><p>${esc(r.comment)}</p>`:''}
      <h4>误码随帧变化</h4>
      <table><tr><th>帧</th><th>原始</th><th>我的</th><th>参考</th></tr>${r.frames.map((m,i)=>`<tr><td>${i+1}</td><td>${pct(r.baseline_frames[i].ber)}</td><td>${pct(m.ber)}</td><td>${pct(r.reference_frames[i].ber)}</td></tr>`).join('')}</table>
      <h4>操作记录</h4>${timeline(a.history,interactive)}</section>`;
  }
  function report(r){
    const css=`body{font:15px/1.7 system-ui;max-width:800px;margin:auto;color:#18435a;padding:30px}h2,h4{color:#086c75}table{width:100%;border-collapse:collapse}td,th{padding:6px;border:1px solid #91b9bf}svg{height:180px;max-width:100%}small{display:block}p{white-space:pre-wrap;overflow-wrap:anywhere}.tr-proof,table{break-inside:avoid}`;
    download(`谛听实训 ${r.student}.html`,`<!doctype html><html lang="zh"><meta charset="utf-8"><title>谛听通信实训 ${esc(r.student)}</title><style>${css}</style><body>${spread(r)}</body></html>`);
  }
  function review(){
    const r=active.review;
    el('Review').innerHTML=`<div class="tr-row tr-review-tools"><b>${esc(active.task.title)}</b>${button('Report','下载实训报告','tr-go')}${button('Collect','收录知识库')}
      ${button('goDesk','回到画布')}${active.token?button('Again','变式重练'):''}</div><div class="tr-spread">${spread(r,true)}</div>`;
  }
  async function archive(){
    const rows=(await records('getAll')).sort((a,b)=>b.updated-a.updated);
    el('Archive').innerHTML=`<article class="tr-sheet"><h2>我的实训</h2>
      <div class="tr-row">${button('Import','导入课堂题包')}${button('Feedback','导入教师评阅')}
      <label><input type="checkbox" id="trMistakes"> 仅看错题</label></div>
      <p>${rows.length} 条记录　保存在当前浏览器中</p>
      ${rows.map((s,i)=>`<div class="tr-entry" data-mistake="${!!s.review&&!s.review.passed}">
        <span><b>${esc(s.task.title)}</b>　${esc(s.answer.student)}<br><small>${new Date(s.updated).toLocaleString()}　${modes[s.task.mode]}　${s.review?fmt(s.review.score)+' 分':s.submission?'待评阅':'进行中'}</small></span>
        ${button('resume'+i,'继续')}${s.review?button('show'+i,'复盘'):''}${s.token?button('retry'+i,'变式重练'):''}</div>`).join('')}</article>`;
    el('Mistakes').onchange=e=>all('.tr-entry').forEach(b=>b.hidden=e.target.checked&&b.dataset.mistake==='false');
    el('Archive').rows=rows;
  }


  function payload(){
    const {task,token,answer:a}=active;
    return {task,token,answer:{...a,evidence:a.evidence.map(({plot,metrics,...item})=>item),attempts:a.attempts+1}};
  }
  async function submit(reveal){
    const {answer:a,task}=active;
    if(!reveal&&(!a.guesses.length||a.guesses.some(g=>!g.id))){
      page('Notes');throw Error('请选择故障类型，或标记链路正常。');
    }
    if(!reveal&&task.mode==='exam'&&!a.student.trim()){page('Send');throw Error('请填写姓名。')}
    status('正在核对作答与测量记录…');
    log(reveal?'查看讲解':'提交诊断 '+guesses(a),true);
    const {submission,review:r}=await api(reveal?'reveal':'submit',payload());
    status('');
    if(submission){
      active.submission=submission;
      a.attempts=submission.answer.attempts;
    }
    if(r){
      active.review=r;await save();await show('Review');
    }else{
      await save();page('Send');exportAnswer();status('提交文件已生成，交给教师评阅后可导入揭晓记录。');
    }
  }
  function exportAnswer(){
    download(`通信实训提交 ${active.submission.answer.student} ${active.id}.json`,active.submission);
  }
  async function repeat(s){
    const id=s.caseId||'random';
    selectCase(id);el('Student').value=s.answer.student;
    await begin(await api('create',{config:{case_id:id,mode:s.task.mode,level:s.task.level}}),id);
  }
  function mark(place){
    const a=active.answer;
    a.guesses=a.guesses.filter(g=>g.id!=='normal');
    a.guesses.push({id:'',location:place,start:active.frame||1,end:active.frame||active.task.frames,confidence:75});
    page('Notes');chain();
    all('[data-g="id"]').at(-1).focus();
  }
  async function act(op){
    if(op==='Close'){box.close();return}
    if(op.startsWith('go'))return show(op.slice(2));
    if(op.startsWith('pick'))return selectCase(op.slice(4));
    if(op.startsWith('tab'))return page(op.slice(3));
    if(op==='Import'||op==='Feedback'){
      const input=el('File');input.value='';
      input.onchange=()=>run(async()=>{
        const data=await read(input.files[0]);
        if(op==='Import'){
          const {task}=await api('check',{task:data});
          await begin({task});return;
        }
        if(!data?.answer||!data?.validation||!data?.scores)throw Error('请选择教师导出的个人揭晓文件。');
        const row=await records('get',data.id);
        if(!row||row.submission?.answer.student!==data.student)throw Error('请选择本机已提交的同一姓名与题号的揭晓文件。');
        active=row;active.review=data;await save();view='';await show('Review');
      });
      input.click();return;
    }
    if(op==='Start'){
      const config={case_id:choice.id,level:+el('Level').value,mode:el('Mode').value};
      status('正在生成接收采样与独立复验数据…');
      const result=await api('create',{config});status('');return begin(result,choice.id);
    }
    const n=Number(op.match(/\d+$/)?.[0]),key=op.replace(/\d+$/,'');
    if(['resume','show','retry'].includes(key)){
      const row=el('Archive').rows[n];
      if(key==='retry')return repeat(row);
      if(key==='resume')return resume(row);
      active=row;return show('Review');
    }
    const {answer:a,task,plans}=active;
    switch(key){
      case 'Guess':return mark('channel');
      case 'Normal':a.guesses=[{id:'normal'}];log('判断为正常链路');chain();page('Notes');break;
      case 'forget':a.guesses.splice(n,1);log('撤回假设');page('Notes');chain();break;
      case 'up':case 'down':return insert(n,n+(key==='up'?-1:1));
      case 'del':return change(a.blocks.filter((_,i)=>i!==n),'移除'+label(a.blocks[n]));
      case 'Reset':return change(clone(task.initial),'恢复原始链路');
      case 'Hint':{
        const {text}=await api('hint',{...payload(),level:a.hints+1});
        active.tips.push(text);log('请求提示 '+(++a.hints));hints();break;
      }
      case 'Pin':{
        if(!trial)throw Error('请等待测量完成。');
        if(a.evidence.length>=32)throw Error('最多保存 32 条测量记录。');
        const {frame,tool}=active;
        a.evidence.push({frame,instrument:tool,blocks:clone(a.blocks),note:'',claim:'',
          metrics:frame?trial.frames[frame-1]:trial.metrics,plot:trial.plots.find(p=>p.id===tool)});
        log('保存'+frameName(frame)+tools[tool],true);page('Evidence');
        all('[data-field="note"]').at(-1).focus();break;
      }
      case 'discard':a.evidence.splice(n,1);page('Evidence');break;
      case 'restore':{
        const e=a.evidence[n];
        active.tool=el('Tool').value=e.instrument;active.frame=+e.frame;el('Frame').value=e.frame;
        return change(clone(e.blocks),'恢复证据 '+(n+1));
      }
      case 'Plan':
        if(!trial)throw Error('请等待测量完成。');
        plans.push({name:'方案 '+(1+plans.length),blocks:clone(a.blocks),metrics:trial.metrics});
        log('保存方案 '+plans.length,true);page('Plans');break;
      case 'use':return change(clone(plans[n].blocks),'载入'+plans[n].name);
      case 'remove':plans.splice(n,1);plans.forEach((p,i)=>p.name='方案 '+(i+1));page('Plans');break;
      case 'Reveal':case 'Submit':return submit(key==='Reveal');
      case 'Collect':{
        const {feedback,repaired,baseline,reference,score,passed}=active.review;
        const {id,task,caseId,frame,tool,plans,tips}=active;
        const replay={id,task,caseId,frame,tool,plans,tips,answer:{...active.answer,student:''}};
        const row={kind:'training',title:task.title,source:'实训复盘',summary:feedback,
          metrics:{...repaired,score},details:{repaired,baseline,reference,score,passed,replay}};
        if(window.ditingCapstone?.active())await window.ditingCapstone.collect(row);
        await window.ditingLibrary.collect(row);
        box.close();return;
      }
      case 'Report':return report(active.review);
      case 'Again':return repeat(active);
      case 'Export':return exportAnswer();
      case 'replay':{
        const h=active.review.answer.history[n];
        a.blocks=clone(h.blocks);await show('Desk');status(`${minsec(+h.time)}　${h.event}　已恢复这一步的接收机。`);break;
      }
    }
    await save();
  }
  box.addEventListener('click',e=>{
    const b=e.target.closest('button');
    if(!b||b.closest('#trTeacher'))return;
    if(b.dataset.do)run(()=>act(b.dataset.do));
    else if(b.dataset.kind)run(()=>insert(b.dataset.kind,active.answer.blocks.length));
    else if(b.dataset.place)run(()=>mark(b.dataset.place));
  });
  window.CommunicationTraining={open:page=>run(()=>show(page||'Library')),
    pick:id=>run(async()=>{await show('Library');selectCase(id)}),
    replay:entry=>run(async()=>{await show('Library');await resume({...clone(entry),preview:true})})
  };

};
