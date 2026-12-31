/* Bounded capture sessions, A/B comparisons and printable, self-contained records. */
window.createCommunicationBoardExperiments=function(core,board) {
  'use strict';
  const {field,lab,currentRecord,openReplay,operation,request,payload,synchronized,status,project,deviceIds}=board;
  const esc=v=>core.esc(String(v));
  const fmt=(n,units='')=>Number.isFinite(n)?Number(n.toPrecision(5))+units:'—';
  const result=item=>item.result || item.reference;
  const kind=item=>item.source==='device'?'板端实测':'电脑参考';
  const code=item=>item.project?.artifact_id?.slice(0,7) || '导入记录';
  const overview=item=>kind(item)+'  '+code(item)+'  '+(item.project?.hardware?.label || item.project?.experiment || '');
  const stats=[
    ['ber','误码率 BER','%',100],['fer','误帧率 FER','%',100],['evm_percent','EVM','%',1],
    ['received_frames','交付帧','',1],['retransmissions','重传','',1],
    ['goodput_bps','吞吐率',' bit/s',1],['ack_ms','确认时延',' ms',1],['sample_rate','采样率',' Hz',1]
  ];
  const metric=(item,k,scale)=>{
    const value=result(item).metrics?.[k];
    return Number.isFinite(value)?value*scale:null;
  };
  function table(items) {
    const pair=items.length===2;
    const body=[];
    for(const [k,name,units,scale] of stats) {
      const [a,b]=items.map(item=>metric(item,k,scale));
      if(a==null && b==null)continue;
      body.push([name,fmt(a,units),fmt(b,units),fmt(a!=null&&b!=null?b-a:null,units==='%'?' 个百分点':units)]);
    }
    const keys=new Set(items.flatMap(item=>Object.keys(item.settings || {})));
    for(const k of keys) {
      const [a,b]=items.map(item=>item.settings?.[k]);
      if(pair && a===b)continue;
      const label=items.flatMap(item=>item.project?.controls || []).find(c=>c.key===k)?.label || k;
      body.push([label,a ?? '—',b ?? '—',Number.isFinite(a)&&Number.isFinite(b)?fmt(b-a):'—']);
    }
    return '<table><thead><tr><th>指标 / 参数</th>'+(pair?'<th>A</th><th>B</th><th>B − A</th>':'<th>本次</th>')+
      '</tr></thead><tbody>'+body.map(row=>'<tr>'+row.slice(0,pair?4:2).map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  }
  const history=new Map();
  let next=0;
  const slot=name=>history.get(field('Slot'+name).value);
  function compare() {
    const a=slot('A'), b=slot('B');
    field('ShowA').disabled=!a;field('ShowB').disabled=!b;
    field('ABReport').disabled=!a || !b;
    field('Delta').innerHTML=a && b?'<p>A  '+esc(overview(a))+'</p><p>B  '+esc(overview(b))+'</p>'+table([a,b]):
      '<p>在数据观察中固定两组实验，或选择最近一次运行。</p>';
  }
  function remember(item,pin) {
    if(!item)return;
    const key=String(++next);
    history.set(key,item);
    const values={A:field('SlotA').value,B:field('SlotB').value};
    if(pin) values[pin]=key;
    else if(!values.A)values.A=key;
    else if(!values.B)values.B=key;
    if(history.size>12)history.delete([...history.keys()].find(k=>!Object.values(values).includes(k)));
    const options='<option value="">选择一次实验</option>'+[...history.entries()].reverse().map(([id,row])=>
      '<option value="'+id+'">#'+id+'  '+esc(overview(row))+'</option>').join('');
    for(const name of ['A','B']){
      const select=field('Slot'+name);select.innerHTML=options;select.value=values[name] || '';
    }
    compare();
  }
  for(const name of ['A','B']){
    field('Pin'+name).onclick=()=>{
      remember(currentRecord(),name);field('Compare').open=true;
      if(slot('A')&&slot('B'))board.switchPane('Analysis');
      status('已固定实验 '+name+'  在实验分析中查看');
    };
    field('Slot'+name).onchange=compare;
    field('Show'+name).onclick=()=>openReplay(slot(name));
  }
  compare();
  function plot(w) {
    if(!w?.samples?.length)return '';
    const extent=Math.max(1,...w.samples.flat().map(Math.abs));
    return '<svg viewBox="0 0 720 162" role="img" aria-label="接收采样波形"><path d="M10 80H710" stroke="#9ecadd"/>'+
      ['#6555b6','#178578'].map((color,axis)=>'<polyline fill="none" stroke="'+color+'" stroke-width="1.5" points="'+
        w.samples.map((s,i)=>(10+700*i/Math.max(1,w.samples.length-1)).toFixed(2)+','+(80-65*s[axis]/extent).toFixed(2)).join(' ')+'"/>').join('')+
      '</svg><p>紫色 I  绿色 Q  '+w.samples.length+' 点  同步位置 '+(w.locked?esc(w.offset):'失锁')+
      '  校正前 EVM '+fmt(w.evm_before,'%')+'  校正后 EVM '+fmt(w.evm_after,'%')+'</p>';
  }
  function report(items) {
    const parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>通信实验报告</title>',
      '<style>body{max-width:900px;margin:auto;padding:24px;color:#214360;font:15px/1.7 system-ui}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px;border-bottom:1px solid #bfd0e1}h1,h2{color:#06757e}article{border:2px solid #abd0e2;background:#f6fbff;border-radius:16px;padding:20px;margin:16px 0}pre,code,td{white-space:pre-wrap;overflow-wrap:anywhere}pre{background:#fff;padding:12px}li{margin:4px}svg{width:100%}summary{cursor:pointer;color:#125b87}@media print{details{break-before:auto}pre{font-size:10px}}</style>',
      '<h1>🌊 谛听  通信实验报告</h1><p>'+esc(new Date().toLocaleString())+'</p>',table(items)];
    for(const [index,row] of items.entries()) {
      const info=row.project || {}, data=result(row);
      parts.push('<article><h2>'+(index?'B':'A')+'  '+esc(overview(row))+'</h2><h3>🔌 设备与接线</h3>');
      for(const [role,target] of Object.entries(info.endpoints || {single:info})){
        parts.push('<p>'+esc(role.toUpperCase()+'  '+(target.board||'')+'  '+(target.language||'')+'  '+(info.hardware?.pins?.[role] || info.preflight?.endpoints?.[role]?.pins || ''))+
          '</p><code>'+esc(target.artifact_id || '')+'</code>');
      }
      parts.push('<p>'+esc((info.hardware?.guide || info.preflight?.guide || []).join('  '))+'</p><h3>🧩 积木与参数</h3><ol>');
      for(const step of info.steps || []){
        const params=row.document?.program?.blocks?.find(x=>x.id===step.id)?.params;
        parts.push('<li>'+esc(step.label || step.kind || step.id)+'  <code>'+esc(JSON.stringify(params||{}))+'</code></li>');
      }
      parts.push('</ol><h3>📈 测量数据</h3>',plot(data.trace?.wave),'<pre>'+esc(JSON.stringify({settings:row.settings,metrics:data.metrics,radio:data.radio,frames:data.frames?.map(f=>({index:f.index,delivered:f.delivered,attempts:f.attempts}))},null,2))+'</pre>');
      parts.push('<h3>💻 工程源码</h3>');
      for(const [file,source] of Object.entries(info.files || {}))
        parts.push('<details><summary>'+esc(file)+'</summary><pre>'+esc(source)+'</pre></details>');
      parts.push('</article>');
    }
    core.download('开发板实验报告'+(items.length===2?'-AB':'')+'.html',parts.join('')+'</html>','text/html;charset=utf-8');
  }
  field('Report').onclick=()=>report([currentRecord()]);
  field('ABReport').onclick=()=>report([slot('A'),slot('B')]);

  let batch, stopped=false;
  const failed=item=>{
    const data=result(item), w=data.trace.wave;
    return !w.locked || w.window?.triggered===false || w.clipped>0 || data.metrics.fer || data.metrics.bit_errors;
  };
  function summary(selected) {
    const {rows,count}=batch;
    const totals={bits:0,errors:0,bad:0,evm:0};
    for (const item of rows) {
      const m=result(item).metrics;
      totals.bits+=m.compared_bits;totals.errors+=m.bit_errors;
      totals.bad+=Number(m.fer>0);totals.evm+=m.evm_percent;
    }
    field('Captures').hidden=false;
    field('CaptureSummary').textContent=(batch.imported?'离线回放':batch.device?'板端实测':'电脑参考')+'  '+
      rows.length+' / '+count+' 帧'+(stopped?'  已暂停':'');
    field('CaptureStats').innerHTML=[['累计 BER',fmt(totals.errors*100/totals.bits,'%')],['累计 FER',fmt(totals.bad*100/rows.length,'%')],
      ['平均 EVM',fmt(totals.evm/rows.length,'%')],['异常帧',rows.filter(failed).length]].map(([k,v])=>'<div><dt>'+k+'</dt><dd>'+v+'</dd></div>').join('');
    field('CaptureGrid').innerHTML=rows.map((item,i)=>'<button type="button" data-frame="'+i+'" aria-pressed="'+(selected===i)+
      '" class="'+(failed(item)?'lost':'delivered')+'">'+(i+1)+'</button>').join('');
    field('Continue').hidden=batch.imported || rows.length===count || !stopped;
    field('CaptureSave').disabled=!rows.length;
  }
  function inspect(index) {
    const item=batch.rows[index];
    summary(index);
    openReplay({...item,project:{...item.project,files:batch.files}},true);
  }
  field('CaptureGrid').onclick=e=>{
    const index=e.target.dataset.frame;
    if(index!==undefined)inspect(Number(index));
  };
  function parameters(device) {
    const controls=['Count','Gap','Trigger','Level','Pre','Length'].map(key=>field('Capture'+key));
    if(!controls.every(input=>input.reportValidity()))throw Error('请核对采集参数。');
    const [count,gap,trigger,level,pre,length]=controls.map(el=>el.value);
    if(+pre>=+length)throw Error('触发前点数应小于窗口长度。');
    return {device,count:+count,gap:+gap,freeze:field('Freeze').checked,rows:[],files:project().files,
      request:payload(),settings:lab.settings(),id:project().artifact_id,ids:device?deviceIds():{},
      capture:{trigger,level:+level,pre:+pre,length:+length}};
  }
  const stop=field('Stop');
  async function capture(device,resume=false) {
    if(!resume) batch=parameters(device);
    if(!project() || batch.id!==project().artifact_id ||
      (device && JSON.stringify(batch.ids)!==JSON.stringify(deviceIds()))) throw Error('请恢复采集时的工程及端口。');
    const {rows,count,settings}=batch;
    stopped=false;
    const prior=stop.onclick;
    stop.onclick=()=>{stopped=true;stop.disabled=true;field('TaskTitle').textContent='本帧结束后暂停';};
    stop.disabled=false;
    field('Task').hidden=false;
    field('TaskBar').max=count;
    field('TaskBar').value=rows.length;
    board.switchPane('Observe');
    field('Body').scrollTop=0;
    summary(-1);
    try {
      while (!stopped && rows.length<count) {
        const index=rows.length+1;
        field('TaskTitle').textContent='采集第 '+index+' / '+count+' 帧';
        const seed=((settings.seed-1+rows.length)%2147483646)+1;
        const body={...batch.request,online:true,settings:{...settings,seed},capture:{...batch.capture,index}};
        const generated=await request('generate',body);
        if(generated.artifact_id!==batch.id) throw Error('固件已改变，请检查工程。');
        const actual=device?await request('run',{...body,...batch.ids}):null;
        if(actual)synchronized(body.settings,lab.draft());
        const item=lab.record(generated,actual,body,false);
        rows.push(item);
        stopped ||= batch.freeze && !!failed(item);
        field('TaskBar').value=rows.length;
        summary(rows.length-1);
        if(!stopped && batch.gap && rows.length<count) {
          const deadline=Date.now()+batch.gap;
          while(!stopped && Date.now()<deadline) await new Promise(resolve=>setTimeout(resolve,Math.min(100,deadline-Date.now())));
        }
      }
    } finally {
      stopped=rows.length<count;
      field('Task').hidden=true;
      stop.onclick=prior;
      summary(rows.length-1);
      if(rows.length) {
        inspect(rows.length-1);
        remember(currentRecord());
      }
    }
    status(stopped?'已暂停  可逐帧回放或继续采集':'采集完成  点击帧号回放');
  }
  field('CaptureRef').onclick=()=>operation('连续参考…',()=>capture(false));
  field('CaptureRun').onclick=()=>operation('连续采集…',()=>capture(true));
  field('Continue').onclick=()=>operation('继续采集…',()=>capture(batch.device,true));
  field('CaptureSave').onclick=()=>core.download('波形帧记录.json',JSON.stringify({format:'randomsign-board-capture',version:1,
    files:batch.files,rows:batch.rows}),'application/json');
  function importBatch(value) {
    batch={...value,imported:true,count:value.rows.length};
    stopped=false;inspect(0);
  }
  return {remember,importBatch,slot,history:()=>[...history.values()].reverse()};
};
