/* The source, detector and all comparison receivers share one immutable recording. */
window.createCommunicationCapture=function(core,lab){
  'use strict';
  const dialog=document.createElement('dialog'),esc=v=>core.esc(String(v)),el=id=>dialog.querySelector('#cc'+id);
  const fmt=x=>Number.isFinite(x)?String(Number(x.toPrecision(5))):'—', pct=x=>Number.isFinite(x)?fmt(x*100)+'%':'—';
  const schemes={qpsk:'QPSK',bpsk:'BPSK',psk8:'8PSK',qam16:'16QAM',qam64:'64QAM',ook:'OOK',ask2:'2ASK',ask4:'4ASK',
    fsk2:'BFSK',fsk4:'4FSK',msk:'MSK',ofdm:'OFDM',am:'AM',dsb:'DSB-SC',fm:'FM'};
  const opts=items=>Object.entries(items).map(([key,label])=>`<option value="${esc(key)}">${esc(label)}</option>`).join('');
  const button=(id,title,extra='')=>`<button type="button" id="cc${id}" ${extra}>${title}</button>`;
  const choice=(id,title,items)=>`<label>${title}<select id="cc${id}">${opts(items)}</select></label>`;
  const input=(id,title,n='',min='',step='any')=>`<label>${title}<input id="cc${id}" type="number" min="${min}" step="${step}" value="${n}" placeholder="自动"></label>`;
  const fields={center:'选频中心 / Hz',bandwidth:'带宽 / Hz',cfo:'频偏 / Hz',phase:'初相 / °',sps:'每符号采样',baud:'符号率 / Baud',
    start:'定时起点 / 点',spacing:'频移间隔 / Hz',nfft:'FFT 点数',cp:'循环前缀',frame_bits:'帧长 / bit',bit_offset:'帧起点 / bit'};
  const pages={identify:'调制识别',receiver:'接收机对照',frame:'帧结构',scratch:'Scratch 方案'};
  dialog.id='cmCapture';dialog.setAttribute('aria-labelledby','ccTitle');
  dialog.innerHTML=`<header><h3 id="ccTitle">📡 自主接收实验室</h3><span id="ccStatus" role="status"></span>${button('Close','返回')}</header>
    <div class="cc-layout"><aside>
      <h4>🌊 录波与采样</h4>
      <label>信号来源<select id="ccSource"></select></label>
      <div id="ccExamples">${choice('Demo','样例制式',schemes)}</div>
      <div id="ccFiles" hidden><label>CSV  TXT  WAV  二进制 I/Q  SigMF<input type="file" multiple id="ccFile"></label>
      ${choice('Type','二进制格式',{cf32:'Float32',cf64:'Float64',ci16:'Int16',ci8:'Int8'})}
      ${choice('Endian','字节顺序',{le:'小端',be:'大端'})}
      <div class="cc-two">${input('ColI','I 列',1,1,1)}${input('ColQ','Q 列  0 为实数',2,0,1)}</div></div>
      <div class="cc-two">${input('Rate','采样率 / Hz',8000,16)}${input('Offset','窗口起点 / 点',0,0,1)}
      ${input('Count','窗口长度 / 点','',32,1)}<label class="cc-check"><input id="ccAnalytic" type="checkbox">实信号转解析</label></div>
      <div class="cc-row">${button('Preview','预览采样')}${button('Run','🐳 自动接收','class="cc-primary"')}</div>
      <details id="ccOptions"><summary>同步与接收参数</summary>
      ${choice('scheme','制式',{'':'自动识别',...schemes})}
      <div class="cc-two">${Object.entries(fields).map(([key,val])=>input(key,val)).join('')}</div>
      ${choice('timing','定时',{'':'自动',0:'分段积分',1:'Gardner',2:'Mueller and Müller'})}
      ${choice('eq','均衡',{'':'自动',0:'直通',1:'CMA',2:'MMA',3:'LMS',4:'NLMS',5:'RLS',6:'DFE'})}
      ${choice('pll','载波环',{'':'自动',0:'固定相位',1:'Costas / PLL'})}
      <label>已知参考信息位<textarea id="ccReference" rows="2" placeholder="可选  0 和 1" maxlength="65536"></textarea></label>
      <div class="cc-row">${button('Reset','恢复自动')}${button('Retry','应用并重测')}</div></details>
      <div id="ccHistory"></div>
    </aside><section class="cc-sheet">
      <div id="ccInfo"></div>
      <canvas id="ccPlot" width="1100" height="374" aria-label="录波频谱与接收观测"></canvas>
      <div class="cc-row" id="ccPlotActions">${button('Wave','采样波形')}${button('Cloud','接收结果')}${button('Send','📟 接入仪器')}</div>
      <nav>${Object.entries(pages).map(([key,val])=>button(key,val)).join('')}</nav>
      <div id="ccBody"></div>
      <div id="ccTools" class="cc-row">${button('Apply','🪸 应用到画布','class="cc-primary"')}${button('Branch','生成接收分支')}${button('Note','📌 记入手册')}${button('Export','导出工程')}</div>
    </section></div>`;
  core.root.append(dialog);
  let data,source,menu=[],archive=[],page='identify',display='wave',running=false;
  const num=id=>Number(el(id).value);
  const table=(heads,rows)=>`<div class="cc-table"><table><thead><tr>${heads.map(h=>'<th>'+h+'</th>').join('')}</tr></thead>
    <tbody>${rows.map(row=>'<tr>'+row.map(cell=>'<td>'+cell+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
  function message(text,error=false){
    el('Status').textContent=text;
    el('Status').classList.toggle('cc-error',error);
  }
  async function task(fn){
    if(running)return;
    running=true;dialog.querySelector('.cc-layout').inert=true;
    try{await fn()}catch(e){message(e.message,true)}finally{running=false;dialog.querySelector('.cc-layout').inert=false}
  }
  function sources(){
    menu=[];
    function add(title,p){menu.push({title,...p})}
    add('试验录波',{type:'demo'});add('本地文件',{type:'file'});
    if(source)add('当前采样  '+source.name,{recording:source});
    const frozen=window.communicationCapture?.();
    frozen?.channels.forEach((ch,i)=>add('仪器 '+String.fromCharCode(i+65)+'  '+ch.label,{recording:{
      i:ch.i,q:ch.q,name:ch.label,sample_rate:frozen.sample_rate??ch.sample_rate}}));
    const rows=window.CommunicationMeasurements.observations(lab.observations(),lab.meta());
    for(const o of rows)if(o.count>=32 && o.domain!=='比特')add('积木  '+o.label+'  '+o.count+' 点',{node:o});
    const record=lab.record();
    for(const [group,r] of [['板端回读',record?.result],['电脑参考',record?.reference]]){
      const trace=r?.trace||r;
      for(const step of record?.project?.steps||[]){
        const values=trace?.nodes?.[step.id];
        if(!(values?.length>=32))continue;
        const wave=trace.wave,complex=Array.isArray(values[0]),label=group+'  '+step.label;
        const rate=wave && (/rrc|wave|adc|dac/.test(step.kind)?wave.measured_sample_rate||wave.rate*wave.sps:wave.measured_symbol_rate||wave.rate);
        add(label,{recording:{i:complex?values.map(v=>v[0]):values,q:complex?values.map(v=>v[1]):undefined,sample_rate:rate,name:label}});
      }
    }
    archive.forEach((recording,i)=>add('最近 '+(i+1)+'  '+recording.name,{recording}));
    el('Source').innerHTML=opts(menu.map(x=>x.title));
  }
  function sync(){
    const item=menu[num('Source')];
    el('Files').hidden=item.type!=='file';
    el('Examples').hidden=item.type!=='demo';
    el('Rate').value=item.recording?.sample_rate||item.node?.sample_rate||8000;
    el('Rate').disabled=item.type==='demo';
    el('Count').value='';el('Offset').value=0;
  }
  function reset(){
    for(const k of [...Object.keys(fields),'scheme','timing','pll','eq','Reference'])el(k).value='';
    el('Analytic').checked=false;
  }
  function settings(){
    const cfg={};
    for(const k of [...Object.keys(fields),'scheme','timing','pll','eq']){
      if(el(k).value!=='')cfg[k]=k==='scheme'?el(k).value:k==='pll'?Boolean(num(k)):num(k);
    }
    return cfg;
  }
  async function payload(){
    const item=menu[num('Source')],sample_rate=num('Rate'),offset=num('Offset'),count=num('Count');
    const p={offset,count};
    if(item.type==='demo')return {...p,demo:el('Demo').value};
    if(item.type==='file'){
      const chosen=[...el('File').files],meta=chosen.find(a=>a.name.endsWith('.sigmf-meta')),file=chosen.find(a=>a!==meta);
      if(!file)throw Error('请选择数据文件。');
      if(file.size>8*1024*1024)throw Error('请选择 8 MiB 以内的录波。');
      const bytes=new Uint8Array(await file.arrayBuffer()),parts=[];
      for(let j=0;j<bytes.length;j+=8192)parts.push(String.fromCharCode(...bytes.subarray(j,j+8192)));
      return {...p,file:{data:btoa(parts.join('')),name:file.name,sample_rate,metadata:meta?JSON.parse(await meta.text()):null,
        i_column:num('ColI'),q_column:num('ColQ'),datatype:el('Type').value+'_'+el('Endian').value}};
    }
    if(item.recording)return {...p,recording:{...item.recording,sample_rate}};
    const v=item.node;
    if(!v.job_id)return {...p,recording:{i:v.i,q:v.q,name:v.label,sample_rate}};
    const i=[],q=[];
    const end=Math.min(v.count,offset+(count||16384));
    for(let start=offset;start<end;start+=1024){
      const row=await lab.request('window',{id:v.job_id,block_id:v.id,offset:start,count:Math.min(1024,end-start),branch:v.branch});
      i.push(...row.i);q.push(...row.q);
    }
    return {recording:{i,q,name:v.label,sample_rate}};
  }
  function samples(record){
    if(record.i)return {i:record.i,q:record.q||Array(record.i.length).fill(0)};
    const a=new Float32Array(Uint8Array.from(atob(record.data),c=>c.charCodeAt(0)).buffer),i=[],q=[];
    for(let k=0;k<a.length;k+=2){i.push(a[k]);q.push(a[k+1])}
    return {i,q};
  }


  function draw(){
    const canvas=el('Plot'),ctx=canvas.getContext('2d'),s=data.spectrum;
    ctx.fillStyle='#07334a';ctx.fillRect(0,0,1100,374);
    ctx.font='600 20px "Microsoft YaHei",sans-serif';
    function grid(x,w,title){
      ctx.strokeStyle='#285468';ctx.lineWidth=1;
      for(let i=0;i<=8;i++){
        ctx.beginPath();ctx.moveTo(x+w*i/8,53);ctx.lineTo(x+w*i/8,320);ctx.stroke();
      }
      for(let i=0;i<=6;i++){
        ctx.beginPath();ctx.moveTo(x,53+267*i/6);ctx.lineTo(x+w,53+267*i/6);ctx.stroke();
      }
      ctx.fillStyle='#b8f4ee';ctx.fillText(title,x,33);
    }
    function line(x,w,values,low,high,color){
      ctx.beginPath();
      values.forEach((v,i)=>ctx.lineTo(x+w*i/Math.max(1,values.length-1),320-267*(v-low)/(high-low||1)));
      ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke();
    }
    const top=Math.ceil(Math.max(...s.db)/10)*10,bottom=Math.min(top-20,Math.floor(s.noise_db/10)*10);
    grid(62,552,'功率谱密度  dB/Hz');
    ctx.fillStyle='#b3d8de';ctx.font='17px monospace';
    ctx.fillText(top,11,64);ctx.fillText(bottom,11,320);
    ctx.fillText(fmt(s.hz[0])+' Hz',62,351);ctx.fillText('0',334,351);
    ctx.textAlign='right';ctx.fillText(fmt(s.hz.at(-1))+' Hz',614,351);ctx.textAlign='left';
    line(62,552,s.db.map(v=>Math.max(bottom,v)),bottom,top,'#6ff5d5');
    if(data.symbols && display==='cloud'){
      grid(665,404,'接收星座  '+data.labels[data.selected]);
      const {i,q}=data.symbols,scale=122/Math.max(.01,...i.map(Math.abs),...q.map(Math.abs));
      ctx.strokeStyle='#5b8b9d';
      for(const radius of [42,84,126]){ctx.beginPath();ctx.arc(867,186.5,radius,0,2*Math.PI);ctx.stroke()}
      ctx.fillStyle='#ffca83c9';i.forEach((v,k)=>ctx.fillRect(865+v*scale,184.5-q[k]*scale,4,4));
      ctx.fillText(i.length+' 个符号   I / Q',665,351);
    }else{
      const recovered=display==='cloud'&&data.demodulated;
      const {i,q}=samples(data.recording);
      const trace=(recovered||i).slice(0,512),quad=q.slice(0,512),scale=Math.max(1e-10,...trace.map(Math.abs),...(recovered?[]:quad.map(Math.abs)));
      grid(665,404,recovered?'解调波形':'录波   I 青色   Q 橙色');
      line(665,404,trace,-scale,scale,'#70eddd');
      if(!recovered)line(665,404,quad,-scale,scale,'#ffbc75');
      ctx.fillStyle='#b3d8de';ctx.fillText('前 '+trace.length+' 点',665,351);
    }
  }
  const badges=r=>`<div class="cc-values"><b>${esc(r.recording.name)}</b><span>${r.recording.count} 点</span><span>${fmt(r.recording.sample_rate)} Hz</span>
    <span>中心 ${fmt(r.spectrum.center_hz)} Hz</span><span>99% 带宽 ${fmt(r.spectrum.bandwidth_hz)} Hz</span>
    <span>噪声底 ${fmt(r.spectrum.noise_db)} dB/Hz</span><span>估测 SNR ${fmt(r.spectrum.snr_db)} dB</span></div>`;
  function bands(r){
    return `<details><summary>频段与突发窗口  ${r.spectrum.bands.length} 个频段  ${r.spectrum.bursts.length} 段采样</summary>
      ${table(['中心 / Hz','带宽 / Hz','选频'],r.spectrum.bands.map((b,i)=>[fmt(b.center_hz),fmt(b.bandwidth_hz),`<button data-band="${i}">提取频段</button>`]))}
      <div class="cc-row">${r.spectrum.bursts.map(([a,b])=>`<button data-start="${a}" data-count="${b-a}">截取 ${a} 至 ${b-1}</button>`).join('')}</div></details>`;
  }
  function identify(r){
    return `<h4>调制候选  ${r.identified==='unknown'?'信号特征较弱  请复核':r.labels[r.identified]}</h4>
      <p>按接收样本与模型的匹配分排序。点选候选制式重新验证。</p>
      ${table(['候选','匹配分','符号率 / Baud','频偏 / Hz','识别依据'],r.candidates.map(v=>[
        `<button data-scheme="${v.scheme}" aria-pressed="${v.scheme===r.selected}">${v.label}</button>`,
        `<meter min="0" max="1" value="${v.score}"></meter> ${v.score.toFixed(3)}`,
        ['am','dsb','fm'].includes(v.scheme)?'—':fmt(r.recording.sample_rate/(v.scheme==='ofdm'?v.nfft+v.cp:v.sps)),fmt(v.cfo),esc(v.reason)]))}
      <p>归一化四阶累积量幅值 ${fmt(r.metrics.cumulant4)}  相位按星座对称周期估计。可在接收参数中手动补偿相位。</p>`;
  }
  function receiver(r){
    if(!r.decision)return `<h4>${r.labels[r.selected]} 解调</h4><p>恢复波形均方根 ${fmt(r.metrics.rms)}  采样率 ${fmt(r.recording.sample_rate)} Hz</p>`;
    const d=r.decision;
    return `<h4>同一录波  前 ${r.trial_count} 点对照</h4>
      ${table(['接收方案','综合分','判决 EVM','残差 / Hz','稳定占比','软可靠性','帧一致率','CRC','参考 BER','距离计算','耗时 / ms'],
      r.receivers.map((v,i)=>[`<button data-trial="${i}" aria-pressed="${v.selected}">${esc(v.name)}</button>`,fmt(v.score),fmt(v.evm_percent)+'%',fmt(v.residual_hz),
        pct(v.stability),pct(v.reliability),pct(v.consistency),pct(v.crc_rate),pct(v.ber),v.distance_count,fmt(v.elapsed_ms)]))}
      <h4>全段复跑  ${esc(d.name)}</h4><p>输出 ${d.count} 位  参考对照 ${d.compared} 位  判决参考 EVM ${fmt(d.evm_percent)}%</p>
      <div class="cc-bars" aria-label="分段 EVM">${d.convergence.map((v,i)=>`<i title="第 ${i+1} 段  ${fmt(v)}%" style="height:${Math.max(2,100*v/Math.max(...d.convergence,1e-6))}%"></i>`).join('')}</div>
      <small>分段判决 EVM 随时间变化  峰值 ${fmt(Math.max(...d.convergence))}%</small>
      <p>综合分结合判决残差、稳定占比、LLR 可靠性、CRC 和已知参考 BER。可点击方案切换全段接收机。</p>`;
  }
  function frame(r){
    const f=r.frame;
    if(!f)return '<p>模拟录波在接收结果中查看解调波形。</p>';
    const intervals=rows=>rows.map(([a,b])=>a+'–'+(b-1)).join('  ')||'—';
    return `<h4>帧结构假设  ${f.period?f.period+' bit':'单段分析'}</h4>
      <p>完整帧 ${f.frames}  候选周期 ${f.repeat_candidates.map(v=>v.bits+' bit ('+pct(v.match)+')').join('  ')||'—'}</p>
      <p>前导候选 ${f.preamble||'—'}<br>固定位 ${intervals(f.fixed)}<br>可变位 ${intervals(f.variable)}  位置从 0 起</p>
      <details><summary>解调比特流  前 65536 位以内</summary><code>${r.bits}</code></details>
      <p>按 CRC 命中数与可打印比例排列。帧长和偏移可手动设置。</p>
      ${table(['偏移 / bit','位序','CRC 命中','长度字段候选','十六进制与文本预览'],f.formats.map(v=>[
        v.offset,v.byte_order==='big'?'高位在前':'低位在前',Object.entries(v.crc).map(([k,n])=>k+' '+n+'/'+v.frames).join(' ')||'—',
        v.length_bytes.join(' ')||'—',`<code>${esc(v.hex)}</code><br><code>${esc(v.text)}</code>`]))}`;
  }
  function scratch(r){
    return `<h4>接收链路预览</h4><div class="cc-blocks">${r.program.blocks.map(b=>`<span>${esc(core.get().definitions[b.kind].label)}</span>`).join('')}</div>
      <p>“应用到画布”载入当前全段接收方案。“生成接收分支”将所选方案与排名靠前的候选共用一份原始录波，最多四路。进入画布后可继续编辑、运行、撤销与保存。</p>`;
  }
  function render(){
    const r=data;
    el('Info').innerHTML=badges(r)+bands(r);
    el('Tools').hidden=!r.program;
    el('Branch').hidden=!(r.receivers?.length>1);
    el('Cloud').hidden=!r.program;
    dialog.querySelector('nav').hidden=!r.program;
    for(const key of Object.keys(pages))el(key).setAttribute('aria-pressed',String(page===key));
    if(!r.program){
      el('Body').innerHTML='<p>在频段与突发窗口中点选采样，或使用自动接收分析整段录波。</p>';
    }else{
      const m=r.metrics;
      for(const key in fields)el(key).placeholder=fmt(key==='baud'?m.baud:r.settings[key]);
      const headline=`<p class="cc-summary"><b>${r.labels[r.selected]}</b>  ${m.baud?fmt(m.baud)+' Baud  ':''}频偏 ${fmt(m.cfo_hz)} Hz  初相 ${fmt(m.phase_deg)}°  ${r.decision?'判决参考 EVM '+fmt(m.evm_percent)+'%':''}</p>`;
      el('Body').innerHTML=headline+({identify,receiver,frame,scratch})[page](r);
    }
    draw();
  }


  async function analyze(p,preview=false,tab='identify'){
    message(preview?'正在读取采样…':'正在识别与验证接收机…');
    const result=await lab.request('capture',{...p,preview,settings:settings(),reference:el('Reference').value.trim()});
    if(source && (p.demo||p.file||p.offset||p.count||source.name!==result.recording.name))archive=[source,...archive].slice(0,4);
    data=result;source=data.recording;
    sources();el('Source').value='2';sync();el('Analytic').checked=false;
    display=preview?'wave':'cloud';page=tab;
    render();
    message(preview?'采样已载入':data.decision?'已验证 '+data.receivers.length+' 套接收方案':'已完成模拟解调');
  }
  function rerun(tab=page){return analyze({recording:source},false,tab)}
  function project(branches=false){
    const p=data.program,doc={document_schema:2,name:'自主接收  '+data.labels[data.selected],program:p};
    if(branches){
      const receivers=[...data.receivers].sort((a,b)=>Number(b.selected)-Number(a.selected));
      doc.branches=receivers.slice(0,4).map(r=>({name:r.name,program:{...p,blocks:[p.blocks[0],...r.steps]}}));
      doc.activeBranch=0;
    }
    return doc;
  }
  function apply(branches){
    return task(async()=>{
      const checked=await lab.request('document-check',{document:project(branches)});
      core.applyDocument(checked.document);
      dialog.close();
      core.status('自主接收工程已载入  点击旗帜运行');
    });
  }
  async function open(recording){
    if(!dialog.open)dialog.showModal();
    reset();sources();
    el('Source').value=recording?.demo?'0':source?'2':'0';
    sync();
    if(recording?.demo)el('Demo').value=recording.demo;
    if(!recording && data){render();return}
    const p=recording?.demo?recording:recording?{recording}:{demo:el('Demo').value};
    return task(()=>analyze(p));
  }
  function restore(details,doc){
    if(!dialog.open)dialog.showModal();
    reset();
    el('Reference').value=details.reference||'';
    const rec=doc.program.blocks[0].params;
    const recording={name:rec.name,data:rec.data,sample_rate:rec.rate_hz};
    for(const [k,v] of Object.entries(details.settings)){
      if(el(k))el(k).value=k==='pll'?Number(v):v;
    }
    return task(()=>analyze({recording},false,details.page||'identify'));
  }
  window.CommunicationCapture={open,restore};
  el('Source').onchange=()=>{sync();reset()};
  el('Demo').onchange=reset;
  el('Close').onclick=()=>dialog.close();
  el('Reset').onclick=()=>{reset();message('下次测量将自动估计参数')};
  el('Preview').onclick=()=>task(async()=>analyze(await payload(),true));
  el('Run').onclick=()=>task(async()=>analyze({...await payload(),analytic:el('Analytic').checked}));
  el('Retry').onclick=()=>task(async()=>analyze({...await payload(),analytic:el('Analytic').checked},false,'receiver'));
  el('Wave').onclick=()=>{display='wave';draw()};
  el('Cloud').onclick=()=>{display='cloud';draw()};
  el('Send').onclick=()=>task(async()=>{
    const values=samples(source);
    await window.receiveCommunicationCapture({sample_rate:source.sample_rate,scheme:data.selected||'analog',
      sps:Math.max(1,Math.min(256,Math.round(data.settings?.sps||1))),
      channels:[{i:values.i.slice(0,8192),q:values.q.slice(0,8192),label:source.name}]});
    dialog.close();
  });
  el('Apply').onclick=()=>apply(false);
  el('Branch').onclick=()=>apply(true);
  el('Note').onclick=()=>task(async()=>{
    const m=data.metrics;
    await window.communicationNotebook.add({kind:'capture',title:project().name,document:project(),metrics:m,
      summary:`${source.name}  ${source.count} 点  采样率 ${source.sample_rate} Hz  ${data.labels[data.selected]}  频偏 ${fmt(m.cfo_hz)} Hz  ${data.decision?'判决 EVM '+fmt(m.evm_percent)+'%  '+data.decision.name:'波形 RMS '+fmt(m.rms)}`,
      details:{settings:data.settings,page,reference:el('Reference').value.trim(),candidates:data.candidates,receivers:data.receivers},
      image:el('Plot').toDataURL('image/png')});
    message('已记入实验手册');
  });
  el('Export').onclick=()=>core.download('diting-'+data.selected+'-receiver.json',JSON.stringify(project(),null,2),'application/json');
  for(const key in pages)el(key).onclick=()=>{page=key;render()};
  dialog.addEventListener('click',e=>{
    const a=e.target.closest('button')?.dataset;
    if(!a)return;
    if(a.band!=null){
      const b=data.spectrum.bands[Number(a.band)];
      el('center').value=b.center_hz;el('bandwidth').value=b.bandwidth_hz;
      el('Options').open=true;task(()=>rerun('identify'));
    }else if(a.start!=null){
      el('Source').value='2';sync();
      el('Offset').value=a.start;el('Count').value=a.count;
      task(async()=>analyze(await payload()));
    }else if(a.scheme){
      el('scheme').value=a.scheme;
      task(()=>rerun('receiver'));
    }else if(a.trial!=null){
      const trial=data.receivers[Number(a.trial)];
      for(const key of ['timing','eq','pll'])el(key).value=Number(trial[key]);
      task(()=>rerun('receiver'));
    }
  });
};
