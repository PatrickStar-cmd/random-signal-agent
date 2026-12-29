/* Every linked axis uses the payload coordinates stored in one immutable run. */
window.createCommunicationRigs=function(core,lab,ctx){
  'use strict';
  const groups={
    modulation:['调制解调','wave','cloud','eye','power','bits','errors'],
    sync:['同步','correlation','timing','phase','wave','eye','cloud','errors'],
    equalizer:['均衡','training','taps','eye','wave','error','cloud','errors'],
    coding:['编码','bits','errors','llr','syndrome','wave','cloud'],
    ofdm:['OFDM','channel','evm','wave','cloud','error','errors'],
    system:['系统性能','ber','fer','throughput','latency_ms','resources','errors','wave']
  };
  const dialog=document.createElement('dialog');
  dialog.id='rig66';
  dialog.setAttribute('aria-label','联合仪器');
  dialog.innerHTML=`<header><strong>⚓ 联合仪器</strong>
    <nav aria-label="测量组合">${Object.entries(groups).map(([k,[name]])=>`<button data-rig="${k}">${name}</button>`).join('')}</nav>
    <button id="rgClose" aria-label="关闭联合仪器">关闭</button></header>
    <div class="rg-sheet">
      <div class="rg-bar">
        <button id="rgCanvas">测量当前画布</button><button id="rgExample">本组示例</button>
        <label>独立帧 <input type="number" min="1" max="64" id="rgFrame" value="1"></label>
        <label>起点 <input type="number" min="1" id="rgStart" value="1"></label>
        <label>长度 <input type="number" min="8" max="512" id="rgCount" value="128"></label>
        <button id="rgRun">更新区间</button>
        <button id="rgPin">设为基线</button><button id="rgClear" hidden>清除基线</button>
      </div>
      <div id="rgLabel"></div>
      <div id="rgObservation" hidden>
        <div id="rgMetrics"></div>
        <div class="rg-link">
          <div class="rg-bar">
            <button id="rgPrev" aria-label="上一点">◀</button>
            <input type="range" min="0" step="1" id="rgCursor" aria-label="联合游标">
            <button id="rgNext" aria-label="下一点">▶</button>
            <button id="rgError">下处误码</button>
            <button id="rgMark">⚑ 标记位置</button>
          </div>
          <output id="rgRead"></output>
        </div>
        <div id="rgPlots"></div>
        <div class="rg-bar rg-notes">
          <label>观测笔记 <input type="text" id="rgNote" maxlength="260" placeholder="写下这里的现象或判断"></label>
          <button id="rgSave"></button>
        </div>
      </div>
      <div id="rgMarks" class="rg-bar"></div>
    </div><footer><span id="rgState" role="status"></span><span id="rgVersion"></span></footer>`;
  document.body.append(dialog);
  const $=id=>dialog.querySelector('#rg'+id),num=v=>Number.isFinite(v)?String(+v.toPrecision(4)):'';
  const status=text=>{$('State').textContent=text};
  const initial=()=>({rig:'modulation',frame:1,offset:0,count:128,cursor:0,lane:0,baseline:null,baseCondition:null,bookmarks:[]});
  let settings=initial(),sample=null,plots=[],job=0;
  function snapshot(){return core.clone(settings)}
  function restore(value){
    job++;
    settings={...initial(),...core.clone(value||{})};
    sample=null;
    if(dialog.open)dialog.close();
  }
  function changed(){ctx.changed()}
  function canvas(doc){
    const p=ctx.project();
    return {document:doc||window.communicationNotebook.snapshot(),
      condition:p?.mission?{mission:p.mission,scenario:p.scenario}:null};
  }
  async function action(fn){
    if(dialog.hasAttribute('aria-busy'))return;
    const current=++job;
    dialog.setAttribute('aria-busy','true');
    try{await fn(current)}
    catch(e){if(job===current)status(e.message)}
    finally{if(job===current)dialog.removeAttribute('aria-busy')}
  }
  function syncInputs(){
    const {frame,offset,count,rig,baseline}=settings;
    for(const b of dialog.querySelectorAll('[data-rig]'))b.setAttribute('aria-pressed',String(b.dataset.rig===rig));
    $('Frame').value=frame;$('Start').value=offset+1;$('Count').value=count;
    $('Pin').disabled=!sample;
    $('Clear').hidden=!baseline;
    $('Run').disabled=!sample;
    $('Save').textContent=ctx.project()?'记入任务与手册':'记入实验手册';
    $('Observation').hidden=!sample;
    $('Label').textContent=sample?'':'选择当前画布或本组示例，开始联合测量。';
    $('Version').textContent='';
    marks();
  }
  async function measure(source,options={}){
    return action(async ticket=>{
      status('正在对齐发送与接收数据…');
      const s={...settings,...options};
      const result=await ctx.api('rig',{...source,rig:s.rig,frame:s.frame,offset:s.offset,count:s.count,
        baseline:s.baseline,baseCondition:s.baseCondition});
      if(job!==ticket)return;
      sample=result;
      settings={...s,baseline:sample.reference||null};
      show();
      changed();
    });
  }
  async function open(id,opts={}){
    job++;
    dialog.removeAttribute('aria-busy');
    const record=opts.evidence,details=record?.details;
    settings.rig=details?.rig||id||settings.rig;
    sample=null;
    if(!dialog.open)dialog.showModal();
    dialog.querySelector('.rg-sheet').scrollTop=0;
    $('Note').value=details?.note||'';
    syncInputs();
    if(details?.shot){
      sample={rig:settings.rig,current:details.shot,document:record.document,reference:details.reference,baseline:details.baseline};
      Object.assign(settings,{frame:details.shot.frame,offset:details.shot.offset,count:details.count,
        cursor:details.cursor,lane:details.lane,baseline:details.reference||null,baseCondition:details.baseline?.condition});
      show();
      status('已打开保存时的原始读数，可移动游标复核。');
      return;
    }
    if(opts.example)return example();
    await measure(canvas(opts.document));
  }
  const restoreInstrument=window.restoreCommunicationInstrument;
  window.restoreCommunicationInstrument=(details,doc)=>details?.rig?
    open(details.rig,{evidence:{details,document:doc}}):restoreInstrument(details,doc);
  const range=()=>({frame:+$('Frame').value,offset:+$('Start').value-1,count:+$('Count').value});
  const source=()=>sample?{document:sample.document,condition:sample.current.condition}:canvas();
  $('Close').onclick=()=>dialog.close();
  dialog.onclose=()=>{if(!dialog.open){job++;dialog.removeAttribute('aria-busy')}};
  $('Run').onclick=()=>measure(source(),range());
  const example=()=>measure({example:true},{baseline:null,baseCondition:null,offset:0,frame:1,cursor:0,lane:0,count:128});
  $('Example').onclick=example;
  $('Canvas').onclick=()=>measure(canvas(),range());
  $('Pin').onclick=()=>{
    settings.baseline=sample.document;
    settings.baseCondition=sample.current.condition;
    sample.baseline=sample.current;
    sample.reference=sample.document;
    show();
    changed();
    status('已固定基线。修改画布后重新测量，自动对齐同一输入与区间。');
  };
  $('Clear').onclick=()=>{
    settings.baseline=null;
    settings.baseCondition=null;
    if(sample){delete sample.baseline;delete sample.reference;show()}
    else syncInputs();
    status('已清除基线');
    changed();
  };
  for(const b of dialog.querySelectorAll('[data-rig]')){
    b.onclick=()=>measure(source(),{rig:b.dataset.rig});
  }
  $('Cursor').oninput=()=>seek(+$('Cursor').value);
  $('Prev').onclick=()=>seek(settings.cursor-1);
  $('Next').onclick=()=>seek(settings.cursor+1);
  $('Error').onclick=()=>{
    const {data,width}=sample.current;
    const j=data.wrong.find(i=>i>settings.cursor*width+settings.lane)??data.wrong[0];
    seek(Math.floor(j/width),true,j%width);
  };
  $('Mark').onclick=()=>{
    const {rig,frame,offset,cursor,lane,count,baseline,baseCondition}=settings;
    const {condition}=sample.current;
    const pos=(offset+cursor)*sample.current.width+lane+1;
    const label=`${groups[rig][0]}  ${condition?.label||''}  帧 ${frame}  ${sample.current.label} ${offset+cursor+1}`+(sample.current.data.sent?'  位 '+pos:'');
    settings.bookmarks.push({rig,frame,offset,cursor,lane,count,baseline,baseCondition,condition,label,document:sample.document,note:$('Note').value});
    marks();
    changed();
    status('已标记  '+label);
  };
  function marks(){
    $('Marks').replaceChildren();
    settings.bookmarks.forEach(({label,document:doc,note,condition,...position},i)=>{
      const b=document.createElement('button'),del=document.createElement('button'),pair=document.createElement('span');
      b.textContent='⚑ '+label;
      b.title=doc.name+'  '+note;
      b.onclick=async()=>{await measure({document:doc,condition},position);$('Note').value=note};
      del.textContent='×';del.setAttribute('aria-label','删除标记 '+label);
      del.onclick=()=>{settings.bookmarks.splice(i,1);marks();changed()};
      pair.append(b,del);$('Marks').append(pair);
    });
  }


  const measures={ber:'BER',fer:'FER',throughput:'吞吐量  bit/s',latency_ms:'帧时长  ms',resources:'输出数组  B'};
  function carrierAt(o,i){return o.carriers[Math.floor(i/(o.streams||1))%o.carriers.length]}
  function point(s,index){
    const {data:d,width,offset,label,clock}=s,n=offset+index,pos=index*width;
    const line=[`帧 ${s.frame}`,`${label} ${n+1} / ${s.total}`];
    if(d.ofdm){
      const o=d.ofdm;
      line.push(`数据块 ${Math.floor(n/(o.carriers.length*(o.streams||1)))+1}`,`子载波 ${carrierAt(o,n)}`);
      if(o.streams)line.push(`流 ${n%o.streams+1}`);
    }else if(clock)line.push(`区间相对时刻 ${num(1000*index/clock)} ms`);
    if(d.eye?.centers)line.push(`抽样点 ${+d.eye.centers[index].toFixed(3)}`);
    line.push(`I ${num(d.i[index])}  Q ${num(d.q[index])}`);
    if(d.sent?.length>pos){
      const a=d.sent.slice(pos,pos+width).join(''),b=d.received.slice(pos,pos+width).join('');
      const lane=settings.lane,j=d.bit_origin+pos+lane;
      line.push(`${d.bit_label} ${j+1}  发送 ${a}  接收 ${b}${a[lane]!==b[lane]?'  误码':''}`);
      if(d.llr)line.push('LLR '+num(d.llr[pos+lane]));
      if(d.syndromes){
        const word=Math.floor(j/7);
        line.push(`码字 ${word+1}  第 ${j%7+1} 位  伴随式 ${d.syndromes[word-d.word_origin]}`);
      }
    }
    return line.join('    ');
  }
  function show(){
    const {current:s,baseline:ref,document:doc,rig}=sample,d=s.data;
    syncInputs();
    const phase=s.condition?.mission==='06'?'波形取首跳  性能取全程':s.condition?.mission==='05'?'波形取首传  性能含重传':'';
    $('Label').textContent=[doc.name,s.condition?.label,phase,s.scheme.toUpperCase(),s.branch?'观测分支 '+s.branch:'',d.algorithm,
      d.ofdm?`FFT ${d.ofdm.nfft}  CP ${d.ofdm.cp}`:'',Number.isFinite(d.sync.frequency)?`估计频偏 ${num(d.sync.frequency)} Hz`:'',
      s.label+` ${s.offset+1} 至 ${s.offset+s.count}`,`种子 ${s.seed}`,ref?'基线 '+sample.reference.name+'  '+(ref.condition?.label||'')+'  橙色':''].filter(Boolean).join('    ');
    $('Version').textContent=`${new Date(s.measured_at).toLocaleTimeString()}    ${s.version}    ${s.token.slice(0,10)}`;
    $('Metrics').replaceChildren();
    const labels={ber:'BER',coded_ber:'译码前 BER',evm_percent:'EVM %',ser:'SER',...measures};
    const keys=rig==='system'?Object.keys(measures):['ber','coded_ber','evm_percent','ser'];
    for(const key of keys){
      if(!Number.isFinite(s.metrics[key]))continue;
      const span=document.createElement('span');
      span.textContent=labels[key]+'  '+(Number.isFinite(ref?.metrics[key])?num(ref.metrics[key])+' → ':'')+num(s.metrics[key]);
      $('Metrics').append(span);
    }
    if(d.sent){
      const span=document.createElement('span');
      span.textContent=`窗口误码  ${d.wrong.length} / ${d.sent.length}`;$('Metrics').append(span);
    }
    $('Cursor').max=s.count-1;
    $('Error').disabled=!d.wrong?.length;
    plots=[];
    $('Plots').replaceChildren();
    for(const key of groups[rig].slice(1)){
      const series=describe(s,key);
      if(!series)continue;
      const base=ref&&describe(ref,key);
      const fig=document.createElement('figure'),cap=document.createElement('figcaption'),canvas=document.createElement('canvas');
      cap.textContent=series.title;canvas.setAttribute('aria-label',cap.textContent);
      fig.append(cap,canvas);
      $('Plots').append(fig);
      plots.push({canvas,series,base});
    }
    seek(settings.cursor,false,settings.lane);
    const extra={sync:d.sync.correlation,equalizer:d.taps,coding:d.sent,ofdm:d.ofdm,modulation:d.eye,system:s.frames};
    status(extra[rig]?'点击图中测量点联动游标。蓝绿为当前读数，红色标出游标。':'当前画布显示可用读数。选择本组示例查看完整仪器。');
  }
  function seek(index,save=true,lane=0){
    const s=sample.current;
    settings.cursor=Math.max(0,Math.min(index,s.count-1));
    settings.lane=Math.max(0,Math.min(lane,s.width-1,(s.data.sent?.length||0)-settings.cursor*s.width-1));
    $('Cursor').value=settings.cursor;
    $('Read').textContent=point(s,settings.cursor);
    for(const plot of plots)draw(plot);
    if(save)changed();
  }
  function describe(s,key){
    const {data:d,width,offset}=s;
    const span=(length,origin=0,step=1)=>Array.from({length},(_,i)=>i*step+origin);
    const series=(title,y,x=span(y.length,offset+1),extra={})=>({title,x,y,...extra});
    const linked=(title,y,extra={})=>series(title,y,undefined,{mode:'index',...extra});
    const bits=(title,y,extra={})=>series(title,y,span(y.length,d.bit_origin+1),{mode:'bits',...extra});
    const o=d.ofdm;
    if(measures[key]&&s.frames?.every(f=>Number.isFinite(f.metrics[key])))return series(measures[key]+'  按独立帧',s.frames.map(v=>v.metrics[key]),s.frames.map(v=>v.frame),{mode:'frames'});
    switch(key){
      case 'wave':return linked('接收波形  I  Q',d.i,{second:d.q});
      case 'cloud':return series('接收星座  I / Q',d.q,d.i,{mode:'cloud',tx:[d.tx_i,d.tx_q]});
      case 'error':return d.error_power&&linked('误差功率',d.error_power);
      case 'phase':return d.phase&&linked('判决点相位差  °',d.phase);
      case 'timing':return d.eye?.timing&&linked('抽样相位  T',d.eye.timing);
      case 'eye':return d.eye&&series(d.eye.label+'  I / T',d.eye.values[0],span(d.eye.values[0].length,-1,2/(d.eye.values[0].length-1)),
          {mode:'eye',traces:d.eye.values});
      case 'power':return d.spectrum&&series('窗口功率谱  dB/Hz',d.spectrum.psd_db,d.spectrum.psd_hz);
      case 'bits':return d.sent&&bits('码流  上方发送  下方接收',d.sent,{second:d.received.map(v=>v-1.45),step:true});
      case 'errors':return d.sent&&bits('误码位置  '+d.bit_label,d.received.map((v,i)=>+(v!==d.sent[i])),{stem:true});
      case 'llr':return d.llr&&bits(d.llr_label,d.llr);
      case 'syndrome':return d.syndromes&&series('Hamming  伴随式位置 / 码字',d.syndromes,span(d.syndromes.length,d.word_origin+1),{mode:'word',stem:true});
      case 'correlation':return d.sync.correlation&&series('帧同步相关峰  起点 '+d.sync.start_symbol,d.sync.correlation,span(d.sync.correlation.length,0,d.sync.correlation_step));
      case 'taps':return d.taps?.length&&series('均衡抽头  '+d.algorithm,d.taps,span(d.taps.length));
      case 'training':return d.training?.length&&series('均衡误差轨迹  MSE',d.training.map(p=>p.mse),d.training.map(p=>p.symbol));
      case 'channel':return o?.magnitude&&series(o.streams?'信道矩阵范数 / 子载波':'信道幅度 / 子载波',o.magnitude,o.streams?o.carriers:span(o.magnitude.length),{mode:'carrier'});
      case 'evm':return o?.evm&&series('EVM % / 子载波',o.evm.percent,o.evm.carriers,{mode:'carrier'});
    }
  }


  function draw({canvas,series:a,base:b}){
    const s=sample.current,d=s.data,c=settings.cursor;
    const W=Math.round(canvas.clientWidth),H=Math.round(canvas.clientHeight);
    if(!W||!H)return;
    const scale=Math.min(2,window.devicePixelRatio);
    canvas.width=W*scale;canvas.height=H*scale;
    const g=canvas.getContext('2d'),css=getComputedStyle(dialog);
    const ink=css.getPropertyValue('--rg-ink'),sea=css.getPropertyValue('--rg-sea'),blue=css.getPropertyValue('--rg-blue');
    const orange=css.getPropertyValue('--rg-reference'),red=css.getPropertyValue('--rg-cursor');
    g.scale(scale,scale);
    g.fillStyle=css.getPropertyValue('--rg-paper');g.fillRect(0,0,W,H);
    const list=[b,a].filter(Boolean);
    const xs=list.flatMap(r=>r.x),ys=list.flatMap(r=>r.traces?r.traces.flat():r.y.concat(r.second||[]));
    let left=Math.min(...xs),right=Math.max(...xs);
    let bottom=Math.min(0,...ys),top=Math.max(0,...ys);
    const X=54,Y=12,w=W-69,h=H-33;
    if(a.mode==='cloud'){
      const span=Math.max(.1,Math.abs(left),Math.abs(right),Math.abs(bottom),Math.abs(top))*1.1;
      left=-span*Math.max(1,w/h);right=-left;bottom=-span*Math.max(1,h/w);top=-bottom;
    }
    if(left===right){left-=.5;right+=.5}
    if(bottom===top)top=bottom+1;
    const x=v=>X+(v-left)/(right-left)*w,y=v=>Y+h-(v-bottom)/(top-bottom)*h;
    function line(x1,y1,x2,y2,color,width=1){
      g.beginPath();g.strokeStyle=color;g.lineWidth=width;g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
    }
    function dot(px,py,color,size=2.4){
      g.fillStyle=color;g.beginPath();g.arc(px,py,size,0,Math.PI*2);g.fill();
    }
    g.fillStyle=ink;g.font='11px monospace';
    const discrete=!['cloud','eye'].includes(a.mode)&&a.x.every(Number.isInteger);
    const ticks=discrete?Math.min(4,right-left):4;
    for(let i=0;i<=4;i++){
      const val=left+(right-left)*i/ticks;
      const tick=discrete?Math.round(val):val;
      const px=x(tick),py=Y+h*i/4;
      g.globalAlpha=.16;
      if(i<=ticks)line(px,Y,px,Y+h,ink);
      line(X,py,X+w,py,ink);
      g.globalAlpha=.9;
      const tickY=[1,0,1,0];
      const label=a.step?tickY[i]:num(top-(top-bottom)*i/4);
      const cy=a.step?y(tickY[i]-(i>=2?1.45:0)):py;
      g.textAlign='right';if(label!=null)g.fillText(label,X-6,cy+3,48);
      g.textAlign=i===ticks?'right':i===0?'left':'center';if(i<=ticks)g.fillText(num(tick),px,H-5,Math.max(30,w/4));
    }
    g.globalAlpha=1;
    const bit=c*s.width+settings.lane;
    const index={index:()=>c,bits:()=>bit,word:()=>Math.floor((d.bit_origin+bit)/7)-d.word_origin,
      frames:()=>a.x.indexOf(s.frame),carrier:()=>a.x.indexOf(carrierAt(d.ofdm,s.offset+c)),cloud:()=>c,eye:()=>c};
    const hit=index[a.mode]?.();
    function curve(r,values,color,width=1.6){
      g.strokeStyle=color;g.lineWidth=width;g.beginPath();
      for(let i=0;i<values.length;i++){
        const px=x(r.x[i]),py=y(values[i]);
        if(r.stem){g.moveTo(px,y(0));g.lineTo(px,py)}
        else{
          if(i&&r.step)g.lineTo(px,y(values[i-1]));
          g.lineTo(px,py);
        }
      }
      g.stroke();
      if(values.length<20||r.stem)values.forEach((v,i)=>{if(!r.stem||v)dot(x(r.x[i]),y(v),color,2)});
    }
    for(const r of list){
      const color=r===a?sea:orange;
      if(r.mode==='cloud'){
        if(r===a&&r.tx[0])for(let i=0;i<r.x.length;i++)dot(x(r.tx[0][i]),y(r.tx[1][i]),ink,3.5);
        g.globalAlpha=.66;
        r.y.forEach((v,i)=>dot(x(r.x[i]),y(v),color,2.3));
        g.globalAlpha=1;
      }else if(r.mode==='eye'){
        g.globalAlpha=Math.max(.05,.6/Math.sqrt(r.traces.length));
        for(const row of r.traces)curve(r,row,color,1);
        g.globalAlpha=1;
        curve(r,r.traces[c],r===a?red:orange,2);
      }else{
        if(r.second)curve(r,r.second,r===a?blue:orange,1.1);
        curve(r,r.y,color);
      }
    }
    if(a.mode==='eye')line(x(0),Y,x(0),Y+h,red);
    else if(hit>=0&&hit<a.x.length){
      const px=x(a.x[hit]);
      if(a.mode!=='cloud')line(px,Y,px,Y+h,red);
      dot(px,y(a.y[hit]),red,4);
    }
    canvas.classList.toggle('rg-interactive',!!a.mode);
    canvas.onclick=a.mode?e=>{
      const px=e.offsetX,py=e.offsetY;
      function nearest(length,score){
        let best=Infinity,i=-1;
        for(let j=0;j<length;j++){const v=score(j);if(v<best){i=j;best=v}}
        return i;
      }
      const j=nearest(a.x.length,i=>Math.abs(px-x(a.x[i])));
      switch(a.mode){
        case 'cloud':return seek(nearest(a.x.length,i=>(px-x(a.x[i]))**2+(py-y(a.y[i]))**2));
        case 'eye':return seek(nearest(a.traces.length,i=>Math.abs(py-y(a.traces[i][j]))));
        case 'frames':return measure(source(),{frame:a.x[j]});
        case 'carrier':{
          const selected=nearest(s.count,i=>Math.abs(a.x[j]-carrierAt(d.ofdm,s.offset+i))*(s.count+1)+Math.abs(c-i));
          return seek(selected);
        }
        case 'bits':return seek(Math.floor(j/s.width),true,j%s.width);
        case 'word':{
          const first=Math.max(0,(j+d.word_origin)*7-d.bit_origin);
          return seek(Math.floor(first/s.width),true,first%s.width);
        }
        default:return seek(j);
      }
    }:null;
  }
  const redraw=()=>{if(dialog.open&&sample)for(const p of plots)draw(p)};
  new ResizeObserver(redraw).observe($('Plots'));
  new MutationObserver(redraw).observe(document.body,{attributeFilter:['data-theme']});
  function capture(title){
    const target=document.createElement('canvas');
    target.width=816;target.height=Math.ceil((94+Math.ceil(plots.length/2)*218)*.8);
    const g=target.getContext('2d'),css=getComputedStyle(dialog);
    g.fillStyle=css.getPropertyValue('--rg-paper');g.fillRect(0,0,target.width,target.height);
    g.scale(.8,.8);
    g.fillStyle=css.getPropertyValue('--rg-ink');g.font='bold 19px sans-serif';
    g.fillText(title+'    '+$('Version').textContent,18,25,985);g.font='15px sans-serif';
    g.fillText($('Label').textContent,18,50,985);
    g.fillText($('Read').textContent,18,73,985);
    plots.forEach(({canvas,series},i)=>{
      const x=18+i%2*508,y=94+Math.floor(i/2)*218;
      g.fillText(series.title,x,y+13);
      g.drawImage(canvas,x,y+20,485,185);
    });
    return target.toDataURL();
  }
  $('Save').onclick=()=>action(async()=>{
    const {rig,current:shot,document:doc,reference,baseline}=sample;
    const {cursor,lane,count}=settings,note=$('Note').value;
    const title=`联合仪器  ${groups[rig][0]}  ${shot.condition?.label||''}  帧 ${shot.frame}  ${shot.label} ${shot.offset+cursor+1}`;
    const item={kind:'instrument',title,metrics:shot.metrics,document:doc,image:capture(title),
      summary:[doc.name,$('Read').textContent,$('Metrics').innerText.replaceAll('\n','  '),note].filter(Boolean).join('    '),
      scenario:shot.condition?.scenario||'normal',details:{rig,shot,baseline,reference,count,cursor,lane,note,version:shot.version,seed:shot.seed}};
    const project=ctx.project();
    if(project)await ctx.collect(item);
    await window.communicationNotebook.add(item);
    status(project?'已记入任务与实验手册':'已记入实验手册');
  });
  return {open,snapshot,restore};
};
