/* Paired measurements, validation-only selection and a frozen test trace. */
window.createCommunicationIdentification=function(core,ctx,bench){
  'use strict';
  const dialog=document.createElement('dialog');
  dialog.id='cmIdentification';
  dialog.setAttribute('aria-label','系统辨识');
  dialog.innerHTML=`<header><h2>系统辨识</h2><button id="siClose">返回</button></header>
    <div class="si-page">
      <section id="siSettings">
        <div class="si-row">
          <label>采样<select id="siSource"><option value="demo">合成功放</option><option value="capture">B 输入  A 输出</option><option value="csv">CSV 文件</option></select></label>
          <label id="siFiles" hidden>输入与输出<input id="siCSV" type="file" accept=".csv,.json" multiple></label>
          <label id="siFreq" hidden>采样率 / Hz<input type="number" id="siRate" value="48000" min="0.000000001" step="any"></label>
          <label>记忆深度<input type="number" min="1" max="16" value="5" id="siDepth"></label>
          <label>输出延迟 / 点<input type="number" min="-4096" max="4096" value="0" id="siLag"></label>
          <label class="si-check"><input type="checkbox" id="siAuto">相关对齐</label>
          <button id="siFit" class="si-go">拟合</button>
        </div>
        <p id="siInputHelp"></p>
        <details id="siSegments"><summary>分段</summary><div class="si-row">
          <label>训练 / %<input type="number" min="1" max="98" id="siTraining" value="60"></label>
          <label>验证 / %<input type="number" min="1" max="98" id="siValidation" value="20"></label>
          <span>其余用于测试。OpenDPD 沿用原始分段。</span>
        </div></details>
      </section>
      <div id="siReport" hidden>
        <p id="siSummary"></p>
        <div class="si-sheet">
          <div><table><thead><tr><th>模型</th><th>系数</th><th>训练</th><th>验证</th></tr></thead><tbody id="siModels"></tbody></table>
            <p>NMSE / dB  越低越好</p>
            <button id="siVerify" class="si-go">冻结并验证</button>
          </div>
          <div id="siResult" hidden>
            <h3 id="siScore"></h3>
            <div class="si-row"><label>波形<select id="siView"><option value="abs">幅度</option><option value="i">实部</option><option value="q">虚部</option></select></label>
            <button id="siWorst">最大残差</button><button id="siZoom">放大区间</button></div>
            <canvas id="siPlot" width="1040" height="410" aria-label="输入、观测输出、模型预测与误差波形"></canvas>
            <input aria-label="测试游标" id="siCursor" type="range" min="0" step="1">
            <output id="siRead"></output><p id="siHigh"></p>
            <div class="si-row">
              <button id="siApply" class="si-go">生成 OFDM 工程</button>
              <button id="siInsert">插入当前链路</button>
              <button id="siNote">📌 记入手册</button>
            </div>
            <p id="siScale"></p>
          </div>
        </div>
      </div>
    </div>
    <footer id="siStatus" role="status"></footer>`;
  document.body.append(dialog);
  const $=id=>dialog.querySelector('#si'+id), num=id=>$(id).valueAsNumber;
  let input, fit, result, trace, selected, zoom=false, left=0, right=0, busy=false;
  const format=n=>Number(n.toPrecision(5)).toString(), percent=v=>Number((100*v).toFixed(2))+'%';
  const title=m=>m.order===1?(m.depth===1?'线性增益':'FIR '+m.depth):m.order+' 阶  '+(m.depth===1?'无记忆':'深度 '+m.depth);
  const status=(s,error=false)=>{$('Status').textContent=s;$('Status').classList.toggle('si-error',error)};
  async function task(action){
    if(busy)return;
    busy=true;dialog.querySelector('.si-page').inert=true;
    try{await action()}catch(e){status(e.message,true)}
    finally{busy=false;dialog.querySelector('.si-page').inert=false}
  }
  function reset(){
    fit=result=input=trace=null;
    $('Report').hidden=$('Result').hidden=true;
    $('Verify').hidden=false;
    status('');
  }
  function source(){
    reset();
    const choice=$('Source').value;
    $('Files').hidden=$('Freq').hidden=choice!=='csv';
    $('InputHelp').textContent={
      demo:'4096 点复信号  48 kHz  固定种子 700',
      capture:'使用仪器当前窗口。先在仪器中接入 A 输出和 B 输入。',
      csv:'单表按输入、输出两列或输入 I/Q、输出 I/Q 四列排列。OpenDPD 同时选取 train、val、test 各自的 input 和 output 六份 CSV，附 spec.json 可自动读取采样率。'
    }[choice];
  }
  function encode(buffer){
    const bytes=new Uint8Array(buffer), parts=[];
    for(let i=0;i<bytes.length;i+=32768)parts.push(String.fromCharCode(...bytes.subarray(i,i+32768)));
    return btoa(parts.join(''));
  }
  async function parse(file){
    const rows=(await file.text()).trim().split(/\r?\n/);
    const fields=line=>line.trim().split(/[,;\t]/).map(v=>v.trim());
    const header=fields(rows[0]), width=header.length;
    const skip=Number(header.some(v=>Number.isNaN(Number(v))));
    const length=rows.length-skip;
    if((width!==2 && width!==4)||length<1||length>600000)throw Error('请选择 60 万行以内的双列或四列 CSV。');
    const data=new Float32Array(length*width);
    for(let i=0;i<length;i++){
      const row=fields(rows[i+skip]);
      if(row.length!==width||row.some(v=>!v||!Number.isFinite(+v)))throw Error(file.name+' 第 '+(i+skip+1)+' 行需要完整数值。');
      data.set(row,i*width);
    }
    return {data,length,width};
  }
  async function csv(){
    const files=[...$('CSV').files];
    const tables=files.filter(f=>/\.csv$/i.test(f.name)),spec=files.find(f=>f.name==='spec.json');
    if(spec)$('Rate').value=JSON.parse(await spec.text()).input_signal_fs;
    let pairs,ends,name;
    if(tables.length===1){
      const {data,length,width}=await parse(tables[0]);
      name=tables[0].name;
      if(width===4)pairs=data;
      else{
        pairs=new Float32Array(length*4);
        for(let i=0;i<length*2;i++)pairs[2*i]=data[i];
      }
    }else{
      if(tables.length!==6)throw Error('请选择一份配对表格或六份 OpenDPD 表格。');
      const parts=[];
      let count=0;
      ends=[];
      for(const split of ['train','val','test']){
        const pair=[];
        for(const side of ['input','output']){
          const filename=split+'_'+side+'.csv', file=tables.find(t=>t.name===filename);
          if(!file)throw Error('缺少 '+filename);
          pair.push(await parse(file));
        }
        if(pair.some(t=>t.width!==2)||pair[0].length!==pair[1].length)throw Error(split+' 需要等长的 I/Q 列。');
        parts.push(pair);count+=pair[0].length;
        if(split!=='test')ends.push(count);
      }
      if(count>600000)throw Error('请选择合计 60 万点以内的输入输出。');
      pairs=new Float32Array(count*4);
      let j=0;
      for(const [a,b] of parts)for(let i=0;i<a.data.length;i+=2){
        pairs[j++]=a.data[i];pairs[j++]=a.data[i+1];pairs[j++]=b.data[i];pairs[j++]=b.data[i+1];
      }
      name='OpenDPD  '+format(num('Rate')/1e6)+' MS/s';
    }
    return {source:'csv',sample_rate:num('Rate'),name,pairs:encode(pairs.buffer),ends,n:pairs.length/4};
  }
  async function read(){
    const source=$('Source').value;
    if(source==='csv')return csv();
    if(source==='demo')return {source,n:4096};
    const data=window.communicationCapture();
    if(!data?.sample_rate||data.channels.length<2)throw Error('请先测量带采样率的 A、B 两路通道。');
    const [a,b]=data.channels;
    return {source,sample_rate:data.sample_rate,name:b.label+' → '+a.label,origin:data.offset,n:data.count,
      channels:[a,b].map(({i,q})=>({i,q}))};
  }
  function showModels(){
    $('Report').hidden=false;
    $('Summary').textContent=fit.name+'  '+format(fit.rate_hz)+' Hz  训练 / 验证 / 测试 '+fit.sizes.join(' / ')+' 点  输出延迟 '+fit.lag+' 点  各段预热 '+fit.warmup+' 点';
    $('Models').innerHTML=fit.models.map((m,i)=>`<tr><td><label><input type="radio" name="siModel" value="${i}" ${i===selected?'checked':''} ${result?'disabled':''}>${title(m)}</label></td><td>${m.terms}</td><td>${m.train.toFixed(3)}</td><td>${m.validation.toFixed(3)}</td></tr>`).join('');
    $('Verify').hidden=!!result;
  }
  function plot(){
    const cursor=num('Cursor'), n=result.count;
    left=zoom?Math.max(0,Math.min(cursor-96,n-192)):0;
    right=zoom?Math.min(n,left+192):n;
    const g=$('Plot').getContext('2d');
    g.fillStyle='#fffcf2';g.fillRect(0,0,1040,410);
    const view=$('View').value;
    const x=i=>78+930*(i-left)/Math.max(1,right-left-1);
    const value=(i,k)=>{
      const j=6*i+k;
      if(k===6)return Math.hypot(trace[j-4]-trace[j-2],trace[j-3]-trace[j-1]);
      return view==='abs'?Math.hypot(trace[j],trace[j+1]):trace[j+(view==='q'?1:0)];
    };
    const stride=Math.ceil((right-left)/1800);
    const states=[['输入','#497383',0],['输出','#037e72',2],['预测','#c66624',4],['残差幅度','#a54258',6]];
    g.font='20px sans-serif';
    for(const [label,color,k] of states){
      g.fillStyle=color;g.fillText(label,90+70*k,27);
    }
    for(const group of [states.slice(0,3),states.slice(3)]){
      const err=group.length===1, top=err?280:50, height=err?85:196;
      let max=0;
      for(let i=left;i<right;i++)for(const [,,k] of group)max=Math.max(max,Math.abs(value(i,k)));
      const signed=!err&&view!=='abs', y=v=>top+height*(1-v/(max||1))/(signed?2:1);
      g.fillStyle='#3d5863';g.font='17px sans-serif';
      g.fillText(Number(max.toPrecision(3)).toString(),4,top+9,71);
      g.fillText('0',44,y(0));
      g.strokeStyle='#c9d7d7';
      for(let i=0;i<=4;i++){g.beginPath();g.moveTo(78,top+i*height/4);g.lineTo(1008,top+i*height/4);g.stroke()}
      for(const [,color,k] of group){
        g.strokeStyle=color;g.lineWidth=2;g.setLineDash(k===4?[6,4]:[]);g.beginPath();
        for(let i=left;i<right;i+=stride){
          let j=i;
          for(let m=i+1;m<Math.min(i+stride,right);m++)if(Math.abs(value(m,k))>Math.abs(value(j,k)))j=m;
          g.lineTo(x(j),y(value(j,k)));
        }
        g.stroke();g.setLineDash([]);
      }
    }
    g.strokeStyle='#204d65';g.beginPath();g.moveTo(x(cursor),40);g.lineTo(x(cursor),367);g.stroke();
    g.fillText(result.start+left,78,396);g.textAlign='right';g.fillText(result.start+right-1,1008,396);g.textAlign='left';
    $('Read').textContent='输出点 '+(result.start+cursor)+'  输入点 '+(result.start+cursor-fit.lag)+'  '+
      states.map(([label,,k])=>label+' '+format(value(cursor,k))).join('  ');
  }
  function showResult(cursor){
    showModels();$('Result').hidden=false;
    const raw=atob(result.trace), bytes=new Uint8Array(raw.length);
    for(let i=0;i<bytes.length;i++)bytes[i]=raw.charCodeAt(i);
    trace=new Float32Array(bytes.buffer);
    zoom=false;
    $('Zoom').textContent='放大区间';
    $('Score').textContent=title(fit.models[selected])+'  测试 NMSE '+result.test.toFixed(3)+' dB';
    $('High').textContent=amplitudeSummary();
    $('Scale').textContent='训练峰值 '+format(fit.peak)+'  OFDM 示例输入缩放 '+format(result.program.blocks[3].params.drive)+'  插入当前链路时保留原幅度。每个抽头间隔一个采样点。';
    $('Cursor').max=result.count-1;
    $('Cursor').value=cursor;
    plot();
  }
  const project=()=>({document_schema:2,name:'辨识模型  '+fit.name,program:result.program});
  function amplitudeSummary(){
    return '输入幅度 ≥ '+format(result.threshold)+' 的采样占 '+percent(result.high_fraction)+'，贡献 '+percent(result.high_error_share)+' 的误差能量。';
  }
  function explain(){
    if(!result)return null;
    const h=result.hotspot, first=result.start+h.first, peak=result.start+result.worst;
    const cursor=h.first+Math.floor(h.width/2);
    const label=fit.name+'  '+title(fit.models[selected])+' 的测试 NMSE 为 '+result.test.toFixed(3)+' dB。';
    const text=result.test<=-240?label+'残差接近数值精度。':
      label+'误差能量最高的连续 '+h.width+' 点在输出点 '+first+' 至 '+(first+h.width-1)+'，占总误差能量的 '+percent(h.share)+'。'+
      '单点残差峰值在输出点 '+peak+'，对应输入点 '+(peak-fit.lag)+'。'+amplitudeSummary();
    return {text,entry:{fit,selected,result,cursor,view:'abs',zoom:true}};
  }
  $('Close').onclick=()=>dialog.close();
  $('Source').onchange=source;
  $('Auto').onchange=()=>{$('Lag').disabled=$('Auto').checked};
  $('Settings').addEventListener('input',reset);
  $('Fit').onclick=()=>task(async()=>{
    reset();status('正在拟合…');
    input=await read();
    const {n}=input;
    if(!input.ends)input.ends=[Math.floor(n*num('Training')/100),Math.floor(n*(num('Training')+num('Validation'))/100)];
    input.lag=$('Auto').checked?'auto':num('Lag');
    input.depth=num('Depth');
    fit=await ctx.request('identify',input);
    selected=fit.selected;
    showModels();status('已选验证误差最低的模型。可改选后冻结。');
  });
  $('Models').onchange=e=>{selected=Number(e.target.value)};
  $('Verify').onclick=()=>task(async()=>{
    status('正在独立验证…');
    result=await ctx.request('identify',{...input,op:'verify',identity:fit.identity,model:fit.models[selected]});
    showResult(result.worst);
    status('测试集  '+result.count+' 点  '+result.test_id.slice(0,12));
  });
  $('Plot').onclick=e=>{
    const pos=(e.offsetX/$('Plot').clientWidth*1040-78)/930;
    $('Cursor').value=Math.max(left,Math.min(right-1,Math.round(left+pos*(right-left-1))));plot();
  };
  $('Cursor').oninput=$('View').onchange=plot;
  $('Worst').onclick=()=>{$('Cursor').value=result.worst;plot()};
  $('Zoom').onclick=()=>{zoom=!zoom;$('Zoom').textContent=zoom?'完整区间':'放大区间';plot()};
  $('Note').onclick=()=>task(async()=>{
    await window.communicationNotebook.add({kind:'instrument',title:'系统辨识  '+fit.name,document:project(),
      summary:[$('Summary'),$('Score'),$('Read'),$('High')].map(el=>el.textContent).join('  '),
      details:{identification:{fit,selected,result,cursor:num('Cursor'),view:$('View').value,zoom}},
      metrics:{'验证 NMSE / dB':fit.models[selected].validation,'测试 NMSE / dB':result.test,'高幅值误差占比':result.high_error_share},
      image:$('Plot').toDataURL('image/png')});
    status('已记入实验手册');
  });
  function exit(){dialog.close();bench.close()}
  $('Apply').onclick=()=>task(async()=>{
    const checked=await ctx.request('document-check',{document:project()});
    core.applyDocument(checked.document);exit();
    core.selectBlock(checked.document.program.blocks[3].id);
    core.status('已生成 OFDM 工程  点击旗帜运行');
  });
  $('Insert').onclick=()=>task(async()=>{
    if(ctx.meta().graph)throw Error('请在单链路画布插入模型。');
    const {program,definitions}=core.get();
    const i=program.blocks.findIndex(b=>definitions[b.kind].category==='channel');
    if(i<0)throw Error('请先搭建带信道的数字调制链路。');
    const next=core.clone(program), block=core.clone(result.program.blocks[3]);
    block.id=core.uid();block.params.drive=1;
    next.blocks.splice(i,0,block);
    await core.api('build',{program:next});
    core.mutate(()=>program.blocks.splice(i,0,block),'已在信道前插入辨识模型');
    core.selectBlock(block.id);exit();
  });
  source();
  return {
    explain,
    open(){if(!dialog.open)dialog.showModal()},
    restore(entry){
      ({fit,selected,result}=entry);
      $('View').value=entry.view;
      showResult(entry.cursor);
      if(entry.zoom)$('Zoom').click();
      status('实验手册  '+result.test_id.slice(0,12));
      if(!dialog.open)dialog.showModal();
    }
  };
};
