/* Geometric positions stay attached to the original bit, also after deinterleaving. */
window.createCommunicationDepth = function(core, lab) {
  'use strict';
  const {byId, get, clone}=core, esc=v=>core.esc(String(v));
  const tabs={map:'整帧地图',coding:'纠错得失',burst:'突发与交织',confidence:'判决置信度',
    decode:'译码回放',compare:'接收机对照',assistant:'误码归因',report:'专题报告'};
  const colors=['#2185bc','#f45154','#16ae86','#f29b36','#9b78ec','#c8d7dc'];
  const states=['正确','传输或残留错误','恢复','新增错误','低裕量','填充'];
  const examples={canvas:'当前画布',canonical:'Hamming QPSK 2 dB',burst_interleave:'强突发噪声交织对照',
    soft_viterbi:'软判决 Viterbi',ldpc:'LDPC 迭代',polar_scl:'Polar CRC-SCL',crc_scramble:'CRC 与扰码',
    board_bpsk:'重复码多数判决',graph:'并行 NLMS / DFE'};
  const fmt=v=>Number.isFinite(v)?String(Number(v.toPrecision(5))):'—', pct=v=>fmt(v*100)+'%';
  const el=name=>byId('dp'+name);
  const opt=(obj,active)=>Object.entries(obj).map(([key,value])=>`<option value="${esc(key)}" ${String(active)===key?'selected':''}>${esc(value)}</option>`).join('');
  const btn=(key,label)=>`<button type="button" id="dp${key}">${label}</button>`;
  const pick=(n,label=n)=>`<button type="button" data-dp-bit="${n}">${esc(label)}</button>`;
  const table=(heads,rows)=>`<div class="dp-table"><table><thead><tr>${heads.map(v=>`<th>${esc(v)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  const strip=(labels,palette=colors)=>`<div class="dp-row dp-key">${labels.map((name,i)=>`<span><i style="background:${palette[i]}"></i>${name}</span>`).join('')}</div>`;
  const dialog=document.createElement('dialog');
  dialog.id='cmDepth';dialog.setAttribute('aria-label','深度链路分析');
  dialog.innerHTML=`<header><h3>🧬 深度链路分析</h3>
    <select id="dpExample" aria-label="分析工程">${opt(examples,'canvas')}</select>
    <div class="dp-row">${btn('Pin','📌 记入手册')}${btn('Export','导出 JSON')}${btn('Close','关闭')}</div></header>
    <p id="dpMessage" role="status"></p>
    <section id="dpPanel" hidden>
    <nav>${Object.entries(tabs).map(([k,v])=>`<button type="button" data-dp-tab="${k}">${v}</button>`).join('')}</nav>
    <div class="dp-layout">
      <aside><h4 id="dpTitle"></h4><div class="dp-row">
        <label>信息位 <input type="number" min="1" id="dpBit"></label>${btn('Go','定位')}${btn('Prev','‹')}${btn('Next','›')}
        <select id="dpFilter" aria-label="位筛选">${opt({error:'全部误码',restored:'已恢复',created:'新增错误',weak:'低裕量',all:'全部位'},'error')}</select>
      </div><p class="dp-note" id="dpFocus"></p>
      <div id="dpPositions" class="dp-row"></div>
      <div class="dp-row">${btn('Trace','🐳 回到探针')}${btn('View','在画布运行')}</div>
      <hr><div id="dpSidebar"></div></aside>
      <div class="dp-page" id="dpPage"></div>
    </div></section>`;
  document.body.append(dialog);
  let data,doc,other,canvasDoc,tab,windowSize,question,start,end,picked=[],timer,revision=0,busy=false;
  let a=0,b=1,lesson=0,symbolFocus=0;
  const stop=()=>{clearInterval(timer);timer=null;if(el('Play'))el('Play').textContent='▶ 播放'};
  const message=(str='',error=false)=>{
    el('Message').textContent=str;el('Message').classList.toggle('dp-error',error);
  };
  function guard(fn){
    return async(...args)=>{try{await fn(...args)}catch(e){message(e.message,true)}};
  }
  function bind(key,fn,action='onclick'){
    if(el(key))el(key)[action]=guard(fn);
  }
  async function sample(name){
    if(name==='canvas')return canvasDoc;
    if(name==='graph'){
      const {graph}=await lab.request('graph-create',{demo:'equalizer'});
      graph.prefix.find(b=>b.kind==='awgn').params.esn0_db=5;
      const program={schema:1,...graph.globals,blocks:[...graph.prefix,...graph.branches[0].blocks,...graph.tail]};
      return {document_schema:2,name:examples[name],graph,program};
    }
    const program=clone(get().catalog.presets[name==='canonical'?'digital':name].program);
    if(name==='canonical')program.blocks=program.blocks.filter(b=>b.kind!=='attenuation');
    if(name==='burst_interleave')Object.assign(program.blocks.find(b=>b.kind==='burst_noise').params,
      {good_to_bad:.02,bad_to_good:.05,bad_snr:-5});
    if(['canonical','soft_viterbi','ldpc'].includes(name))program.blocks.find(b=>b.kind==='awgn').params.esn0_db=name==='canonical'?2:1;
    return {document_schema:2,name:examples[name],program};
  }
  async function load(args={}){
    stop();
    const ticket=++revision;
    busy=true;message('🐳 正在按工程种子读取整帧采样…');
    el('Pin').disabled=el('Export').disabled=true;
    try{
      const result=await lab.request('depth',{document:doc,window:windowSize,other,compare:[a,b],...args});
      if(ticket!==revision)return;
      data=result;symbolFocus=args.symbol||data.confidence?.number||0;
      if(!end){start=0;end=data.count}
      if(data.bit<=start||data.bit>end){
        const w=end-start;start=Math.max(0,Math.min(data.count-w,data.bit-Math.ceil(w/2)));end=start+w;
      }
      question=data.question;
      message();el('Panel').hidden=false;
      draw();
    }finally{
      if(ticket===revision){busy=false;el('Pin').disabled=el('Export').disabled=!data}
    }
  }
  async function choose(name,args={}){
    stop();data=other=undefined;lesson=a=0;b=1;start=end=0;question='';
    el('Panel').hidden=true;el('Example').value=name;
    el('Pin').disabled=el('Export').disabled=true;
    doc=await sample(name);
    if(args.other)other=args.other;
    if(args.compare)[a,b]=args.compare;
    if(args.range)[start,end]=args.range;
    await load(args);
  }
  async function open(args={}){
    tab=Object.hasOwn(tabs,args.tab)?args.tab:args.question?'assistant':'map';
    windowSize=args.window||32;
    canvasDoc=window.communicationNotebook.snapshot();
    el('Filter').value='error';
    if(!dialog.open)dialog.showModal();dialog.scrollTop=0;
    await guard(choose)(canvasDoc?.program?.blocks?.length>1||canvasDoc?.graph?'canvas':'canonical',args);
  }
  function selectBit(bit,symbol){
    if(busy||!bit)return;
    if(data.bit===bit&&!symbol)return;
    return load({bit,symbol});
  }
  bind('Example',()=>choose(el('Example').value),'onchange');
  bind('Close',()=>dialog.close());
  dialog.onclose=()=>{stop();revision++;busy=false};
  dialog.onclick=guard(e=>{
    const target=e.target.closest('button');
    if(!target||!data||busy)return;
    if(target.dataset.dpTab){tab=target.dataset.dpTab;draw()}
    if(target.dataset.dpBit)return selectBit(Number(target.dataset.dpBit));
    if(target.dataset.dpExample)return choose(target.dataset.dpExample);
  });
  bind('Go',()=>selectBit(el('Bit').valueAsNumber));
  el('Bit').onkeydown=e=>{if(e.key==='Enter')el('Go').click()};
  function filtered(){
    const out=data.layers.at(-1),cf=data.confidence,mode=el('Filter').value;
    if(mode==='weak'){
      if(!cf)return [];
      const row=data.layers.find(v=>v.title==='接收判决');
      return [...new Set(row.owner.filter((v,i)=>v&&cf.weak[Math.floor(i/cf.width)]==='1'))].sort((x,y)=>x-y);
    }
    const wanted={error:'13',restored:'2',created:'3',all:'012345'}[mode];
    return out.owner.filter((v,i)=>wanted.includes(out.status[i]));
  }
  function positions(){
    picked=filtered();
    el('Prev').disabled=el('Next').disabled=!picked.length;
    const first=Math.max(0,Math.min(picked.length-48,picked.indexOf(data.bit)-12));
    el('Positions').innerHTML=`<b>${picked.length} 位</b> ${first?'…':''}${picked.slice(first,first+48).map(i=>pick(i)).join('')}${picked.length>first+48?'…':''}`;
    el('Positions').querySelector(`[data-dp-bit="${data.bit}"]`)?.setAttribute('aria-pressed','true');
  }
  bind('Filter',positions,'onchange');
  bind('Prev',()=>selectBit(picked.findLast(n=>n<data.bit)??picked.at(-1)));
  bind('Next',()=>selectBit(picked.find(n=>n>data.bit)??picked[0]));
  async function canvas(trace=false,node=''){
    if(el('Example').value!=='canvas')await lab.restoreDocument(clone(doc),true);
    await lab.runDocument(doc);
    lab.layout.showProbe();dialog.close();
    if(trace)return window.openCommunicationTrace(data.bit);
    if(node&&!doc.graph)core.selectBlock(node);
  }
  bind('Trace',()=>canvas(true));bind('View',()=>canvas());
  function draw(){
    stop();
    dialog.querySelectorAll('[data-dp-tab]').forEach(btn=>btn.setAttribute('aria-pressed',String(btn.dataset.dpTab===tab)));
    const {bit,metrics:m,count,confidence:cf,hamming:h,change}=data;
    el('Title').textContent=`${m.bit_errors} / ${count} 误码   ${pct(m.ber)}`;
    el('Bit').value=bit;el('Bit').max=count;
    el('Trace').hidden=!data.traceable;
    el('View').textContent=el('Example').value==='canvas'?'定位画布':'载入画布并运行';
    const first=data.layers[0],last=data.layers.at(-1);
    el('Focus').textContent=`第 ${bit} 位   ${first.bits[bit-1]} → ${last.bits[bit-1]}   ${states[+last.status[bit-1]]}`+
      (h?`\n码字 ${h.selected.word}   码位 ${h.selected.position}   综合征 ${h.selected.syndrome}`:'')+
      (cf?`\n${cf.scheme.toUpperCase()} 符号 ${cf.number}   第 ${cf.lane} 位`:'');
    positions();
    el('Sidebar').innerHTML=`<h4>帧记录</h4>${table(['观察量','本帧'],[
      ['种子',data.seed],['信源位数',count],...(cf?[['编码位差错',m.coded_bit_errors+' / '+m.coded_bit_count],['低裕量符号',cf.risk]]:[]),
      ...(change?[['恢复',change.saved],['新增错误',change.added],['净恢复',change.gain]]:[]),
      ['最长连续误码',data.bursts.sink.longest]])}
      <p>${esc(doc.name||'通信实验')}<br>输入标识 <code>${data.input_hash.slice(0,12)}</code></p>`;
    el('Page').replaceChildren();
    ({map,coding,burst,confidence,decode,compare,assistant,report})[tab]();
  }
  const page=html=>{el('Page').innerHTML=html};
  const plot=(name,height=320)=>`<canvas id="dp${name}" width="960" height="${height}" role="img" aria-label="${tabs[tab]}"></canvas>`;
  const move=(cv,e)=>{
    const rect=cv.getBoundingClientRect();
    return [(e.clientX-rect.left)*cv.width/rect.width,(e.clientY-rect.top)*cv.height/rect.height];
  };
  function ctx(name){
    const cv=el(name),p=cv.getContext('2d');
    p.fillStyle='#0b354e';p.fillRect(0,0,cv.width,cv.height);
    p.fillStyle='#e8f8ff';p.font='17px "Microsoft YaHei", sans-serif';
    return p;
  }
  function line(p,x,y,r,s,color='#568598',w=1){
    p.strokeStyle=color;p.lineWidth=w;p.beginPath();p.moveTo(x,y);p.lineTo(r,s);p.stroke();
  }
  function marker(p,x,y,r,color){
    p.fillStyle=color;p.beginPath();p.arc(x,y,r,0,2*Math.PI);p.fill();
  }
  function map(){
    page(`<h4>整帧误码地图</h4>
      <div class="dp-row">${btn('Home','整帧')}${btn('Plus','＋ 放大')}${btn('Minus','－ 缩小')}
      <span id="dpRange"></span><input type="range" min="0" id="dpPan" aria-label="平移帧窗口"></div>
      ${strip(states)}${plot('Map',data.layers.length*51+55)}
      <p id="dpHover">单击定位，拖选区间放大，按住 Shift 拖动平移。各行横轴为本级序号，金线连接所选位置。</p>
      <details><summary>位置映射表</summary>
      ${table(['层级','总数','位置','数值','状态'],data.layers.map(row=>[esc(row.title),row.status.length,row.index,
      row.bits?.[row.index-1]??'符号',states[+row.status[row.index-1]]]))}</details>
      <p>校验位定位到关联组，金色刻线标出单独翻转本层输入位所影响的编码位置。</p>
      ${data.layers.filter(row=>row.affected?.length).map(row=>`<details><summary>${esc(row.title)}   关联 ${row.affected.length} 个输出位</summary><p>${row.affected.join('、')}</p></details>`).join('')}`);
    const cv=el('Map'),left=156,w=765,rows=data.layers;
    let drag=null;
    function locate(e){
      const [x,y]=move(cv,e),i=Math.floor((y-28)/51);
      if(!rows[i]||x<left||x>left+w)return;
      const row=rows[i],lo=Math.floor(start*row.status.length/data.count),hi=Math.ceil(end*row.status.length/data.count);
      const pos=Math.min(hi-1,lo+Math.floor((x-left)/w*(hi-lo)));
      return {row,x,pos,bit:row.owner[pos],fraction:(x-left)/w};
    }
    function paint(){
      const p=ctx('Map'),width=end-start;
      el('Range').textContent=`${start+1} 至 ${end} / ${data.count}`;
      el('Pan').max=data.count-width;el('Pan').value=start;
      let prev;
      rows.forEach((row,i)=>{
        const y=30+i*51,n=row.status.length,lo=Math.floor(start*n/data.count),hi=Math.ceil(end*n/data.count);
        const vw=w/(hi-lo),x=left+(row.index-.5-lo)*vw;
        p.fillStyle='#e3f5fa';p.font='16px "Microsoft YaHei"';p.fillText(row.title,12,y+17,134);
        p.fillStyle='#92d6e8';p.font='13px Consolas';p.fillText(`${row.index} / ${n}`,13,y+34);
        if(vw<1){p.fillStyle=colors[0];p.fillRect(left,y,w,28)}
        for(let j=lo;j<hi;j++){
          const code=+row.status[j],xx=left+(j-lo)*vw;
          if(vw<1&&code===0)continue;
          p.fillStyle=colors[code];p.fillRect(xx,y,Math.max(1,vw-(vw>5?1.5:0)),28);
          if(vw>=18&&row.bits){
            p.textAlign='center';p.fillStyle='#fff';p.font='bold 17px Consolas';p.fillText(row.bits[j],xx+vw/2,y+20);p.textAlign='left';
          }
        }
        const anchor=Math.max(left,Math.min(left+w,x));
        for(const j of row.affected||[]){
          if(j<=lo||j>hi)continue;
          const px=left+(j-.5-lo)*vw;
          line(p,px,y-5,px,y+4,'#ffdb73',3);
        }
        if(prev)line(p,prev.x,prev.y,anchor,y,'#ffd477',2);
        if(anchor===x){
          p.strokeStyle='#ffd477';p.lineWidth=2;p.strokeRect(anchor-Math.max(3,vw/2),y-2,Math.max(6,vw),32);
        }else marker(p,anchor,y+14,4,'#ffd477');
        prev={x:anchor,y:y+30};
      });
      p.fillStyle='#9accdc';p.font='16px sans-serif';p.fillText('相对帧位置   '+pct(start/data.count),left,cv.height-9);
      p.fillText(pct(end/data.count),left+w-64,cv.height-9);
    }
    function zoom(size,mid=data.bit-.5){
      size=Math.max(1,Math.min(data.count,Math.round(size)));
      start=Math.max(0,Math.min(data.count-size,Math.floor(mid-size/2)));
      end=start+size;paint();
    }
    bind('Home',()=>zoom(data.count));bind('Plus',()=>zoom((end-start)/2));bind('Minus',()=>zoom((end-start)*2));
    bind('Pan',()=>{const size=end-start;start=el('Pan').valueAsNumber;end=start+size;paint()},'oninput');
    cv.onpointerdown=e=>{const hit=locate(e);if(hit){drag={...hit,start,end,pan:e.shiftKey};cv.setPointerCapture(e.pointerId)}};
    cv.onpointermove=e=>{
      const hit=locate(e);if(!hit)return;
      const {pos,row,bit}=hit;
      el('Hover').textContent=`${row.title}   序号 ${pos+1}   ${states[+row.status[pos]]}   ${bit?'关联信息位 '+bit:'填充位'}`;
      if(drag){
        const width=drag.end-drag.start;
        if(drag.pan)return zoom(width,drag.start+width*(.5+drag.fraction-hit.fraction));
        paint();const p=cv.getContext('2d');p.fillStyle='#90edd948';p.fillRect(drag.x,18,hit.x-drag.x,cv.height-36);
      }
    };
    cv.onpointerup=guard(e=>{
      const hit=locate(e),from=drag;drag=null;
      if(!hit||!from||from.pan)return paint();
      if(Math.abs(hit.x-from.x)<6){paint();return selectBit(hit.bit)}
      zoom((end-start)*Math.abs(hit.fraction-from.fraction),start+(end-start)*(hit.fraction+from.fraction)/2);
    });
    cv.onpointercancel=()=>{drag=null;paint()};
    paint();
  }
  function suggestion(name){
    return `<button type="button" data-dp-example="${name}">试读 ${examples[name]}</button>`;
  }
  function bars(name,bins,suffix){
    const p=ctx(name),cv=p.canvas,h=cv.height;
    const peak=Math.max(1,...bins.map(v=>v[1])),w=876/Math.max(1,bins.length);
    bins.forEach(([label,value],i)=>{
      const x=44+i*w,y=h-32-(h-75)*value/peak;
      p.fillStyle='#3eb6b7';p.fillRect(x+3,y,Math.max(1,w-6),h-32-y);
      if(w>=30){
        p.textAlign='center';p.fillStyle='#e3f5fa';p.fillText(value+suffix,x+w/2,y-8,w-2);p.fillText(label,x+w/2,h-8,w);
      }
    });
    line(p,35,h-32,930,h-32);
  }
  function coding(){
    const {change:m,hamming:h,lessons}=data;
    page(`<h4>从编码判决到信息恢复</h4>
      ${m?table(['比较基线','原有差错','恢复','原错保留','新增','最终差错','净恢复'],[
        [m.reference,m.before,m.saved,m.remaining,m.added,m.after,m.gain]])+
        `<p>信息位 BER   ${pct(m.before/data.count)} → ${pct(m.after/data.count)}   原错恢复率 ${m.before?pct(m.saved/m.before):'—'}</p>`:''}
      ${h?`<h4>Hamming 码字</h4>${table(['码字','单错','多错','纠正','误纠','漏检','出错码字纠正率'],[
        [h.words,h.single,h.multiple,h.corrected,h.miscorrected,h.missed,
        h.single+h.multiple?pct(h.corrected/(h.single+h.multiple)):'—']])}
        ${strip(['接收正确','成功纠正','误纠','漏检'],[colors[0],colors[2],colors[3],colors[1]])}
        ${plot('Words',Math.min(520,42+Math.ceil(h.words/40)*23))}
        <p id="dpWord">点击码字查看综合征与纠错路径</p>
        <div class="dp-note">第 ${h.selected.word} 码字   发送 ${h.selected.sent} → 接收 ${h.selected.received} → 纠正 ${h.selected.corrected}
        <br>综合征 ${h.selected.syndrome}   错位 ${h.selected.wrong.join('、')||'无'}   残留 ${h.selected.left.join('、')||'无'}</div>
        <h4>每码字判错位数分布</h4>${plot('Hist',192)}`:''}
      ${lessons.length?table(['译码器','输入差错位','所选位'],lessons.map(d=>[esc(d.label),d.error_count,d.index]))+'<button data-dp-tab="decode">逐步回放</button>':suggestion('canonical')}`);
    if(!h)return;
    bars('Hist',h.histogram,' 个');
    const p=ctx('Words'),cv=p.canvas,cols=40,height=(cv.height-26)/Math.ceil(h.words/cols);
    for(let i=0;i<h.words;i++){
      const x=19+i%cols*23,y=12+Math.floor(i/cols)*height;
      p.fillStyle=[colors[0],colors[2],colors[3],colors[1]][+h.labels[i]];p.fillRect(x,y,20,Math.max(1,height-2));
      if(i+1===h.selected.word){p.lineWidth=2;p.strokeStyle='#ffdc82';p.strokeRect(x-1,y-1,22,height)}
    }
    const word=e=>{const [x,y]=move(cv,e);return Math.floor((x-19)/23)+cols*Math.floor((y-12)/height)};
    cv.onclick=guard(e=>selectBit(h.owner[word(e)]));
    cv.onpointermove=e=>{const i=word(e);if(h.owner[i])el('Word').textContent=`第 ${i+1} 码字   ${['接收正确','成功纠正','误纠','漏检'][h.labels[i]]}`};
  }
  function player(count,frame,initial=0){
    let i=initial;
    function show(){
      el('Seek').value=i;el('Step').textContent=`${i+1} / ${count}`;frame(i);
    }
    const advance=()=>{i=(i+1)%count;show();if(i===count-1)stop()};
    bind('Play',()=>{
      if(timer)return stop();
      if(i===count-1){i=0;show()}
      timer=setInterval(advance,+el('Speed').value);el('Play').textContent='Ⅱ 暂停';
    });
    bind('Speed',()=>{if(timer){stop();el('Play').click()}},'onchange');
    bind('Back',()=>{stop();i=(i+count-1)%count;show()});
    bind('Forward',()=>{stop();advance()});
    bind('Seek',()=>{stop();i=+el('Seek').value;show()},'oninput');el('Seek').max=count-1;
    show();
  }
  const controls=()=>`<div class="dp-row">${btn('Back','回退')}${btn('Play','▶ 播放')}${btn('Forward','单步')}
    <select id="dpSpeed" aria-label="回放速度"><option value="1600">慢速</option><option value="750" selected>常速</option><option value="200">快速</option><option value="35">高速</option></select>
    <input type="range" id="dpSeek" aria-label="步骤" min="0"><span id="dpStep"></span></div>`;
  function burst(){
    const {bursts:v,matrix:m,experiment:ex}=data;
    const labels={sink:'最终信息',decision:'判决编码位',deinterleaved:'解交织'};
    page(`<h4>误码串与局部 BER</h4>
      <div class="dp-row"><label>位置 <select id="dpSeries">${opt(Object.fromEntries(Object.keys(v).map(k=>[k,labels[k]])),'sink')}</select></label>
      <label>窗口 <input type="number" min="1" max="32768" value="${windowSize}" id="dpWindow"> 位</label>${btn('Scan','重算')}</div>
      ${table(['层级','误码','最长串','最高窗口 BER','起点'],Object.entries(v).map(([k,w])=>[labels[k],w.count,w.longest,pct(w.peak),w.start]))}
      ${plot('Curve',245)}<p id="dpPeak"></p><div id="dpDist"></div>
      ${m?`<h4>交织矩阵   ${m.rows} 行 × ${m.columns} 列</h4>${controls()}${plot('Matrix',330)}<p id="dpMatrixPos"></p>`:suggestion('burst_interleave')}
      ${data.interleave_trial?`<h4>同一信源与种子下的列数对照</h4>${btn('Trial','运行 7 组列数对照')}`:''}
      ${ex?table(['列数','发送位数','最终误码','BER'],ex.map(row=>[row.columns===1?'原序':row.columns,row.coded,row.errors,pct(row.ber)])):''}`);
    function curve(){
      const key=el('Series').value,w=v[key],p=ctx('Curve');
      const x=i=>48+875*i/Math.max(1,w.rates.length-1),y=r=>190-145*r/Math.max(.001,w.peak);
      for(let i=0;i<4;i++)line(p,48,45+i*48,924,45+i*48);
      p.fillText('BER  '+pct(w.peak),48,29);p.fillText('1',45,219);p.fillText(String(w.rates.length),864,219);
      p.strokeStyle='#4ddbc9';p.lineWidth=2;p.beginPath();
      w.rates.forEach((r,i)=>p.lineTo(x(i),y(r)));p.stroke();
      marker(p,x(w.start-1),y(w.peak),5,'#ffc56e');
      for(let j=0;j<875;j++){
        const lo=Math.floor(j*w.rates.length/875);
        const high=Math.max(...w.rates.slice(lo,Math.max(lo+1,Math.floor((j+1)*w.rates.length/875))));
        p.fillStyle=`rgba(255,112,92,${high/Math.max(.001,w.peak)})`;p.fillRect(48+j,230,1,11);
      }
      el('Peak').textContent=`${w.window} 位滑动窗口   最密集区间 ${w.start} 至 ${w.start+w.window-1}   点击曲线定位`;
      p.canvas.onclick=guard(e=>{
        const pos=Math.max(0,Math.min(w.rates.length-1,Math.round((move(p.canvas,e)[0]-48)*(w.rates.length-1)/875)));
        const row=key==='sink'?data.layers.at(-1):data.layers.find(row=>key==='decision'?row.title==='接收判决':row.key==='deinterleave');
        return selectBit(row.owner[pos]);
      });
      el('Dist').innerHTML=table(['分布','长度或距离 × 次数'],[['连续误码长度',w.lengths.map(pair=>pair.join(' × ')).join('，')||'—'],
        ['相邻误码序号差',w.gaps.map(pair=>pair.join(' × ')).join('，')||'—']]);
    }
    bind('Series',curve,'onchange');curve();
    bind('Scan',()=>{if(el('Window').reportValidity()){windowSize=+el('Window').value;return load({bit:data.bit})}});
    bind('Trial',()=>load({bit:data.bit,experiment:true}));
    if(!m)return;
    let first;
    const h=265/Math.min(14,m.rows),w=870/m.columns;
    player(m.tx.length,i=>{
      const p=ctx('Matrix'),col=Math.floor(i/m.rows),row=i%m.rows;
      first=Math.max(0,Math.min(m.rows-14,row-6));
      for(let j=0;j<m.columns;j++){
        for(let k=first;k<Math.min(first+14,m.rows);k++){
          const n=j*m.rows+k,x=46+j*w,y=25+(k-first)*h;
          p.fillStyle=!m.owner[n]?colors[5]:m.tx[n]===m.rx[n]?colors[0]:colors[1];p.fillRect(x,y,w-2,h-2);
          if(n===i){p.strokeStyle='#ffdf70';p.lineWidth=3;p.strokeRect(x,y,w-2,h-2)}
          if(w>22){p.fillStyle='#fff';p.font='15px Consolas';p.fillText(m.rx[n],x+w/2-4,y+h/2+4)}
        }
      }
      p.fillStyle='#fff';p.fillText('按行写入   按列发送   珊瑚色为判错位   显示第 '+(first+1)+' 行起',46,316);
      el('MatrixPos').textContent=`第 ${row+1} 行 第 ${col+1} 列   原序 ${row*m.columns+col+1} → 发送序 ${i+1}   ${m.tx[i]} → ${m.rx[i]}`;
    },m.selected-1);
    el('Matrix').onclick=guard(e=>{
      const [x,y]=move(el('Matrix'),e);return selectBit(m.owner[Math.floor((x-46)/w)*m.rows+first+Math.floor((y-25)/h)]);
    });
  }
  function confidence(){
    const c=data.confidence;
    if(!c)return page(`<h4>星座判决分析</h4>${suggestion('canonical')}`);
    const n=symbolFocus-1;
    const decisions=data.layers.find(row=>row.title==='接收判决');
    const levels=(a,cuts)=>cuts.length?fmt(Math.min(...cuts.map(v=>Math.abs(v-a)))):'—';
    page(`<h4>${c.scheme.toUpperCase()} 判决区域</h4>
      <div class="dp-row"><select id="dpScatterFilter" aria-label="星座筛选">${opt({all:'全部符号',error:'判错符号',weak:'低裕量符号',correct:'正确符号'},'all')}</select>
       <label>符号 <input type="number" id="dpSym" min="1" max="${c.i.length}" value="${n+1}"></label>${btn('SymGo','查看')}</div>
      ${plot('Scatter',540)}
      <p>符号 ${n+1}   I/Q (${fmt(c.i[n])}, ${fmt(c.q[n])})   判决裕量 ${fmt(c.margin[n])}
      <br>I 裕量 ${levels(c.i[n],c.xcuts)}   Q 裕量 ${levels(c.q[n],c.ycuts)}   低裕量阈值 ${fmt(c.threshold)}</p>
      ${table(['符号内位置','关联信息位','接收判决','LLR'],c.llr.slice(n*c.width,(n+1)*c.width).map((v,i)=>{
        const pos=n*c.width+i,owner=decisions.owner[pos];return [i+1,owner?pick(owner):'填充',decisions.bits[pos],fmt(v)]
      }))}
      <h4>置信度与实测误码率</h4><p>${c.model}   正值偏向 0</p>
      ${table(['|LLR|','比特数','判错数','BER'],c.bins.map(b=>[b.label,b.total,b.errors,b.total?pct(b.errors/b.total):'—']))}
      <details><summary>有符号 LLR 分布</summary>${plot('LLR',210)}</details>`);
    const bins=Array.from({length:16},(_,i)=>[i===0?'＜−7':i===15?'≥7':String(i-8),0]);
    c.llr.forEach(v=>bins[Math.min(15,Math.max(0,Math.floor(v)+8))][1]++);bars('LLR',bins,'');
    function focus(i){
      const owner=decisions.owner.slice(c.width*i,c.width*(i+1)).find(Boolean);
      return selectBit(owner||data.bit,i+1);
    }
    function scatter(){
      const p=ctx('Scatter'),cv=p.canvas,mode=el('ScatterFilter').value;
      const scale=Math.max(1.4,...c.ideal.map(pt=>Math.hypot(pt[0],pt[1])),c.i.reduce((s,v,i)=>Math.max(s,Math.abs(v),Math.abs(c.q[i])),0));
      const x=v=>368+v*236/scale,y=v=>268-v*236/scale;
      for(const v of c.xcuts)line(p,x(v),18,x(v),518);
      for(const v of c.ycuts)line(p,118,y(v),618,y(v));
      if(c.scheme==='psk8')for(let j=0;j<8;j++){
        const angle=Math.PI*(j+.5)/4;line(p,x(0),y(0),x(scale*Math.cos(angle)),y(scale*Math.sin(angle)));
      }
      line(p,x(0),16,x(0),520,'#c6e9e8');line(p,115,y(0),620,y(0),'#c6e9e8');
      const show=i=>mode==='all'||(mode==='error'?c.errors[i]==='1':mode==='correct'?c.errors[i]==='0':c.weak[i]==='1');
      for(let i=0;i<c.i.length;i++)if(show(i))marker(p,x(c.i[i]),y(c.q[i]),c.i.length>4000?1.6:3,c.errors[i]==='1'?colors[1]:c.weak[i]==='1'?colors[4]:'#50cdbc');
      for(const [a,b,label] of c.ideal){
        marker(p,x(a),y(b),3,'#fff');if(c.ideal.length<=16){p.fillStyle='white';p.fillText(label,x(a)+6,y(b)-6)}
      }
      p.strokeStyle='#ffda72';p.lineWidth=3;p.beginPath();p.arc(x(c.i[n]),y(c.q[n]),9,0,2*Math.PI);p.stroke();
      p.fillStyle='white';p.fillText('I',626,y(0));p.fillText('Q',x(0)+9,24);
      ['判决前采样','正确 '+(c.i.length-c.wrong),'判错 '+c.wrong,'低裕量 '+c.risk,'选中 '+(n+1),'理想点'].forEach((label,i)=>{
        p.fillStyle=['#fff','#50cdbc',colors[1],'#c3a8ff','#ffda72','#fff'][i];p.fillText(label,715,135+51*i);
      });
      cv.onclick=guard(e=>{
        const [a,b]=move(cv,e);let nearest=Infinity,k;
        for(let i=0;i<c.i.length;i++)if(show(i)){
          const d=(x(c.i[i])-a)**2+(y(c.q[i])-b)**2;
          if(d<nearest){nearest=d;k=i}
        }
        if(k!=null)return focus(k);
      });
    }
    bind('SymGo',()=>{if(el('Sym').reportValidity())return focus(+el('Sym').value-1)});
    bind('ScatterFilter',scatter,'onchange');scatter();
  }
  function decode(){
    if(!data.lessons.length)return page(`<h4>逐步译码</h4>${suggestion('soft_viterbi')} ${suggestion('ldpc')} ${suggestion('polar_scl')}`);
    const active=data.lessons[lesson],steps=active.steps;
    page(`<h4>真实接收数据回放</h4>
      <div class="dp-row"><select id="dpDecoder" aria-label="译码器">${opt(data.lessons.map(v=>v.label),lesson)}</select>
      ${doc.graph?'':btn('GoNode','定位译码积木')}</div>
      ${controls()}<div id="dpLive" class="dp-note"></div>
      ${plot('Lesson',225)}
      <div class="dp-steps">${steps.map((s,i)=>`<button type="button" data-dp-step="${i}">${i+1}　${esc(s)}</button>`).join('')}</div>`);
    bind('Decoder',()=>{lesson=+el('Decoder').value;draw()},'onchange');
    bind('GoNode',()=>canvas(false,active.id));
    const rows=Array.from(dialog.querySelectorAll('[data-dp-step]'));
    player(steps.length,i=>{
      el('Live').textContent=steps[i];
      rows.forEach((node,j)=>node.setAttribute('aria-pressed',String(i===j)));
      const node=rows[i],box=node.parentElement;box.scrollTop=node.offsetTop-box.clientHeight/2;
      const p=ctx('Lesson'),history=active.ldpc||active.polar;
      if(history){
        const arr=history.map(row=>row.llr??row.correct),min=Math.min(0,...arr),max=Math.max(1,...arr);
        const x=k=>45+k*860/Math.max(1,arr.length-1),y=v=>182-130*(v-min)/(max-min);
        p.fillText(active.ldpc?'后验 LLR':'目标位正确的幸存路径数',45,32);
        line(p,45,y(0),910,y(0));p.fillText(fmt(max),5,58,38);
        for(let j=0;j<arr.length;j++){
          if(j)line(p,x(j-1),y(arr[j-1]),x(j),y(arr[j]),'#55d2c4',2);
          marker(p,x(j),y(arr[j]),j===i-1?7:2,j===i-1?'#ffdb79':'#fff');
        }
      }else if(active.viterbi){
        const t=active.viterbi,depth=t.history.length;
        const x=k=>70+k*810/depth,y=k=>39+k*44;
        for(let j=0;j<4;j++)p.fillText(j.toString(2).padStart(2,'0'),18,y(j)+6);
        const reached=Math.min(i,depth),traced=Math.max(0,i-depth);
        for(let j=0;j<depth;j++)for(let k=0;k<4;k++){
          if(t.history[j].scores[k]==null)continue;
          const live=j>=depth-traced&&t.survivor[j].state===k;
          if(j<reached)line(p,x(j),y(t.history[j].predecessors[k]),x(j+1),y(k),live?'#ffda72':'#5ba4bd',live?4:1);
          marker(p,x(j+1),y(k),4,j===i-1?'#ffda72':'#58dbc4');
        }
        for(let j=0;j<depth;j++){
          p.fillStyle=t.history[j].step===active.index?'#ffda72':'#eefaff';p.fillText(t.history[j].step,x(j+1)-9,210);
        }
      }else if(active.hamming){
        const item=active.hamming.selected;
        ['发送','接收','纠正'].forEach((label,k)=>{
          const bits=[item.sent,item.received,item.corrected][k],y=23+k*64;
          p.fillStyle='white';p.fillText(label,35,y+31);
          if(i<[0,1,3][k])return;
          [...bits].forEach((v,j)=>{
            const x=136+j*108;p.fillStyle=bits[j]!==item.sent[j]?colors[1]:(k===2&&item.received[j]!==v?colors[2]:colors[0]);
            p.fillRect(x,y,85,46);p.fillStyle='white';p.fillText(v,x+36,y+30);
            if(i===2&&k===1&&item.syndrome===j+1){p.strokeStyle='#ffdf65';p.lineWidth=4;p.strokeRect(x,y,85,46)}
          });
        });
      }else{
        steps.forEach((s,j)=>{
          const x=60+840*j/Math.max(1,steps.length-1);
          if(j)line(p,60+840*(j-1)/Math.max(1,steps.length-1),94,x,94,'#64bdca',3);
          marker(p,x,94,18,j===i?'#ffc067':j<i?'#62dacf':'#5286a3');
          p.fillStyle='#fff';p.fillText(j+1,x-4,146);
        });
        p.fillText(steps[i],56,190,840);
      }
    });
    rows.forEach((node,j)=>node.onclick=()=>{el('Seek').value=j;el('Seek').dispatchEvent(new Event('input'))});
  }
  function compare(){
    const rows=data.branches,buttons=doc.graph?'':`<label>对照工程 <input id="dpOther" type="file" accept=".json"></label>`;
    if(rows.length<2){
      page(`<h4>同信道接收机对照</h4><p>选择相同发送信号与信道采样的工程 JSON，或载入并行接收示例。</p>${buttons} ${suggestion('graph')}`);
      bind('Other',addOther,'onchange');return;
    }
    const names=rows.map(v=>v.name),first=rows[a],second=rows[b],src=data.layers[0].bits;
    const types=['共同正确','A 独立恢复','B 独立恢复','共同错误'];
    const code=Array.from(src,(v,i)=>2*(v!==first.bits[i])+(v!==second.bits[i]));
    const totals=types.map((_,j)=>code.filter(k=>k===j).length);
    const palette=[colors[0],colors[2],colors[3],colors[1]],stages=Math.max(first.steps.length,second.steps.length);
    page(`<h4>同一信息位的两路接收结果</h4>
      <div class="dp-row"><label>A <select id="dpA">${opt(names,a)}</select></label>
      <label>B <select id="dpB">${opt(names,b)}</select></label>${buttons}</div>
      ${table(types,[totals])}${strip(types,palette)}
      ${plot('Diff',Math.min(430,36+17*Math.ceil(data.count/64)))}
      <p>第 ${data.bit} 位   ${types[code[data.bit-1]]}   A 误码 ${first.errors}   B 误码 ${second.errors}</p>
      <div class="dp-row">分歧位置 ${code.flatMap((v,i)=>v===1||v===2?[i+1]:[]).slice(0,40).map(n=>pick(n)).join('')||'两路交付一致'}</div>
      <h4>同步回放</h4>${controls()}<div class="dp-note" id="dpDiffLive"></div>`);
    const cv=el('Diff'),p=ctx('Diff'),h=(cv.height-28)/Math.ceil(data.count/64);
    code.forEach((v,i)=>{
      const x=31+14*i%896,y=15+Math.floor(i/64)*h;
      p.fillStyle=palette[v];p.fillRect(x,y,12,Math.max(1,h-1));
      if(data.bit===i+1){p.strokeStyle='#ffdf72';p.lineWidth=2;p.strokeRect(x-1,y-1,14,h+1)}
    });
    cv.onclick=guard(e=>{
      const [x,y]=move(cv,e),n=1+Math.floor((x-31)/14)+64*Math.floor((y-15)/h);
      if(n>0&&n<=data.count)return selectBit(n);
    });
    player(stages,i=>{
      const entry=v=>v.steps[i===stages-1?v.steps.length-1:Math.min(i,v.steps.length-2)];
      el('DiffLive').textContent=`A   ${entry(first)}\nB   ${entry(second)}`;
    });
    bind('A',()=>{const v=+el('A').value;if(v===b)b=a;a=v;return load({bit:data.bit})},'onchange');
    bind('B',()=>{const v=+el('B').value;if(v===a)a=b;b=v;return load({bit:data.bit})},'onchange');
    bind('Other',addOther,'onchange');
  }
  async function addOther(){
    const file=el('Other').files[0];
    if(!file)return;
    const prev=other;
    try{
      other=JSON.parse(await file.text());a=0;b=1;
      await load({bit:data.bit});
    }catch(e){other=prev;throw e}
  }
  const prompt=()=>data.matrix?'研究交织列数对误码率和吞吐率的影响':'研究信噪比和相位偏差对误码率的影响，目标 BER 低于 0.01';
  function assistant(){
    const qs=['为什么第 '+data.bit+' 位发生变化？','误码集中在哪些码字？','如何验证相位偏差与噪声？','软判决挽救了哪些位？','增加交织深度有何影响？'];
    page(`<h4>🐳 谛听  误码归因</h4><div class="dp-row">${qs.map((q,i)=>`<button type="button" data-dp-question="${i}">${q}</button>`).join('')}</div>
      <textarea id="dpQuestion" rows="2" aria-label="误码问题" placeholder="询问位序、判决、差错或接收方案" maxlength="600">${esc(question)}</textarea>
      <div class="dp-row">${btn('Ask','根据本帧回答')}${btn('Verify','对照验证原因')}${btn('Research','设计复验')}</div>
      <div class="dp-note">${esc(data.answer)}</div>
      ${data.diagnosis?table(['验证因素','实际调整',data.diagnosis.metric+' 改善'],data.diagnosis.rows.map(row=>[esc(row.title),esc(row.edits.join('，')),fmt(row.change)])):''}
      <div class="dp-row"><button data-dp-tab="burst">交织列数对照</button><button data-dp-tab="decode">查看译码过程</button>
      <button data-dp-tab="confidence">定位判决点</button></div>`);
    const query=verify=>load({bit:data.bit,question:el('Question').value,verify});
    bind('Ask',()=>query(false));bind('Verify',()=>query(true));
    dialog.querySelectorAll('[data-dp-question]').forEach(button=>button.onclick=guard(()=>{
      el('Question').value=qs[+button.dataset.dpQuestion];return query(false);
    }));
    bind('Research',guard(async()=>{
      if(el('Example').value!=='canvas')await lab.restoreDocument(clone(doc),true);
      dialog.close();return window.CommunicationResearch.open({prompt:prompt()});
    }));
  }
  function report(){
    page(`<h4>误码专题   ${esc(doc.name||'通信链路')}</h4><p>信源与接收序号从 1 开始   种子 ${data.seed}</p>
      <div class="dp-note">${esc(data.summary)}</div>
      ${data.hamming?table(['选中码字','发送','接收','综合征','纠正后'],[[
        data.hamming.selected.word,data.hamming.selected.sent,data.hamming.selected.received,data.hamming.selected.syndrome,data.hamming.selected.corrected]]):''}
      ${data.experiment?table(['交织列数','最终误码','BER'],data.experiment.map(row=>[row.columns,row.errors,pct(row.ber)])):''}
      ${data.diagnosis?`<p>${esc(data.diagnosis.summary)}</p>`:''}
      <h4>实验图与结论</h4><img id="dpFigure" alt="整帧追踪专题图">
      <p>点击顶部「记入手册」，从观测档案打开本页或编入实验报告。</p>`);
    el('Figure').src=image();
  }
  function image(){
    const cv=document.createElement('canvas'),p=cv.getContext('2d');
    const extra=el('Page').querySelector('canvas:not(#dpMap)');
    const height=data.layers.length*38+214;
    cv.width=1080;cv.height=height+(extra?extra.height+60:0);
    p.fillStyle='#092f45';p.fillRect(0,0,cv.width,cv.height);p.fillStyle='#fff';
    p.font='bold 26px "Microsoft YaHei"';p.fillText(`整帧追踪   第 ${data.bit} 位   BER ${pct(data.metrics.ber)}   种子 ${data.seed}`,24,43);
    p.font='16px "Microsoft YaHei"';
    states.forEach((s,i)=>{p.fillStyle=colors[i];p.fillRect(30+174*i,70,19,17);p.fillStyle='#fff';p.fillText(s,56+174*i,84)});
    data.layers.forEach((row,i)=>{
      const y=110+i*38,n=row.status.length,w=818/n;
      p.fillStyle='#fff';p.fillText(row.title,26,y+18,134);p.fillText(row.index,161,y+18,62);
      p.fillStyle=colors[0];p.fillRect(220,y,818,21);
      for(let j=0;j<n;j++)if(row.status[j]!=='0'){p.fillStyle=colors[+row.status[j]];p.fillRect(220+j*w,y,Math.max(1,w),21)}
      p.strokeStyle='#ffda78';p.lineWidth=2;p.strokeRect(220+(row.index-.5)*w-Math.max(3,w/2),y-2,Math.max(6,w),25);
    });
    p.fillStyle='#fff';p.fillText(data.summary.split('\n')[0],27,height-62);
    p.fillText(data.summary.split('\n')[1],27,height-30,1010);
    if(extra){p.fillText(tabs[tab],27,height+6);p.drawImage(extra,60,height+24)}
    return cv.toDataURL('image/png');
  }
  bind('Export',()=>{
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify({document:doc,...data})],{type:'application/json'}));
    a.download='depth-'+data.seed+'-'+data.bit+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  });
  bind('Pin',async()=>{
    const details={bit:data.bit,window:windowSize,tab,question:data.question,verify:!!data.diagnosis,
      experiment:!!data.experiment,range:[start,end],compare:[a,b],symbol:symbolFocus,input_hash:data.input_hash,other};
    const summary=[tab==='assistant'?data.answer:data.summary,tab==='assistant'?'':data.diagnosis?.summary,
      data.experiment?.map(v=>v.columns+' 列 '+v.errors+' 个错误').join('，')].filter(Boolean).join('\n');
    el('Pin').disabled=true;
    try{
      await window.communicationNotebook.add({kind:'depth',title:'误码专题  '+tabs[tab]+'  第 '+data.bit+' 位',
        document:doc,summary,metrics:data.metrics,details,image:image()});
      message('✓ 已记入实验手册');
    }finally{el('Pin').disabled=false}
  });
  window.CommunicationDepth={open};
};
