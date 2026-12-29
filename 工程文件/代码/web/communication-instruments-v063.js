/* Extra instruments consume the same aligned acquisition as the original bench. */
window.CommunicationStation=(()=>{
  'use strict';
  const tools=[
    ['vector','📡','矢量信号分析仪'],['network','📐','网络分析仪'],['phase_noise','🌫️','相位噪声分析仪'],
    ['jitter','🕒','抖动分析仪'],['distortion','🔉','失真分析仪'],['sounder','📶','信道探测仪'],
    ['counter','⏱️','频率计'],['protocol','🔍','协议分析仪']
  ];
  const empty={
    vector:'选择数字调制判决，接入 A 测量和可选的 B 参考。',network:'A 接输出，B 接输入，采集至少 16 点有变化的波形。',
    phase_noise:'请接入至少 32 点的载波，调制信号可用 B 路发送参考消除数据相位。',jitter:'请在 I 路采集至少三个上升沿。',
    distortion:'请接入 I 路单音，采集至少 32 点及 3 个完整周期。',sounder:'A 接收、B 发送。用宽带激励或减小信道分析仪抽头数，使各抽头可辨识。',
    counter:'请在 I 路采集两个或更多上升沿。',protocol:'请接入完整串口帧或选择分包比特，确认逻辑分析仪的波特率与电平。'
  };
  const button=(id,title)=>'<button type="button" id="ci'+id+'">'+title+'</button>';
  const controls=select=>({
    vector:select('VectorPlot','显示',{iq:'误差矢量',amplitude:'幅度误差',phase:'相位误差'}),
    network:select('NetworkPlot','传输',{gain_db:'幅频',phase_deg:'相频',delay:'群时延',coherence:'相干系数'}),
    phase_noise:select('PhasePlot','偏移频率',{ssb_db:'单边带谱',integrated_deg:'积分相位噪声'}),
    jitter:select('JitterPlot','显示',{tie:'时间间隔误差',periods:'周期抖动',cycle:'相邻周期差',hist:'TIE 直方图'}),
    sounder:select('SounderPlot','显示',{pdp:'功率时延谱',corr:'频率相关',doppler:'多普勒谱'}),
    protocol:select('Protocol','帧',{uart:'UART 自动识别 RS1',rs1:'UART RS1',packet:'分包比特 CRC16'})
  });
  const extras=(input,select)=>({
    scope:'<details><summary>数学通道  参考波形  余辉</summary><div class="ci-options">'+
      select('Math','数学通道',{off:'关闭',add:'A + B',sub:'A − B',mul:'A × B',div:'A ÷ B',diff:'A 差分',integral:'A 积分',fft:'A FFT'})+
      input('MathGain','数学显示增益',1,-1e6,1e6)+input('Scale','纵轴上限  0 自动',0,0,1e30)+
      select('Persistence','余辉',{none:'关闭',fade:'余辉叠加',density:'密度显示'})+
      input('Decay','衰减帧数',5,1,16,1)+button('ResetGlow','清除余辉')+button('Keep','保存 A 参考')+
      select('Baseline','基准',{off:'关闭',show:'参考波形',delta:'A − 参考'})+'</div><p id="ciBaselineInfo"></p></details>'+
      '<details><summary>通道自动测量</summary><div id="ciReadings"></div></details>',
    spectrum:'<div class="ci-options">'+select('Marker','峰值标注',{1:'主峰',3:'前三峰',5:'前五峰',0:'关闭'})+
      button('Receive','📡 转入自主接收')+'</div><div id="ciPeaks"></div>',
    protocol:'<details><summary>帧结构与校验记录</summary><div id="ciPackets"></div></details>'+
      '<p>RS1 使用同步字、序号、位数、负载与 CRC16。分包格式使用序号、字节数、负载与 CRC16。</p>'
  });
  const bar=(select,list)=>'<div class="ci-helm"><details><summary>📟 仪器库  '+list.length+' 台</summary>'+
    '<div class="ci-tools" aria-label="选择可见仪器">'+list.map(([k,e,n])=>
      '<button type="button" data-ci-tool="'+k+'" aria-pressed="true">'+e+' '+n+'</button>').join('')+'</div></details>'+
    select('Layout','布局',{auto:'自适应',single:'单列',dual:'双列',triple:'三列'})+
    select('Jump','定位',{'':'选择仪器',...Object.fromEntries(list.map(([k,e,n])=>[k,e+' '+n]))})+
    button('Continuous','▷ 连续采集')+button('Auto','自动量程')+button('SaveBench','保存布局')+button('RestoreBench','载入布局')+
    '<label class="ci-note">标注<input id="ciNote" type="text" maxlength="80" placeholder="写入选中图表"></label></div>';
  function metrics(d){
    return {
      vector:{'矢量 EVM / %':d.vector?.evm,'MER / dB':d.vector?.mer_db,'相位误差 / °':d.vector?.phase_rms},
      network:{'传输峰值 / dB':d.network&&Math.max(...d.network.gain_db)},
      phase_noise:{'积分相位噪声 / °':d.phase_noise?.integrated_deg.at(-1)},
      jitter:{'周期抖动':d.jitter?.period_rms,'TIE 峰峰值':d.jitter?.tie_pp},
      distortion:{'THD / %':d.distortion?.thd,'THD+N / %':d.distortion?.thdn,'SINAD / dB':d.distortion?.sinad,'SFDR / dB':d.distortion?.sfdr},
      sounder:{'RMS 时延':d.sounder?.rms,'相干带宽 50%':d.sounder?.bw50,'多普勒峰值':d.sounder?.doppler?.peak},
      counter:{'频率':d.counter?.frequency,'占空比':d.counter?.duty},
      protocol:{'CRC 异常':d.protocol?.crc_errors,'缺失序号':d.protocol?.missing,'重复序号':d.protocol?.retries}
    };
  }
  function plots({$,graph,range,fmt,info,pct,colors,snap,time,timeUnit,link}){
    const unit=()=>snap().sample_rate?'Hz':'周 / 点';
    const seconds=()=>snap().sample_rate?'s':'点';
    const freq=v=>fmt(v,' '+unit());
    const duration=v=>fmt(v,' '+seconds());
    function line(key,x,y,xLabel,yLabel,step){
      const valid=y.filter(Number.isFinite);
      const v=graph(key,[x[0],x.at(-1)===x[0]?x[0]+1:x.at(-1)],valid.length?range(valid):[-1,1],xLabel,yLabel);
      let start=0;
      for(let i=0;i<=x.length;i++){
        if(Number.isFinite(y[i]) && !(step&&x[i]-x[i-1]>1.5*step))continue;
        if(i-start===1)v.dot(x[start],y[start],2.5,colors[1]);
        if(i-start>1)v.path(x.slice(start,i),y.slice(start,i),colors[1]);
        start=Number.isFinite(y[i])?i:i+1;
      }
      return v;
    }
    const count=values=>values.map((_,i)=>i+1);
    function vector(){
      const d=snap().vector, k=$('VectorPlot').value;
      if(k==='iq'){
        const r=Math.max(.01,...d.i.map(Math.abs),...d.q.map(Math.abs))*1.08;
        const canvas=$('Plot-vector'), aspect=Math.max(1,(canvas.clientWidth-79)/(canvas.clientHeight-52));
        const v=graph('vector',[-r*aspect,r*aspect],[-r,r],'ΔI / RMS','ΔQ / RMS');
        d.i.forEach((x,i)=>v.dot(x,d.q[i],2,'#166b8880'));
      }else line('vector',count(d[k]),d[k],'判决序号',k==='amplitude'?'幅度误差 / %':'相位误差 / °');
      info('vector',(d.reference==='B'?'B 路参考':'最近理想点')+'    EVM '+fmt(d.evm,'%')+'    MER '+(d.mer_db==null?'∞ dB':fmt(d.mer_db,' dB'))+
        '\n幅度误差 RMS '+fmt(d.amplitude_rms,'%')+'    相位误差 RMS '+fmt(d.phase_rms,'°'));
    }
    function network(){
      const d=snap().network, k=$('NetworkPlot').value;
      line('network',d.hz,d[k],unit(),{gain_db:'增益 / dB',phase_deg:'相位 / °',delay:'群时延 / '+seconds(),coherence:'相干系数'}[k],d.step);
      const i=d.gain_db.indexOf(Math.max(...d.gain_db));
      info('network','A 输出 / B 输入    H1 估计    '+d.hz.length+' 个有效频点\n峰值 '+fmt(d.gain_db[i],' dB')+
        ' @ '+freq(d.hz[i])+'    群时延 '+duration(d.delay[i])+'    相干系数 '+fmt(d.coherence[i]));
    }
    function phase_noise(){
      const d=snap().phase_noise, k=$('PhasePlot').value;
      line('phase_noise',d.hz,d[k],'偏移 / '+unit(),k==='ssb_db'?(snap().sample_rate?'SSB / dBc/Hz':'SSB / dBc/归一化频率'):'累计 RMS / °');
      info('phase_noise',(d.aided?'A 相对 B':'A 载波')+'    线性频率 '+freq(d.frequency)+'    去趋势 RMS '+fmt(d.rms_deg,'°')+
        '\n积分 '+freq(d.hz[0])+' 至 '+freq(d.hz.at(-1))+'    '+fmt(d.integrated_deg.at(-1),'°'));
    }
    function jitter(){
      const d=snap().jitter, k=$('JitterPlot').value;
      if(k==='hist'){
        const v=graph('jitter',range(d.bin_center),[0,Math.max(...d.hist)*1.08],'TIE / '+seconds(),'计数');
        const w=(v.x1-v.x0)/d.hist.length;
        d.hist.forEach((value,i)=>{v.c.fillStyle=colors[1];v.c.fillRect(v.x(d.bin_center[i])-w*.4,v.y(value),w*.8,v.y1-v.y(value));});
      }else line('jitter',count(d[k]),d[k],'上升沿序号',seconds());
      info('jitter','相对平均周期    TIE 峰峰值 '+duration(d.tie_pp)+'    TIE RMS '+duration(d.tie_rms)+
        '\n周期 RMS '+duration(d.period_rms)+'    相邻周期差 RMS '+duration(d.cycle_rms));
    }
    function distortion(){
      const d=snap().distortion;
      const v=line('distortion',d.hz,d.db,unit(),'I 路 / dBc');
      for(let i=1;i<=1+d.harmonic_db.length;i++){
        const hz=i*d.frequency;
        if(hz>d.hz.at(-1))break;
        v.dot(hz,d.db[Math.round(hz/d.hz[1])],3,colors[2]);
      }
      info('distortion','I 路单音 '+freq(d.frequency)+'    '+d.harmonic_db.length+' 个带内谐波    THD '+fmt(d.thd,'%')+
        '\nTHD+N '+fmt(d.thdn,'%')+'    SINAD '+fmt(d.sinad,' dB')+'    SFDR '+fmt(d.sfdr,' dB')+' @ '+freq(d.spur_hz));
    }
    function sounder(){
      const d=snap().sounder, k=$('SounderPlot').value;
      if(k==='doppler' && !d.doppler){
        $('Plot-sounder').hidden=true;
        info('sounder','请延长采集窗口，覆盖至少八个有效估计时段。');
        return;
      }
      const h=snap().channel;
      let taps='';
      if(k==='corr')line('sounder',d.hz,d.corr,'频差 / '+unit(),'频率相关幅度');
      else if(k==='doppler')line('sounder',d.doppler.hz,d.doppler.db,unit(),'最强径 / dB');
      else {
        const pad=.5/(snap().sample_rate||1);
        const v=graph('sounder',[-pad,d.tau.at(-1)+pad],[-80,3],'时延 / '+seconds(),'归一功率 / dB');
        const coef=x=>Math.abs(x)<1e-12?0:fmt(x);
        d.tau.forEach((t,i)=>{
          const y=Math.max(-80,d.pdp_db[i]);
          v.path([t,t],[-80,y],colors[1],2.2);
          v.dot(t,y,3,colors[1]);
          if(d.tau.length<=4){
            const label='h['+i+'] = '+coef(h.i[i])+(coef(h.q[i])?(h.q[i]>0?' + ':' − ')+coef(Math.abs(h.q[i]))+'j':'');
            taps+='   '+label;
            v.c.textAlign='center';v.c.fillStyle=colors[0];
            v.c.fillText(label,v.x(t),v.y(Math.max(y-8,-75)),(v.x1-v.x0)/d.tau.length-5);
          }
        });
      }
      const bw=x=>x==null?'> '+freq(d.hz.at(-1)):freq(x);
      info('sounder','平均时延 '+duration(d.mean)+'    RMS 时延扩展 '+duration(d.rms)+'    多普勒峰值 '+freq(d.doppler?.peak)+
        '\n相关幅度降至 0.9 / 0.5 时的相干带宽    '+bw(d.bw90)+' / '+bw(d.bw50)+(taps?'\n'+taps.trim():''));
    }
    function counter(){
      const d=snap().counter;
      line('counter',count(d.rates),d.rates,'周期序号',unit());
      info('counter',freq(d.frequency)+'    周期 '+duration(d.period)+'    占空比 '+pct(d.duty)+'    '+d.cycles+' 周期'+
        '\nI 路门限 '+fmt(d.level)+'    后半段相对前半段频率漂移 '+freq(d.drift));
    }
    function protocol(){
      const data=snap(), d=data.protocol, uart=d.mode==='uart';
      const v=graph('protocol',[time(0),time(data.count-1)],[0,1.2],timeUnit(),'状态');
      const frames=uart?data.logic.frames:d.packets;
      const width=Math.max(2,Math.min(24,(v.x1-v.x0)/Math.max(1,frames.length)*.7));
      let last=-100;
      for(const row of frames){
        const valid=uart?row.parity&&row.stop:row.valid;
        const x=v.x(time(row.start)),y=v.y(valid?1:.35);
        v.c.fillStyle=valid?(row.retry?colors[2]:colors[1]):'#bd4439';
        v.c.fillRect(x,y,Math.min(width,v.x1-x),v.y1-y);
        if(x-last>26){v.c.textAlign='left';v.c.fillText(uart?row.value.toString(16).padStart(2,'0'):String(row.sequence),x,y-6);last=x;}
      }
      link('protocol',v);
      info('protocol',d.mode.toUpperCase()+'    '+d.bytes+' 字节'+(d.uart_errors==null?'':'    UART 异常 '+d.uart_errors)+
        (uart?'\n'+d.hex.slice(0,71):'    有效交付 '+d.accepted+' 包\nCRC 异常 '+d.crc_errors+'    序号缺失 '+d.missing+'    同序重传 '+d.retries));
      $('Packets').textContent=uart?'UART 字节  '+d.hex:d.packets.map(row=>
        '采样 '+(row.start+data.offset)+'    序号 '+row.sequence+'    '+row.size+' 字节    '+(row.crc?'CRC 通过':'CRC 异常')+
        (row.retry?'    重传':'')+'    '+row.payload).join('\n')||'请选择包含完整帧头和 CRC 的采样窗口。';
    }
    return {vector,network,phase_noise,jitter,distortion,sounder,counter,protocol};
  }
  function mathTrace(op,a,b,rate){
    if(op==='diff')return a.map((v,i)=>i?v-a[i-1]:0);
    if(op==='integral'){
      let total=0;
      return a.map((v,i)=>i?total+=(v+a[i-1])/(2*rate):0);
    }
    if(!b)return null;
    const fn={add:(x,y)=>x+y,sub:(x,y)=>x-y,mul:(x,y)=>x*y,div:(x,y)=>y===0?null:x/y}[op];
    return a.map((v,i)=>fn(v,b[i]));
  }
  function install({$,dialog,render,measure,act,fmt,status,labels,snap,source,frozen}){
    const grid=$('Grid'), panes=new Map(), cards=new Map([...grid.children].map(c=>[c.dataset.ciCard,c]));
    const num=id=>$(id).valueAsNumber;
    const part=(s,mode)=>mode==='q'?s.q:mode==='magnitude'?s.i.map((v,i)=>Math.hypot(v,s.q[i])):s.i;
    const rows=[];
    let reference, active, timer, running=false;
    const cap=(n,min,max)=>Math.max(min,Math.min(n,max));
    const markerColor='#ab416e';
    $('Marker').value='1';
    function jump(key){
      const card=cards.get(key);
      if(!card)return;
      if(card.hidden)dialog.querySelector('[data-ci-tool="'+key+'"]').click();
      if(key!=='generator')$('PinView').value=key;
      if(active && active!==card)focusCard(active);
      card.scrollIntoView({block:'center'});
      render();
    }
    $('Jump').onchange=()=>{jump($('Jump').value);$('Jump').value='';};
    function setLayout(){
      grid.dataset.layout=$('Layout').value;
      render();
    }
    $('Layout').onchange=setLayout;
    $('Auto').onclick=()=>{$('Scale').value=0;jump('scope');};
    $('SaveBench').onclick=()=>$('SaveSetup').click();
    $('RestoreBench').onclick=()=>$('LoadSetup').click();
    function layout(){
      return {reference,order:[...grid.children].map(c=>({key:c.dataset.ciCard,wide:c.classList.contains('ci-wide'),
        height:parseInt(c.style.getPropertyValue('--ci-height'))||210}))};
    }
    function restore(state){
      reference=state?.reference;
      rows.length=0;
      for(const item of state?.order||[]){
        const card=cards.get(item.key);
        if(!card)continue;
        card.classList.toggle('ci-wide',!!item.wide);
        card.style.setProperty('--ci-height',cap(item.height,150,720)+'px');
        grid.append(card);
      }
      grid.dataset.layout=$('Layout').value;
    }
    function focusCard(card){
      if(active){
        active.classList.remove('ci-maximized');
        active.querySelector('[data-ci-action=focus]').setAttribute('aria-pressed','false');
        active=null;
      }else{
        active=card;
        card.classList.add('ci-maximized');
        card.querySelector('[data-ci-action=focus]').setAttribute('aria-pressed','true');
      }
      render();
    }
    function mirror(key){
      const win=panes.get(key);
      if(!win)return;
      if(win.closed){panes.delete(key);return;}
      const source=$('Plot-'+key), target=win.document.querySelector('canvas');
      target.hidden=source.hidden;
      if(!source.hidden){
        target.width=source.width;target.height=source.height;
        target.getContext('2d').drawImage(source,0,0);
      }
      win.document.querySelector('p').textContent=$('Info-'+key).textContent;
    }
    function detach(key){
      const pane=window.open('','_blank','popup,width=800,height=510');
      if(!pane)throw Error('请允许仪器弹出独立窗口。');
      const doc=pane.document;
      doc.title=labels[key]+'  谛听';
      doc.body.style.cssText='margin:0;padding:16px;background:#123f53;color:#e9faff;font:16px/1.6 system-ui;white-space:pre-wrap';
      const title=doc.createElement('strong'), canvas=doc.createElement('canvas');
      title.textContent='📟 '+labels[key]+'    同步观察';
      canvas.style.cssText='width:100%;margin-top:12px;border-radius:6px;max-height:72vh';
      doc.body.append(title,canvas,doc.createElement('p'));
      panes.get(key)?.close();panes.set(key,pane);mirror(key);
    }
    function toggleWide(card){
      card.classList.toggle('ci-wide');
      render();
    }
    function handles(key,card){
      const title=card.querySelector('h3'),bar=document.createElement('div');
      bar.className='ci-window-tools';
      const tool=(action,icon,label,fn)=>{
        const b=document.createElement('button');
        b.type='button';b.textContent=icon;b.title=label;b.setAttribute('aria-label',label);
        b.dataset.ciAction=action;
        if(fn)b.onclick=act(fn);
        bar.append(b);
        return b;
      };
      const drag=tool('move','⠿','拖动吸附或用方向键移动');
      tool('width','↔','切换整行宽度',()=>toggleWide(card));
      if(key!=='generator')tool('detach','↗','打开独立观察窗口',()=>detach(key));
      tool('focus','⛶','单台全屏或还原',()=>focusCard(card));
      title.after(bar);
      drag.onkeydown=e=>{
        if(!e.key.startsWith('Arrow'))return;
        e.preventDefault();
        const forward=['ArrowRight','ArrowDown'].includes(e.key);
        const items=[...grid.children].filter(c=>!c.hidden);
        const target=items[items.indexOf(card)+(forward?1:-1)];
        if(!target)return;
        if(forward)target.after(card);else target.before(card);
        drag.focus();
      };
      drag.onpointerdown=e=>{
        if(active || e.button!==0)return;
        drag.setPointerCapture(e.pointerId);
        let target;
        drag.onpointermove=event=>{
          const next=document.elementFromPoint(event.clientX,event.clientY)?.closest('[data-ci-card]');
          target?.classList.remove('ci-target');
          target=next===card?null:next;
          target?.classList.add('ci-target');
        };
        drag.onlostpointercapture=()=>{
          target?.classList.remove('ci-target');
          drag.onpointermove=null;
          if(!target)return;
          if(card.compareDocumentPosition(target)&Node.DOCUMENT_POSITION_FOLLOWING)target.after(card);
          else target.before(card);
          render();
        };
      };
      drag.onpointercancel=()=>{drag.onpointermove=null;drag.onlostpointercapture=null;grid.querySelector('.ci-target')?.classList.remove('ci-target');};
      if(key==='generator')return;
      const grip=tool('size','◢','拖动改变图高，双击恢复');
      card.append(grip);
      grip.ondblclick=()=>{card.style.removeProperty('--ci-height');render();};
      grip.onpointerdown=e=>{
        const h=$('Plot-'+key).clientHeight, y=e.clientY;
        grip.setPointerCapture(e.pointerId);
        grip.onpointermove=p=>card.style.setProperty('--ci-height',cap(h+p.clientY-y,150,720)+'px');
        grip.onlostpointercapture=()=>{grip.onpointermove=null;render();};
      };
    }
    cards.forEach((card,key)=>handles(key,card));
    dialog.addEventListener('cancel',e=>{if(active){e.preventDefault();focusCard(active);}});
    function stop(){
      running=false;clearTimeout(timer);
      $('Continuous').textContent='▷ 连续采集';
    }
    dialog.addEventListener('close',()=>{
      stop();
      if(active)focusCard(active);
      for(const pane of panes.values())pane.close();
      panes.clear();
    });
    async function advance(){
      if(!running||!dialog.open)return;
      if(frozen()){stop();return;}
      const next=num('Offset')+num('Count');
      const end=Math.min(262144,source().count || 262144);
      $('Offset').value=next>=end?0:next;
      try{
        await measure();
        if(running)timer=setTimeout(advance,350);
      }catch(error){stop();status(error.message,true);}
    }
    $('Continuous').onclick=()=>{
      if(running){stop();return;}
      if(frozen()){status('解除冻结后可逐窗采集。',true);return;}
      running=true;$('Continuous').textContent='Ⅱ 暂停采集';
      advance();
    };
    $('Freeze').addEventListener('click',stop);
    $('Run').addEventListener('click',stop);
    $('Receive').onclick=act(async()=>{
      const data=snap(), ch=data.channels[0];
      if(!data.sample_rate)throw Error('请为 A 通道设置采样率。');
      stop();
      dialog.close();
      await window.CommunicationCapture.open({i:ch.i.slice(),q:ch.q.slice(),sample_rate:data.sample_rate,name:ch.label});
    });
    for(const id of ['VectorPlot','NetworkPlot','PhasePlot','JitterPlot','SounderPlot','Scale','Marker','MathGain','Persistence','Decay','Baseline','PinView'])$(id).onchange=render;
    $('Protocol').onchange=act(measure);
    $('Note').oninput=render;
    $('Math').onchange=()=>{
      if($('Math').value==='fft'){$('Spectral').value='fft';jump('spectrum');}
      else render();
    };
    $('Keep').onclick=()=>{
      const d=snap(), ch=d.channels[0];
      reference={label:ch.label,i:ch.i.slice(),q:ch.q.slice(),rate:d.sample_rate,offset:d.offset};
      $('Baseline').value='show';render();
    };
    $('ResetGlow').onclick=()=>{rows.length=0;render();};
    function archive(old,data){
      if(!old||old.count!==data.count||old.sample_rate!==data.sample_rate||old.channels[0].label!==data.channels[0].label){
        rows.length=0;return;
      }
      if($('Persistence').value==='none')return;
      rows.unshift(old.channels[0]);
      rows.length=Math.min(16,rows.length);
    }
    function history(view,x,mode){
      const fade=$('Persistence').value;
      if(fade==='none')return;
      const frames=cap(Math.floor(num('Decay')||5),1,16);
      const list=rows.slice(0,frames);
      if(fade==='fade'){
        list.forEach((row,i)=>view.path(x,part(row,mode),'rgba(17,138,156,'+(.5*Math.exp(-3*i/frames))+')',1.2));
        return;
      }
      const density=new Map();
      for(const row of list){
        part(row,mode).forEach((v,i)=>{
          const px=Math.round(view.x(x[i])),py=Math.round(view.y(v)),code=px*4096+py;
          if(py<view.y0||py>view.y1)return;
          density.set(code,(density.get(code)||0)+1);
        });
      }
      for(const [code,n] of density){
        view.c.fillStyle='hsla('+Math.max(20,198-180*n/frames)+' 77% 45% / .8)';
        view.c.fillRect(Math.floor(code/4096)-1,code%4096-1,3,3);
      }
    }
    function overlay(data,mode){
      const lines=[], hints=[];
      const [a,b]=data.channels.map(c=>part(c,mode));
      const op=$('Math').value;
      const add=(values,color,label)=>{
        const max=Math.max(...values.map(v=>Math.abs(v)));
        lines.push({values,color,label,max});
      };
      if(op!=='off'&&op!=='fft'){
        const m=mathTrace(op,a,b,data.sample_rate||1);
        if(m){
          const gain=Number.isFinite(num('MathGain'))?num('MathGain'):1;
          add(m.map(v=>v===null||!Number.isFinite(v*gain)?null:v*gain),'#9c4791',$('Math').selectedOptions[0].textContent+' × '+gain);
          if(m.includes(null))hints.push('除数为零的位置留空。');
        }else hints.push('请接入 B 路。');
      }
      if(reference)hints.push('基准 '+reference.label+'    '+reference.i.length+' 点');
      if($('Baseline').value!=='off'){
        if(!reference)hints.push('请先保存 A 参考。');
        else if(reference.i.length!==a.length||reference.rate!==data.sample_rate)hints.push('请选择相同采样率和点数的参考。');
        else {
          const y=part(reference,mode);
          if($('Baseline').value==='show')add(y,'#ca772a','A 参考');
          else add(a.map((v,i)=>v-y[i]),'#ca772a','A − 参考');
        }
      }
      $('BaselineInfo').textContent=hints.join('    ');
      return lines;
    }
    function scopeSummary(data,overlay,peak){
      $('Readings').innerHTML=data.channels.map((d,i)=>{
        const stat=data.statistics[i];
        return '<div><b>'+('ABCD'[i])+'</b>    峰值 '+fmt(d.peak)+'    I 均值 '+fmt(stat.mean_i)+'    Q 均值 '+fmt(stat.mean_q)+
          '    RMS '+fmt(d.rms)+'    功率 '+fmt(stat.power)+'    I 峰峰值 '+fmt(stat.span)+'</div>';
      }).join('');
      const t=data.statistics[0];
      return '量程 '+fmt(peak)+'    A 均值 I '+fmt(t.mean_i)+'    RMS '+fmt(data.channels[0].rms)+'    功率 '+fmt(t.power)+
        overlay.map(r=>'\n'+r.label+'    峰值 '+fmt(r.max)).join('');
    }
    function spectrum(view,x,y,unit){
      const peaks=[];
      const count=Number($('Marker').value);
      if(count)for(let i=0;i<y.length;i++){
        if((i===0||y[i]>y[i-1])&&(i===y.length-1||y[i]>=y[i+1]))peaks.push(i);
      }
      const indices=peaks.sort((a,b)=>y[b]-y[a]).slice(0,count);
      $('Peaks').textContent=indices.map((k,i)=>(i+1)+'  '+fmt(x[k])+' '+unit).join('     ');
      for(const [j,i] of indices.entries()){
        view.dot(x[i],y[i],3,markerColor);
        view.c.fillStyle=markerColor;view.c.textAlign='center';
        view.c.fillText((j+1).toString(),view.x(x[i]),view.y(y[i])-5);
      }
    }
    function decorate(key,missing){
      const canvas=$('Plot-'+key);
      if(!missing&&!canvas.hidden&&$('PinView').value===key&&$('Note').value){
        const c=canvas.getContext('2d'), w=canvas.clientWidth;
        c.save();c.fillStyle='#15475be8';c.fillRect(56,21,w-82,20);
        c.fillStyle='white';c.textAlign='left';c.font='bold 12px system-ui';
        c.fillText($('Note').value,62,35,w-94);c.restore();
      }
      if(missing&&key==='protocol')$('Packets').textContent='';
      mirror(key);
    }
    return {layout,restore,archive,overlay,history,scopeSummary,spectrum,decorate,jump};
  }
  return {tools,controls,extras,bar,plots,empty,metrics,install,mathTrace};
})();
