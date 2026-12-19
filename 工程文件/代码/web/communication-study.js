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
  let plan,source,token,kind,settings,result,metric,initial;
  function reset(){plan=null;result=null;el('Research').replaceChildren();}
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
    el('Research').innerHTML=`
      <h3>${esc(plan.title)}</h3><p id="caPlanText">${esc(plan.summary)}</p>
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
  function chart(rows,cfg,key){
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
    state('实验进度  '+value.completed+' / '+value.total);
    if(value.rows?.length)el('StudyResults').innerHTML=chart(value.rows,settings,metric);
  }
  function renderResult(){
    const rows=result.rows, cfg=result.settings;
    const opts={...goals,score:'综合评分'};
    for(const k of Object.keys(goals))if(!rows.some(r=>Number.isFinite(r.metrics[k])))delete opts[k];
    el('StudyResults').innerHTML=`
      <h4>${esc(result.title)}  ${rows.length} 组</h4><p>${esc(result.summary)}</p>
      <label>观察指标<select id="caMetric">${select(opts,metric)}</select></label>
      <div id="caPlot"></div>
      <div class="ca-table"><table><thead><tr><th>设计</th><th>指标</th><th>评分</th><th>详情</th></tr></thead><tbody id="caRows"></tbody></table></div>
      <div id="caDetail"></div>
      ${result.verification?'<h4>独立复验  '+(result.verified?'通过':'继续调参')+'</h4>'+scorecard(result.verification):''}
      <details><summary>指标口径与评分</summary><p>${esc(result.measurement)}</p><p>${esc(result.scoring)}</p></details>
      <div class="ca-row">
      ${result.document && (cfg.mode!=='optimize'||result.verified)?'<button id="caAdopt" class="ca-primary">预览候选工程</button>':''}
      <button id="caSaveStudy">导出 JSON</button><button id="caStudyCSV">导出 CSV</button></div>`;
    function refresh(){
      metric=el('Metric').value;
      el('Plot').innerHTML=chart(rows,cfg,metric);
      el('Rows').innerHTML=rows.map((row,i)=>'<tr><td>'+esc(row.label)+'<small>'+esc(Object.values(row.params).join(' / '))+
        (row.pareto?'  Pareto':'')+'</small></td><td>'+fmt(metric==='score'?row.score:row.metrics[metric])+
        '</td><td>'+fmt(row.score)+'</td><td><button data-trial="'+i+'">查看</button></td></tr>').join('');
    }
    el('Rows').onclick=e=>{if(e.target.dataset.trial!=null)el('Detail').innerHTML=scorecard(rows[Number(e.target.dataset.trial)]);};
    el('Metric').onchange=refresh;refresh();
    if(el('Adopt'))el('Adopt').onclick=()=>task(()=>{
      guard(token);
      preview({document:result.document,changes:[result.summary],new_project:cfg.mode==='compare'||initial.program.blocks.length===1});
    });
    el('SaveStudy').onclick=()=>core.download('实验设计与结果.json',JSON.stringify({source,result},null,2),'application/json');
    el('StudyCSV').onclick=()=>{
      const csv=v=>'"'+String(v??'').replaceAll('"','""')+'"';
      const data=[['方案','参数','评分','符合约束','Pareto','种子','理论 BER',...Object.values(goals)],
        ...rows.map(r=>[r.label,JSON.stringify(r.params),r.score,r.feasible,r.pareto,r.seeds.join(' '),r.metrics.theory_ber,...Object.keys(goals).map(k=>r.metrics[k])])];
      core.download('实验指标.csv','\uFEFF'+data.map(row=>row.map(csv).join(',')).join('\r\n'),'text/csv');
    };
  }
  async function execute(){
    const options=readSettings();
    await configure(options);
    settings=plan.settings;
    metric=settings.objective;
    el('PlanOptions').open=false;
    const stop=el('Stop');
    core.setBusy(true);
    try {
      state('正在构建实验…');
      const doc=plan.document, built=await ctx.request('workbench-build',{document:doc});
      stop.hidden=false;
      result=await ctx.runJob('workbench-study',{document:doc,token:built.token,settings});
      if(!result?.rows?.length){state('实验已停止。');return;}
      renderResult();
      state(({early_stop:'达到早停条件',budget:'达到搜索预算',cancelled:'实验已停止',complete:'实验已完成'})[result.stop_reason]||'实验已完成');
    } finally {stop.hidden=true;core.setBusy(false);}
  }
  async function configure(options,text=''){
    guard(token);
    const proposal=await ctx.request('study-plan',{document:source,text,settings:options});
    guard(token);
    plan=proposal;settings=null;result=null;
    fields();
    if(plan.settings.mode!=='compare' && initial.program.blocks.length===1)
      el('PlanText').prepend('使用 Hamming 与 QPSK 数字通信示例。');
    state('计划已就绪  最多 '+plan.estimated_runs+' 次运行');
  }
  async function activate(page,text=''){
    switchPage(page);
    const key=identity();
    if(!text && kind===page && plan && token===key && JSON.stringify(active())===JSON.stringify(initial))return;
    reset();kind=page;token=key;initial=active();source=initial;
    const opt=page==='Optimize';
    if(source.program.blocks.length===1){
      source={document_schema:2,name:'数字通信示例',program:core.clone(core.get().catalog.presets.digital.program)};
      el('Research').innerHTML='<p>使用数字通信示例。</p>';
    }
    const options=opt?{mode:'optimize'}:text?{}:{mode:'compare'};
    await configure(options,text);

  }
  return {activate,progress,reset};
};
