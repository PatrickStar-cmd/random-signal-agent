(() => {
  'use strict';
  const lab=document.createElement('dialog');
  lab.id='predictionLab';
  lab.setAttribute('aria-labelledby','prTitle');
  lab.innerHTML=`
    <header><h2 id="prTitle">预测实验</h2><button id="prClose" type="button">返回</button></header>
    <form>
      <fieldset>
        <label>信号<select id="prSource">
          <option value="demo">AR(1) 样例</option><option value="observed">当前原始观测</option>
          <option value="saved" hidden>手册采样</option>
        </select></label>
        <label>随机种子<input id="prSeed" type="number" min="0" max="4294967295" value="42" required></label>
        <label>采样起点<input id="prStart" type="number" value="0" min="0" required></label>
        <label>历史窗口<input id="prWindow" type="number" min="16" max="1024" value="128" required></label>
        <label>预测步长<input id="prHorizon" type="number" min="1" max="32" value="1" required></label>
        <label>每段点数<input id="prCount" type="number" min="8" max="256" value="128" required></label>
        <label id="prOrderLabel">候选阶数<input id="prOrders" value="1 8 32 64" required></label>
        <button id="prRun" class="pr-main">运行验证</button>
      </fieldset>
      <main><nav>
        <button type="button" id="prForecast">滚动预测</button>
        <button type="button" id="prExcite">激励设计</button>
      </nav>
      <p id="prStatus" role="status"></p>
      <section id="prResults" hidden>
        <div class="pr-tools"><label>查看 <select id="prSelect"></select></label><span id="prLegend"></span></div>
        <canvas id="prGraph" width="1220" height="400" aria-label="实测与估计曲线"></canvas>
        <p id="prReading"></p>
        <div class="pr-table"><table id="prTable"></table></div>
        <footer>
          <button type="button" id="prReveal" class="pr-main">锁定方案并揭晓测试段</button>
          <button type="button" id="prNote">记入手册</button>
          <button type="button" id="prSave">导出数据</button>
        </footer>
      </section></main>
    </form>`;
  document.body.append(lab);
  const el=k=>lab.querySelector('#pr'+k),fmt=n=>n==null?'—':Number(n.toPrecision(5)).toString();
  const name=p=>p?'AR('+p+')':'保持上一值';
  const controls=['window','horizon','count','start','seed','orders'];
  const input=k=>el(k[0].toUpperCase()+k.slice(1));
  let data, samples, exciting=false, index=0, pos=0;
  function settings(){
    const source=el('Source').value;
    el('Seed').disabled=!exciting&&source!=='demo';
    el('Start').disabled=source!=='observed';
    if(source==='demo')el('Start').value=0;
    for(const label of lab.querySelectorAll('fieldset label')) {
      label.hidden=exciting&&!label.contains(el('Seed'));
      label.querySelector(':is(select,input)').disabled ||= label.hidden;
    }
    for(const k of ['Window','Horizon','Count','Orders','Source'])el(k).disabled=exciting;
    el('Forecast').setAttribute('aria-pressed',String(!exciting));
    el('Excite').setAttribute('aria-pressed',String(exciting));
    el('Run').textContent=exciting?'比较激励':'运行验证';
  }
  function config(){
    if(exciting)return {mode:'excitation',seed:+el('Seed').value};
    const cfg={source:el('Source').value};
    for(const k of controls)cfg[k]=k==='orders'?input(k).value.trim().split(/[，,\s]+/).map(Number):+input(k).value;
    if(cfg.source==='saved')cfg.samples=samples;
    return cfg;
  }
  async function request(endpoint,payload){
    const response=await fetch('/api/'+endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...payload,session_id:sessionId})});
    const body=await response.json();
    if(!response.ok)throw Error(body.error||response.statusText);
    return body;
  }
  function plot(){
    const c=el('Graph'),g=c.getContext('2d');
    c.width=Math.min(1220,Math.max(600,Math.round(c.clientWidth*1.7)));
    const w=c.width,h=c.height,L=90,R=w-24,B=h-52,T=23;
    const row=data.rows[index],n=exciting?data.taps.length:data.config.count;
    const skip=!exciting&&data.reveal?n:0;
    const a=exciting?data.taps:data.actual.slice(skip),b=exciting?row.taps:row.forecast.slice(skip);
    const coords=exciting?a.map((_,i)=>i):data.indices.slice(skip);
    const lo=Math.min(-.01,...a,...b),hi=Math.max(.01,...a,...b);
    const x=i=>L+(R-L)*i/(n-1),y=v=>B-(B-T)*(v-lo)/(hi-lo);
    g.fillStyle='#fffef7';g.fillRect(0,0,w,h);g.font='21px sans-serif';
    g.lineWidth=1.5;g.strokeStyle='#bad6d8';g.fillStyle='#35586d';
    for(let i=0;i<=4;i++){
      const v=lo+i*(hi-lo)/4;
      g.beginPath();g.moveTo(L,y(v));g.lineTo(R,y(v));g.stroke();
      g.textAlign='right';g.fillText(Number(v.toPrecision(3)),L-10,y(v)+6,L-15);
      const k=Math.round((n-1)*i/4);
      g.textAlign=i===4?'right':'center';g.fillText(coords[k],x(k),B+34);
    }
    for(const [series,color] of [[a,'#117683'],[b,'#cf5829']]){
      g.lineWidth=3;g.strokeStyle=g.fillStyle=color;g.beginPath();
      series.forEach((v,i)=>g.lineTo(x(i),y(v)));g.stroke();
      g.beginPath();g.arc(x(pos),y(series[pos]),7,0,2*Math.PI);g.fill();
    }
    g.strokeStyle='#274e64';g.lineWidth=1.5;g.beginPath();g.moveTo(x(pos),T);g.lineTo(x(pos),B);g.stroke();
    el('Reading').textContent=(exciting?'抽头 ':'样本 ')+coords[pos]+'　实际 '+fmt(a[pos])+'　估计 '+fmt(b[pos])+'　误差 '+fmt(a[pos]-b[pos]);
  }
  function render(){
    const r=data.rows[index];
    const headline=exciting?'等功率激励  五抽头 FIR  同一段宽带信号复验':
      '验证段选出 '+name(data.selected)+'　'+(data.reveal?'测试段':'验证段')+' '+data.indices.at(-data.config.count)+' 至 '+data.indices.at(-1);
    el('Status').textContent=headline;
    el('Legend').textContent=exciting?'青色 真实抽头　橙色 估计抽头':'青色 原始观测　橙色 提前 '+data.config.horizon+' 步预测';
    el('Reveal').hidden=exciting||data.reveal;
    el('Note').hidden=!exciting&&!data.reveal;
    el('Results').hidden=false;
    const head=exciting?['激励','有效频点','矩阵秩','测试 RMSE']:['模型','拟合 RMS','验证 RMSE','误差相关¹','失稳窗口','测试 RMSE'];
    el('Table').innerHTML='<thead><tr>'+head.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+
      data.rows.map((row,i)=>{
        const cells=exciting?[row.name,(row.coverage*100).toFixed(1)+'%',row.rank+' / 5',fmt(row.rmse)]:
          [name(row.order),fmt(row.fitted),fmt(row.validation.rmse),fmt(row.validation.lag1),row.order?row.unstable+' / '+data.config.count:'—',fmt(row.test?.rmse)];
        return '<tr'+(r===row?' class="pr-current"':'')+'><td><button type="button" data-index="'+i+'">'+cells[0]+'</button></td>'+
          cells.slice(1).map(v=>'<td>'+v+'</td>').join('')+'</tr>';
      }).join('')+'</tbody><caption>'+(exciting?'有效频点按输入功率谱筛选。选择激励可比较抽头偏差。':'¹ 验证误差的一阶归一化自相关。失稳窗口按最大根模 ≥ 1 统计。')+'</caption>';
    const a=exciting?data.taps:data.actual.slice(-data.config.count),b=exciting?r.taps:r.forecast.slice(-data.config.count);
    pos=a.reduce((m,v,i)=>Math.abs(v-b[i])>Math.abs(a[m]-b[m])?i:m,0);
    plot();
  }
  async function run(params=config(),chosen=null){
    el('Results').hidden=true;
    el('Status').textContent='正在计算…';
    lab.querySelector('fieldset').disabled=true;
    el('Forecast').disabled=el('Excite').disabled=true;
    try{
      data=await request('prediction',params);
      index=exciting?0:data.rows.findIndex(row=>row.order===data.selected);
      if(chosen!=null&&data.rows[chosen])index=Number(chosen);
      el('Select').replaceChildren(...data.rows.map((r,i)=>new Option(exciting?r.name:name(r.order),i)));
      el('Select').value=index;
      render();
    }catch(err){el('Status').textContent=err.message}
    finally{lab.querySelector('fieldset').disabled=el('Forecast').disabled=el('Excite').disabled=false}
  }
  el('Select').onchange=()=>{index=+el('Select').value;render()};
  el('Table').onclick=e=>{if(e.target.dataset.index!=null){el('Select').value=e.target.dataset.index;el('Select').onchange()}};
  el('Graph').onpointerdown=e=>{
    const c=el('Graph'),n=exciting?data.taps.length:data.config.count;
    pos=Math.max(0,Math.min(n-1,Math.round((e.offsetX/c.clientWidth*c.width-90)/(c.width-114)*(n-1))));
    plot();
  };
  lab.querySelector('fieldset').oninput=()=>{
    settings();el('Results').hidden=true;el('Status').textContent='参数已调整，请重新运行。';
  };
  lab.querySelector('form').onsubmit=e=>{e.preventDefault();run()};
  el('Reveal').onclick=()=>run({...data.config,reveal:true},index);
  el('Forecast').onclick=()=>{exciting=false;settings();run()};
  el('Excite').onclick=()=>{exciting=true;settings();run()};
  el('Close').onclick=()=>lab.close();
  new ResizeObserver(()=>{if(lab.open&&!el('Results').hidden)plot()}).observe(el('Graph'));
  el('Save').onclick=()=>{
    const link=document.createElement('a');link.download=exciting?'激励设计.json':'滚动预测.json';
    link.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  };
  el('Note').onclick=async()=>{
    const r=data.rows[index],opts=exciting?config():{...data.config,reveal:true};
    const item={kind:'prediction',title:exciting?'激励设计  '+r.name:'滚动预测  '+name(r.order),details:{opts,index},
      summary:el('Status').textContent+'　'+el('Reading').textContent,image:el('Graph').toDataURL(),
      metrics:exciting?{覆盖率:r.coverage,测试误差:r.rmse}:{阶数:r.order,验证误差:r.validation.rmse,测试误差:r.test.rmse}};
    try{await request('communications/lab-notes',{op:'add',item});el('Status').textContent='已记入实验手册'}
    catch(e){el('Status').textContent=e.message}
  };
  window.openPredictionLab=async(order,saved)=>{
    const cfg=saved?.opts;
    exciting=cfg?.mode==='excitation';
    if(cfg){
      samples=cfg.samples;
      for(const k of controls)if(k in cfg)input(k).value=k==='orders'?cfg.orders.join(' '):cfg[k];
      el('Source').value=cfg.source||'demo';
    }else if(order){
      el('Orders').value=[...new Set([1,8,32,64,order])].sort((a,b)=>a-b).join(' ');
    }
    settings();
    if(!lab.open)lab.showModal();
    await run(cfg,saved?.index);
  };
  document.getElementById('openPrediction').onclick=()=>window.openPredictionLab();
})();
