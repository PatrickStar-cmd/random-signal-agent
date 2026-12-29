/* Lab notebook and progress for paired trials and constrained searches. */
window.createCommunicationStudy=function(core,ctx,ui) {
  'use strict';
  const {el,active,esc,fmt,state,task,preview,switchPage,identity,guard}=ui;
  const modes={compare:'调制与理论对照',single:'单因素实验',factorial:'多因素实验',ablation:'消融实验',monte_carlo:'蒙特卡洛实验'};
  const methods={bayes:'贝叶斯优化',genetic:'遗传算法',pso:'粒子群优化',pareto:'多目标 Pareto'};
  const goals={ber:'误码率 BER',ser:'误符号率 SER',fer:'误帧率 FER',evm_percent:'EVM / %',throughput:'有效吞吐率 / bit/s',
    latency_ms:'帧时长 / ms',resources:'数组字节数',rmse:'均方根误差'};
  const select=(dict,key)=>Object.entries(dict).map(([k,v])=>'<option value="'+esc(k)+'"'+(k===key?' selected':'')+'>'+esc(v)+'</option>').join('');
  const number=(k,label,n,min,max,step=1)=>`<label>${label}<input id="ca${k}" type="number" min="${min}" max="${max}" step="${step}" value="${n??''}"></label>`;
  const colors=['#1263c6','#7752c8','#078477','#c87513'];
  const pages=new Map();
  let plan,source,token,kind,settings,result,metric,initial,historyId,favorites,imported,detached;
  function reset(){
    pages.clear();plan=result=null;el('Research').replaceChildren();
    if(kind&&!el('Research').hidden){
      el('Research').innerHTML='<button id="caRefreshStudy">按当前画布重新规划</button>';
      el('RefreshStudy').onclick=()=>task(()=>activate(kind,'',true));
    }
  }
  function savePage(){
    if(plan)pages.set(kind,{plan,source,token,settings,result,metric,initial,historyId,favorites,imported,detached,
      nodes:[...el('Research').childNodes]});
  }
  function notebook(){
    el('Research').innerHTML=`<div class="ca-archive">
      <label>${kind==='Optimize'?'优化':'实验'}记录<select id="caHistory"></select></label>
      <div class="ca-row"><button id="caPairOpen">配对统计</button><button id="caAdaptiveOpen">自适应实验</button><button id="caResearchOpen">智能研究</button></div>
      <div class="ca-row"><button id="caRestoreStudy">打开记录</button><button id="caNewStudy">从画布新建</button>
      <button id="caImportStudy">导入 JSON</button><input type="file" id="caStudyFile" accept=".json,application/json" hidden></div>
      </div><div id="caEditor"></div>`;
    el('ResearchOpen').onclick=()=>window.CommunicationResearch.open();
    el('PairOpen').onclick=()=>window.openCommunicationAnalysis('paired',{a:active()});
    el('AdaptiveOpen').onclick=()=>window.openCommunicationAnalysis('adaptive',{a:active(),limit_ber:plan?.settings.limit_ber});
    el('RestoreStudy').onclick=()=>task(async()=>{
      const id=el('History').value;
      if(!id)throw Error('先选择一条实验记录。');
      await restore(await ctx.request('study-history',{id}));
    });
    el('NewStudy').onclick=()=>task(()=>activate(kind,'',true));
    el('ImportStudy').onclick=()=>el('StudyFile').click();
    el('StudyFile').onchange=e=>task(async()=>{
      const file=e.target.files[0];e.target.value='';
      if(file)await restore(await ctx.request('study-import',{bundle:JSON.parse(await file.text())}));
    });
  }
  async function history(){
    el('Research').querySelectorAll('button:not(#caStop),input,select').forEach(control=>control.disabled=true);
    const {items}=await ctx.request('study-history');
    const entries=items.filter(item=>(item.mode==='optimize')===(kind==='Optimize'));
    el('History').innerHTML=entries.map(item=>{
      const time=new Date(item.time*1000).toLocaleString('zh-CN',{hour12:false});
      const status=item.complete?'已完成':`可续跑 ${item.completed}/${item.total??'…'}`;
      return `<option value="${item.id}" ${historyId===item.id?'selected':''}>${item.favorites.length?'★ ':''}${esc(item.title)}  ${status}  ${time}  ${esc(item.name)}</option>`;
    }).join('')||'<option value="">运行后自动保存</option>';
    el('RestoreStudy').hidden=!entries.length;
  }
  async function restore(record){
    const restored=await ctx.request('study-plan',{document:record.source,settings:record.settings});
    const page=restored.settings.mode==='optimize'?'Optimize':'Study';
    if(page!==kind)savePage();
    kind=page;switchPage(kind);token=identity();initial=active();detached=true;
    source=record.source;plan=restored;settings=plan.settings;historyId=record.id;
    favorites=record.favorites;imported=record.imported;result=record.result;
    metric=settings.secondary?'pareto':settings.objective;
    notebook();await history();fields();el('PlanOptions').open=false;
    renderResult();
    state('已打开记录  '+(result.complete?'可查看每组测量与种子':'可从上次进度继续'));
  }
  function legend(spec){
    return Object.entries(spec?.choice_labels||{}).map(([k,v])=>esc(k)+' '+esc(v)).join('，');
  }
  function fields(){
    const cfg=plan.settings,opt=cfg.mode==='optimize';
    const codes={bpsk:'BPSK',qpsk:'QPSK',qam16:'16QAM'};
    const axes=plan.axes.map((axis,i)=>{
      const opts=Object.fromEntries(plan.parameters.map(p=>[p.path,p.label]));
      const spec=plan.parameters.find(p=>p.path===axis.path).spec;
      return `<div class="ca-axis"><label>参数 ${i+1}<select id="caAxis${i}">${select(opts,axis.path)}</select></label>
        <small id="caLegend${i}">${legend(spec)}</small>
        <label>候选值  以逗号分隔<input id="caValues${i}" value="${esc(axis.values.join(', '))}" maxlength="360"></label></div>`;
    }).join('');
    el('Editor').innerHTML=`
      <h3>${esc(plan.title)}</h3><p id="caPlanText">${esc(plan.summary)}</p>
      ${detached?'<div class="ca-row"><span>工程快照  '+esc(source.name||'通信实验')+'</span><button id="caPreviewSource">预览原工程</button></div>':''}
      <details id="caPlanOptions" open><summary>实验设置</summary>
        <div class="ca-grid">
          <label>${opt?'优化算法':'实验方式'}<select id="caMode">${select(opt?methods:modes,opt?cfg.method:cfg.mode)}</select></label>
          ${number('Trials','重复次数',cfg.trials,1,100)}
          <label>目标指标<select id="caGoal">${select(goals,cfg.objective)}</select></label>
          ${opt && cfg.method==='pareto'?'<label>第二目标<select id="caSecond">'+select(goals,cfg.secondary)+'</select></label>':''}
          ${number('Limit','BER 上限  可选',cfg.limit_ber,0,1,'any')}
          ${opt?number('Budget','搜索预算',cfg.budget,1,64)+number('Patience','早停轮数  0 关闭',cfg.patience,0,64):''}
        </div>
        ${cfg.mode==='compare'?'<div class="ca-row">'+Object.entries(codes).map(([k,v])=>'<label class="ca-check"><input data-scheme="'+k+'" type="checkbox" '+(cfg.schemes.includes(k)?'checked':'')+'>'+v+'</label>').join('')+'</div>':''}
        ${axes}
      </details>
      <div class="ca-row"><button id="caCheckPlan">更新计划</button><button class="ca-primary" id="caStart">${opt?'开始优化':'运行实验'}</button>
        <button id="caResumeStudy" hidden>继续运行</button>
        <button id="caStop" hidden>停止</button></div>
      <progress id="caProgress" value="0" max="${plan.estimated_runs}" hidden></progress>
      <div id="caStudyResults"></div>`;
    el('Mode').onchange=()=>task(async()=>{
      try{await configure(opt?{...readSettings(),method:el('Mode').value}:{mode:el('Mode').value});}
      catch(e){el('Mode').value=opt?cfg.method:cfg.mode;throw e;}
    });
    if(el('Second'))el('Goal').onchange=()=>{
      if(el('Second').value===el('Goal').value)el('Second').value=el('Goal').value==='ber'?'throughput':'ber';
    };
    plan.axes.forEach((a,i)=>{
      el('Axis'+i).onchange=()=>{
        const p=plan.parameters.find(p=>p.path===el('Axis'+i).value);
        el('Values'+i).value=p.values.join(', ');
        el('Legend'+i).innerHTML=legend(p.spec);
      };
    });
    el('CheckPlan').onclick=()=>task(()=>configure(readSettings()));
    el('Start').onclick=()=>task(execute);
    el('ResumeStudy').onclick=()=>task(()=>execute({resume:true}));
    if(el('PreviewSource'))el('PreviewSource').onclick=()=>task(async()=>{
      const built=await ctx.request('workbench-build',{document:source});guard(token);
      preview({document:built.document,changes:['恢复实验前的工程快照'],new_project:true});
    });
    el('Stop').onclick=async()=>{
      try{await ctx.cancelStudy();state('正在停止任务…');}catch(e){state(e.message,true);}
    };
  }
  function readSettings(){
    const cfg=plan.settings;
    for(const input of el('PlanOptions').querySelectorAll('input'))if(!input.reportValidity())throw Error('请检查实验参数。');
    const axes=plan.axes.map((a,i)=>{
      const path=el('Axis'+i).value;
      const p=plan.parameters.find(p=>p.path===path);
      const values=el('Values'+i).value.trim().split(/[,，\s]+/).filter(Boolean).map(x=>{
        if(p.type==='boolean' && ['true','false','1','0'].includes(x))return x==='true'||x==='1';
        const v=Number(x);
        if(!Number.isFinite(v))throw Error('请填写数值或选择项编号。');
        return v;
      });
      if(!values.length)throw Error('请填写候选值。');
      return {path,values};
    });
    const options={...cfg,axes,objective:el('Goal').value,limit_ber:el('Limit').value===''?null:Number(el('Limit').value),trials:Number(el('Trials').value)};
    if(cfg.mode==='optimize')Object.assign(options,{method:el('Mode').value,budget:Number(el('Budget').value),patience:Number(el('Patience').value)});
    if(el('Second'))options.secondary=el('Second').value;
    if(cfg.mode==='compare')options.schemes=[...el('Research').querySelectorAll('[data-scheme]:checked')].map(b=>b.dataset.scheme);
    return options;
  }
  function scorecard(row){
    const m=row.metrics;
    return '<article class="ca-card"><h4>'+esc(row.label)+'</h4><p>'+esc(Object.values(row.params).join(' / '))+
      '  '+(row.feasible?'符合约束':'超出约束')+(row.pareto?'  Pareto':'')+'</p>'+
      '<dl class="ca-metrics">'+Object.entries(goals).filter(([k])=>Number.isFinite(m[k])).map(([k,v])=>'<div><dt>'+esc(v)+'</dt><dd>'+fmt(m[k])+'</dd></div>').join('')+
      '</dl><small>种子 '+esc(row.seeds.join(', '))+'</small><p>'+
      (m.bit_count?'比特 '+m.bit_count+'  差错 '+m.bit_errors:'')+(m.ber_interval?'  BER 95% 区间 '+m.ber_interval.map(fmt).join(' 至 '):'')+
      '</p></article>';
  }
  function paretoChart(rows,cfg){
    const points=rows.map(row=>({row,x:row.metrics[cfg.objective],y:row.metrics[cfg.secondary]}));
    const axis=key=>{
      const values=points.map(p=>p[key]),low=Math.min(...values),high=Math.max(...values);
      return {low,span:high-low,scale:v=>high===low ? .5 : (v-low)/(high-low)};
    };
    const a=axis('x'),b=axis('y');
    const x=v=>76+304*a.scale(v),y=v=>167-136*b.scale(v);
    const label=key=>esc(goals[key])+(key==='throughput'?' ↑':' ↓');
    let svg=`<svg class="ca-plot ca-pareto" viewBox="0 0 420 212" aria-label="Pareto 双目标散点图">
      <text x="74" y="15">${label(cfg.secondary)}</text>
      <text x="228" y="205" text-anchor="middle">${label(cfg.objective)}</text>`;
    for(let i=0;i<=4;i++){
      const u=a.low+a.span*i/4,v=b.low+b.span*i/4;
      if(a.span||i===2)svg+=`<path d="M${x(u)} 31V167"/><text x="${x(u)}" y="185" text-anchor="middle">${Number(u.toPrecision(3))}</text>`;
      if(b.span||i===2)svg+=`<path d="M76 ${y(v)}H380"/><text x="68" y="${y(v)+4}" text-anchor="end">${Number(v.toPrecision(3))}</text>`;
    }
    const front=points.filter(p=>p.row.pareto).sort((a,b)=>a.x-b.x);
    if(front.length>1)svg+='<polyline fill="none" points="'+front.map(p=>x(p.x)+','+y(p.y)).join(' ')+'"/>';
    for(const p of [...points.filter(p=>!p.row.pareto),...front]){
      const r=p.row,name=esc((r.index+1)+'  '+r.label+'  '+fmt(p.x)+' / '+fmt(p.y));
      svg+=`<circle cx="${x(p.x)}" cy="${y(p.y)}" r="${r.pareto?5.8:4.3}" class="${r.pareto?'front':r.feasible?'feasible':'outside'}"
        role="button" aria-label="${name}" tabindex="0" data-choice="${r.index}"><title>${name}</title></circle>`;
    }
    return svg+'</svg><div class="ca-key ca-scatter-key"><span>前沿</span><span>可行</span><span>超出约束</span></div>';
  }
  function chart(rows,cfg,key){
    if(key==='pareto')return paretoChart(rows,cfg);
    const compare=cfg.mode==='compare', search=cfg.mode==='optimize', multi=cfg.mode==='factorial';
    const groups=new Map();
    for(const row of rows){
      const label=compare?row.label:multi?String(row.params[cfg.axes[1].path]):search?'搜索轨迹':'实验观测';
      if(!groups.has(label))groups.set(label,[]);
      const value=key==='score'?row.score:row.metrics[key];
      const x=search||cfg.mode==='monte_carlo'?row.index+1:Number(row.x);
      if(Number.isFinite(value)&&Number.isFinite(x))groups.get(label).push({x,y:value,theory:row.metrics.theory_ber});
    }
    const points=[...groups.values()].flat();
    if(!points.length)return '<p>请选择本次实验采集的指标。</p>';
    const theory=compare&&key==='ber';
    const min=Math.min(0,...points.map(p=>p.y));
    const max=Math.max(...points.flatMap(p=>[p.y,theory?p.theory||0:0]))||(min<0?0:1);
    const low=Math.min(...points.map(p=>p.x)),high=Math.max(...points.map(p=>p.x));
    const x=v=>high===low?226:60+(v-low)/(high-low)*330;
    const y=v=>166-145*(v-min)/(max-min);
    let svg='<svg class="ca-plot" viewBox="0 0 420 204" role="img" aria-label="'+esc(goals[key]||'评分')+'">';
    for(let n=0;n<=4;n++){
      const level=min+n*(max-min)/4;
      svg+='<path d="M60 '+y(level)+' H392" stroke="#c2dced"/><text x="54" y="'+(y(level)+4)+'" text-anchor="end">'+Number(level.toPrecision(3))+'</text>';
    }
    const ticks=[...new Set(points.map(p=>p.x))].sort((a,b)=>a-b);
    ticks.forEach((t,i)=>{if(i%Math.ceil(ticks.length/6)===0)svg+='<text x="'+x(t)+'" y="186" text-anchor="middle">'+Number(t.toPrecision(4))+'</text>';});
    const keys=[];
    [...groups].forEach(([label,series],index)=>{
      const color=colors[index%colors.length];
      keys.push('<b style="color:'+color+'">━ '+esc(label)+'</b>');
      const draw=(values,k,extra)=>'<polyline fill="none" stroke="'+color+'" stroke-width="2.5" '+extra+' points="'+values.map(p=>x(p.x)+','+y(p[k])).join(' ')+'"/>';
      if(theory)svg+=draw(series.filter(p=>Number.isFinite(p.theory)),'theory','stroke-dasharray="5 4"');
      svg+=draw(series,'y','');
      for(const p of series)svg+='<circle cx="'+x(p.x)+'" cy="'+y(p.y)+'" r="3.7" fill="'+color+'" stroke="white"><title>'+esc(label)+'  '+p.x+'  '+fmt(p.y)+'</title></circle>';
    });
    return svg+'</svg><div class="ca-key">'+keys.join('  ')+(theory?'  虚线为理论参考':'')+'</div><small>横轴  '+
      esc(search?'候选序号':cfg.axes[0]?.label||'记录序号')+'</small>';
  }
  function progress(value){
    if(!settings || !el('Progress') || !value.total)return;
    const bar=el('Progress');
    bar.hidden=false;bar.max=value.total;bar.value=value.completed;
    state((value.phase||'实验进度')+'  '+value.completed+' / '+value.total);
    if(value.rows?.length)el('StudyResults').innerHTML=chart(value.rows,settings,metric);
  }
  function renderResult(){
    el('ResumeStudy').hidden=result.complete;
    const bar=el('Progress');
    bar.hidden=false;bar.value=result.completed||0;bar.max=result.total||plan.estimated_runs;
    if(!result.rows?.length){
      el('StudyResults').innerHTML='<p>已保留 '+(result.completed||0)+' 次测量，继续运行将从下一次测量开始。</p>'+
        (result.samples?'<button id="caSaveStudy">导出 JSON</button>':'');
      if(el('SaveStudy'))el('SaveStudy').onclick=exportRecord;
      return;
    }
    const rows=result.rows,cfg=result.settings,opt=cfg.mode==='optimize';
    const opts={...goals,score:'综合评分'};
    if(cfg.secondary)opts.pareto='Pareto 双目标散点';
    for(const k of Object.keys(goals))if(!rows.some(r=>Number.isFinite(r.metrics[k])))delete opts[k];
    const selected=result.verification?.index??result.selection??result.best?.index??0;
    const adopt=result.document&&(!opt||result.verified&&!imported)?'<button id="caAdopt" class="ca-primary">预览候选工程</button>':'';
    el('StudyResults').innerHTML=`
      <h4>${esc(result.title)}  ${rows.length} 组</h4><p>${esc(result.summary||'已保存当前进度。')}</p>
      <label>观察指标<select id="caMetric">${select(opts,metric)}</select></label>
      <div id="caPlot"></div>
      ${opt?`<div class="ca-grid">
        <label>候选 A<select id="caCandidate"></select></label>
        <label>对照 B<select id="caReference"></select></label>
      </div><div id="caFavorites" class="ca-row"></div>
      <div id="caComparison"></div><button id="caPairChoices">以 A 和 B 做配对统计</button>
      ${result.complete?'<div class="ca-row"><button id="caFavorite"></button><button id="caVerify">独立复验 A</button>'+adopt+'</div>':''}`:''}
      <div class="ca-table"><table><thead><tr><th>设计</th><th>指标</th><th>评分</th><th>详情</th></tr></thead><tbody id="caRows"></tbody></table></div>
      <div id="caDetail"></div>
      ${result.verification?'<h4>独立复验  第 '+(result.verification.index+1)+' 组  '+(result.verified?'通过':'继续调参')+'</h4>'+scorecard(result.verification):''}
      ${opt&&imported?'<p>已恢复原始测量。独立复验后可预览候选工程。</p>':''}
      <details><summary>指标口径与评分</summary><p>${esc(result.measurement||'')}</p><p>${esc(result.scoring||'')}</p></details>
      <div class="ca-row">
      ${opt?'':adopt}
      <button id="caPinStudy">📌 记入手册</button><button id="caSaveStudy">导出 JSON</button><button id="caStudyCSV">导出 CSV</button></div>`;
    function compare(){
      const a=rows[Number(el('Candidate').value)],b=rows[Number(el('Reference').value)];
      const metrics=Object.keys(goals).filter(k=>Number.isFinite(a.metrics[k])&&Number.isFinite(b.metrics[k]));
      const cells=(key,x,y)=>`<tr><td>${esc(key)}</td><td>${fmt(x)}</td><td>${fmt(y)}</td><td>${x>y?'+':''}${fmt(x-y)}</td></tr>`;
      el('Comparison').innerHTML=`<div class="ca-table"><table><thead><tr><th>指标</th><th>A  ${a.index+1}</th><th>B  ${b.index+1}</th><th>A − B</th></tr></thead>
        <tbody>${cells('评分',a.score,b.score)}${metrics.map(k=>cells(goals[k],a.metrics[k],b.metrics[k])).join('')}</tbody></table></div>`;
      if(el('Favorite'))el('Favorite').textContent=favorites.includes(a.index)?'★ 取消收藏 A':'☆ 收藏 A';
      if(el('Adopt'))el('Adopt').hidden=a.index!==result.verification.index;
      for(const point of el('Plot').querySelectorAll('[data-choice]')){
        point.classList.toggle('chosen',Number(point.dataset.choice)===a.index);
        point.classList.toggle('reference',Number(point.dataset.choice)===b.index);
      }
      for(const b of el('Rows').querySelectorAll('[data-trial]'))b.setAttribute('aria-pressed',String(Number(b.dataset.trial)===a.index));
      el('Detail').innerHTML=scorecard(a);
    }
    let inspected=0;
    function choose(index){
      inspected=Number(index);
      if(opt){el('Candidate').value=String(index);compare();}
      else el('Detail').innerHTML=scorecard(rows[index]);
    }
    function choices(a,b){
      const labels=Object.fromEntries(rows.map(r=>[r.index,(favorites.includes(r.index)?'★ ':'')+(r.index+1)+'  '+r.label+
        (r.index===result.best?.index?'  推荐':'')]));
      el('Candidate').innerHTML=select(labels,String(a));el('Reference').innerHTML=select(labels,String(b));
      el('Favorites').innerHTML=favorites.map(i=>`<button data-favorite="${i}">★ ${i+1}  ${esc(rows[i].label)}</button>`).join('');
    }
    if(opt){
      const best=result.best?.index??0;
      choices(selected,best!==selected?best:rows.find(r=>r.index!==selected)?.index??selected);
      el('Candidate').onchange=el('Reference').onchange=compare;
      el('PairChoices').onclick=()=>task(async()=>{
        const [a,b]=await Promise.all(['Candidate','Reference'].map(async field=>{
          const row=rows[Number(el(field).value)];
          const {document}=await ctx.request('lab-analysis',{mode:'candidate',a:plan.document,params:row.params});
          return {...document,name:'第 '+(row.index+1)+' 组  '+row.label};
        }));
        await window.openCommunicationAnalysis('paired',{a,b,metric:cfg.objective,limit_ber:cfg.limit_ber});
      });
      el('Favorites').onclick=e=>{if(e.target.dataset.favorite!=null)choose(e.target.dataset.favorite);};
      if(el('Favorite'))el('Favorite').onclick=()=>task(async()=>{
        const i=Number(el('Candidate').value);
        const next=favorites.includes(i)?favorites.filter(n=>n!==i):[...favorites,i];
        ({favorites}=await ctx.request('study-favorites',{id:historyId,favorites:next}));
        choices(i,el('Reference').value);compare();await history();state('已保存收藏  '+favorites.length+' 组');
      });
      if(el('Verify'))el('Verify').onclick=()=>task(()=>execute({candidate:Number(el('Candidate').value)}));
      el('Plot').onclick=e=>{if(e.target.dataset.choice!=null)choose(e.target.dataset.choice);};
      el('Plot').onkeydown=e=>{
        if(e.target.dataset.choice!=null&&['Enter',' '].includes(e.key)){e.preventDefault();choose(e.target.dataset.choice);}
      };
    }
    function refresh(){
      metric=el('Metric').value;
      el('Plot').innerHTML=chart(rows,cfg,metric);
      el('Rows').innerHTML=rows.map((row,i)=>'<tr><td>'+(i+1)+'  '+esc(row.label)+'<small>'+esc(Object.values(row.params).join(' / '))+
        (row.pareto?'  Pareto':'')+'</small></td><td>'+(metric==='pareto'?fmt(row.metrics[cfg.objective])+' / '+fmt(row.metrics[cfg.secondary]):fmt(metric==='score'?row.score:row.metrics[metric]))+
        '</td><td>'+fmt(row.score)+'</td><td><button data-trial="'+i+'">查看</button></td></tr>').join('');
      if(opt)compare();
    }
    el('Rows').onclick=e=>{if(e.target.dataset.trial!=null)choose(e.target.dataset.trial);};
    el('Metric').onchange=refresh;refresh();
    el('PinStudy').onclick=()=>task(async()=>{
      const chosen=el('Candidate')?Number(el('Candidate').value):inspected;
      const reference=el('Reference')?Number(el('Reference').value):null;
      const metrics={...rows[chosen].metrics};
      if(opt&&result.verification){
        for(const [key,v] of Object.entries(result.verification.metrics))metrics['独立复验 '+key]=v;
      }
      const details={id:historyId,metric,chosen,reference,
        snapshot:{id:historyId,source,result,favorites,settings:result.settings,imported}};
      const summary=(result.summary||result.completed+' 次测量')+(opt?'  A '+rows[chosen].label+'  B '+rows[reference].label:'');
      await window.communicationNotebook.add({kind:'study',title:result.title,summary,
        document:plan.document,details,metrics:Object.fromEntries(Object.entries(metrics).filter(([,v])=>Number.isFinite(v))),
        image:await plotImage()});
      state('实验记录与曲线已记入手册。');
    });
    if(el('Adopt'))el('Adopt').onclick=()=>task(()=>{
      guard(token);
      if(opt&&Number(el('Candidate').value)!==result.verification.index)throw Error('请先独立复验当前候选方案。');
      preview({document:result.document,changes:[result.summary],new_project:detached||cfg.mode==='compare'||initial.program.blocks.length===1});
    });
    el('SaveStudy').onclick=exportRecord;
    el('StudyCSV').onclick=()=>{
      const csv=v=>'"'+String(v??'').replaceAll('"','""')+'"';
      const data=[['方案','参数','评分','符合约束','Pareto','种子','理论 BER',...Object.values(goals),'收藏','阶段'],
        ...[...rows,...(result.verification?[result.verification]:[])].map(r=>[r.label,JSON.stringify(r.params),r.score,r.feasible,r.pareto,r.seeds.join(' '),r.metrics.theory_ber,
          ...Object.keys(goals).map(k=>r.metrics[k]),favorites.includes(r.index),r===result.verification?'独立复验':'实验测量'])];
      core.download('实验指标.csv','\uFEFF'+data.map(row=>row.map(csv).join(',')).join('\r\n'),'text/csv');
    };
  }
  async function plotImage(){
    const plot=el('Plot').querySelector('svg');
    if(!plot)return;
    const svg=plot.cloneNode(true);
    svg.setAttribute('xmlns','http://www.w3.org/2000/svg');
    svg.setAttribute('width','840');svg.setAttribute('height','424');
    svg.querySelectorAll('text').forEach(t=>{t.setAttribute('font-size','10');t.setAttribute('fill','#164968');});
    svg.querySelectorAll('path').forEach(t=>{t.setAttribute('stroke','#c6dce2');t.setAttribute('fill','none');});
    for(const point of svg.querySelectorAll('circle[data-choice]')){
      point.setAttribute('fill',point.matches('.front')?'#078477':point.matches('.feasible')?'#1263c6':'#9daeb5');
      point.setAttribute('stroke',point.matches('.chosen')?'#8a2546':point.matches('.reference')?'#7752c8':'#fff');
      point.setAttribute('stroke-width','2');
    }
    svg.querySelector('polyline:not([stroke])')?.setAttribute('stroke','#078477');
    const img=new Image();
    img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg.outerHTML);
    await img.decode();
    const c=document.createElement('canvas');c.width=840;c.height=424;
    const g=c.getContext('2d');g.fillStyle='#fffdf3';g.fillRect(0,0,c.width,c.height);g.drawImage(img,0,0);
    return c.toDataURL('image/png');
  }
  window.restoreCommunicationStudy=async details=>{
    if(core.byId('caPanel').hidden)core.byId('cmAssistant').click();
    await task(async()=>{
      const {items}=await ctx.request('study-history');
      const item=items.find(r=>r.id===details.id);
      if(item){
        await restore({...details.snapshot,favorites:item.favorites});
      }else{
        await restore(await ctx.request('study-import',{bundle:details.snapshot}));
      }
      if(el('Candidate')){
        el('Candidate').value=String(details.chosen);
        el('Reference').value=String(details.reference);
      }
      el('Metric').value=details.metric;
      el('Metric').onchange();
      if(!el('Candidate'))el('Rows').querySelectorAll('[data-trial]')[details.chosen]?.click();
      el('Plot').scrollIntoView({block:'nearest'});
    });
  };
  function exportRecord(){
    core.download('实验设计与结果.json',JSON.stringify({source,result,favorites},null,2),'application/json');
  }
  async function execute({resume=false,candidate=null}={}){
    guard(token);
    if(!resume&&candidate===null){
      await configure(readSettings());
      settings=plan.settings;metric=settings.secondary?'pareto':settings.objective;
    }else{
      settings=plan.settings;
      fields();
    }
    el('PlanOptions').open=false;
    const stop=el('Stop');
    core.setBusy(true);
    try {
      state('正在构建实验…');
      let job;
      if(resume){
        job=await ctx.request('job-status',{id:historyId});
        if(['cancelled','failed','interrupted'].includes(job.status))
          job=await ctx.request('job-control',{id:historyId,control:'resume'});
      }else{
        let payload;
        if(candidate!==null)payload={verify_id:historyId,candidate};
        else{
          const doc=plan.document,built=await ctx.request('workbench-build',{document:doc});
          payload={source,document:doc,token:built.token,settings};
        }
        job=await ctx.request('job-start',{kind:'workbench-study',payload});
      }
      historyId=job.id;stop.hidden=false;
      result=await ctx.watchJob(job);
      if(!resume)imported=false;
      renderResult();
      state(result.complete?({early_stop:'达到早停条件',budget:'达到搜索预算',complete:'实验已完成'})[result.stop_reason]:'进度已保存，可继续运行');
    } finally {stop.hidden=true;core.setBusy(false);await history();}
  }
  async function configure(options,text=''){
    guard(token);
    const proposal=await ctx.request('study-plan',{document:source,text,settings:options});
    guard(token);
    plan=proposal;settings=result=historyId=null;favorites=[];imported=false;
    fields();
    if(!detached&&plan.settings.mode!=='compare'&&initial.program.blocks.length===1)
      el('PlanText').prepend('使用 Hamming 与 QPSK 数字通信示例。');
    state('计划已就绪  最多 '+plan.estimated_runs+' 次运行');
  }
  async function activate(page,text='',fresh=false){
    switchPage(page);
    savePage();
    const cached=pages.get(page);
    kind=page;
    if(!fresh&&!text&&cached&&cached.token===identity()&&JSON.stringify(active())===JSON.stringify(cached.initial)){
      ({plan,source,token,settings,result,metric,initial,historyId,favorites,imported,detached}=cached);
      el('Research').replaceChildren(...cached.nodes);
      await history();return;
    }
    plan=result=historyId=null;token=identity();initial=active();source=initial;detached=false;
    notebook();await history();
    if(source.program.blocks.length===1)
      source={document_schema:2,name:'数字通信示例',program:core.clone(core.get().catalog.presets.digital.program)};
    const options=page==='Optimize'?{mode:'optimize'}:text?{}:{mode:'compare'};
    await configure(options,text);
  }
  return {activate,progress,reset};
};
