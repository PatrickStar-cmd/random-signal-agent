
/* Offline class packets. Teacher keys stay in this dialog and teacher downloads. */
window.createCapstoneClass = function(core,lab,ctx) {
  'use strict';
  const box=document.createElement('dialog');
  box.id='cc66Class';
  box.setAttribute('aria-labelledby','cc66Heading');
  document.body.append(box);
  const $=key=>box.querySelector('#cc66'+key);
  const list=(selector,host=box)=>[...host.querySelectorAll(selector)];
  const esc=value=>core.esc(String(value??''));
  const api=(action,data)=>ctx.api('classroom',{action,...data});
  const button=(key,label,go=false)=>`<button id="cc66${key}" type="button" class="${go?'cc-go':''}">${label}</button>`;
  const option=(k,v)=>`<option value="${esc(k)}">${esc(v)}</option>`;
  const book=(title,left,heading,right)=>`<div class="dt-book">
    <section class="dt-leaf dt-notes"><div class="dt-title"><span class="dt-stamp">谛听</span><h3>${esc(title)}</h3></div>${left}</section>
    <section class="dt-leaf dt-record"><div class="dt-heading"><h3>${esc(heading)}</h3></div>${right}</section></div>`;
  const read=async file=>{
    if(!file)throw Error('请先选择 JSON 文件。');
    return JSON.parse(await file.text());
  };
  const filename=name=>String(name).replace(/[\\/:*?"<>|]/g,'_').slice(0,80);
  const download=(name,obj)=>core.download(filename(name)+'.json',JSON.stringify(obj,null,2),'application/json');
  const stages=ctx.steps;
  const criteria=['系统设计','积木与参数','测量与证据','故障与优化','独立复验','报告与答辩'];
  const defaults=[15,15,20,15,20,15];
  const manual=[0,3,5];
  const kinds={measure:'测量',verify:'复验',rig:'仪器',training:'实训',note:'记录'};
  const lots={normal:'正常',stress:'挑战',recovery:'恢复'};
  const tabs={Author:'编排与发放',Send:'学生提交',Grade:'教师批阅',Inspect:'批注与重交'};
  const number=x=>typeof x==='number'?Number(x.toPrecision(6)):String(x);
  const metrics=values=>Object.entries(values||{}).map(([k,v])=>`${esc(k)} ${esc(number(v))}`).join('　');
  const chain=doc=>doc.program.blocks.map(b=>core.get().definitions[b.kind]?.label||b.kind).join(' → ');
  const mission=()=>ctx.missions.find(t=>t.id===$('Mission').value);
  const binder=()=>ctx.project()?.assignment;
  const status=(message,bad=false)=>{$('State').textContent=message;$('State').classList.toggle('cc-warn',bad)};
  let initialized=false,publication,batch,busy=false,selected=0;

  function restrictions(doc){
    const task=binder();
    if(!task)return [];
    if(doc.graph)return ['综合设计任务采用单链路积木工程。'];
    const disallowed=doc.program.blocks.map(b=>b.kind).filter(k=>task.allowed.length&&k!=='sink'&&!task.allowed.includes(k));
    return [...new Set(disallowed)].map(k=>'请替换超出开放范围的积木  '+(core.get().definitions[k]?.label||k));
  }

  async function action(fn){
    if(busy)return;
    busy=true;
    $('Body').inert=true;
    status('正在核对任务与实验记录…');
    try{await fn()}
    catch(error){status(error.message,true)}
    finally{busy=false;$('Body').inert=false}
  }

  function prepare(){
    if(initialized)return;
    initialized=true;
    box.innerHTML=`<div class="cc-row cc-title"><strong id="cc66Heading">📖 综合实验课堂</strong>
      <span id="cc66State" role="status" aria-live="polite"></span>${button('Close','关闭')}</div>
      <div id="cc66Body"><nav aria-label="综合实验课堂">
        ${Object.entries(tabs).map(([k,label])=>button('Tab'+k,label)).join('')}</nav>
        ${Object.keys(tabs).map(k=>`<div id="cc66${k}" hidden></div>`).join('')}
        <input type="file" accept=".json" id="cc66TaskFile" hidden>
      </div>`;
    $('Close').onclick=()=>box.close();
    for(const key in tabs)$('Tab'+key).onclick=()=>open(key);
    $('TaskFile').onchange=e=>action(async()=>{
      const file=e.target.files[0];e.target.value='';
      const {task}=await api('check',{task:await read(file)});
      box.close();
      try{await ctx.assign(task);ctx.log('领取课堂任务  '+task.title)}
      catch(error){box.showModal();throw error}
    });
    authorPage();
    gradePage();
  }

  function open(key='Author'){
    prepare();
    if(!Object.hasOwn(tabs,key))key='Author';
    for(const k in tabs){
      $(k).hidden=key!==k;
      $('Tab'+k).setAttribute('aria-pressed',String(key===k));
    }
    if(key==='Send'||key==='Inspect')studentPage(key);
    status(binder()?binder().title:'五阶段实验手册');
    if(!box.open)box.showModal();
    $('Body').scrollTop=0;
  }

  function importTask(){
    if(!box.open)open('Send');
    $('TaskFile').click();
  }

  function authorPage(){
    const all=Object.values(core.get().definitions).filter(b=>b.kind!=='sink');
    $('Author').innerHTML=book('编排综合设计',`
      <label>综合项目<select id="cc66Mission">${ctx.missions.map(m=>option(m.id,m.id+'  '+m.title)).join('')}</select></label>
      <label>起始方案<select id="cc66Design"></select></label>
      <label>任务名称<input id="cc66Title" maxlength="80"></label>
      <label>设计目标<textarea id="cc66Goal" rows="3" maxlength="600"></textarea></label>
      <small id="cc66Objective"></small>
      <h4>阶段要求</h4>
      ${stages.map((s,i)=>`<div class="cc-phase">
        <label><input type="checkbox" id="cc66Need${i}" checked>${i+1}  ${s}　必交记录</label>
        <textarea id="cc66Step${i}" rows="2" maxlength="500" aria-label="${s}要求"></textarea></div>`).join('')}`,
      '考核条件与分发',`
      <div class="cc-grid"><label>开放提示<select id="cc66Hints">${['关闭','观察方向','原理提示','操作建议','完整讲解'].map((s,i)=>option(i,s)).join('')}</select></label>
        <label>对照方案或工况<select id="cc66Minimum">${[1,2,3,4,5,6].map(n=>option(n,n+' 组')).join('')}</select></label></div>
      <details><summary>允许拼接的积木　<output id="cc66Allowed"></output></summary>
        <div class="cc-row"><input type="search" id="cc66Filter" aria-label="筛选积木" placeholder="搜索积木或类别">
          ${button('All','全选当前')}${button('None','清空当前')}</div>
        <div id="cc66Blocks" class="cc-grid">${all.map(b=>`<label data-index="${esc([b.label,b.kind,b.category].join(' ').toLowerCase())}">
          <input type="checkbox" value="${esc(b.kind)}" checked>${esc(b.label)}</label>`).join('')}</div></details>
      <h4>六项权重　<output id="cc66Total">100</output> / 100</h4>
      <div class="cc-grid">${criteria.map((s,i)=>`<label>${s}  ${manual.includes(i)?'教师':'实测'}
        <input type="number" id="cc66Weight${i}" min="0" max="100" step="1" value="${defaults[i]}"></label>`).join('')}</div>
      <p>搭建按 Build 检查，测量按可复现的不同方案与工况计分。性能按三枚教师私有种子复验后的达标项占比计分。</p>
      ${button('Publish','生成课堂文件',true)}
      <div id="cc66Issued" hidden>
        <div id="cc66Outline"></div>
        <div class="cc-row">${button('StudentPacket','下载学生任务')}${button('TeacherPacket','下载教师验收包')}</div>
        <small>学生任务发给全班。教师验收包含私有工况种子，请单独留存。</small>
      </div>`);
    $('Mission').value='02';$('Minimum').value='2';
    const inputs=list('#cc66Blocks input');
    const weights=()=>defaults.map((_,i)=>$('Weight'+i).valueAsNumber);
    function invalidate(){
      $('Issued').hidden=true;
      $('Allowed').textContent=inputs.filter(b=>b.checked).length+' / '+inputs.length;
      $('Total').textContent=weights().reduce((x,y)=>x+y,0);
    }
    function load(){
      const m=mission();
      $('Title').value=m.title;$('Goal').value=m.goal;
      $('Objective').textContent='独立复验标准　'+m.objective;
      $('Design').innerHTML=m.designs.map(d=>option(d.id,d.label)).join('');
      m.steps.forEach((s,i)=>$('Step'+i).value=s);
      invalidate();
    }
    $('Mission').onchange=load;
    $('Author').oninput=e=>{if(e.target!==$('Filter'))invalidate()};
    load();
    $('Filter').oninput=e=>{
      const term=e.target.value.toLowerCase().trim();
      for(const input of inputs)input.parentNode.hidden=!input.parentNode.dataset.index.includes(term);
    };
    for(const key of ['All','None'])$(key).onclick=()=>{
      for(const input of inputs)if(!input.parentNode.hidden)input.checked=key==='All';
      invalidate();
    };
    $('Publish').onclick=()=>action(async()=>{
      const allowed=inputs.filter(b=>b.checked).map(b=>b.value);
      if(!allowed.length)throw Error('请选择允许使用的积木，并保留起始方案中的积木。');
      const config={title:$('Title').value,goal:$('Goal').value,mission:$('Mission').value,design:$('Design').value,
        steps:stages.map((_,i)=>$('Step'+i).value),requirements:stages.map((_,i)=>$('Need'+i).checked),
        hints:+$('Hints').value,minimum:+$('Minimum').value,allowed:allowed.length===inputs.length?[]:allowed,
        weights:weights()};
      publication=await api('publish',{config});
      $('Issued').hidden=false;
      $('Outline').innerHTML=`<h4>${esc(publication.task.title)}</h4><p>${esc(chain(publication.task.document))}</p>
        <small>任务编号 ${esc(publication.task.id)}</small>`;
      status('课堂文件已生成');$('Issued').scrollIntoView({block:'nearest'});
    });
    $('StudentPacket').onclick=()=>download(publication.task.title+' 学生任务',publication.task);
    $('TeacherPacket').onclick=()=>download(publication.task.title+' 教师验收',publication.key);
  }

  function difference(diff){
    if(!diff)return '';
    const stringify=v=>esc(JSON.stringify(v)??'空');
    const changes=[
      ...diff.parameters.map(p=>`${esc(p.path)}　${stringify(p.before)} → ${stringify(p.after)}`),
      ...diff.connections.added.map(c=>`新增接线　${esc(c.from)} → ${esc(c.to)}`),
      ...diff.connections.removed.map(c=>`移除接线　${esc(c.from)} → ${esc(c.to)}`),
      ...diff.metrics.filter(m=>m.difference).map(m=>`同工况复验　${esc(m.metric)}　${esc(number(m.before))} → ${esc(number(m.after))}`),
      ...diff.notes.map(n=>`${esc(n.stage)}　${esc(n.before)} → ${esc(n.after)}`)];
    return `<details><summary>与上一版对照　${changes.length} 处变更</summary>${changes.map(s=>`<p>${s}</p>`).join('')}</details>`;
  }

  function studentPage(key){
    const project=ctx.project(),task=binder(),host=$(key);
    if(!task){
      host.innerHTML=book('领取课堂任务',`<p>选择教师发放的学生任务文件，载入起始方案和五阶段要求。</p>
        ${button('Load'+key,'导入学生任务',true)}`,'课堂记录','<p>从实验中心继续已领取的任务，再查看该项目的提交历史和教师批注。</p>');
      $('Load'+key).onclick=importTask;
      return;
    }
    const state=project.classwork||={student:'',changes:'',history:[]};
    const last=state.history.at(-1);
    const steps=stages.map((s,i)=>`<label>${i+1}  ${s}　${task.requirements[i]?'必交':'选填'}
      <small>${esc(task.steps[i])}</small><textarea rows="2" maxlength="6000" data-note="${i}">${esc(project.notes[i])}</textarea></label>`).join('');
    if(key==='Send'){
      const doc=ctx.current(),current=ctx.stamp(doc);
      const rows=project.evidence.map((r,i)=>({...r,i})).reverse().filter(r=>kinds[r.kind]);
      let measures=0,others=0;
      const picks=rows.map(r=>{
        const checked=r.kind==='measure'? ++measures<=6:++others<=10;
        const same=r.stamp===current&&(r.scenario||'normal')===(project.scenario||'normal');
        const label=r.title.startsWith(kinds[r.kind])?r.title:kinds[r.kind]+'　'+r.title;
        return `<label><input type="checkbox" data-entry="${r.i}" ${checked?'checked':''}>
          <span>${esc(label)}<small>${same?'当前方案':'对照资料'}　${esc(lots[r.scenario])}</small></span></label>`;
      }).join('');
      host.innerHTML=book(task.title,`
        <p>${esc(task.goal)}</p><small>独立复验标准　${esc(task.objective)}</small>
        <details><summary>评分要求与开放积木</summary>
          <p>${criteria.map((name,i)=>name+' '+esc(task.weights[i])+' 分').join('　')}</p>
          <p>${task.allowed.length?task.allowed.map(k=>esc(core.get().definitions[k].label)).join('　'):'开放全部积木'}</p>
        </details>
        <label>姓名或学号<input type="text" id="cc66Name" maxlength="80" value="${esc(state.student)}" ${last?'readonly':''}></label>
        ${steps}`,`第 ${state.history.length+1} 次提交`,`
        <p>${esc(chain(doc))}</p>
        <h4>提交证据</h4>
        <p>${task.requirements[2]?'请':'建议'}选取 ${esc(task.minimum)} 组方案或工况作对照，最多 6 组核心测量与 10 份其他证据。${task.requirements[3]?'请附当前方案的复验记录。':''}</p>
        <div class="cc-picks">${picks||'<p>在画布完成测量后回到这里。</p>'}</div>
        ${last?`<label>本次修改说明<textarea id="cc66Changes" rows="3" maxlength="3000">${esc(state.changes)}</textarea></label>`:''}
        <div class="cc-row">${button('HandIn','导出学生提交',true)}${button('Return','查看批注')}</div>
        <small>提交文件包含工程、阶段记录、所选证据和上一版对照。请交给任课教师。</small>`);
      $('Name').oninput=e=>{state.student=e.target.value;ctx.changed()};
      if(last)$('Changes').oninput=e=>{state.changes=e.target.value;ctx.changed()};
      for(const field of list('[data-note]',host))field.oninput=e=>{
        project.notes[+field.dataset.note]=e.target.value;ctx.changed();ctx.refresh();
      };
      $('Return').onclick=()=>open('Inspect');
      $('HandIn').onclick=()=>action(async()=>{
        const selected=list('[data-entry]:checked',host).map(el=>project.evidence[+el.dataset.entry]);
        const remaining=selected.filter(e=>e.kind!=='measure').length;
        if(remaining>10)throw Error('请选择最多 10 份辅助证据。');
        const cond=project.scenario||'normal';
        for(const [index,kind] of [[2,'measure'],[3,'verify']]){
          if(task.requirements[index]&&!selected.some(r=>r.kind===kind&&r.stamp===current&&(r.scenario||'normal')===cond))
            throw Error('请补齐当前方案的'+kinds[kind]+'记录并勾选。');
        }
        const minimal=d=>({name:d.name,document_schema:d.document_schema,program:d.program,tools:d.tools,graph:d.graph});
        const evidence=selected.map(e=>({kind:e.kind,title:e.title,summary:e.summary,metrics:e.metrics,
          document:['measure','verify'].includes(e.kind)?minimal(e.document):undefined,
          seed:e.details?.seed,scenario:e.details?.scenario||e.scenario||'normal',caption:e.caption,image:e.image}));
        const work={task:task.id,student:state.student.trim(),document:minimal(doc),notes:project.notes,
          evidence,previous:last?.snapshot,changes:state.changes,scenario:cond};
        const result=await api('submit',{task,work});
        const file=filename(task.title+' '+work.student+' 第'+result.submission.revision+'版');
        download(file,result.submission);
        state.student=work.student;state.history.push({snapshot:result.snapshot,diff:result.diff,changes:state.changes});
        state.changes='';
        ctx.log('导出课堂提交  第 '+result.submission.revision+' 版');
        await ctx.flush();
        ctx.refresh();open('Inspect');status('已导出 '+file+'.json');
      });
    }else{
      const history=[...state.history].reverse().map(({snapshot,diff,feedback,changes})=>`<section class="cc-phase">
          <b>第 ${esc(snapshot.revision)} 版　${esc(snapshot.student)}</b>
          ${changes?`<p>${esc(changes)}</p>`:''}
          ${feedback?`<h4>${esc(feedback.decision)}　${esc(feedback.score)} / 100</h4>
            <p>${criteria.map((name,i)=>name+' '+esc(feedback.scores[i])+'/'+esc(task.weights[i])).join('　')}</p>
            ${feedback.comments.map((s,i)=>s?`<p><b>${stages[i]}</b>　${esc(s)}</p>`:'').join('')}`:'<p>等待教师批注</p>'}
          ${difference(diff)}</section>`).join('');
      host.innerHTML=book('提交历史',history||'<p>完成首次提交后，在此导入教师反馈。</p>','修改与复验',`
        <h4>${esc(task.title)}</h4>
        <div class="cc-row">${button('ReadFeedback','导入教师反馈',true)}${button('Again',last?'修改并重交':'准备提交')}</div>
        <input id="cc66FeedbackFile" type="file" accept=".json" hidden>
        <p>可按批注返回对应阶段。保留上一版积木、参数与记录，重交时自动对照。</p>
        <div class="cc-row">${stages.map((s,i)=>button('Jump'+i,(i+1)+' '+s)).join('')}</div>`);
      $('ReadFeedback').disabled=!last;
      $('ReadFeedback').onclick=()=>$('FeedbackFile').click();
      $('FeedbackFile').onchange=e=>action(async()=>{
        const file=e.target.files[0];e.target.value='';
        const feedback=await read(file);
        const prior=state.history.find(row=>row.snapshot.id===feedback.id);
        if(!prior||feedback.schema!=='diting-capstone-feedback-1'||feedback.task!==task.id||
           feedback.student!==state.student||feedback.revision!==prior.snapshot.revision||
           !Array.isArray(feedback.scores)||feedback.scores.length!==6||
           !feedback.scores.every((v,i)=>Number.isFinite(v)&&v>=0&&v<=task.weights[i])||
           feedback.score!==+feedback.scores.reduce((a,b)=>a+b,0).toFixed(2)||
           !Array.isArray(feedback.comments)||feedback.comments.length!==5||
           !feedback.comments.every(s=>typeof s==='string'))throw Error('请选择当前任务和提交版本对应的教师反馈。');
        prior.feedback=feedback;
        ctx.log('收录教师批注  第 '+feedback.revision+' 版');
        await ctx.flush();
        open('Inspect');status('教师评分与阶段批注已收录');
      });
      $('Again').onclick=()=>open('Send');
      stages.forEach((_,i)=>$('Jump'+i).onclick=()=>{
        project.step=i;ctx.log('按批注复核  '+stages[i]);ctx.refresh();box.close();
      });
    }
  }

  function gradePage(){
    $('Grade').innerHTML=`<div class="cc-row cc-strip">
      <label>教师验收包<input id="cc66Key" type="file" accept=".json"></label>
      <label>学生提交文件　每批最多 64 份<input id="cc66Work" type="file" accept=".json" multiple></label>
      ${button('GradeNow','批量复验',true)}
    </div><div class="cc-strip cc-row" id="cc66Selection" hidden>
      <label>选择学生与版本<select id="cc66Student"></select></label>
      <span id="cc66Stats"></span>${button('Csv','导出成绩 CSV')}
    </div><div id="cc66Review"></div>`;
    $('GradeNow').onclick=()=>action(async()=>{
      const key=await read($('Key').files[0]),files=[...$('Work').files];
      if(!files.length||files.length>64)throw Error('请选择 1 至 64 份学生提交文件。');
      const entries=[],ids=new Set();
      const previous=JSON.stringify(batch?.key)===JSON.stringify(key)?batch.entries:[];
      for(const file of files){
        status(`正在复验 ${entries.length+1} / ${files.length}　${file.name}`);
        try{
          const submission=await read(file);
          if(ids.has(submission.id))throw Error('同一版作业只需导入一次。');
          ids.add(submission.id);
          const {reviews:[review]}=await api('grade',{key,submissions:[submission]});
          const prior=previous.find(e=>e.review.id===review.id&&JSON.stringify(e.submission)===JSON.stringify(submission));
          entries.push({manual:['','',''],comments:stages.map(()=>''),decision:'完成',...prior,submission,review});
        }catch(error){throw Error(file.name+'  '+error.message)}
      }
      batch={key,entries};selected=0;
      $('Selection').hidden=false;
      drawReview();status('批量复验已完成，等待教师复核');
    });
    $('Student').onchange=e=>{selected=+e.target.value;drawReview()};
    $('Csv').onclick=()=>{
      const rows=[['姓名或学号','提交版次','实测达标','教师结论',...criteria,'总分',...stages.map(s=>s+'评语')]];
      for(const {review,feedback} of batch.entries)rows.push([review.student,review.revision,review.passed?'是':'否',
        feedback?.decision||'待批阅',...(feedback?.scores||review.scores),feedback?.score??'',...(feedback?.comments||stages.map(()=>''))]);
      const quote=x=>'"'+String(x??'').replace(/^\s*[=+\-@]/,"'$&").replaceAll('"','""')+'"';
      core.download(filename(batch.key.task.title)+' 成绩.csv','\ufeff'+rows.map(r=>r.map(quote).join(',')).join('\r\n'),'text/csv;charset=utf-8');
    };
  }

  function refreshBatch(){
    const {entries}=batch;
    $('Student').innerHTML=entries.map(({review:r,feedback:f},i)=>option(i,`${r.student}　第 ${r.revision} 版　${f?f.score+' 分':'待批阅'}`)).join('');
    $('Student').value=String(selected);
    $('Stats').textContent=`实测达标 ${entries.filter(e=>e.review.passed).length} / ${entries.length}　已批阅 ${entries.filter(e=>e.feedback).length} 份`;
  }

  function drawReview(){
    refreshBatch();
    const {task}=batch.key,entry=batch.entries[selected],{review:r,submission:s}=entry;
    const sum=()=>Number(r.scores.reduce((total,v,i)=>total+(v??Number(entry.manual[manual.indexOf(i)])),0).toFixed(2));
    $('Review').innerHTML=book(s.student+'　第 '+s.revision+' 版',`
      <h4>${esc(task.title)}</h4><p>${esc(task.goal)}</p><small>独立复验标准　${esc(task.objective)}</small>
      <p>${esc(chain(s.document))}</p>
      <details><summary>查看积木参数</summary>${s.document.program.blocks.map(b=>`<p>${esc(core.get().definitions[b.kind]?.label||b.kind)}　${esc(JSON.stringify(b.params))}</p>`).join('')}</details>
      ${r.changes?`<h4>学生修改说明</h4><p>${esc(r.changes)}</p>`:''}${difference(r.diff)}
      <h4>阶段记录与批注</h4>
      ${stages.map((stage,i)=>`<div class="cc-phase">
        <b>${i+1}　${stage}　${r.stages[i]?'✓':'待核对'}</b><p>${esc(task.steps[i])}</p>
        <p>${esc(s.notes[i]||'留空')}</p>
        <textarea rows="2" data-comment="${i}" maxlength="2000" aria-label="${stage}批注" placeholder="教师批注">${esc(entry.comments[i])}</textarea>
      </div>`).join('')}`,
      '独立复验与评分',`
      <h4>测量复跑　${r.distinct} 组有效方案或工况</h4>
      ${r.replay.map(m=>`<details><summary>${esc(m.title)}　${m.matches?'读数一致':'请核对读数'}</summary>
        <p>${m.current?'当前方案':'对照方案'}　${esc(lots[m.scenario])}　种子 ${esc(m.seed)}</p><p>${metrics(m.metrics)}</p></details>`).join('')}
      <details><summary>学生提交证据　${s.evidence.length} 份</summary>
        ${s.evidence.map(e=>`<div class="cc-phase"><b>${esc(e.title)}</b><p>${esc(e.summary)}</p><small>${metrics(e.metrics)}</small>
          ${/^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(e.image)?`<img src="${e.image}" alt="实验证据">`:''}
          <p>${esc(e.caption)}</p></div>`).join('')}</details>
      <h4>教师工况　${r.passed?'验收通过':'待改进'}</h4>
      ${r.checks.map(c=>`<p>${c.passed?'✓':'待改进'}　${esc(c.label)}　实测 ${esc(number(c.actual))}　目标 ${esc(c.target)}</p>`).join('')}
      <details><summary>复验汇总指标</summary><p>${metrics(r.metrics)}</p></details>
      <h4>成绩　<output id="cc66Score">${sum()}</output> / 100</h4>
      <div class="cc-grid">${criteria.map((name,i)=>`<label>${name} / ${task.weights[i]}
        ${manual.includes(i)?`<input type="number" data-manual="${manual.indexOf(i)}" min="0" max="${task.weights[i]}" step="any" value="${esc(entry.manual[manual.indexOf(i)])}" placeholder="教师评分">`:
        `<b>实测　${r.scores[i]} 分</b>`}</label>`).join('')}</div>
      <label>评阅决定<select id="cc66Decision"><option>完成</option><option>修改后重交</option></select></label>
      <div class="cc-row">${button('Finalize','保存评分并下载反馈',true)}</div>
      <small>反馈文件仅包含本次学生编号、评分与批注。学生在「批注与重交」导入。</small>`);
    const update=()=>{
      if(entry.feedback){delete entry.feedback;refreshBatch()}
      $('Score').textContent=sum();
    };
    $('Decision').value=entry.decision;
    $('Decision').onchange=e=>{entry.decision=e.target.value;update()};
    for(const field of list('[data-comment]'))field.oninput=()=>{entry.comments[+field.dataset.comment]=field.value;update()};
    for(const field of list('[data-manual]'))field.oninput=()=>{entry.manual[+field.dataset.manual]=field.value;update()};
    $('Finalize').onclick=()=>action(async()=>{
      const grades=entry.manual.map((v,i)=>v===''&&task.weights[manual[i]]?null:Number(v));
      const {feedback}=await api('feedback',{key:batch.key,submission:s,manual:grades,comments:entry.comments,decision:entry.decision});
      entry.feedback=feedback;
      refreshBatch();status(`${s.student}　${feedback.score} 分　${feedback.decision}`);
      download(`${task.title} ${s.student} 第${r.revision}版 反馈`,feedback);
    });
  }

  return {open:()=>open('Author'),submit:()=>open('Send'),inspect:()=>open('Inspect'),importTask,restrictions};
};
