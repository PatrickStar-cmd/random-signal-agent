window.createOceanReplay=function(ctx){
  'use strict';
  const dialog=document.createElement('dialog');
  dialog.id='cpOcean';dialog.className='cp-dialog';dialog.setAttribute('aria-label','水声信道');
  document.body.append(dialog);
  const $=selector=>dialog.querySelector(selector);
  const {esc,option}=ctx;
  const pct=v=>v==null?'—':Number((v*100).toFixed(3))+'%';
  let result,active,busy=false;
  async function request(data){
    const response=await fetch('/api/communications/ocean',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    const content=await response.json();
    if(!response.ok)throw Error(content.error||response.statusText);
    return content;
  }
  function track(frame){
    const body=$('#ocFrame');
    for(const b of dialog.querySelectorAll('[data-frame]'))b.setAttribute('aria-pressed',+b.dataset.frame===frame.frame);
    const summary=`第 ${frame.frame} 帧　相关峰 ${frame.correlation.toFixed(3)}　接收采样 ${frame.sample}`;
    if(!frame.captured){
      body.innerHTML=`<p>${summary}</p><p class="cp-warn">前导相关峰低于 0.44，帧捕获失败。</p>`;
      return;
    }
    body.innerHTML=`<p>${summary}</p><canvas width="1280" height="360" role="img" aria-label="直接判决与均衡后的 BPSK 同相幅度，红色标出误码位置"></canvas>
      <div class="cp-row">${result.receivers.map(r=>{
        const row=frame[r.id];
        return `<span>${r.label}　误码 ${row.errors} 位${row.first?'，首错第 '+row.first+' 位':''}</span>`;
      }).join('')}</div><small>横轴为载荷位序。虚线是判决门限，红点标出误码。</small>`;
    const canvas=$('canvas'),width=canvas.width=Math.max(620,2*canvas.clientWidth),c=canvas.getContext('2d');
    const size=Math.max(1,...frame.direct.values.map(Math.abs),...frame.nlms.values.map(Math.abs));
    const X=i=>44+i*(width-88)/(result.payload-1);
    c.fillStyle='#f2fbfa';c.fillRect(0,0,width,360);c.font='24px sans-serif';
    result.receivers.forEach((r,k)=>{
      const y=96+k*150,row=frame[r.id],Y=i=>y-row.values[i]*57/size;
      c.strokeStyle='#91b8c4';c.lineWidth=2;c.setLineDash([8,7]);c.beginPath();c.moveTo(36,y);c.lineTo(width-36,y);c.stroke();c.setLineDash([]);
      c.fillStyle=c.strokeStyle=k?'#007965':'#14619a';c.fillText(r.label,25,y-63);
      c.lineWidth=2.6;c.beginPath();row.values.forEach((v,i)=>c.lineTo(X(i),Y(i)));c.stroke();
      c.fillStyle='#c04029';for(const j of row.indices){c.beginPath();c.arc(X(j-1),Y(j-1),6,0,Math.PI*2);c.fill()}
    });
    c.fillStyle='#265368';c.textAlign='center';for(const j of [1,32,64,96,128])c.fillText(j,X(j-1),345);
  }
  const redraw=new ResizeObserver(()=>{
    const current=$('[data-frame][aria-pressed=true]');
    if(dialog.open&&current&&$('canvas')&&Math.abs($('canvas').width-Math.max(620,2*$('canvas').clientWidth))>2)
      track(result.frames[+current.dataset.frame-1]);
  });
  redraw.observe(dialog);
  function display(){
    const {training:t,holdout:h,receivers:rs,frames}=result;
    $('#ocRead').innerHTML=`<div class="cp-top"><b>${esc(t.label)} → ${esc(h.label)}</b><span>复验 ${h.start_s} s</span></div>
      <h3>接收对照</h3>
      <div class="cp-table"><table><thead><tr><th>接收器</th><th>捕获率</th><th>丢帧</th><th>PER</th><th>BER</th><th>有效吞吐</th></tr></thead>
      <tbody>${rs.map(r=>`<tr><th>${r.label}</th><td>${pct(r.capture_rate)}</td><td>${r.lost}</td><td>${pct(r.per)}</td><td>${pct(r.ber)}</td><td>${Math.round(r.throughput)} bit/s</td></tr>`).join('')}</tbody></table></div>
      <small>BER 按已捕获帧计算。PER 包含丢帧，有效吞吐按复验时长和正确整帧计算。</small>
      <h4>逐帧判决</h4>
      <div id="ocFrames">${frames.map(r=>`<button data-frame="${r.frame}" title="第 ${r.frame} 帧">${r.frame}<span>${r.captured?r.direct.errors+' / '+r.nlms.errors:'丢帧'}</span></button>`).join('')}</div>
      <small>每帧错误位数按直接判决 / 均衡排列</small><div id="ocFrame"></div>
      <details><summary>测量记录</summary>
      <p>训练捕获 ${t.captured}/${t.count} 帧，12 dB。冻结均衡器后，用独立载荷复验 ${h.count} 帧。每帧用公开前导恢复时序、增益与相位。</p>
      <p>训练起点 ${t.start_index} 点（${t.index_rate} Hz），复验起点 ${h.start_index} 点（${h.index_rate} Hz）。复验接收信号功率 ${h.signal_power.toExponential(4)}，噪声功率 ${h.noise_power.toExponential(4)}。</p>
      <p>复验噪声种子 ${h.noise_seed}，接收数据 SHA-256<br>${h.rx_hash}</p></details>`;
    $('#ocFrames').onclick=e=>{
      const button=e.target.closest('[data-frame]');if(button)track(frames[+button.dataset.frame-1]);
    };
    track(frames.find(r=>!r.captured||r.direct.errors||r.nlms.errors)||frames[0]);
    $('#ocRead').scrollTop=0;
    $('#ocSave').disabled=false;
  }
  async function measure(){
    const data=Object.fromEntries([...new FormData($('form'))].map(([k,v])=>[k,k.endsWith('_source')?v:Number(v)]));
    busy=true;$('fieldset').disabled=true;$('#ocSave').disabled=true;
    $('#ocStatus').textContent='正在发送训练帧与复验帧…';
    try{
      result=await request(data);display();$('#ocStatus').textContent='';
    }catch(e){$('#ocStatus').textContent=e.message}
    finally{busy=false;$('fieldset').disabled=false}
  }
  async function open(settings){
    if(busy)return;
    active=ctx.project();
    const catalog=await request({action:'catalog'});
    const saved=active.evidence.findLast(r=>r.details.ocean)?.details.ocean.config;
    const cfg=settings||saved||{train_source:'shallow',test_source:'shallow',train_start:2,test_start:20,seed:704,
      taps:7,step:.1,element:0,snr_db:0,doppler_hz:1};
    const field=(key,label,min,max,step=1)=>`<label>${label}<input required type="number" min="${min}" max="${max}" step="${step}" name="${key}" value="${esc(cfg[key])}"></label>`;
    const source=(key,label)=>`<label>${label}<select name="${key}">${Object.entries(catalog.sources).map(([v,t])=>option(v,t,cfg[key])).join('')}</select></label>`;
    dialog.innerHTML=`<header><h2>🌊 水声信道</h2><div class="cp-row"><button id="ocSave" disabled>记入手册</button><button id="ocClose">返回</button></div></header>
      <div class="cp-spread"><aside><form><fieldset>
        ${source('train_source','训练信道')}${source('test_source','复验信道')}
        <div class="oc-pair">${field('train_start','训练起点 (s)',0,35,.1)}${field('test_start','复验起点 (s)',0,35,.1)}</div>
        <div class="oc-pair">${field('taps','抽头数',3,25,2)}${field('step','学习步长',.001,.8,.001)}</div>
        ${field('snr_db','复验信噪比 (dB)',-30,30,.5)}
        ${field('doppler_hz','仿真多普勒 (Hz)',-20,20,.1)}
        ${field('element','Black 阵元 (0–7)',0,7)}
        ${field('seed','种子',0,4294967294)}
        <button type="submit" class="cp-go">▶ 训练并复验</button>
      </fieldset></form><p id="ocStatus" role="status" data-cp-error></p>
      <small>BPSK　18 kHz 载波　96 kHz 采样<br>6 kBd　前导 64 位　载荷 128 位<br>帧首尾各 64 个保护符号，单帧能量 1</small>
      <small><a href="https://doi.org/10.5281/zenodo.21287414" target="_blank" rel="noopener">UWA Channels Black</a>　${catalog.available?'本地已就绪':'将 black.mat 与 black_noise.mat 放入 ~/.cache/uwa-channels 或 UWA_CHANNELS_CACHE 指定的目录。'}</small>
      </aside><section id="ocRead"></section></div>`;
    const form=$('form');
    function update(){
      const sources=[form.elements.train_source.value,form.elements.test_source.value];
      form.elements.element.parentElement.hidden=!sources.includes('black');
      form.elements.doppler_hz.parentElement.hidden=sources.every(v=>v==='black');
      form.querySelector('[type=submit]').disabled=sources.includes('black')&&!catalog.available;
      $('#ocRead').innerHTML=`<h3>接收对照</h3><p>在训练段确定 NLMS 权重，再对同一段接收波形比较直接判决与均衡效果。</p>`;
      $('#ocStatus').textContent=sources.includes('black')&&!catalog.available?'请先载入 Black 实测数据。':'';
      $('#ocSave').disabled=true;
    }
    $('#ocClose').onclick=()=>dialog.close();
    form.oninput=update;
    form.onsubmit=e=>{e.preventDefault();measure()};
    $('#ocSave').onclick=()=>ctx.task(async()=>{
      if(ctx.project()!==active)throw Error('请回到原项目。');
      const {training:t,holdout:h,receivers:[a,b],config}=result;
      const summary=`${t.label} ${t.start_s} s → ${h.label} ${h.start_s} s，${config.taps} 抽头，${h.snr_db} dB。直接判决 PER ${pct(a.per)}，均衡后 PER ${pct(b.per)}，丢帧 ${b.lost}。`;
      const metrics={capture_rate:b.capture_rate,lost:b.lost,direct_per:a.per,per:b.per,direct_throughput:a.throughput,throughput:b.throughput};
      if(b.ber!=null)metrics.ber=b.ber;
      await ctx.collect({kind:'note',title:'水声信道  接收对照',summary,metrics,details:{ocean:result,seed:config.seed,input_hash:h.rx_hash}});
      $('#ocStatus').textContent='已记入项目手册';$('#ocSave').disabled=true;
    });
    update();dialog.showModal();
    if(form.checkValidity()&&!form.querySelector('[type=submit]').disabled)await measure();
  }
  return {open};
};
