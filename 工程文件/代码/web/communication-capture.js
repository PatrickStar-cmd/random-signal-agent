/* Local recording index. Dataset coordinates include core:offset, stream coordinates also include dropped samples. */
window.CaptureWindows=(()=>{
  'use strict';
  const limit=262144;
  function index(file,metadata,format){
    const main=metadata?.global;
    if(metadata && (!main || !(main['core:sample_rate']>=16) || main['core:sample_rate']>1e9 || (main['core:num_channels']??1)!==1))
      throw Error('请选择标有采样率的单通道 SigMF 录波。');
    const type=main?main['core:datatype']:format;
    const match=/^(cf32|cf64|ci16|ci8)_(le|be)$/.exec(type==='ci8'?'ci8_le':type);
    if(!match)throw Error('录波格式支持 cf32、cf64、ci16 和 ci8。');
    const stride={cf32:8,cf64:16,ci16:4,ci8:2}[match[1]];
    const integer=v=>{
      if(!Number.isSafeInteger(v)||v<0)throw Error('录波索引需要非负整数。');
      return v;
    };
    const first=integer(main?.['core:offset']??0);
    const captures=metadata?.captures?.length?metadata.captures:[{'core:sample_start':first}];
    let skip=0;
    const segments=captures.map((info,i)=>{
      const start=integer(info['core:sample_start']),stream=integer(info['core:global_index']??start);
      skip+=integer(info['core:header_bytes']??0);
      return {id:i,start,stream,skip,hz:info['core:frequency']??0,time:info['core:datetime']||''};
    });
    const stop=integer(first+(file.size-skip-integer(main?.['core:trailing_bytes']??0))/stride);
    if(segments[0].start!==first)throw Error('首段起点需要与录波起点一致。');
    segments.forEach((s,i)=>{
      s.end=segments[i+1]?.start??stop;
      if(s.end<=s.start)throw Error('请检查采集段的起点与数据长度。');
      const prev=segments[i-1];
      s.gap=prev?s.stream-prev.stream-(s.start-prev.start):0;
      s.reset=!prev||s.gap!==0||s.hz!==prev.hz;
    });
    function at(point){
      const s=segments.findLast(s=>s.start<=point);
      if(!s||point>=s.end)throw Error('请选择录波范围内的采样起点。');
      return s;
    }
    const marks=(metadata?.annotations||[]).map(m=>{
      const start=integer(m['core:sample_start']),s=at(start);
      const end=m['core:sample_count']==null?s.end:start+integer(m['core:sample_count']);
      return {start,end:Math.min(end,stop),label:String(m['core:label']||m['core:comment']||'标注').slice(0,120)};
    });
    return {file,first,stop,stride,segments,marks,at,type:match[0],rate:main?.['core:sample_rate'],sha512:main?.['core:sha512']};
  }
  function encode(bytes){
    const parts=[];
    for(let i=0;i<bytes.length;i+=8192)parts.push(String.fromCharCode(...bytes.subarray(i,i+8192)));
    return btoa(parts.join(''));
  }
  async function read(info,start,width,windows=1){
    const {file,first,stride,at,type}=info;
    if(!Number.isSafeInteger(start)||!Number.isSafeInteger(width)||width<32||width*windows>limit)
      throw Error('每窗至少 32 点，连续接收合计最多 262144 点。');
    const head=at(start),slices=[];
    let point=start;
    // Assemble one receiver run before synchronization so filter and loop state survive window edges.
    for(let block=0;block<windows;block++){
      const end=Math.min(start+(block+1)*width,info.stop);
      while(point<end){
        const s=at(point);
        if(s!==head && s.reset)break;
        const next=Math.min(end,s.end);
        slices.push(file.slice((point-first)*stride+s.skip,(next-first)*stride+s.skip));
        point=next;
      }
      if(point<end||point===info.stop)break;
    }
    if(point-start<32)throw Error('本段剩余采样少于 32 点，请调整起点。');
    const next=point<info.stop?at(point):null;
    const location={name:file.name.slice(0,120),bytes:file.size,start,end:point,segment:head.id+1,stream:head.stream+start-head.start,
      gap:head.gap,center:head.hz,time:head.time,type,marks:info.marks.filter(m=>m.start<point&&m.end>start),
      boundary:next?.start===point&&next.reset};
    const blob=new Blob(slices);
    const suffix=' ['+start+', '+point+')';
    const payload={name:file.name.slice(0,120-suffix.length)+suffix,data:encode(new Uint8Array(await blob.arrayBuffer())),
      sample_rate:info.rate,center_hz:head.hz,datatype:type};
    if(info.sha512&&blob.size===file.size)payload.sha512=info.sha512;
    return {file:payload,location};
  }
  return {index,read,encode};
})();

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
  const windows=window.CaptureWindows;
  dialog.id='cmCapture';dialog.setAttribute('aria-labelledby','ccTitle');
  dialog.innerHTML=`<header><h3 id="ccTitle">📡 自主接收实验室</h3><span id="ccStatus" role="status"></span>${button('Close','返回')}</header>
    <div class="cc-layout"><aside>
      <h4>🌊 录波与采样</h4>
      <label>信号来源<select id="ccSource"></select></label>
      <div id="ccExamples">${choice('Demo','样例制式',schemes)}</div>
      <div id="ccFiles" hidden><label>CSV  TXT  WAV  二进制 I/Q  SigMF<input type="file" multiple id="ccFile"></label>
      <div id="ccFormat" class="cc-two">${choice('Type','二进制格式',{cf32:'Float32',cf64:'Float64',ci16:'Int16',ci8:'Int8'})}
      ${choice('Endian','字节顺序',{le:'小端',be:'大端'})}
      ${input('ColI','I 列',1,1,1)}${input('ColQ','Q 列  0 为实数',2,0,1)}</div>
      <div id="ccIndex" hidden>
      <small id="ccExtent"></small>
      <label>采集段<select id="ccSegment"></select></label>
      <label id="ccMarkRow">标注<select id="ccMark"></select></label>
      <div class="cc-row">${button('Previous','上一窗')}${choice('Span','连续接收',{1:'1 窗',2:'2 窗',4:'4 窗',8:'8 窗'})}${button('Next','下一窗')}</div>
      </div></div>
      <div class="cc-two">${input('Rate','采样率 / Hz',8000,16)}${input('Offset','窗口起点 / 点',0,0,1)}
      ${input('Count','窗口长度 / 点','',32,1)}<label class="cc-check"><input id="ccAnalytic" type="checkbox">实信号转解析</label></div>
      <div class="cc-row">${button('Preview','预览采样')}${button('Run','🐳 自动接收','class="cc-primary"')}</div>
      ${choice('Evaluation','评分方式',{independent:'独立盲测',guided:'参考辅助调试'})}
      <label>参考信息位<textarea id="ccReference" rows="2" placeholder="可选  接收完成后评分" maxlength="2097152"></textarea></label>
      <details id="ccOptions"><summary>同步与接收参数</summary>
      ${choice('scheme','制式',{'':'自动识别',...schemes})}
      <div class="cc-two">${Object.entries(fields).map(([key,val])=>input(key,val)).join('')}</div>
      ${choice('timing','定时',{'':'自动',0:'分段积分',1:'Gardner',2:'Mueller and Müller'})}
      ${choice('eq','均衡',{'':'自动',0:'直通',1:'CMA',2:'MMA',3:'LMS',4:'NLMS',5:'RLS',6:'DFE'})}
      ${choice('pll','载波环',{'':'自动',0:'固定相位',1:'Costas / PLL'})}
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
  let data,source,menu=[],archive=[],page='identify',display='wave',running=false,local;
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
        const rate=wave && (['board_rrc','wave_link','board_frame','board_clock','board_dc','board_iq','board_agc','board_fir','board_match'].includes(step.kind)?wave.measured_sample_rate||wave.rate*wave.sps:wave.measured_symbol_rate||wave.rate);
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
    if(item.type==='file' && local)showIndex();
  }
  function reset(){
    for(const k of [...Object.keys(fields),'scheme','timing','pll','eq','Reference'])el(k).value='';
    el('Analytic').checked=false;
    el('Evaluation').value='independent';setMode();
  }
  function setMode(){
    el('Reference').placeholder=el('Evaluation').value==='guided'?'选择接收方案时参与评分':'可选  接收完成后评分';
  }
  function selectSegment(start){
    const segment=local.at(start);
    el('Segment').value=segment.id;
    el('Offset').value=start;
    el('Previous').disabled=start<=local.first;
    el('Next').disabled=adjacent(start,1)>=local.stop;
  }
  function showIndex(){
    el('Index').hidden=!local;
    el('Format').hidden=!!local?.rate;
    el('Rate').disabled=!!local?.rate;
    if(!local)return;
    if(local.rate)el('Rate').value=local.rate;
    el('Extent').textContent=local.type+'  '+(local.stop-local.first).toLocaleString()+' 点  '+local.segments.length+' 段';
    el('Segment').innerHTML=opts(local.segments.map(s=>
      (s.id+1)+'  ['+s.start+', '+s.end+')'+(s.gap>0?'  缺 '+s.gap+' 点':'')+(s.hz?'  '+s.hz+' Hz':'')));
    el('MarkRow').hidden=!local.marks.length;
    el('Mark').innerHTML='<option value="">跳至标注</option>'+opts(local.marks.map(m=>m.start+'  '+m.label));
    el('Count').value=local.stop-local.first<=262144?local.stop-local.first:16384;
    el('Span').value=1;
    selectSegment(local.first);
  }
  async function loadIndex(){
    local=null;showIndex();
    el('Offset').value=0;el('Count').value='';
    const files=[...el('File').files];
    if(!files.length)return;
    const meta=files.find(f=>/\.sigmf-meta$/i.test(f.name)),file=files.find(f=>f!==meta);
    if(!file || files.length>(meta?2:1))throw Error('请选一个数据文件或一对 SigMF 数据和元数据文件。');
    if(!meta && /\.(csv|txt|wav|sigmf)$/i.test(file.name))return;
    const info=meta?JSON.parse(await meta.text()):null;
    if(meta && /\.sigmf-data$/i.test(file.name) && meta.name.slice(0,-4)!==file.name.slice(0,-4))
      throw Error('请选择同名的 SigMF 数据和元数据文件。');
    local=windows.index(file,info,el('Type').value+'_'+el('Endian').value);
    showIndex();
    message('已索引  '+file.name);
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
      const file=el('File').files[0];
      if(!file)throw Error('请选择数据文件。');
      if(!local)await loadIndex();
      if(local){
        const selection=await windows.read(local,offset,count||num('Count'),num('Span'));
        if(!local.rate)Object.assign(selection.file,{sample_rate,i_column:num('ColI'),q_column:num('ColQ')});
        return selection;
      }
      if(file.size>8*1024*1024)throw Error('长录波请选择二进制 I/Q 文件或配对的 SigMF 数据与元数据文件。');
      return {...p,file:{data:windows.encode(new Uint8Array(await file.arrayBuffer())),name:file.name,sample_rate,
        i_column:num('ColI'),q_column:num('ColQ')}};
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
  async function jump(start){
    selectSegment(start);
    return analyze(await payload(),true);
  }
  function adjacent(start,direction){
    const width=num('Count')*num('Span');
    if(direction===1){
      const end=Math.min(local.stop,start+width);
      const next=local.segments.find(s=>s.start>start&&s.reset&&s.start<end);
      return next?.start??end;
    }
    const segment=local.segments.findLast(s=>s.start<start&&s.reset);
    return Math.max(segment.start,start-width);
  }
  async function step(direction){
    el('Mark').value='';
    return jump(adjacent(num('Offset'),direction));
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
  function provenance(record){
    const w=record.location;
    if(!w)return '';
    const marks=w.marks.map(m=>esc(m.label+' ['+m.start+', '+m.end+')')).join('  ');
    return `<p class="cc-origin" title="采样 SHA-256  ${record.digest}">第 ${esc(w.segment)} 段  原始流 [${esc(w.stream)}, ${w.stream+w.end-w.start})
      ${w.center?'  射频 '+fmt(w.center)+' Hz':''} ${w.time?esc(w.time):''} ${w.boundary?'  已到采集断点':''}
      ${marks?'<br>'+marks:''}</p>`;
  }
  function bands(r){
    return `<details><summary>频段与突发窗口  ${r.spectrum.bands.length} 个频段  ${r.spectrum.bursts.length} 段采样</summary>
      ${table(['中心 / Hz','带宽 / Hz','选频'],r.spectrum.bands.map((b,i)=>[fmt(b.center_hz),fmt(b.bandwidth_hz),`<button data-band="${i}">提取频段</button>`]))}
      <div class="cc-row">${r.spectrum.bursts.map(([a,b])=>`<button data-start="${a}" data-count="${b-a}">截取 ${(r.recording.location?.start||0)+a} 至 ${(r.recording.location?.start||0)+b-1}</button>`).join('')}</div></details>`;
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
      <h4>全段复跑  ${esc(d.name)}</h4><p>输出 ${d.count} 位  判决参考 EVM ${fmt(d.evm_percent)}%</p>
      <div class="cc-bars" aria-label="分段 EVM">${d.convergence.map((v,i)=>`<i title="第 ${i+1} 段  ${fmt(v)}%" style="height:${Math.max(2,100*v/Math.max(...d.convergence,1e-6))}%"></i>`).join('')}</div>
      <small>分段判决 EVM 随时间变化  峰值 ${fmt(Math.max(...d.convergence))}%</small>
      <p>综合分结合判决残差、稳定占比、LLR 可靠性和 CRC。${r.evaluation==='guided'?'参考 BER 参与接收方案选择。':'接收方案与输出固定后独立评分。'}</p>`;
  }
  function score(r){
    const g=r.grade;
    if(!g)return '';
    const title=r.evaluation==='guided'?'参考辅助':'独立盲测';
    return `<div class="cc-grade" title="完整输出 SHA-256  ${r.bit_digest}"><b>${title}</b>
      ${g.expected?`<span>BER ${pct(g.ber)}</span><span>错误 ${g.errors} 位</span><span>覆盖 ${pct(g.coverage)}  ${g.compared}/${g.expected}</span>
      <span>缺失 ${g.missing} 位</span>${g.extra?'<span>多出 '+g.extra+' 位</span>':''}
      ${g.expected_frames?`<span>缺帧 ${g.lost_frames}/${g.expected_frames}</span><span>错帧 ${g.error_frames}</span><span>含缺帧 FER ${pct(g.frame_error_rate)}</span>`:''}`:'<span>使用接收端观测</span>'}
      ${g.first_error!=null?'<span>首错位置 '+g.first_error+' bit</span>':''}</div>`;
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
    el('Info').innerHTML=badges(r)+provenance(r.recording)+bands(r);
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
      el('Body').innerHTML=headline+score(r)+({identify,receiver,frame,scratch})[page](r);
    }
    draw();
  }


  async function analyze(p,preview=false,tab='identify'){
    message(preview?'正在读取采样…':'正在识别与验证接收机…');
    const {location,...request}=p,reference=el('Reference').value.trim();
    const result=await lab.request('capture',{...request,preview,settings:settings(),reference,evaluation:el('Evaluation').value});
    result.reference=reference;
    const previous=p.recording?.location;
    if(previous){
      const offset=p.offset||0,start=previous.start+offset,end=start+result.recording.count;
      result.recording.location={...previous,start,end,stream:previous.stream+offset,boundary:end===previous.end&&previous.boundary,
        marks:previous.marks.filter(m=>m.start<end&&m.end>start)};
      const suffix=' ['+start+', '+end+')';
      result.recording.name=previous.name.slice(0,120-suffix.length)+suffix;
      if(result.program)result.program.blocks[0].params.name=result.recording.name;
    }
    if(location)result.recording.location=location;
    const fromFile=location || (menu[num('Source')]?.type==='file' && p.recording===source && local);
    if(source && (p.demo||p.file||p.offset||p.count||source.name!==result.recording.name))archive=[source,...archive].slice(0,4);
    data=result;source=data.recording;
    sources();
    if(fromFile){
      el('Source').value='1';
      selectSegment(source.location.start);
      el('Next').disabled=source.location.end>=local.stop;
    }else{
      el('Source').value='2';sync();
    }
    el('Analytic').checked=false;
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
    if(!recording && data){sourcesForCurrent();render();return}
    reset();sources();
    el('Source').value=recording?.demo?'0':source?'2':'0';
    sync();
    if(recording?.demo)el('Demo').value=recording.demo;
    const p=recording?.demo?recording:recording?{recording}:{demo:el('Demo').value};
    return task(()=>analyze(p));
  }
  function sourcesForCurrent(){
    const active=num('Source');
    sources();
    el('Source').value=active===1&&local?'1':'2';
    if(el('Source').value==='2')sync();
  }
  function restore(details,doc){
    if(!dialog.open)dialog.showModal();
    reset();
    el('Reference').value=details.reference||'';
    el('Evaluation').value=details.evaluation||'guided';setMode();
    const rec=doc.program.blocks[0].params;
    const recording={name:rec.name,data:rec.data,sample_rate:rec.rate_hz,center_hz:rec.center_hz,location:details.location};
    for(const [k,v] of Object.entries(details.settings)){
      if(el(k))el(k).value=k==='pll'?Number(v):v;
    }
    return task(()=>analyze({recording},false,details.page||'identify'));
  }
  window.CommunicationCapture={open,restore};
  el('Source').onchange=()=>{sync();reset()};
  el('Evaluation').onchange=setMode;
  el('File').onchange=el('Type').onchange=el('Endian').onchange=()=>task(loadIndex);
  el('Segment').onchange=()=>task(()=>{el('Mark').value='';return jump(local.segments[num('Segment')].start)});
  el('Mark').onchange=()=>task(async()=>{
    if(!el('Mark').value)return;
    const m=local.marks[num('Mark')],size=Math.max(32,Math.min(262144,m.end-m.start));
    el('Count').value=size;el('Span').value='1';
    await jump(Math.max(local.first,Math.min(m.start,local.stop-size)));
  });
  el('Previous').onclick=()=>task(()=>step(-1));
  el('Next').onclick=()=>task(()=>step(1));
  el('Offset').onchange=el('Count').onchange=el('Span').onchange=()=>{
    if(local && num('Source')===1){
      try{selectSegment(num('Offset'))}catch(e){message(e.message,true)}
    }
  };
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
    const m=data.metrics,g=data.grade;
    await window.communicationNotebook.add({kind:'capture',title:project().name,document:project(),metrics:m,
      summary:`${source.name}  ${source.count} 点  采样率 ${source.sample_rate} Hz  ${data.labels[data.selected]}  频偏 ${fmt(m.cfo_hz)} Hz  ${data.decision?'判决 EVM '+fmt(m.evm_percent)+'%  '+data.decision.name:'波形 RMS '+fmt(m.rms)}`
        +(g?.expected?'  '+(data.evaluation==='guided'?'参考辅助':'独立盲测')+'  BER '+pct(g.ber)+'  覆盖 '+pct(g.coverage)+'  缺失 '+g.missing+' 位':''),
      details:{settings:data.settings,page,reference:data.reference,evaluation:data.evaluation,grade:g,bit_digest:data.bit_digest,
        location:source.location,digest:source.digest,candidates:data.candidates,receivers:data.receivers},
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
      if(num('Source')===1&&local && source.location){
        el('Span').value='1';el('Offset').value=source.location.start+Number(a.start);
      }else{
        el('Source').value='2';sync();el('Offset').value=a.start;
      }
      el('Count').value=a.count;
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
