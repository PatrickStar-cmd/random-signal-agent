/* Reuse the same compiled documents, job seeds and probe as the Scratch editor. */
window.createCommunicationAdaptive=function(core,ctx){
  'use strict';
  const {root,byId,get,clone}=core, esc=v=>core.esc(String(v));
  const el=id=>byId('ax'+id), request=p=>ctx.request('lab-analysis',p);
  const fmt=v=>Number.isFinite(v)?String(Number(v.toPrecision(5))):'—';
  const pct=v=>fmt(100*v)+'%';
  const range=a=>a.map(fmt).join(' 至 ');
  const goals={ber:'误码率 BER',ser:'符号差错率 SER',fer:'误帧率 FER',evm_percent:'EVM / %',
    throughput:'有效吞吐 / bit/s',latency_ms:'帧时长 / ms',resources:'数组字节数',rmse:'均方根误差'};
  const objectives={throughput:'最高有效吞吐',db:'最低所需信噪比',ber:'最低 BER',latency_ms:'最短帧时长',resources:'最小数组占用',evm_percent:'最低 EVM'};
  const options=(items,value)=>Object.entries(items).map(([v,label])=>`<option value="${esc(v)}" ${String(value)===v?'selected':''}>${esc(label)}</option>`).join('');
  const number=(id,title,value='',step='any')=>`<label>${title}<input type="number" step="${step}" id="ax${id}" value="${esc(value)}"></label>`;
  const select=(id,title,items)=>`<label>${title}<select id="ax${id}">${options(items)}</select></label>`;
  const colors=['#116b89','#b04a30','#6856a8'];
  const panel=document.createElement('dialog');
  panel.id='cmLabAnalysis';panel.setAttribute('aria-labelledby','axHeading');
  root.append(panel);
  panel.innerHTML=`<header><h3 id="axHeading">实验手册  对照与选参</h3><button id="axClose">关闭</button></header>
    <div class="ax-pages"><div class="ax-setup">
      <div class="ax-tabs"><button id="axPaired">配对统计</button><button id="axAdaptive">自适应实验</button></div>
      <div id="axControls">
        <div id="axStrategyWrap">${select('Strategy','实验设计',{pair:'对照工程 A 与 B',coding:'工程 A  计算编码增益',modulation:'工程 A  比较三种调制'})}</div>
        <div class="ax-source">
          <label>工程 A<select id="axA"></select></label><label hidden>候选 A<select id="axChoiceA"></select></label>
          <label id="axBLabel">工程 B<select id="axB"></select></label><label hidden>候选 B<select id="axChoiceB"></select></label>
        </div>
        <div id="axPairFields" class="ax-fields">
          ${select('Metric','统计指标',goals)}
          ${number('Target','达标阈值 ≤',.01)}
          ${number('Pairs','配对次数',20,1)}
        </div>
        <div id="axSearchFields">
          <div class="ax-fields">
            ${select('Scale','信噪比口径',{eb:'信息位 Eb/N₀',es:'发送端 Es/N₀'})}
            ${select('Objective','约束内优先',objectives)}
            ${number('Low','起点 / dB',0)}${number('High','终点 / dB',10)}
            ${number('Step','临界分辨率 / dB',.25)}${number('Limit','目标 BER ≤',.01)}
            ${select('Criterion','达标依据',{upper:'95% 区间上界',estimate:'实测 BER'})}
            ${number('Trials','每点初筛次数',2,1)}
            ${number('Budget','运行总预算',120,1)}${number('Verify','独立复验次数',10,1)}
          </div>
          <details id="axLimits"><summary>附加约束  选填</summary><div class="ax-fields">
            ${number('Throughput','吞吐 ≥ bit/s')}${number('Latency','帧时长 ≤ ms')}
            ${number('Evm','EVM ≤ %')}${number('Resources','数组 ≤ B')}
          </div></details>
        </div>
        <div class="ax-fields">${number('Seed','起始种子',42,1)}${number('Seconds','时长上限 / s',20,1)}</div>
        <button class="ax-primary" id="axRun">开始测量</button>
      </div><p id="axStatus" role="status"></p>
    </div><div class="ax-result"><div id="axBody"></div>
      <div class="ax-row" id="axActions" hidden><button id="axPin">📌 记入手册</button><button id="axExport">导出 JSON</button></div>
    </div></div>`;
  let mode,record,busy=false,entries={},studies=new Map();
  const status=(message='',error=false)=>{el('Status').textContent=message;el('Status').classList.toggle('ax-error',error)};
  const lookup=k=>entries[el(k).value];
  const isPair=()=>mode==='paired';
  const useB=()=>isPair()||el('Strategy').value==='pair';
  const controls=()=>panel.querySelectorAll('button:not(#axClose),select,input');
  async function task(fn,info='正在测量…'){
    if(busy)return;
    busy=true;status(info);controls().forEach(b=>b.disabled=true);
    try{await fn()}catch(e){status(e.message,true)}
    finally{busy=false;controls().forEach(b=>b.disabled=false)}
  }
  function experimentDoc(raw){
    const doc={document_schema:2,name:raw.name,program:raw.program};
    for(const key of ['graph','graphActiveBranch','tools','groups','annotations','probes','notes','library']){
      if(raw[key]!=null)doc[key]=raw[key];
    }
    return clone(doc);
  }
  function example(coded){
    const program=clone(get().catalog.presets.digital.program);
    program.blocks=program.blocks.filter(b=>b.kind!=='attenuation'&&(coded||!b.kind.startsWith('hamming_')));
    program.blocks.find(b=>b.kind==='awgn').params.esn0_db=2;
    return experimentDoc({name:(coded?'Hamming ':'未编码 ')+'QPSK  2 dB',program});
  }
  function sourceFields(){
    el('BLabel').hidden=!useB();
    for(const k of ['A','B'])el('Choice'+k).parentElement.hidden=!(k==='A'||useB())||!lookup(k)?.study;
    if(!isPair()&&el('Strategy').value==='coding')el('Scale').value='eb';
  }
  function showMode(key){
    mode=key;
    for(const k of ['Paired','Adaptive'])el(k).setAttribute('aria-pressed',String(k.toLowerCase()===key));
    el('StrategyWrap').hidden=el('SearchFields').hidden=isPair();
    el('PairFields').hidden=!isPair();
    sourceFields();
    el('Body').innerHTML=isPair()?
      '<h4>相同种子下的两套工程</h4><p>每组用相同种子运行 A、B，记录输入标识和指标差值。可从差异最大的那一组回到鲸鱼探针。</p>':
      '<h4>寻找达到目标 BER 的信噪比</h4><p>先在范围内初筛五点，在跨过目标的位置加密。对 95% 区间覆盖目标的点追加种子，最后用独立种子复验。</p><p>编码增益以未编码、Hamming 和卷积码的同一信息位能量为基准。</p>';
    record=null;el('Actions').hidden=true;status();
  }
  function threshold(){
    const metric=el('Metric').value;
    el('Target').parentElement.firstChild.textContent='达标阈值 '+(metric==='throughput'?'≥':'≤');
    el('Target').value=({throughput:1000,evm_percent:10,latency_ms:500,resources:16384})[metric]??.01;
  }
  el('Metric').onchange=threshold;
  el('Strategy').onchange=el('Scale').onchange=sourceFields;
  el('Paired').onclick=()=>showMode('paired');
  el('Adaptive').onclick=()=>showMode('adaptive');
  el('Close').onclick=()=>panel.close();
  for(const key of ['A','B'])el(key).onchange=()=>task(async()=>{
    const id=lookup(key).study;
    el('Choice'+key).replaceChildren();
    if(id){
      if(!studies.has(id))studies.set(id,await ctx.request('study-history',{id}));
      const r=studies.get(id);
      const rows=r.result.rows;
      if(!rows.length)throw Error('请先完成至少一组候选测量。');
      const opts=Object.fromEntries(rows.map((row,i)=>[i,(r.favorites.includes(i)?'★ ':'')+(i+1)+'  '+row.label]));
      el('Choice'+key).innerHTML=options(opts,r.result.best?.index);
    }
    sourceFields();status();
  },'正在读取候选…');
  async function readDoc(key){
    const entry=lookup(key);
    if(entry.doc)return entry.doc;
    if(entry.project){
      const {document}=await ctx.request('project-load',{id:entry.project,version:entry.version});
      return experimentDoc(document);
    }
    if(!el('Choice'+key).value)throw Error('请先完成一组候选测量。');
    const saved=studies.get(entry.study),i=Number(el('Choice'+key).value);
    const row=saved.result.rows[i];
    const {document}=await request({mode:'candidate',a:experimentDoc(saved.source),params:row.params});
    return {...document,name:'候选 '+(i+1)+'  '+row.label};
  }
  async function open(key='paired',args={}){
    if(busy)return;
    if(!panel.open)panel.showModal();
    panel.scrollTop=0;
    await task(async()=>{
      studies.clear();
      const current=ctx.documentValue(),available=doc=>doc?.program?.blocks.length>1;
      const a=available(args.a)?args.a:available(current)?current:example(false);
      const b=available(args.b)?args.b:example(true);
      entries={a:{doc:experimentDoc(a),name:'A  '+a.name},b:{doc:experimentDoc(b),name:'B  '+b.name}};
      if(available(current))entries.current={doc:experimentDoc(current),name:'当前画布  '+current.name};
      entries.raw={doc:example(false),name:'示例  未编码 QPSK  2 dB'};
      entries.coded={doc:example(true),name:'示例  Hamming QPSK  2 dB'};
      const [{projects},{items}]=await Promise.all([ctx.request('project-list'),ctx.request('study-history')]);
      for(const p of projects){
        entries[p.id]={project:p.id,name:'工程  '+p.name+'  v'+p.version};
        for(const v of p.versions||[])if(v.version!==p.version)
          entries[p.id+'-'+v.version]={project:p.id,version:v.version,name:'快照  '+p.name+'  v'+v.version};
      }
      for(const s of items)if(s.mode==='optimize'&&s.completed>0)
        entries['s'+s.id]={study:s.id,name:'候选  '+s.name+'  '+s.title+'  '+new Date(s.time*1000).toLocaleString('zh-CN')};
      for(const k of ['A','B'])el(k).innerHTML=options(Object.fromEntries(Object.entries(entries).map(([k,e])=>[k,e.name])),k.toLowerCase());
      el('Seed').value=args.seed??a.program.seed;
      el('Metric').value=args.metric in goals?args.metric:'ber';threshold();
      el('Objective').value=args.objective in objectives?args.objective:'throughput';
      el('Limit').value=args.limit_ber??.01;
      if(args.limit_ber!=null&&el('Metric').value==='ber')el('Target').value=args.limit_ber;
      el('Strategy').value=args.strategy||'pair';
      showMode(key);
    },'正在打开实验记录…');
  }
  const num=id=>el(id).value===''?null:el(id).valueAsNumber;
  function configuration(){
    const settings={mode,seed:num('Seed'),seconds:num('Seconds')};
    return isPair()?{...settings,trials:num('Pairs'),metric:el('Metric').value,target:num('Target')}:
      {...settings,strategy:el('Strategy').value,scale:el('Scale').value,objective:el('Objective').value,
       low:num('Low'),high:num('High'),step:num('Step'),limit_ber:num('Limit'),trials:num('Trials'),
       budget:num('Budget'),verify:num('Verify'),criterion:el('Criterion').value,
       throughput:num('Throughput'),latency_ms:num('Latency'),evm_percent:num('Evm'),resources:num('Resources')};
  }
  el('Run').onclick=()=>task(async()=>{
    const a=await readDoc('A'),b=useB()?await readDoc('B'):null;
    const settings=configuration();
    const result=await request({...settings,a,b});
    display({result,settings,a,b});
  });
  function drawChart(title,minX,maxX,minY,maxY,showY=true){
    const canvas=el('Plot');
    const c=canvas.getContext('2d');
    canvas.width=1220;canvas.height=540;c.scale(2,2);
    c.fillStyle='#fffdf3';c.fillRect(0,0,610,270);c.lineWidth=1;
    const x=v=>70+500*(v-minX)/(maxX-minX),y=v=>224-174*(v-minY)/(maxY-minY);
    const line=(p,q,color='#a4c3c8',w=1)=>{
      c.strokeStyle=color;c.lineWidth=w;c.beginPath();c.moveTo(...p);c.lineTo(...q);c.stroke();
    };
    const label=(str,x,y,align='left',color='#204863')=>{
      c.textAlign=align;c.fillStyle=color;c.fillText(str,x,y);
    };
    c.font='bold 15px "Microsoft YaHei", sans-serif';label(title,14,24);
    c.font='13px Consolas,monospace';
    for(let i=0;i<=4;i++){
      const vx=minX+i*(maxX-minX)/4,vy=minY+i*(maxY-minY)/4;
      line([x(vx),50],[x(vx),224],'#dee9e7');
      if(showY)line([70,y(vy)],[570,y(vy)],'#dee9e7');
      label(Number(vx.toPrecision(4)),x(vx),246,'center');
      if(showY)label(Number(vy.toPrecision(4)),64,y(vy)+4,'right');
    }
    line([70,224],[570,224]);line([70,50],[70,224]);
    return {c,x,y,line,label};
  }
  function distribution(){
    const data=record.result,which=el('Series').value,plot=el('Shape').value;
    const values=data.frames.map(f=>f[which]).sort((a,b)=>a-b);
    const count=values.length,lo=values[0],hi=values[count-1];
    const axis=goals[data.metric]+'  '+el('Series').selectedOptions[0].textContent;
    const pad=hi>lo?(hi-lo)*.06:Math.max(Math.abs(lo)*.05,.001);
    if(plot==='hist'){
      const n=hi===lo?1:Math.min(12,Math.ceil(Math.sqrt(count)));
      const bins=Array(n).fill(0);
      const low=lo-pad,high=hi+pad,dx=(high-low)/n;
      for(const v of values)bins[Math.min(n-1,Math.floor((v-low)/dx))]++;
      const {c,x,y}=drawChart(axis+'  直方图  纵轴为次数',low,high,0,Math.max(...bins));
      c.fillStyle=colors[0];
      bins.forEach((v,i)=>c.fillRect(x(low+i*dx)+2,y(v),500/n-4,224-y(v)));
    }else if(plot==='box'){
      const q=data.summaries[which].quartiles;
      const {c,x,y,line,label}=drawChart(axis+'  箱线图  须线为最小和最大值',lo-pad,hi+pad,0,1,false);
      const t=y(.66),b=y(.34);
      line([x(lo),y(.5)],[x(hi),y(.5)],colors[0],2);
      c.fillStyle='#93d7d8';c.fillRect(x(q[1]),t,x(q[3])-x(q[1]),b-t);
      for(const i of [0,1,2,3,4])line([x(q[i]),t],[x(q[i]),b],i===2?colors[1]:colors[0],i===2?3:1);
      label('Q1  '+fmt(q[1])+'    中位数  '+fmt(q[2])+'    Q3  '+fmt(q[3]),320,90,'center');
    }else{
      const {line,x,y}=drawChart(axis+'  经验累积分布  P(X ≤ x)',lo-pad,hi+pad,0,1);
      let prev=lo-pad;
      values.forEach((v,i)=>{
        line([x(prev),y(i/count)],[x(v),y(i/count)],colors[0],2);
        line([x(v),y(i/count)],[x(v),y((i+1)/count)],colors[0],2);
        prev=v;
      });
      line([x(prev),y(1)],[x(hi+pad),y(1)],colors[0],2);
    }
    record.plot=plot;record.series=which;
  }
  const chart='<canvas id="axPlot" aria-label="本次实验数据图"></canvas>';
  const table=(heads,rows)=>'<div class="ax-table"><table><thead><tr>'+heads.map(t=>'<th>'+esc(t)+'</th>').join('')+'</tr></thead><tbody>'+
    rows.map(r=>'<tr>'+r.map(t=>'<td>'+esc(t)+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
  function paired(){
    const r=record.result,s=r.summaries,n=r.frames.length;
    const tableRows=['a','b','delta'].map((k,i)=>{
      const m=s[k];
      return [['A','B','A − B'][i],fmt(m.mean),range(m.ci),fmt(m.worst),m.pass_rate==null?'—':pct(m.pass_rate)];
    });
    const sign=r.metric==='throughput'?'≥':'≤';
    const unit=goals[r.metric];
    const summary=`${n} 组配对  ${unit} 均值差 ${fmt(s.delta.mean)}  95% 区间 ${range(s.delta.ci)}  达标 ${sign} ${fmt(r.target)}`;
    el('Body').innerHTML=`<h4>${esc(unit)}  配对统计</h4><p>A  ${esc(record.a.name)}<br>B  ${esc(record.b.name)}</p>
      <div class="ax-row">${select('Series','观察',{delta:'差值 A − B',a:'方案 A',b:'方案 B'})}
      ${select('Shape','图形',{hist:'直方图',box:'箱线图',cdf:'累计分布'})}</div>
      ${chart}
      ${table(['方案','均值','均值 95% 区间','最差值','达标比例'],tableRows)}
      <p>${n} 组共同种子  ${r.matched} 组输入标识相同  目标 ${sign} ${fmt(r.target)}<br>达标比例 95% Wilson 区间  A ${range(s.a.pass_interval)}  B ${range(s.b.pass_interval)}</p>
      <p>按种子逐次统计，均值区间使用 Student t。差值区间按每组 A − B 计算。</p>
      <h4>回到本次观测</h4><div class="ax-row"><button id="axLargest">差异最大</button><button id="axWorstA">A 最差</button><button id="axWorstB">B 最差</button></div>
      <label>配对记录<select id="axFrame">${options(Object.fromEntries(r.frames.map((f,i)=>[i,`第 ${i+1} 组  种子 ${f.seed}  A ${fmt(f.a)}  B ${fmt(f.b)}  Δ ${fmt(f.delta)}`])),record.frame??r.max_index)}</select></label>
      <div class="ax-row"><button id="axReplayA">复跑 A 并查看探针</button><button id="axReplayB">复跑 B 并查看探针</button></div>`;
    el('Series').value=record.series||'delta';el('Shape').value=record.plot||'hist';
    el('Series').onchange=el('Shape').onchange=distribution;distribution();
    el('Frame').onchange=()=>{record.frame=Number(el('Frame').value)};
    el('Frame').onchange();
    for(const [name,index] of [['Largest',r.max_index],['WorstA',s.a.worst_index],['WorstB',s.b.worst_index]]){
      el(name).onclick=()=>{el('Frame').value=String(index);el('Frame').onchange()};
    }
    ['A','B'].forEach((k,i)=>el('Replay'+k).onclick=()=>replay(r.documents[i],r.frames[record.frame].seed));
    return {title:'配对统计  '+unit,summary,metrics:{'A 均值':s.a.mean,'B 均值':s.b.mean,'均值差':s.delta.mean,'区间下限':s.delta.ci[0],'区间上限':s.delta.ci[1],'A 达标比例':s.a.pass_rate,'B 达标比例':s.b.pass_rate}};
  }
  function adaptive(){
    const r=record.result,g=r.grids[r.selected],v=r.verification;
    const scale=r.scale==='eb'?'Eb/N₀':'Es/N₀';
    const reason={time:'达到时长上限',resolved:'完成初筛与加密',budget:'用完运行预算'}[r.stop];
    const label=r.verified?'独立复验通过':v?.trials===record.settings.verify?'待调整后复验':'待完成复验';
    const summary=`${g.label}  ${scale} ${fmt(r.db)} dB  ${label}  复验 BER ${fmt(v?.metrics.ber)}  运行 ${r.completed}/${r.budget} 次`;
    const rows=r.grids.map(z=>{
      const s=z.sensitivity;
      return [z.label,fmt(z.threshold?.db),z.threshold?range(z.threshold.bracket):'范围外',fmt(z.gain_db),
        s?range([s.lo,s.hi]):'—',fmt(s?.slope)];
    });
    const lists=r.grids.map(z=>`<details><summary>${esc(z.label)}  ${z.points.length} 个测点  Es/N₀ 偏移 ${fmt(z.offset)} dB</summary>
      ${table(['dB','阶段','追加次数','BER','95% 区间','有效吞吐','约束'],z.points.map(p=>[
        fmt(p.db),p.stage==='refine'?'临界加密':'初筛',Math.max(0,p.trials-record.settings.trials),fmt(p.metrics.ber),
        range(p.metrics.ber_interval),fmt(p.metrics.throughput),p.feasible?'通过':'待调整']))}</details>`).join('');
    const checks=Object.entries(r.limits).map(([key,value])=>[goals[key],(key==='throughput'?'≥ ':'≤ ')+fmt(value),fmt(v?.metrics[key])]);
    if(r.objective!=='db'&&!(r.objective in r.limits))checks.push([goals[r.objective],'优先',fmt(v?.metrics[r.objective])]);
    const verify=v?`<p>独立种子 ${v.seeds[0]} 至 ${v.seeds.at(-1)}  共 ${v.trials} 次  ${v.metrics.bit_errors} / ${v.metrics.bit_count} bit<br>
      BER 95% 区间 ${range(v.metrics.ber_interval)}</p>
      ${table(['验收指标','目标','实测'],checks)}`:'';
    el('Body').innerHTML=`<h4>${esc(label)}  ${esc(objectives[r.objective])}</h4>
      <p>A  ${esc(record.a.name)}${record.b?'<br>B  '+esc(record.b.name):''}</p>
      <p>${esc(summary)}<br>${esc(reason)}  ${fmt(r.elapsed)} s  BER 按${r.criterion==='upper'?' 95% 区间上界':'实测值'}验收</p>
      ${chart}${verify}<div class="ax-row"><button id="axReplay">载入测点并查看探针</button></div>
      <h4>门限与敏感性  dB</h4>${table(['方案','目标门限','实测区间','编码增益','最敏感区间','ΔBER/dB'],rows)}
      <p>门限按实测 BER 跨越目标处线性插值。最敏感区间取相邻点间 BER 斜率绝对值最大处。${record.settings.strategy==='coding'?'增益为未编码门限减去该方案门限。':''}</p>
      ${lists}`;
    const max=Math.max(r.limits.ber,...r.grids.flatMap(z=>z.points.map(p=>p.metrics.ber_interval[1])))*1.05;
    const {c,x,y,line,label:legend}=drawChart('BER 对 '+scale+' / dB',record.settings.low,record.settings.high,0,max);
    c.setLineDash([4,4]);line([70,y(r.limits.ber)],[570,y(r.limits.ber)],'#884523');c.setLineDash([]);
    r.grids.forEach((z,i)=>{
      legend(z.label,220+125*i,24,'left',colors[i]);
      z.points.forEach((p,j)=>{
        const pos=[x(p.db),y(p.metrics.ber)];
        if(j){const q=z.points[j-1];line([x(q.db),y(q.metrics.ber)],pos,colors[i],2)}
        line(...p.metrics.ber_interval.map(t=>[x(p.db),y(t)]),colors[i]);
        c.beginPath();c.arc(...pos,3,0,Math.PI*2);c.fillStyle=colors[i];c.fill();
      });
    });
    el('Replay').onclick=()=>replay(r.document,v?.seeds[0]??r.seed);
    const metrics={dB:r.db,'运行次数':r.completed,'复验通过':Number(r.verified)};
    if(v)metrics.BER=v.metrics.ber;
    for(const z of r.grids)if(z.gain_db!=null)metrics[z.label+' 增益 dB']=z.gain_db;
    return {title:'自适应实验  '+objectives[r.objective],summary,metrics};
  }
  function withSeed(raw,seed){
    const doc=experimentDoc(raw);
    (doc.graph?doc.graph.globals:doc.program).seed=seed;
    return doc;
  }
  function replay(raw,seed){
    return task(async()=>{
      const doc=withSeed(raw,seed);
      await ctx.restoreDocument(doc,true);
      await ctx.runDocument(doc);
      const block=doc.program.blocks.find(b=>b.kind==='awgn')||doc.program.blocks.at(-2);
      if(block&&!doc.graph)core.selectBlock(block.id);
      ctx.layout.showProbe();
      if(!byId('caPanel').hidden)byId('caClose').click();
      panel.close();status('复跑完成  种子 '+seed);
      byId('communicationsPanel').scrollIntoView({block:'start'});
      core.status('已复跑  '+doc.name+'  种子 '+seed);
    },'正在复跑到画布…');
  }
  function display(details){
    record=details;
    const info=isPair()?paired():adaptive();
    el('Actions').hidden=false;
    const r=details.result;
    status('完成 '+r.completed+' 次运行  '+fmt(r.elapsed)+' s'+(r.stop==='time'?'  已到时长上限':''));
    el('Pin').onclick=()=>task(async()=>{
      const document=isPair()?withSeed(r.documents[record.series==='b'?1:0],r.frames[record.frame].seed):
        withSeed(r.document,r.verification?.seeds[0]??r.seed);
      await window.communicationNotebook.add({kind:'analysis',...info,document,details:record,image:el('Plot').toDataURL('image/png')});
      status('已记入实验手册。');
    },'正在记录实验…');
    el('Export').onclick=()=>core.download('统计与自适应实验.json',JSON.stringify(record,null,2),'application/json');
    if(matchMedia('(max-width:800px)').matches)el('Body').scrollIntoView({block:'start'});
  }
  window.openCommunicationAnalysis=open;
  window.restoreCommunicationAnalysis=async details=>{
    const settings=details.settings;
    await open(settings.mode,{a:details.a,b:details.b,...settings});
    const map={seconds:'Seconds',target:'Target',trials:isPair()?'Pairs':'Trials',scale:'Scale',budget:'Budget',low:'Low',high:'High',
      step:'Step',verify:'Verify',criterion:'Criterion',throughput:'Throughput',latency_ms:'Latency',evm_percent:'Evm',resources:'Resources'};
    for(const [k,id] of Object.entries(map))if(k in settings)el(id).value=settings[k]??'';
    display(clone(details));
  };
};
