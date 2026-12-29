/* Paired parameter studies share the active canvas and a replayable notebook record. */
window.createCommunicationResearch=function(core,ctx){
  'use strict';
  const {byId,root}=core,esc=v=>core.esc(String(v)),el=k=>byId('rsx'+k);
  const api=payload=>ctx.request('research',payload);
  const fmt=x=>Number.isFinite(x)?String(Number(x.toPrecision(4))):'—';
  const pct=x=>fmt(100*x)+'%', range=a=>a.map(fmt).join(' 至 ');
  const opts=(data,v)=>Object.entries(data).map(([k,t])=>`<option value="${esc(k)}" ${k===String(v)?'selected':''}>${esc(t)}</option>`).join('');
  const topics={current:'当前画布',range:'QPSK 频偏与多径',theory:'未编码 QPSK 理论基准',equalizer:'多径均衡器',burst:'交织抗突发',phase:'载波相位噪声'};
  const methods={grid:'全因子',orthogonal:'正交表',lhs:'拉丁超立方',random:'随机扰动',surface:'响应面',ablation:'配对消融'};
  const objectives={ber:'误码率 BER',throughput:'最高有效吞吐 / bit/s',fer:'误帧率',ser:'误符号率',evm_percent:'EVM / %',latency_ms:'帧时长 / ms',resources:'数组字节数'};
  const fields={target:'目标 BER ≤',precision:'95% 区间半宽',size:'抽样点数',repeats:'每点初筛次数',extra:'主动追加次数',verify:'独立复验次数',seed:'起始种子',budget:'总帧数预算',seconds:'时长上限 / s'};
  const labels={safe:'达标',edge:'临界',over:'超限'},colors={safe:'#16816b',edge:'#bc7116',over:'#be4e43'};
  const dial=document.createElement('dialog');
  dial.id='rsxLab';dial.setAttribute('aria-labelledby','rsxTitle');
  dial.innerHTML=`<header><strong id="rsxTitle">🗺️ 智能实验研究</strong><span id="rsxState" role="status"></span><button id="rsxClose">关闭</button></header>
    <div class="rsx-pages"><section class="rsx-setup"><fieldset id="rsxForm">
      <label>研究目标<textarea rows="2" id="rsxPrompt" placeholder="研究 QPSK 频偏和多径下的可靠工作范围，BER 小于 0.01"></textarea></label>
      <button id="rsxSuggest">🐳 按目标制定方案</button>
      <div class="rsx-grid"><label>实验来源<select id="rsxTopic">${opts(topics)}</select></label><label>设计方法<select id="rsxMethod">${opts(methods)}</select></label></div>
      <label>优选指标<select id="rsxObjective">${opts(objectives)}</select></label>
      <h4>实验因素与水平</h4><div id="rsxAxes"></div><button id="rsxAdd">＋ 增加因素</button>
      <div class="rsx-grid">${Object.entries(fields).map(([k,label])=>`<label>${label}<input type="number" step="any" id="rsx${k}"></label>`).join('')}</div>
      </fieldset><div class="rsx-tools"><button id="rsxPlan">预览计划</button><button id="rsxStart" class="rsx-primary">开始测量</button><button id="rsxPause" hidden>暂停</button></div>
      <progress id="rsxBar" max="1" value="0" aria-label="研究进度"></progress>
    </section><section class="rsx-results" id="rsxPage">
    <div id="rsxPlanText"></div><div id="rsxResult" hidden><p id="rsxSummary"></p>
    <nav id="rsxTabs">${['工作区间','敏感度','因素交互','响应曲面','理论偏差','复验与排名'].map((t,i)=>`<button data-rsx-tab="${i}">${t}</button>`).join('')}</nav>
    <div class="rsx-tools"><select id="rsxX" aria-label="横轴"></select><select id="rsxY" aria-label="纵轴"></select><select id="rsxSlice" aria-label="固定条件"></select></div>
    <canvas id="rsxPlot" width="960" height="480" aria-label="工作区间与测量图，点击测点查看详情"></canvas>
    <div id="rsxDetail"></div><div id="rsxReadings"></div>
    <div class="rsx-tools"><button id="rsxLoad">↗ 载入测点并运行</button><button id="rsxWorst">最差工况</button><button id="rsxKeep">📌 记入手册</button><button id="rsxExport">导出 JSON</button></div>
    <details><summary>测量与种子明细</summary><div id="rsxLog"></div></details></div></section></div>`;
  root.append(dial);
  let plan,record,report,busy=false,pause=false,index=0,tab=0,hit=[],dirty=false;
  const state=(s,error=false)=>{el('State').textContent=s;el('State').classList.toggle('rsx-error',error)};
  const task=async fn=>{try{return await fn()}catch(e){state(e.message,true)}};
  function axis(a){
    const field=document.createElement('div'),rows=plan.catalog;
    field.className='rsx-factor';
    field.innerHTML=`<select aria-label="因素">${opts(Object.fromEntries(rows.map(r=>[r.path,r.label])),a.path)}</select><button title="删除因素">×</button><input aria-label="候选水平，空格分隔"><small></small>`;
    const sel=field.querySelector('select'),inp=field.querySelector('input');
    function levels(v){
      const row=rows.find(r=>r.path===sel.value);
      inp.value=(v||row.values).map(Number).join(' ');
      field.querySelector('small').textContent=Object.entries(row.spec.choice_labels||{}).map(([k,v])=>k+' '+v).join('   ')||(row.type==='boolean'?'0 关闭   1 开启':'');
    }
    sel.onchange=()=>levels();levels(a.values);
    field.querySelector('button').onclick=()=>{field.remove();changed()};
    el('Axes').append(field);
  }
  const changed=()=>{dirty=true;el('Start').textContent='开始测量';state('参数已改动，可先预览新计划。')};
  const axisList=()=>[...el('Axes').children].map(f=>({path:f.querySelector('select').value,values:f.querySelector('input').value.trim().split(/[\s,，]+/).map(Number)}));
  el('Add').onclick=()=>{
    if(!plan)return;
    const a=plan.catalog.find(r=>!axisList().some(v=>v.path===r.path));
    if(a&&axisList().length<6){axis(a);changed()}
  };
  function preview(){
    const s=plan.settings;
    for(const k of ['Topic','Method','Prompt','Objective'])el(k).value=s[k.toLowerCase()];
    for(const k of Object.keys(fields))el(k).value=s[k];
    el('size').closest('label').hidden=!['lhs','random'].includes(s.method);
    el('Axes').replaceChildren();s.axes.forEach(axis);el('Add').hidden=s.method==='ablation';
    el('PlanText').innerHTML=`<h3>${esc(plan.document.name||topics[s.topic])}　${methods[s.method]}</h3>
     <p>${plan.points.length} 组参数 × ${s.repeats} 次  初筛 ${plan.initial} 帧，另留 ${s.extra} 帧追加和 ${s.verify} 帧独立复验。单帧试跑估时约 ${fmt(plan.forecast)} s。</p>
     <details id="rsxInspect" open><summary>检查变量、对照与测点</summary><p>同一轮共用信源种子，固定其余积木参数。噪声和信道状态按工程生成。按 95% Wilson 上界判断达标，排名优先选择达标且${objectives[s.objective]}最优的测点。</p>
     ${table(s.axes.map(a=>a.label),plan.points)}</details>`;
    dirty=false;
  }
  function table(head,rows){
    return `<div class="rsx-table"><table><thead><tr>${head.map(h=>'<th>'+esc(h)+'</th>').join('')}</tr></thead><tbody>${rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
  }
  function inputs(){
    const settings=Object.fromEntries(Object.keys(fields).map(k=>[k,Number(el(k).value)]));
    settings.objective=el('Objective').value;
    return {axes:axisList(),settings};
  }
  function lock(yes){
    busy=yes;el('Form').disabled=yes;el('Plan').disabled=yes;el('Start').disabled=yes;
    el('Pause').hidden=!yes||!record;el('Keep').disabled=yes;
  }
  async function prepare(overrides={}){
    if(busy)return;
    lock(true);dirty=true;state('正在构建首个测点…');
    try{
      plan=await api({op:'plan',document:window.communicationNotebook.snapshot(),prompt:el('Prompt').value,...overrides});
      record=null;report=null;index=tab=0;
      el('Start').textContent='开始测量';el('Result').hidden=true;el('Bar').value=0;
      preview();state('计划已就绪，核对参数后开始。');
    }finally{lock(false)}
  }
  const selection=()=>({topic:el('Topic').value,method:el('Method').value});
  el('Form').oninput=changed;
  el('Topic').onchange=()=>task(()=>prepare({topic:el('Topic').value}));
  el('Method').onchange=()=>task(()=>prepare(selection()));
  el('Suggest').onclick=()=>task(()=>prepare({settings:Object.fromEntries(
    ['budget','seconds','precision','verify','extra'].filter(k=>plan&&Number(el(k).value)!==plan.settings[k]).map(k=>[k,Number(el(k).value)]))}));
  el('Plan').onclick=()=>task(()=>prepare({...selection(),...inputs()}));
  el('Close').onclick=()=>dial.close();
  dial.onclose=()=>{pause=true};
  el('Pause').onclick=()=>{pause=true;state('当前批次完成后暂停。')};
  const seed=(s,j)=>(s.seed+j)%4294967295;
  function nextStage(){
    const s=record.settings;
    if(record.stage==='first'){
      const n=Math.min(s.extra,s.budget-record.frames.length-s.verify);
      record.stage='extra';
      if(n>0&&report.extra.length){
        s.axes=report.axes;
        const choices=report.extra,base=plan.initial;
        for(let i=0;i<n;i++){
          const {point,reason}=choices[i%choices.length];
          const used=record.queue.filter(t=>t.stage==='extra'&&t.point.every((v,j)=>point[j]===v)).length;

          record.queue.push({point,stage:'extra',reason,seed:seed(s,base+used)});
        }
        return;
      }
    }
    if(record.stage==='extra'){
      record.stage='verify';
      const point=report.rows[report.order[0]].point;
      for(let i=0;i<s.verify;i++)record.queue.push({point,stage:'verify',seed:seed(s,10000+i)});
      if(s.verify)return;
    }
    record.stage='done';
  }
  async function review(){
    report=await api({op:'review',settings:record.settings,frames:record.frames});
    index=report.order[0];display();
  }
  async function measure(){
    if(dirty||!plan)await prepare(plan?{...selection(),...inputs()}:selection());
    if(!record||record.stage==='done'){
      const s=core.clone(plan.settings);
      const counts=new Map(),queue=[];
      for(const point of plan.points){
        const key=point.join('|');
        for(let j=0;j<s.repeats;j++){
          const n=counts.get(key)||0;
          queue.push({point,stage:'first',seed:seed(s,n)});counts.set(key,n+1);
        }
      }
      record={settings:s,queue,frames:[],elapsed:0,stage:'first'};
    }
    pause=false;lock(true);
    try{
      const {queue,frames,settings:s}=record;
      const end=performance.now()+s.seconds*1000;
      while(record.stage!=='done'&&!pause&&performance.now()<end){
        if(frames.length===queue.length){
          await review();nextStage();continue;
        }
        const tasks=queue.slice(frames.length,frames.length+5),start=performance.now();
        state(`${{first:'初筛',extra:'追加',verify:'复验'}[record.stage]}  ${frames.length} / ${queue.length} 帧`);
        const data=await api({op:'measure',document:plan.document,settings:s,tasks});
        record.elapsed+=(performance.now()-start)/1000;
        frames.push(...data);el('Bar').max=queue.length;el('Bar').value=frames.length;
      }
      if(record.stage!=='done'&&frames.length)await review();
      const done=record.stage==='done';
      state(`${done?'测量完成':pause?'已暂停':'已到本轮时长上限'}  ${frames.length} 帧  ${fmt(record.elapsed)} s`);
      if(matchMedia('(max-width:800px)').matches)el('Page').scrollIntoView({block:'start'});
    }finally{
      lock(false);el('Start').textContent=record.stage==='done'?'重新测量':'继续测量';
    }
  }
  el('Start').onclick=()=>task(measure);

  function display(){
    const axes=record.settings.axes;
    el('Inspect').open=false;el('Result').hidden=false;el('Summary').textContent=report.summary;
    const names=Object.fromEntries(axes.map((a,i)=>[i,a.label.replace(/^链路 /,'')]));
    el('X').innerHTML=opts(names,0);el('Y').innerHTML=opts(names,axes.length>1?1:0);
    el('Log').innerHTML=table(['阶段','参数','种子','输入标识','误码','信息位'],record.frames.map((r,j)=>[
      record.queue[j].reason||({first:'初筛',verify:'独立复验',extra:'追加'})[r.stage],r.point.join(' / '),r.seed,r.input_hash?.slice(0,10)||'—',r.metrics.bit_errors,r.metrics.bit_count]));
    slices();
  }
  function sliceOf(r){
    return r.point.filter((_,j)=>j!==+el('X').value&&j!==+el('Y').value).join(' / ');
  }
  function slices(){
    const values=[...new Set(report.rows.map(sliceOf))];
    el('Slice').innerHTML=opts(Object.fromEntries(values.map(v=>[v,v?'固定 '+v:'全部测点'])),sliceOf(report.rows[index]));
    draw();
  }
  for(const k of ['X','Y'])el(k).onchange=()=>{
    if(el('X').value===el('Y').value)el(k==='X'?'Y':'X').value=(+el(k).value+1)%record.settings.axes.length;
    slices();
  };
  el('Slice').onchange=()=>{index=report.rows.findIndex(r=>sliceOf(r)===el('Slice').value);draw()};
  el('Tabs').onclick=e=>{if(e.target.dataset.rsxTab){tab=+e.target.dataset.rsxTab;draw()}};
  function draw(){
    const cfg=record.settings,{axes,objective,target}=cfg;
    const {rows,order,effects,interactions,curves,model,verification}=report;
    const x=+el('X').value,y=+el('Y').value,axis=axes[x],second=axes[y],is2=x!==y;
    for(const b of el('Tabs').children)b.setAttribute('aria-pressed',Number(b.dataset.rsxTab)===tab);
    el('X').hidden=![0,2,3].includes(tab);
    el('Y').hidden=el('X').hidden||!is2;el('Slice').hidden=![0,3].includes(tab)||axes.length<3;
    const cv=el('Plot'),g=cv.getContext('2d'),dark=document.documentElement.dataset.theme==='dark'||document.body.dataset.theme==='dark';
    const ink=dark?'#d9f4f3':'#133c54',grid=dark?'#336177':'#d5e7e6',blue=dark?'#7ce0de':'#006779';
    const label=(s,x,y,col=ink,align='left',size=18)=>{g.fillStyle=col;g.font=`${size}px "Microsoft YaHei",sans-serif`;g.textAlign=align;g.fillText(s,x,y)};
    const line=(a,b,color=grid,w=1)=>{g.beginPath();g.moveTo(...a);g.lineTo(...b);g.strokeStyle=color;g.lineWidth=w;g.stroke()};
    function dot(i,u,v,color=blue,r=7){
      g.beginPath();g.arc(u,v,r,0,Math.PI*2);g.fillStyle=color;g.fill();
      if(index===i){g.strokeStyle=dark?'#fff':'#172f51';g.lineWidth=3;g.stroke()}
      hit.push([u,v,i]);
    }
    hit=[];g.fillStyle=dark?'#0e3045':'#fffef9';g.fillRect(0,0,960,480);
    const shown=rows.map((r,i)=>i).filter(i=>sliceOf(rows[i])===el('Slice').value);
    const vals=(r,k)=>r.metrics[k],ber=r=>vals(r,'ber');
    let readings='';
    const field=(t,key)=>{const a=axes[key],v=a.values;return 100+(t-v[0])/(v.at(-1)-v[0])*800};
    const heat=t=>`hsl(${190-174*t} 56% ${46+12*t}%)`;
    if(tab===0&&is2){
      label('BER   达标',30,32,colors.safe);label('临界',144,32,colors.edge);label('超限',206,32,colors.over);
      label(second.label,930,32,ink,'right');label(axis.label,516,465,ink,'center');
      const measured=k=>[...new Set(shown.map(i=>rows[i].point[k]))].sort((a,b)=>a-b);
      const a=measured(x),b=measured(y),w=770/a.length,h=355/b.length;
      const X=i=>155+w*(i+.5),Y=j=>404-h*(j+.5);
      const cells=new Map();
      for(let i=0;i<a.length;i++)for(let j=0;j<b.length;j++){
        g.fillStyle=grid;
        g.fillRect(X(i)-w/2+1,Y(j)-h/2+1,w-2,h-2);
        if(w>35&&h>18)label('—',X(i),Y(j)+5,ink,'center',13);
      }
      for(const [i,v] of a.entries())label(fmt(+v),X(i),431,ink,'center',Math.min(17,w/3.2));
      for(const [j,v] of b.entries())label(fmt(+v),143,Y(j)+5,ink,'right',16);
      for(const i of shown){
        const r=rows[i],p=a.indexOf(r.point[x]),q=b.indexOf(r.point[y]),u=X(p),v=Y(q);
        g.fillStyle=colors[r.status];g.fillRect(u-w/2+1,v-h/2+1,w-2,h-2);
        if(w>56&&h>22)label(pct(ber(r)),u,v+6,'white','center',Math.min(18,w/5));
        if(i===index){g.strokeStyle=ink;g.lineWidth=4;g.strokeRect(u-w/2+3,v-h/2+3,w-6,h-6)}
        hit.push([u,v,i,w/2,h/2]);cells.set(p+','+q,ber(r));
      }
      for(let p=1;p<a.length;p++)for(let q=1;q<b.length;q++){
        const rect=[[p-1,q-1],[p,q-1],[p,q],[p-1,q]];
        if(!rect.every(k=>cells.has(k.join(','))))continue;
        const crossings=[];
        rect.forEach(([u,v],k)=>{
          const [s,t]=rect[(k+1)%4],l=cells.get(u+','+v),r=cells.get(s+','+t);
          if((l<=target)!==(r<=target)){
            const f=(target-l)/(r-l);crossings.push([X(u+f*(s-u)),Y(v+f*(t-v))]);
          }
        });
        while(crossings.length)line(crossings.shift(),crossings.shift(),'#fff2ad',3);
      }
      readings='<p>颜色按 95% 区间判断，金线为相邻实测 BER 跨越目标的插值位置。浅色格为待测组合。点击色块定位。</p>';
    }else if(tab===1){
      const max=Math.max(...effects.map(r=>r.span),1e-12);
      label('因素敏感度   各水平的均值极差',26,34);
      effects.forEach((e,i)=>{
        const y=72+i*65;
        label(e.label.slice(-21),320,y+6,ink,'right',16);
        const len=443*e.span/max;g.fillStyle=blue;g.fillRect(555-len/2,y-12,len,24);
        label(pct(e.share),906,y+6,ink,'right');
      });
      line([555,49],[555,455],grid,2);
      readings=table(['因素','极差','优选水平','相邻局部斜率'],effects.map(e=>[e.label,fmt(e.span),e.best,e.slopes.map(fmt).join(' / ')||'离散选项']))+
        '<p>按各水平平均值的差异排序。非均衡抽样时，其他因素的分布也会影响均值。</p>';
    }else if(tab===2&&is2){
      const pair=interactions.find(r=>[r.x,r.y].includes(x)&&[r.x,r.y].includes(y));
      const cells=pair.cells.map(([u,v,t])=>x===pair.x?[u,v,t]:[v,u,t]);
      const max=Math.max(1e-10,...cells.map(a=>a[2]));
      label('交互作用   '+objectives[objective],28,32);
      for(let i=0;i<=4;i++){const v=390-i*82;line([95,v],[760,v]);label(fmt(max*i/4),88,v+5,ink,'right',15)}
      const X=v=>95+(field(v,x)-100)*.83;
      for(const v of axis.values)label(fmt(+v),X(v),417,ink,'center',15);
      second.values.forEach((v,i)=>{
        const co=heat(i/Math.max(1,second.values.length-1));
        const pts=cells.filter(k=>k[1]===+v).map(([a,b,t])=>[X(a),390-328*t/max]);
        label('● '+fmt(+v),805,61+i*19,co,'left',16);
        pts.forEach((p,j)=>{if(j)line(pts[j-1],p,co,3);g.fillStyle=co;g.fillRect(p[0]-4,p[1]-4,8,8)});
      });
      label(axis.label,430,462,ink,'center');
      readings=table(['因素 A','因素 B','最大双重差分'],interactions.map(p=>[axes[p.x].label,axes[p.y].label,fmt(p.contrast)]))+'<p>固定两个因素水平后对其余观测取均值，完整四角测点用于计算交互。图例为纵轴因素水平。</p>';
    }else if(tab===3&&is2){
      const enough=model.rank===model.terms&&axes.every(a=>['number','integer'].includes(a.type));
      label(enough?'二次响应面  '+objectives[objective]:'实测高度  '+objectives[objective],27,32);
      const norm=(v,a)=>(v-a.values[0])/(a.values.at(-1)-a.values[0]);
      const v0=rows[index].point;
      function predict(u,v){
        const z=v0.map((value,j)=>{
          const a=axes[j].values;
          const val=j===x||j===y?a[0]+(a.at(-1)-a[0])*(j===x?u:v):value;
          return (val-model.center[j])/model.scale[j];
        });
        const f=[1,...z,...z.map(n=>n*n)];
        for(let i=0;i<z.length;i++)for(let j=i+1;j<z.length;j++)f.push(z[i]*z[j]);
        return f.reduce((s,n,i)=>s+n*model.coefficients[i],0);
      }
      const mesh=[];
      if(enough)for(let i=0;i<=20;i++)for(let j=0;j<=20;j++)mesh.push([i/20,j/20,predict(i/20,j/20)]);
      const values=[...mesh.map(a=>a[2]),...shown.map(i=>vals(rows[i],objective))];
      const low=Math.min(...values),span=Math.max(...values)-low||1;
      const pt=(a,b,c)=>[480+370*(a-b),218+103*(a+b)-166*(c-low)/span];
      for(let i=0;i<=10;i++){
        line(pt(0,i/10,low),pt(1,i/10,low));line(pt(i/10,0,low),pt(i/10,1,low));
      }
      mesh.forEach((p,i)=>{
        const co=heat((p[2]-low)/span);
        if(i%21)line(pt(...mesh[i-1]),pt(...p),co,1.6);
        if(i>=21)line(pt(...mesh[i-21]),pt(...p),co,1.6);
      });
      for(const i of shown){
        const r=rows[i],u=norm(r.point[x],axis),v=norm(r.point[y],second),w=vals(r,objective);
        line(pt(u,v,low),pt(u,v,w),blue,2);dot(i,...pt(u,v,w),heat((w-low)/span));
      }
      label(axis.label,917,459,ink,'right',16);label(second.label,43,459,ink,'left',16);
      readings=`<p>模型秩 ${model.rank} / ${model.terms}，拟合 RMSE ${fmt(model.rmse)}。${enough?'网格显示二次估计，圆点为实测值。':'选择连续数值因素及响应面设计，补全二次模型。'}</p>`;
    }else if(tab===5){
      const top=order.slice(0,10);
      label('优选顺序   每帧 BER 达标比例及 95% 区间',28,34);
      top.forEach((i,j)=>{
        const r=rows[i],v=68+39*j;
        label(r.point.join(' / '),277,v+6,ink,'right',16);
        line([301,v],[821,v]);line([301+r.interval[0]*520,v],[301+r.interval[1]*520,v],colors[r.status],4);
        dot(i,301+r.probability*520,v,colors[r.status]);label(pct(r.probability),839,v+6);
      });
      readings=table(['参数','达标概率','BER 上界裕量',objectives[objective]],order.map(i=>{const r=rows[i];return [r.point.join(' / '),pct(r.probability),fmt(r.margin),fmt(vals(r,objective))]}));
      if(verification)readings=`<p>保留种子复验 ${verification.count} 帧，BER 区间 ${range(verification.metrics.ber_interval)}，${labels[verification.status]}。</p>`+readings;
    }else{
      const theory=tab===4&&curves.length;
      const ids=theory?curves.find(c=>c.ids.includes(index)).ids:shown;
      const vs=ids.map(i=>theory?rows[i].eb:+rows[i].point[x]);
      const X=k=>114+790*(vs[k]-Math.min(...vs))/(Math.max(...vs)-Math.min(...vs)||1);
      const Y=v=>70-55*Math.log10(Math.max(1e-6,v));
      label(theory?'实测 BER 与未编码 AWGN 参考  '+rows[index].scheme.toUpperCase():'实测 BER  95% 区间',28,32);
      for(let i=0;i<=6;i++){line([105,70+55*i],[913,70+55*i]);label('10^−'+i,86,76+55*i,ink,'right',15)}
      line([105,Y(target)],[913,Y(target)],'#db873c',2);
      let prev;
      ids.map((i,j)=>[i,j]).sort((a,b)=>vs[a[1]]-vs[b[1]]).forEach(([i,j])=>{
        const r=rows[i],u=X(j),v=Y(ber(r));
        if(prev){line(prev,[u,v],blue,2);if(theory)line([prev[0],prev[2]],[u,Y(r.theory)],'#9863bc',3)}
        line([u,Y(r.metrics.ber_interval[0])],[u,Y(r.metrics.ber_interval[1])],blue,2);
        dot(i,u,v,colors[r.status]);label(fmt(vs[j]),u,425,ink,'center',15);prev=[u,v,Y(r.theory||0)];
      });
      label(theory?'Eb/N₀ / dB':axis.label,508,463,ink,'center');
      readings=theory?table(['Eb/N₀','BER','理论','绝对偏差','相对偏差'],ids.map(i=>{const r=rows[i];return [fmt(r.eb),fmt(ber(r)),fmt(r.theory),fmt(r.absolute),r.relative==null?'—':pct(r.relative)]}))+
        table(['方案','实测门限 dB','理论门限 dB','实现偏移 dB','相对理论增益 dB'],curves.map(c=>[c.scheme+' '+c.label.join(' / '),fmt(c.threshold),fmt(c.theoretical),fmt(c.shift),c.shift==null?'—':fmt(-c.shift)]))+
        '<p>紫线为同一信息位能量下未编码 AWGN 参考，Gray 16QAM 取近似值。正偏移表示需要更高的 Eb/N₀。曲线最低显示至 10⁻⁶。</p>':
        '<p>选择未编码 QPSK 理论基准，或使用 BPSK、QPSK、16QAM 和白噪声符号链路扫描 Es/N₀。双因素视图需要两个实验因素。</p>';
    }
    el('Readings').innerHTML=readings;
    const r=rows[index],m=r.metrics;
    el('Detail').innerHTML=`<b>${labels[r.status]}　${esc(r.point.join(' / '))}</b>　种子 ${r.seed}　误码 ${m.bit_errors} / ${m.bit_count}　BER ${fmt(m.ber)}　95% 区间 ${range(m.ber_interval)}　裕量 ${fmt(r.margin)}　有效吞吐 ${fmt(m.throughput)} bit/s`;
  }
  el('Plot').onclick=e=>{
    const rect=e.target.getBoundingClientRect(),x=(e.clientX-rect.left)*960/rect.width,y=(e.clientY-rect.top)*480/rect.height;
    const found=hit.find(([a,b,i,w=15,h=15])=>Math.abs(a-x)<=w&&Math.abs(b-y)<=h);
    if(found){index=found[2];slices()}
  };
  el('Worst').onclick=()=>{index=report.worst;tab=0;slices()};
  el('Load').onclick=()=>task(async()=>{
    const doc=await api({op:'point',document:plan.document,settings:record.settings,tasks:[report.rows[index]]});
    await ctx.restoreDocument(doc,true);await ctx.runDocument(doc);ctx.layout.showProbe();dial.close();
    if(!byId('caPanel').hidden)byId('caClose').click();
    core.status('已载入研究测点  种子 '+doc.program.seed);
  });
  const details=()=>({plan,record,index,tab});
  el('Keep').onclick=()=>task(async()=>{
    const selected=await api({op:'point',document:plan.document,settings:record.settings,tasks:[report.rows[index]]});
    await window.communicationNotebook.add({kind:'research',title:'智能研究  '+topics[plan.settings.topic],
      summary:report.summary+'  选中测点 '+el('Detail').textContent,document:selected,
      metrics:report.rows[index].metrics,details:details(),image:el('Plot').toDataURL()});state('已记入实验手册。');
  });
  el('Export').onclick=()=>core.download('智能实验研究.json',JSON.stringify({...details(),report},null,2),'application/json');
  window.CommunicationResearch={
    async open({prompt='',topic,method}={}){
      if(!dial.open)dial.showModal();
      if(!busy&&(!plan||prompt||topic||method||(!record&&plan.settings.topic==='current'))){
        el('Prompt').value=prompt;
        await task(()=>prepare({topic,method}));
      }
    },
    async restore(d){
      if(busy)throw Error('请先暂停当前实验。');
      ({plan,record,index,tab}=d);preview();
      report=await api({op:'review',settings:record.settings,frames:record.frames});
      dial.showModal();display();el('Bar').max=record.queue.length;el('Bar').value=record.frames.length;
      el('Start').textContent=record.stage==='done'?'重新测量':'继续测量';state('已恢复手册数据和测点。');
    }
  };
  const menu=document.createElement('details');
  menu.className='cm-command-menu rsx-menu';
  menu.innerHTML=`<summary>🧭 探究</summary><div class="cm-menu-body"><button id="rsxDepth">🧬 整帧误码与译码</button><button id="rsxResearch">🗺️ 智能实验研究</button><button id="rsxCapture">📡 自主接收</button><button id="rsxExamples">📚 综合实验</button></div>`;
  root.querySelector('.cm-command-main').append(menu);
  for(const [key,fn] of Object.entries({Depth:()=>window.CommunicationDepth.open(),Research:()=>window.CommunicationResearch.open(),Capture:()=>window.CommunicationCapture.open()})){
    el(key).type='button';el(key).onclick=()=>{menu.open=false;task(fn)};
  }

  const lessons=document.createElement('dialog');
  lessons.id='rsxLessons';lessons.setAttribute('aria-label','综合实验手册');
  root.append(lessons);
  lessons.innerHTML=`<header><strong>📚 综合实验手册</strong><button id="rsxDone">关闭</button></header>
    <div class="rsx-pages"><nav id="rsxList"></nav><article id="rsxLesson"></article></div>`;
  el('Done').onclick=()=>lessons.close();
  el('Examples').type='button';
  let requestedLesson;
  window.ditingLesson=n=>{requestedLesson=n;return el('Examples').onclick()};
  el('Examples').onclick=()=>task(async()=>{
    menu.open=false;lessons.showModal();
    const cards=await api({op:'lessons'});
    el('List').innerHTML=cards.map(c=>`<button>${String(c.number).padStart(2,'0')}　${esc(c.title)}</button>`).join('');
    [...el('List').children].forEach((button,i)=>button.onclick=()=>{
      for(const b of el('List').children)b.setAttribute('aria-pressed',b===button);
      const c=cards[i];localStorage.setItem('diting-lesson-'+ctx.session(),String(c.number));
      el('Lesson').innerHTML=`<small>谛听通信实验室　实验 ${c.number} / 12</small><h2>${esc(c.title)}</h2>
       <p>${esc(c.aim)}</p><h4>操作步骤</h4><p>${esc(c.steps)}</p><details><summary>查看参考结果</summary><p>${esc(c.expected)}</p></details>
       <h4>思考题</h4><p>${esc(c.question)}</p><div class="rsx-tools"><button id="rsxOpenLesson" class="rsx-primary">载入并开始</button><button id="rsxTemplate">下载报告模板</button></div><p id="rsxLessonState" role="status"></p>`;
      el('Template').onclick=()=>core.download(c.title+'.md',`# ${c.title}\n\n## 实验目标\n\n${c.aim}\n\n## 操作步骤\n\n${c.steps}\n\n## 参数与观测图\n\n## 结果分析\n\n${c.question}\n\n## 实验结论\n`,'text/markdown');
      el('OpenLesson').onclick=async()=>{
        const launch=el('OpenLesson');launch.disabled=true;
        try{
          const entry=await api({op:'lesson',number:c.number});
          if(entry.module==='research')await window.CommunicationResearch.open({topic:entry.mode});
          else if(entry.module==='capture')await window.CommunicationCapture.open({demo:entry.mode});
          else{
            await ctx.restoreDocument(entry.document,true);
            await ctx.runDocument(entry.document);ctx.layout.showProbe();
            if(entry.module==='instrument'){
              const id=entry.document.program.blocks.find(b=>b.kind==='complex_multipath').id;
              const ref=entry.document.program.blocks.find(b=>b.kind==='tx_frame').id;
              await window.openChannelSounder(id,ref);
            }else await window.CommunicationDepth.open({bit:[5,18,1,205,4][i],tab:entry.mode});
          }
          lessons.close();
        }catch(e){el('LessonState').textContent=e.message}
        finally{launch.disabled=false}
      };
    });
    const number=requestedLesson||Number(localStorage.getItem('diting-lesson-'+ctx.session()))||1;
    requestedLesson=null;el('List').children[number-1].click();
  });
};
