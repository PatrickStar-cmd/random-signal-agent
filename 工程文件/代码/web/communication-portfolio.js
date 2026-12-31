window.createCapstonePortfolio=function(core,lab,ctx){
  'use strict';
  const {esc,button,api,task,changed,project,statusOf,log}=ctx;
  const dialog=document.createElement('dialog');
  dialog.id='cpPortfolio';dialog.className='cp-dialog';dialog.setAttribute('aria-label','项目手册');
  document.body.append(dialog);
  const pages={evidence:'测量证据',plans:'方案对照',log:'日志与答辩',report:'实验报告'};
  const $=key=>core.byId('cp'+key),when=r=>new Date(r.created).toLocaleString();
  const num=v=>typeof v==='number'?Number(v.toPrecision(6)):v;
  const name=k=>core.get().definitions[k]?.label||k;
  const fmt=v=>esc(typeof v==='object'?JSON.stringify(v):num(v));
  let page,selected,diffs=[];
  const entries=p=>page==='plans'?p.checkpoints:p.evidence;
  const row=p=>entries(p).find(r=>r.id===selected)||entries(p).at(-1);
  const memo=(key,place,val)=>`<textarea rows="3" id="cp${key}" aria-label="${place}" placeholder="${place}">${esc(val)}</textarea>`;
  const chain=doc=>doc.program.blocks.map(b=>name(b.kind)).join(' → ');
  function measures(r,base){
    const metrics=Object.entries(r.metrics).filter(([,v])=>typeof v==='number');
    const compare=base&&base.id!==r.id;
    const diff=(k,v)=>{
      const before=base.metrics[k];
      if(typeof before!=='number')return '<td colspan="2">无同名指标</td>';
      return `<td>${num(before)}</td><td>${v>before?'+':''}${num(v-before)}</td>`;
    };
    if(!metrics.length)return '';
    return `<div class="cp-table"><table><thead><tr><th>测量值</th><th>本次</th>${compare?'<th>基线</th><th>差值</th>':''}</tr></thead><tbody>`+
      metrics.map(([k,v])=>`<tr><th>${esc(k)}</th><td>${num(v)}</td>${compare?diff(k,v):''}</tr>`).join('')+'</tbody></table></div>';
  }
  function evidence(p,r){
    if(!r)return '<h3>记录第一次测量</h3><p>在任务页测量当前方案，或从联合仪器保存带游标的快照。</p>';
    const base=p.evidence.find(v=>v.id===p.baseline),d=r.details;
    return `<div class="cp-top"><b>${esc(ctx.steps[r.step])}</b>${when(r)}</div><h3>${esc(r.title)}</h3>
      <p>${esc(r.summary)}</p><p>${esc(chain(r.document))}</p>
      <div class="cp-row">${button('load','回到此方案')}${d.rig?button('replay','原始测点'):''}${d.replay?button('training','回到实训'):''}${d.ocean?button('ocean','水声复验'):''}
      ${r.kind==='measure'?button('base',base===r?'已设基线':'固定为基线'):''}${button('archive','收入知识库')}</div>
      ${r.image?`<img src="${esc(r.image)}" alt="观测图"><label>图注<input id="cpCaption" maxlength="300" value="${esc(r.caption)}"></label>`:''}
      ${memo('Observation','这次测量说明了什么',r.note)}
      ${(d.checks||[]).map(c=>`<p class="${c.passed?'cp-check':'cp-warn'}">${c.passed?'✓':'○'} ${esc(c.label)}　${fmt(c.actual)}　${fmt(c.target)}</p>`).join('')}
      ${base&&base!==r?`<small>基线  ${esc(base.title)}　${when(base)}</small>`:''}
      ${measures(r,base)}${(d.trials||[]).map(t=>`<details><summary>种子 ${esc(t.seed)}　${t.passed?'通过':'继续优化'}</summary>${measures(t)}</details>`).join('')}
      <details><summary>工况与原始记录</summary><pre>${esc(JSON.stringify(d,null,2))}</pre></details>`;
  }
  function compare(r){
    if(!r)return '<h3>保存第一份方案</h3>';
    const now=ctx.current(),a=now.program,b=r.document.program;
    diffs=[];
    const add=(k,from,to,label,index)=>{
      if(JSON.stringify(from)!==JSON.stringify(to))diffs.push({k,from,to,label,index});
    };
    for(const k of ['seed','sample_rate','sample_count','symbol_rate'])add(k,a[k],b[k],k);
    const occurrences={};
    b.blocks.forEach(block=>{
      const k=block.kind,n=occurrences[k]||0;occurrences[k]=n+1;
      const current=a.blocks.filter(v=>v.kind===k)[n];if(!current)return;
      for(const [field,value] of Object.entries(block.params))
        add(field,current.params[field],value,name(k)+' '+(n+1)+'  '+field,a.blocks.indexOf(current));
    });
    const canMerge=!now.graph&&!r.document.graph;
    return `<div class="cp-top"><b>${esc(ctx.steps[r.step])}</b>${when(r)}</div><h3>${esc(r.name)}</h3>
      <p>当前  ${esc(chain(now))}</p><p>保存  ${esc(chain(r.document))}</p>
      <div class="cp-row">${button('load','恢复此检查点')}${button('rename','重命名')}</div>
      <p>同类积木按出现顺序配对，左侧为当前值，右侧为保存值。</p>
      ${diffs.map((d,i)=>`<label class="cp-diff"><input type="checkbox" data-diff="${i}" ${canMerge?'':'disabled'}><span>${esc(d.label)}<br>${fmt(d.from)} → ${fmt(d.to)}</span></label>`).join('')||'共同参数一致'}
      ${canMerge&&diffs.length?button('merge','应用勾选参数','','cp-go'):!canMerge?'<p>多支路工程可整份恢复。</p>':''}`;
  }
  function timeline(p){
    return `${memo('Journal','写下本轮观察或下一步计划','')}${button('entry','写入日志')}
      ${(p.questions||[]).map((q,i)=>`<h4>${ctx.steps[q.step]}  ${esc(q.question)}</h4><p>${esc(q.advice)}</p>${memo('Answer'+i,'我的回答',q.answer)}`).join('')}
      <h3>操作轨迹</h3>${p.log.slice().reverse().map(l=>`<article><small>${when(l)}　${ctx.steps[l.step]}</small><p>${esc(l.text)}</p></article>`).join('')}`;
  }
  async function report(p){
    const {checks}=await api('check',{project:p});
    return `<h3>${esc(p.title)}</h3><p>${esc(p.goal)}</p><label>作者<input id="cpAuthor" maxlength="80" value="${esc(p.author)}"></label>
      ${p.notes.map((n,i)=>memo('Section'+i,ctx.steps[i],n).replace('<textarea',`<h4>${ctx.steps[i]}</h4><textarea`)).join('')}
      <h3>报告引用</h3><div class="cp-row">${p.evidence.map((r,i)=>button('reference',`[${i+1}] ${r.caption||r.title}`,r.id)).join('')}</div>
      <h3>提交检查 ${checks.filter(c=>c.passed).length} / ${checks.length}</h3>
      <div class="cp-review">${checks.map(c=>`<span class="${c.passed?'cp-check':'cp-warn'}">${c.passed?'✓':'○'} ${esc(c.label)}</span>`).join('')}</div>
      <div class="cp-row">${button('review','重新检查')}${['pdf','docx','html','md','zip'].map(k=>button('export',k==='zip'?'完整项目 ZIP':k.toUpperCase(),k,k==='zip'?'cp-go':'')).join('')}</div>`;
  }
  async function draw(){
    const p=project(),tag=ctx.stamp(ctx.current()),r=row(p);
    const list=['evidence','plans'].includes(page);
    const html=list?(page==='plans'?compare(r):evidence(p,r)):page==='log'?timeline(p):await report(p);
    dialog.innerHTML=`<header><h3>项目手册</h3><nav class="cp-row">${Object.entries(pages).map(([k,v])=>button('page',v,k,page===k?'cp-go':'')).join('')}</nav>${button('close','关闭')}</header>
      <div data-cp-error role="status"></div><div class="cp-spread ${list?'':'cp-single'}">
      ${list?`<aside>${page==='plans'?button('checkpoint','＋ 保存当前方案'):''}${entries(p).map((e,i)=>`<button type="button" data-cp="record" data-id="${esc(e.id)}" aria-pressed="${e===r}">
        <b>${i+1}  ${esc(e.name||e.title)}</b><small>${page==='plans'?ctx.steps[e.step]:statusOf(e,tag)}　${when(e)}</small></button>`).join('')}</aside>`:''}
      <section>${html}</section></div>`;
    const bind=(k,fn)=>{if($(k))$(k).oninput=e=>{fn(e.target.value);changed()}};
    bind('Author',v=>p.author=v);bind('Caption',v=>r.caption=v);bind('Observation',v=>r.note=v);
    p.notes.forEach((_,i)=>bind('Section'+i,v=>{p.notes[i]=v;if(p.step===i)$('Notes').value=v}));
    p.questions.forEach((q,i)=>bind('Answer'+i,v=>q.answer=v));
  }
  async function open(key='evidence'){
    await ctx.flush(true);page=key;selected='';await draw();if(!dialog.open)dialog.showModal();
  }
  dialog.onclose=()=>task(async()=>{await ctx.flush();ctx.refresh()});
  dialog.onclick=e=>task(async()=>{
    const b=e.target.closest('[data-cp]');if(!b)return;
    const k=b.dataset.id,p=project(),r=row(p);
    switch(b.dataset.cp){
      case 'close':return dialog.close();
      case 'page':page=k;selected='';break;
      case 'record':selected=k;break;
      case 'reference':page='evidence';selected=k;break;
      case 'entry':if($('Journal').value.trim())log($('Journal').value);break;
      case 'base':p.baseline=r.id;log('固定基线  '+r.title);break;
      case 'checkpoint':ctx.checkpoint('方案 '+(p.checkpoints.length+1));selected='';break;
      case 'rename':{const name=prompt('检查点名称',r.name);if(name?.trim()){r.name=name.trim();changed()}break}
      case 'merge':{
        const doc=ctx.current(),patch=[...dialog.querySelectorAll('[data-diff]:checked')];
        if(!patch.length)throw Error('请勾选要应用的参数。');
        for(const check of patch){
          const d=diffs[check.dataset.diff];
          (d.index===undefined?doc.program:doc.program.blocks[d.index].params)[d.k]=d.to;
        }
        await lab.request('workbench-build',{document:doc});
        ctx.checkpoint('合并参数前');await ctx.restore(doc);log('应用 '+patch.length+' 个参数');dialog.close();return ctx.reveal();
      }
      case 'load':
        ctx.checkpoint('回溯前');await ctx.restore(r.document);
        p.step=r.step;p.scenario=r.scenario;if(r.design)p.design=r.design;
        log('回溯  '+(r.name||r.title));dialog.close();return ctx.reveal();
      case 'replay':return ctx.rigLab().open(r.details.rig,{evidence:r});
      case 'ocean':return window.ditingOcean.open(r.details.ocean.config);
      case 'training':dialog.close();return window.CommunicationTraining.replay(r.details.replay);
      case 'archive':dialog.close();if($('Phone').open)$('Phone').close();
        return window.ditingLibrary.collect({...r,id:undefined,kind:'journal',summary:[r.summary,r.note,r.caption].filter(Boolean).join('\n'),source:p.title});
      case 'review':await ctx.flush(true);break;
      case 'export':{
        await ctx.flush(true);const blob=await api('export',{project:p,format:k});
        return core.download(p.title+'.'+k,blob,blob.type);
      }
    }
    await draw();
  });
  return {open};
};
