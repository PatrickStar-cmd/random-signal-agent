/* Follow the actual decision samples and numbered observation points. */
window.createCommunicationTrace=function(core,ctx){
  'use strict';
  const {root,byId,get,esc}=core,host=byId('cmScopeHost'),dial=byId('cmWhaleScope');
  const idOf=card=>card.dataset.key||card.dataset.cmId;
  const graph=()=>ctx.graphEditor.active();
  const cards=()=>[...root.querySelectorAll(graph()?'#cmGraphStage [data-key]:not([data-lane="analysis"])':'#cmProgram [data-cm-id]')];
  const current=()=>graph()?ctx.graphEditor.selectedKey():get().selectedId;
  const pins=[null,null,null,null];
  const rack=document.createElement('section');
  rack.id='ctRack';rack.setAttribute('aria-label','多点信号探针');
  rack.innerHTML=`<div class="ct-actions"><button type="button" id="ctOpen">🔍 逐位追踪</button>
    <button type="button" id="ctTour">▷ 逐级演示</button></div>
    <div class="ct-rack"><span>拖到积木</span>${pins.map((_,i)=>'<button type="button" data-ct-pin="'+i+'" title="拖到积木或点击固定当前观察点" aria-label="编号探针 '+(i+1)+'">'+(i+1)+'</button>').join('')}</div>
    <div id="ctPins"></div>`;
  const panel=document.createElement('section');
  panel.id='ctTrace';panel.hidden=true;panel.setAttribute('aria-label','逐位误码追踪');
  panel.innerHTML=`<div class="ct-header"><b>逐位追踪</b><button type="button" id="ctClose">返回舷窗</button></div>
    <div id="ctSelection"><div class="ct-nav"><button type="button" id="ctPrev" title="上一误码">‹</button>
      <label>第 <input type="number" min="1" step="1" required form="ctStandalone" id="ctBit" aria-label="信息位序号"> 位</label>
      <button type="button" id="ctGo">定位</button><button type="button" id="ctNext" title="下一误码">›</button></div>
      <details id="ctErrorList"><summary></summary><div></div></details></div>
    <div id="ctState" role="status"></div>
    <div id="ctControls" class="ct-nav"><button type="button" id="ctPlay">▶ 播放</button>
      <button type="button" id="ctStep">单步</button>
      <select id="ctSpeed" aria-label="演示速度"><option value="1500">慢速</option><option value="800" selected>常速</option><option value="400">快速</option></select></div>
    <div id="ctFocus" aria-live="polite"></div><canvas width="600" height="570" id="ctPlot" aria-label="选中位星座判决和采样窗口"></canvas>
    <div id="ctSymbol"></div><div id="ctPath"></div>
    <div class="ct-nav"><button type="button" id="ctDepth">🧬 整帧分析</button>
    <button type="button" id="ctNote">📌 记入手册</button></div>`;
  host.append(rack,panel);
  const sink=byId('cmSinkCanvas');
  const sinkButton=document.createElement('button');
  sinkButton.type='button';sinkButton.id='ctSink';sinkButton.textContent='🔍 追踪误码';
  byId('cmSinkCaption').after(sinkButton);
  const reduce=matchMedia('(prefers-reduced-motion:reduce)');
  let lastResult, data, stages=[], index=-1, timer=0, version=0, choosing=false, rewind=false;
  function context(card){return card.querySelector('.cm-block-select strong,[data-node-title]')?.textContent||idOf(card)}
  function lights(list){
    if(reduce.matches)return;
    const step=Math.min(100,1250/list.length);
    list.forEach((card,i)=>{
      const light=document.createElement('i');
      light.className='ct-signal';light.style.animationDelay=i*step+'ms';
      light.onanimationend=()=>light.remove();card.append(light);
    });
  }
  function pinPlot(canvas,a){
    const c=canvas.getContext('2d');
    c.fillStyle='#0e3751';c.fillRect(0,0,240,64);
    c.strokeStyle='#7ac4de69';c.beginPath();c.moveTo(0,32);c.lineTo(240,32);c.stroke();
    const n=Math.min(48,a.i.length),y=v=>32-25*v/(a.peak||1);
    for(const [values,color] of [[a.i,'#78ebde'],[a.q,'#f8bf58']]){
      if(!values?.some(Number)&&values===a.q)continue;
      c.beginPath();c.strokeStyle=color;c.lineWidth=2;
      for(let i=0;i<n;i++){
        const x=4+232*i/Math.max(1,n-1);
        if(i&&a.domain==='比特')c.lineTo(x,y(values[i-1]));
        c.lineTo(x,y(values[i]));
      }
      c.stroke();
    }
  }
  function updatePins(){
    root.querySelectorAll('.ct-badge').forEach(e=>e.remove());
    const output=byId('ctPins');output.replaceChildren();
    const list=cards();
    pins.forEach((key,i)=>{
      const card=list.find(b=>idOf(b)===key);
      const handle=rack.querySelector('[data-ct-pin="'+i+'"]');
      handle.setAttribute('aria-pressed',String(!!card));
      if(!card){pins[i]=null;return;}
      const badge=document.createElement('b');badge.className='ct-badge';badge.textContent=i+1;
      badge.style.right=(3+22*card.querySelectorAll('.ct-badge').length)+'px';card.append(badge);
      const {a}=ctx.instruments.selected(key);
      const line=document.createElement('div');
      line.innerHTML='<button type="button" class="ct-reading"><b>'+(i+1)+'  '+esc(context(card))+'</b><canvas width="240" height="64"></canvas><small></small></button>'+
        '<button class="ct-unpin" type="button" aria-label="移除探针 '+(i+1)+'">×</button>';
      const reading=line.firstElementChild,plot=line.querySelector('canvas');
      plot.hidden=!a?.i?.length;
      if(!plot.hidden)pinPlot(plot,a);
      line.querySelector('small').textContent=a?a.count+' 点   RMS '+Number(a.rms.toPrecision(4)):'等待运行';
      reading.onclick=()=>{if(a)ctx.instruments.open(key);else pick(key)};
      line.lastElementChild.onclick=()=>{pins[i]=null;updatePins()};
      output.append(line);
    });
    ctx.instruments.observe();
  }
  let drag;
  rack.querySelectorAll('[data-ct-pin]').forEach((button,i)=>{
    button.onpointerdown=e=>{
      if(e.button||get().busy)return;
      button.setPointerCapture(e.pointerId);
      drag={x:e.clientX,y:e.clientY,id:e.pointerId};
    };
    button.onpointermove=e=>{
      if(drag?.id!==e.pointerId)return;
      if(!drag.mark&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5)return;
      if(!drag.mark){
        drag.mark=document.createElement('span');drag.mark.className='ct-float';
        drag.mark.textContent=i+1;document.body.append(drag.mark);
      }
      drag.mark.style.transform='translate('+e.clientX+'px,'+e.clientY+'px)';
      drag.card?.classList.remove('cw-target');
      drag.card=document.elementFromPoint(e.clientX,e.clientY)?.closest('#cmProgram [data-cm-id],#cmGraphStage [data-key]');
      drag.card?.classList.add('cw-target');
    };
    button.onpointerup=button.onpointercancel=button.onlostpointercapture=e=>{
      if(drag?.id!==e.pointerId)return;
      if(e.type==='pointerup'&&!get().busy){
        if(drag.card)pins[i]=idOf(drag.card);
        else if(!drag.mark)pins[i]=current();
        updatePins();
      }
      drag.card?.classList.remove('cw-target');drag.mark?.remove();drag=null;
    };
    button.onclick=e=>{if(!e.detail&&!get().busy){pins[i]=current();updatePins()}};
  });

  function paint(record){
    const canvas=byId('ctPlot'),c=canvas.getContext('2d'),s=record.symbol;
    canvas.height=s?562:208;
    c.scale(2,2);c.fillStyle='#092e49';c.fillRect(0,0,300,canvas.height/2);
    const amber='#ffd26d',green='#73efe0',coral='#ff8f72';
    function line(x,y,a,b,color,width=1){
      c.strokeStyle=color;c.lineWidth=width;c.beginPath();c.moveTo(x,y);c.lineTo(a,b);c.stroke();
    }
    function label(text,x,y,color='#e5f4ff'){
      c.fillStyle=color;c.font='12px system-ui';c.fillText(text,x,y);
    }
    function dot(x,y,r,color){
      c.fillStyle=color;c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.fill();
    }
    if(s){
      const peak=Math.max(1,...s.ideal.flat().map(Math.abs),...s.decision.map(Math.abs))*1.24;
      const X=v=>150+v*76/peak,Y=v=>91-v*76/peak;
      function boundaries(axis){
        const coords=[...new Set(s.ideal.map(p=>p[axis]))].sort((a,b)=>a-b);
        return coords.slice(1).map((n,i)=>(coords[i]+n)/2);
      }
      const region=(limits,x)=>[limits.findLast(v=>v<x)??-peak,limits.find(v=>v>x)??peak];
      const vert=boundaries(0),hor=boundaries(1);
      const [lo,hi]=region(vert,s.chosen[0]),[bot,top]=region(hor,s.chosen[1]);
      c.fillStyle='#a8e9ff28';c.fillRect(X(lo),Y(top),X(hi)-X(lo),Y(bot)-Y(top));
      c.setLineDash([3,4]);
      for(const x of vert)line(X(x),15,X(x),167,'#6aafcf');
      for(const y of hor)line(74,Y(y),226,Y(y),'#6aafcf');
      c.setLineDash([]);
      for(const [x,y] of s.cloud)if(Math.abs(y)<=peak&&Math.abs(x)<=peak)dot(X(x),Y(y),1.7,'#6be6e188');
      for(const [x,y] of s.ideal){line(X(x)-4,Y(y),X(x)+4,Y(y),amber);line(X(x),Y(y)-4,X(x),Y(y)+4,amber)}
      line(X(s.tx[0]),Y(s.tx[1]),X(s.decision[0]),Y(s.decision[1]),'#fff',1.5);
      dot(X(s.tx[0]),Y(s.tx[1]),4,amber);dot(X(s.decision[0]),Y(s.decision[1]),4,coral);
      label('发送',10,26,amber);label(s.sent,10,43);label('判决',251,26,coral);label(s.decided,251,43);
      label('Q',147,13);label('I',230,96);label('判决区',246,158,'#9dd6eb');
    }
    const w=s?s.window:record.bits,lines=s?[w.rx.map(p=>p[0]),w.rx.map(p=>p[1])]:[w.source,w.sink];
    const count=lines[0].length,index=(s?s.number:record.bit)-w.start;
    const left=i=>16+i*268/Math.max(1,count-1),center=s?222:45;
    const amplitude=Math.max(1,...lines.flat().map(Math.abs));
    const y=val=>s?center-val*27/amplitude:center+15-30*val;
    label(s?'信道 I':'发送位',10,center-25,green);label(s?'Q':'信宿位',63,center-25,amber);
    label((s?'符号 ':'信息位 ')+(index+w.start),193,center-25,coral);
    line(16,center,284,center,'#5f98b8');line(left(index),center-20,left(index),center+28,coral);
    lines.forEach((arr,k)=>{
      const color=k?amber:green;
      for(let i=1;i<count;i++){
        line(left(i-1),y(arr[i-1]),left(i),y(arr[i]),color,1.6);
      }
      dot(left(index),y(arr[index]),3,color);
    });
    label(w.start,12,center+48);label(w.start+count-1,248,center+48);
  }
  const point=v=>'('+v.map(x=>Number(x.toFixed(3))).join(', ')+')';
  function explain(s){
    if(s.kind==='hamming_encode')return '码字 '+s.codeword+'  '+s.word+'  数据位 '+s.word_position;
    if(s.kind==='hamming_decode')return '接收 '+s.word+'  综合征 '+s.syndrome+'\n'+
      (s.syndrome?'翻转第 '+s.syndrome+' 位':'保留码字')+' → '+s.corrected+'\n'+
      '错位 '+(s.wrong.join('、')||'无')+'   残留 '+(s.remaining.join('、')||'无')+
      (s.syndrome?(s.remaining.length?'  误纠':'  已纠正'):'');
    if(s.kind==='bit_flip')return '码字 '+s.changed.codeword+' 第 '+s.changed.position+' 位  '+s.changed.before+' → '+s.changed.after;
    if(s.kind==='deinterleave'||s.kind==='interleave')return '第 '+s.input_position+' 位 → 第 '+s.position+' 位';
    if(s.bits)return '编码位组 '+s.bits+' → 符号 '+s.position+'  '+point(s.point);
    if(s.label_bits)return '符号 '+s.input_position+' → '+s.label_bits+'  取第 '+s.lane+' 位'+
      (s.related_errors.length?'\n相关判错位  '+s.related_errors.join('、'):'');
    if(s.point)return '符号 '+s.position+'  '+point(s.point)+'\n偏移 '+point(s.delta);
    if(s.value!=null)return '第 '+s.position+' 位  '+s.value;
    return s.info;
  }
  function pick(id){
    let card=cards().find(b=>idOf(b)===id);
    if(!card)return;
    choosing=true;
    try{
      if(graph()){
        ctx.graphEditor.select(id,true);
        card=cards().find(b=>idOf(b)===id);
      }
      else core.selectBlock(id);
    }finally{choosing=false}
    const view=card.closest('.cm-scratch-viewport');
    if(view){
      const r=card.getBoundingClientRect(),v=view.getBoundingClientRect();
      if(r.top<v.top||r.bottom>v.bottom)view.scrollTop+=r.top-v.top-(v.height-r.height)/2;
    }
    lights([card]);
  }
  function show(i,select=true){
    index=i;rewind=false;
    const st=stages[i];
    if(!st)return;
    if(!timer)byId('ctPlay').textContent=index===stages.length-1?'▶ 重播':'▶ 播放';
    byId('ctFocus').textContent=(i+1)+' / '+stages.length+'   '+st.label+'\n'+explain(st);
    byId('ctFocus').classList.toggle('ct-fault',!!st.mismatch||!!st.related_errors?.length);
    byId('ctPath').querySelectorAll('button').forEach((b,n)=>b.setAttribute('aria-pressed',String(n===i)));
    if(select)pick(st.id);
  }
  function pause(){
    clearInterval(timer);timer=0;
    byId('ctPlay').textContent=index===stages.length-1?'▶ 重播':'▶ 播放';
  }
  function step(){
    show(rewind?0:(index+1)%stages.length);
    if(index===stages.length-1)pause();
  }
  function play(){
    if(timer){pause();return}
    if(rewind||index===stages.length-1||index<0)show(0);
    timer=setInterval(step,Number(byId('ctSpeed').value));
    byId('ctPlay').textContent='Ⅱ 暂停';
  }
  function dismiss(){
    version++;pause();index=-1;data=null;stages=[];
    panel.hidden=true;dial.hidden=false;rack.hidden=false;
    root.querySelectorAll('.ct-suspect').forEach(b=>b.classList.remove('ct-suspect'));
    if(!host.hidden)host.scrollTop=0;
    ctx.instruments.observe();
  }
  function render(){
    const first=stages.find(s=>s.id===data?.first_error);
    const direct=stages.find(s=>s.id===data?.first_bit_error);
    const result=byId('ctState');
    panel.querySelector('.ct-header b').textContent=data?'逐位追踪':'逐级演示';
    byId('ctSelection').hidden=byId('ctPlot').hidden=byId('ctNote').hidden=byId('ctDepth').hidden=!data;
    byId('ctControls').hidden=!stages.length;
    byId('ctSymbol').textContent='';
    if(data){
      byId('ctBit').max=data.count;byId('ctBit').value=data.bit;
      const list=byId('ctErrorList');
      list.open=false;
      list.querySelector('summary').textContent='误码 '+data.errors.length+' / '+data.count+' 位';
      const box=list.querySelector('div');box.replaceChildren();
      const more=()=>{
        const shown=box.querySelectorAll('[data-ct-bit]').length;
        box.querySelector('button.ct-more')?.remove();
        const rows=data.errors.slice(shown,shown+100);
        box.insertAdjacentHTML('beforeend',rows.map(n=>'<button type="button" data-ct-bit="'+n+'">'+n+'</button>').join(''));
        if(data.errors.length>shown+rows.length){
          const btn=document.createElement('button');btn.type='button';btn.className='ct-more';
          btn.textContent='更多';btn.onclick=more;box.append(btn);
        }
      };
      more();
      byId('ctPrev').disabled=byId('ctNext').disabled=!data.errors.length;
      const s=data.symbol;
      if(s)byId('ctSymbol').textContent='第 '+s.number+' 符号  '+Number((s.time_s*1000).toPrecision(5))+
        ' ms\n发送 '+point(s.tx)+'\n信道 '+point(s.rx)+'\n判决前 '+point(s.decision)+'\n判决前偏移 '+point(s.delta);
      result.textContent='位 '+data.bit+'  '+data.sent+' → '+data.received+'   '+(data.sent===data.received?'正确':'误码')+
        (first?'\n首次关联差错  '+first.label:'')+
        (direct&&direct!==first?'\n所选位首次出错  '+direct.label:'');
      paint(data);
    }else result.textContent='逐级查看观察点';
    const path=byId('ctPath');path.replaceChildren();
    stages.forEach((stage,i)=>{
      const row=document.createElement('button');row.type='button';
      const fault=stage.mismatch||!!stage.related_errors?.length;
      if(fault)cards().find(b=>idOf(b)===stage.id)?.classList.add('ct-suspect');
      row.classList.toggle('ct-fault',fault);
      row.textContent=(i+1)+'  '+stage.label+(stage===first?'  首次关联差错':'')+'\n'+explain(stage);
      row.onclick=()=>{pause();show(i)};path.append(row);
    });
    index=-1;pause();
    show(first?stages.indexOf(first):0);rewind=!!first;
  }
  function snapshot(){
    return window.communicationNotebook.snapshot();
  }
  async function open(bit,tour=false){
    if(get().busy)return;
    try{
      if(!get().result)await ctx.runDocument();
      dismiss();ctx.layout.showProbe();
      const ticket=version,result=get().result;
      host.scrollTop=0;
      if(tour){
        stages=cards().map(card=>{
          const id=idOf(card),{a}=ctx.instruments.selected(id);
          return {id,label:context(card),info:a?a.domain+'   '+a.count+' 点   RMS '+Number(a.rms.toPrecision(4)):'待测量'};
        });
      }else{
        if(graph())throw Error('并行图可选逐级演示，逐位追踪请选择单路收发链路。');
        const record=await ctx.request('bit-trace',{document:snapshot(),bit,token:result.token});
        if(version!==ticket||get().result!==result)return;
        data=record;stages=data.stages;
      }
      rack.hidden=dial.hidden=true;panel.hidden=false;
      render();
      if(tour)play();
      if(matchMedia('(max-width:740px)').matches)panel.scrollIntoView({block:'nearest'});
    }catch(error){
      dismiss();core.status(error.message,true);
    }
  }
  function jump(direction){
    const rows=data.errors;
    const next=direction>0?rows.find(n=>n>data.bit)??rows[0]:rows.findLast(n=>n<data.bit)??rows.at(-1);
    open(next);
  }
  window.openCommunicationTrace=bit=>open(bit);
  byId('ctDepth').onclick=()=>{pause();window.CommunicationDepth.open({bit:data.bit})};
  byId('ctOpen').onclick=sinkButton.onclick=()=>open();
  byId('ctTour').onclick=()=>open(undefined,true);
  byId('ctClose').onclick=dismiss;
  byId('ctNext').onclick=()=>jump(1);
  byId('ctPrev').onclick=()=>jump(-1);
  byId('ctErrorList').onclick=e=>{
    const bit=e.target.dataset.ctBit;
    if(bit)open(Number(bit));
  };
  const input=byId('ctBit');
  byId('ctGo').onclick=()=>{if(input.reportValidity())open(input.valueAsNumber)};
  input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();byId('ctGo').click()}};
  byId('ctPlay').onclick=play;
  byId('ctStep').onclick=()=>{pause();step()};
  byId('ctSpeed').onchange=()=>{if(timer){pause();play()}};
  byId('ctNote').onclick=async()=>{
    pause();
    const symbol=data.symbol,decoder=stages.find(s=>s.kind==='hamming_decode');
    const metrics={信息位:data.bit,发送:data.sent,接收:data.received,误码数:data.errors.length,比特数:data.count,
      ber:data.errors.length/data.count};
    if(symbol)Object.assign(metrics,{符号序号:symbol.number,符号内位次:symbol.lane});
    if(decoder)Object.assign(metrics,{码字:decoder.codeword,综合征:decoder.syndrome});
    const note=byId('ctNote');note.disabled=true;
    try{
      await window.communicationNotebook.add({kind:'trace',document:snapshot(),title:'逐位追踪  第 '+data.bit+' 位',
        summary:[byId('ctState').textContent,byId('ctSymbol').textContent,decoder&&explain(decoder)].filter(Boolean).join('\n'),
        details:{bit:data.bit,input_hash:data.input_hash,stages},metrics,image:byId('ctPlot').toDataURL('image/png')});
      note.textContent='✓ 已记入';
      setTimeout(()=>note.textContent='📌 记入手册',1800);
    }catch(e){core.status(e.message,true)}
    finally{note.disabled=false}
  };
  sink.addEventListener('click',e=>{
    const s=get().result?.sink;
    if(!s||s.kind!=='digital'||graph())return;
    const rect=sink.getBoundingClientRect(),width=Math.max(240,Math.round(rect.width));
    // Match the existing sink's 43 px left and 15 px right axis margins.
    const x=(e.clientX-rect.left)*width/rect.width-43;
    if(x < -3 || x > width-55)return;
    const f=Math.min(1,Math.max(0,x/(width-58)));
    open(1+Number(byId('cmOffset').value)+Math.round(f*(s.plot_count-1)));
  });
  root.addEventListener('cm-select',()=>{
    if(panel.hidden||choosing)return;
    pause();
    const i=stages.findIndex(s=>s.id===current());
    if(i!==-1)show(i,false);
  });
  function sync(){
    const {busy,result}=get();
    byId('ctOpen').disabled=byId('ctTour').disabled=busy;
    sinkButton.hidden=!result||result.sink?.kind!=='digital'||graph();
    if(!sinkButton.hidden)sink.title='点击信宿图中的比特查看完整路径';
    else sink.removeAttribute('title');
    if(busy){pause();return}
    if(result!==lastResult){
      lastResult=result;dismiss();
      if(result&&!root.hidden)lights(cards().filter(b=>b.getClientRects().length));
    }
    if(pins.some(Boolean))updatePins();
  }
  root.addEventListener('cm-state',sync);
  root.addEventListener('cm-scratch-render',sync);
  root.addEventListener('click',e=>{
    const side=e.target.closest('[data-side]')?.dataset.side;
    if(side&&side!=='probe')pause();
  });
  new MutationObserver(()=>{if(root.hidden)pause()}).observe(root,{attributes:true,attributeFilter:['hidden']});
  sync();
};
