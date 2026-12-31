/* Frozen observations, replay and editable report chapters share the same notebook entries. */
window.createCommunicationNotebook=function(core,ctx){
  'use strict';
  const {root,byId,get,clone,esc}=core, $=key=>byId('nb'+key);
  const api=(op,data={})=>ctx.request('lab-notes',{op,...data});
  const dlg=document.createElement('dialog');
  dlg.id='cmNotebook';dlg.setAttribute('aria-label','实验手册 观测档案');
  dlg.innerHTML=`<header><strong>📖 实验手册</strong>
    <nav><button id="nbPages">观测档案</button><button id="nbCompare">双页对照</button><button id="nbWrite">分析与成稿</button><button id="nbKnowledge">📚 知识库</button></nav>
    <button id="nbClose" aria-label="关闭实验手册">关闭</button></header>
    <div class="nb-body"><aside><input id="nbFilter" type="search" placeholder="查找工程或记录" aria-label="查找实验记录">
    <label><input id="nbStarred" type="checkbox"> 只看书签</label><label><input id="nbAuto" type="checkbox"> 自动记录运行</label>
    <div id="nbList"></div><button id="nbBlank">＋ 新增笔记</button></aside>
    <div class="nb-main"><div id="nbSpread"></div>
    <div id="nbCompose" hidden><div class="nb-row"><label>报告标题<input id="nbTitle" maxlength="100" value="通信原理实验报告"></label>
      <label>作者<input id="nbAuthor" maxlength="80" placeholder="姓名与班级"></label></div>
      <div class="nb-row"><input id="nbQuestion" maxlength="2000" placeholder="例如  哪个方案的吞吐率更高？" aria-label="向谛听提问">
      <button id="nbDraft">按选中记录起草</button></div>
      <div id="nbReferences"></div><div id="nbSections"></div><div class="nb-row" id="nbFormats">
      <strong>导出报告</strong><button data-format="pdf">PDF</button><button data-format="docx">Word</button>
      <button data-format="md">Markdown</button><button data-format="html">HTML</button></div>
    </div></div></div><footer><span id="nbState" role="status"></span><output id="nbCount"></output></footer>`;
  root.append(dlg);
  const state=t=>{$('State').textContent=t};
  let entries=[],selected=new Set(),active='',view='pages',replaying=false,revision=0,chapterKey='';
  const escape=v=>esc(String(v)),value=n=>Number(n.toPrecision(6)).toString();
  const labels={coded_bit_count:'编码位数',coded_ber:'译码前 BER',symbol_count:'符号数',symbol_errors:'符号错误',
    effective_rate:'有效码率',clipped_samples:'削顶次数',hamming_syndromes:'非零伴随式',spectral_efficiency:'频谱效率',
    papr_db:'峰均比 / dB',rmse:'均方根误差',sync_score:'同步得分',ber:'BER',fer:'FER',bit_count:'信息位',bit_errors:'误码数',coded_bit_errors:'译码前误码',evm_percent:'EVM / %',
    net_bit_rate:'净速率 / bit/s',throughput:'吞吐 / bit/s',latency_ms:'帧时长 / ms',resources:'输出数组 / B',ser:'SER'};
  const autoKey='diting-notebook-auto';
  $('Auto').checked=localStorage.getItem(autoKey)!=='off';
  $('Auto').onchange=()=>localStorage.setItem(autoKey,$('Auto').checked?'on':'off');
  function snapshot(){
    const {program}=get(),m=ctx.meta();
    const doc={document_schema:2,name:m.name,program};
    for(const key of ['graph','graphActiveBranch','tools','groups','library','branches','activeBranch','probes','scope','notes','subprojects'])
      if(m[key]!=null)doc[key]=m[key];
    return clone(doc);
  }
  function onError(e){if(dlg.open)state(e.message);else core.status(e.message,true)}
  function button(id,text,fn){
    const b=document.createElement('button');b.type='button';b.id='nb'+id;b.textContent=text;
    b.onclick=async()=>{try{await fn()}catch(e){onError(e)}};return b;
  }
  function png(canvas){
    if(!canvas?.width||!canvas.height)return '';
    const target=document.createElement('canvas'),ratio=Math.min(1,1200/canvas.width,850/canvas.height);
    target.width=canvas.width*ratio;target.height=canvas.height*ratio;
    const g=target.getContext('2d');g.fillStyle=canvas.closest('#cmWhaleScope')?'#102f49':'#fffef8';
    g.fillRect(0,0,target.width,target.height);g.drawImage(canvas,0,0,target.width,target.height);
    return target.toDataURL();
  }
  async function boardImage(){
    const plot=[...byId('cmBoardObservePane').querySelectorAll('svg')].find(s=>s.childElementCount&&s.getClientRects().length);
    if(!plot)return '';
    const svg=plot.cloneNode(true),box=plot.viewBox.baseVal;
    if(!box.width||!box.height)return '';
    const scale=Math.min(1050/box.width,540/box.height);
    const canvas=document.createElement('canvas');
    canvas.width=Math.round(scale*box.width);canvas.height=Math.round(scale*box.height)+38;
    svg.setAttribute('xmlns','http://www.w3.org/2000/svg');
    svg.setAttribute('width',canvas.width);svg.setAttribute('height',canvas.height-38);
    const img=new Image();
    img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg.outerHTML);
    await img.decode();
    const g=canvas.getContext('2d');
    g.fillStyle='#fffdf3';g.fillRect(0,0,canvas.width,canvas.height);
    g.drawImage(img,0,38);g.font='18px sans-serif';g.fillStyle='#164968';
    g.fillText(plot.getAttribute('aria-label')||'开发板观测',14,26);
    return canvas.toDataURL();
  }
  async function add(item,quiet=false){
    const saved=await api('add',{item});
    if(!quiet){
      core.status('已记入手册  '+item.title);
      $('Open').textContent='📖 查看记录';
    }
    return saved;
  }
  function capture(kind){
    const {result,selectedId,program,sweeps}=get();
    const title=ctx.meta().name||'通信实验';
    const details={selectedId,graphKey:ctx.graphEditor.selectedKey?.(),plot:root.querySelector('[data-cm-plot][aria-pressed=true]')?.dataset.cmPlot};
    const document=snapshot();
    if(kind==='note')return {kind,title:title+'  笔记',document,summary:'',details};
    if(kind==='sweep'){
      if(!sweeps?.length)throw Error('请先运行性能扫描。');
      return {kind,title:title+'  性能曲线',summary:byId('cmSweepStatus').textContent,document,details:{sweeps,metric:byId('cmSweepMetric').value},image:png(byId('cmSweepCanvas'))};
    }
    if(kind==='board'){
      const board=ctx.record();
      if(!board)throw Error('请先在开发板工作台选择记录。');
      const source=board.source==='device'?'板端回读':'电脑参考';
      return {kind,title:title+'  '+source,summary:source+'  '+(board.project?.board||'')+'  '+(board.project?.language||''),
        document:board.document?.document_schema===2?board.document:null,details:board,metrics:board.result?.metrics||board.reference?.metrics||{}};
    }
    if(!result)throw Error('请先运行实验并选择观测位置。');
    if(result.seed!=null&&document.program.seed!==result.seed){
      document.program.seed=result.seed;
      if(document.graph)document.graph.globals.seed=result.seed;
    }
    const item={kind,title,summary:result.summary||'',metrics:result.metrics,document,details};
    details.token=result.token;details.seed=result.seed;
    if(kind==='probe'){
      const point=root.querySelector('#cmWhaleScope .cw-title')?.textContent||program.blocks.find(b=>b.id===selectedId)?.kind;
      item.title=title+'  '+point;
      item.summary=[point,root.querySelector('#cmWhaleScope .cw-meter')?.textContent,result.summary].filter(Boolean).join('  ');
      item.image=png(root.querySelector('#cmWhaleScope canvas'));
      details.mode=root.querySelector('#cmWhaleScope [data-cw-view][aria-pressed=true]')?.dataset.cwView;
    }else if(kind==='window'){
      item.kind='probe';item.title=title+'  信号观察';item.image=png(byId('cmScopeA'));
      details.window=Object.fromEntries(['cmProbeA','cmProbeB','cmProbePlot','cmProbeOffset','cmScopeScale','cmScopeDifference','cmScopeAlign','cmScopeCursor'].map(id=>{
        const e=byId(id);return [id,e.type==='checkbox'?e.checked:e.value]}));
      item.summary=['cmScopeInfoA','cmScopeInfoB','cmScopeCursorInfo'].map(id=>byId(id).textContent).join('  ');
    }else item.image=png(byId('cmAnalysisCanvas'));
    return item;
  }
  function onResult(result){
    if(!result||replaying||!$('Auto').checked)return;
    const item=capture('run');
    // Wait for the chart renderer, but keep the exact original configuration.
    requestAnimationFrame(()=>{if(get().result===result)item.image=png(byId('cmAnalysisCanvas'));else item.image='';
      add(item,true).catch(onError)});
  }
  async function restore(item){
    const d=item.details;
    if(item.kind==='prediction'){dlg.close();return window.openPredictionLab(null,d)}
    if(item.kind==='instrument'){dlg.close();if(d?.rig)await window.ditingCapstone.ensure();return window.restoreCommunicationInstrument(d,item.document)}
    if(item.kind==='board'){dlg.close();return ctx.board.replay(d)}
    if(item.kind==='joint'){dlg.close();return ctx.board.joint.restore(d)}
    if(item.kind==='study'){dlg.close();return window.restoreCommunicationStudy(d)}
    if(item.kind==='capture'){dlg.close();return window.CommunicationCapture.restore(d,item.document)}
    if(item.kind==='research'){dlg.close();return window.CommunicationResearch.restore(d,item.document)}
    if(item.kind==='analysis'){dlg.close();return window.restoreCommunicationAnalysis(d)}
    if(!item.document)throw Error('这页记录以批注和图表为主。');
    dlg.close();replaying=true;
    try{
      await ctx.restoreDocument({...item.document,sweeps:d.sweeps||[]},true);
      if(item.kind==='sweep'){
        byId('cmSweepMetric').value=d.metric;byId('cmSweepMetric').dispatchEvent(new Event('change'));ctx.layout.showAnalysis('compare');return;
      }
      ctx.layout.showProbe();
      if(item.kind==='note')return;
      if(item.kind==='diagnosis')return ctx.copilot.restoreDiagnosis(d);
      await ctx.runDocument();
      if(d.graphKey&&item.document.graph)ctx.graphEditor.select(d.graphKey,true);
      else if(d.selectedId)core.selectBlock(d.selectedId);
      if(d.plot)root.querySelector('[data-cm-plot="'+CSS.escape(d.plot)+'"]')?.click();
      if(d.mode!=null)root.querySelector('#cmWhaleScope [data-cw-view="'+CSS.escape(d.mode)+'"]')?.click();
      if(item.kind==='depth')return window.CommunicationDepth.open(d);
      if(item.kind==='trace')return window.openCommunicationTrace(d.bit);
      if(d.window){
        ctx.layout.showAnalysis('signals');
        for(const [id,v] of Object.entries(d.window)){
          const e=byId(id);if(e?.closest('.cm-scopes'))e[e.type==='checkbox'?'checked':'value']=v;
        }
        byId('cmProbeWindow').click();
      }else root.querySelector('.cm-editor').scrollIntoView({block:'center'});
      core.status('已恢复观测  '+item.title);
    }finally{replaying=false}
  }
  const when=x=>new Date(x.created).toLocaleString('zh-CN',{hour12:false});
  function list(){
    const needle=$('Filter').value.trim().toLowerCase();
    $('List').innerHTML=entries.filter(x=>(!$('Starred').checked||x.bookmark)&&(x.title+x.project+x.category).toLowerCase().includes(needle)).map(x=>
      `<div class="nb-entry" data-id="${x.id}"><input type="checkbox" aria-label="选择 ${escape(x.title)}" ${selected.has(x.id)?'checked':''}>
      <button aria-pressed="${x.id===active}"><small>${x.bookmark?'★ ':''}${escape(x.category)}  ${when(x)}</small>${escape(x.title)}</button></div>`).join('')||'<p>暂无匹配的记录</p>';
    $('Count').textContent='选中 '+selected.size+' 份 / 共 '+entries.length+' 份';
  }
  function metrics(m){
    return '<dl>'+Object.entries(m).map(([k,v])=>'<div><dt>'+escape(labels[k]||k)+'</dt><dd>'+value(v)+'</dd></div>').join('')+'</dl>';
  }
  function draw(canvas,src){
    const g=canvas.getContext('2d'),img=new Image();
    img.onload=()=>{canvas.width=img.width;canvas.height=img.height;g.drawImage(img,0,0)};
    img.src=src;
  }
  function annotate(canvas,mode){
    let origin,base;
    const g=canvas.getContext('2d');
    const pos=e=>{const r=canvas.getBoundingClientRect();return [(e.clientX-r.left)*canvas.width/r.width,(e.clientY-r.top)*canvas.height/r.height]};
    canvas.onpointerdown=e=>{
      canvas.setPointerCapture(e.pointerId);origin=pos(e);base=g.getImageData(0,0,canvas.width,canvas.height);
    };
    canvas.onpointermove=e=>{
      if(!origin)return;
      const [x,y]=origin,[u,v]=pos(e),scale=canvas.width/canvas.clientWidth;
      g.lineWidth=2*scale;g.strokeStyle='#ca4222';g.lineCap='round';
      if(mode.value!=='pen')g.putImageData(base,0,0);
      g.beginPath();
      if(mode.value==='circle')g.ellipse((x+u)/2,(y+v)/2,Math.abs(u-x)/2,Math.abs(v-y)/2,0,0,2*Math.PI);
      else{
        g.moveTo(x,y);g.lineTo(u,v);
        if(mode.value==='arrow'){
          const angle=Math.atan2(v-y,u-x);
          for(const a of [angle-.5,angle+.5]){g.moveTo(u,v);g.lineTo(u-10*scale*Math.cos(a),v-10*scale*Math.sin(a))}
        }else origin=[u,v];
      }
      g.stroke();
    };
    canvas.onpointerup=canvas.onpointercancel=()=>{origin=null};
  }
  function leaf(item){
    const page=document.createElement('article'),id=item.id;
    page.className='nb-leaf';
    page.innerHTML=`<div class="nb-row"><span class="dt-stamp">谛听</span><b>${escape(item.category)}</b>
      <small>第 ${entries.length-entries.findIndex(x=>x.id===id)} 页</small><button data-op="star">${item.bookmark?'★ 已标记':'☆ 书签'}</button></div>
      <h3>${escape(item.title)}</h3><small>${when(item)}  v${item.version}  ${item.seed==null?'':'种子 '+item.seed}</small>
      ${item.image?'<canvas aria-label="实验图表及手绘批注"></canvas><div class="nb-row"><label>图上标记 <select><option value="circle">圈选</option><option value="arrow">箭头</option><option value="pen">手绘</option></select></label><button data-op="clear">恢复原图</button></div>':''}
      <p>${escape(item.summary)}</p>${metrics(item.metrics)}
      <label>手写批注<textarea maxlength="8000" rows="3" placeholder="写下观察、推断和下一步实验">${escape(item.note)}</textarea></label>
      <div class="nb-row"><button data-op="save">保存批注</button><button data-op="restore">回到实验 ↗</button>
      <button data-op="compare">配对复验</button><button data-op="delete">移除</button></div>`;
    const canvas=page.querySelector('canvas');
    if(canvas){draw(canvas,item.marked||item.image);annotate(canvas,page.querySelector('select'));canvas.ondblclick=()=>restore(item).catch(onError)}
    page.onclick=async e=>{
      const op=e.target.dataset.op;
      if(!op)return;
      try{
        if(op==='restore')await restore(item);
        if(op==='clear')draw(canvas,item.image);
        if(op==='star'){
          await api('edit',{id,bookmark:!item.bookmark});
          entries.find(x=>x.id===id).bookmark=item.bookmark=!item.bookmark;
          e.target.textContent=item.bookmark?'★ 已标记':'☆ 书签';list();
        }
        if(op==='save'){
          const note=page.querySelector('textarea').value;
          await api('edit',{id,note,marked:canvas?canvas.toDataURL():''});state('已保存批注和图上标记');chapterKey='';
        }
        if(op==='delete'&&confirm('移除这份实验记录？')){
          await api('remove',{id});selected.delete(id);
          if(localStorage.getItem(draftKey())?.includes(id))localStorage.removeItem(draftKey());
          await open();
        }
        if(op==='compare'){
          const ids=[...selected].filter(k=>k!==id);
          const b=ids.length?(await api('get',{id:ids[0]})).document:snapshot();
          if(!item.document||!b)throw Error('请选择两份含工程的记录。');
          dlg.close();window.openCommunicationAnalysis('paired',{a:item.document,b});
        }
      }catch(err){onError(err)}
    };
    return page;
  }
  function ordered(){return selected.size?[...selected]:active?[active]:[]}
  function references(ids){
    $('References').innerHTML=ids.map((id,i)=>'<button data-ref="'+id+'">图 '+(i+1)+'  '+escape(entries.find(e=>e.id===id).title)+'</button>').join('');
  }
  async function compose(force=false){
    const ids=ordered();
    if(!ids.length)throw Error('请先记入或勾选观测。');
    const key=ids.join(',');
    if(!force&&chapterKey===key)return;
    const cached=JSON.parse(localStorage.getItem(draftKey())||'null');
    if(!force&&cached?.key===key){
      $('Author').value=cached.author;$('Title').value=cached.title;$('Question').value=cached.question;
      showChapters(ids,cached.sections);state('已恢复上次编辑的报告。');return;
    }
    const data=await api('draft',{ids,question:$('Question').value});
    showChapters(ids,data.sections);
  }
  function showChapters(ids,sections){
    references(ids);
    $('Sections').innerHTML=sections.map(s=>`<section><label><input type="checkbox" ${s.enabled===false?'':'checked'}> ${escape(s.title)}</label>
      <textarea maxlength="12000" rows="${Math.min(9,Math.ceil(s.text.length/45)+2)}">${escape(s.text)}</textarea></section>`).join('');
    chapterKey=ids.join(',');state('图号按勾选顺序排列  可编辑各段内容和勾选导出章节');
  }
  const draftKey=()=>'diting-notebook-draft-'+ctx.session();
  function chapters(){
    return [...$('Sections').children].map(x=>({title:x.querySelector('label').textContent.trim(),
      enabled:x.querySelector('input').checked,text:x.querySelector('textarea').value}));
  }
  $('Compose').oninput=()=>{
    if(!chapterKey)return;
    localStorage.setItem(draftKey(),JSON.stringify({key:chapterKey,sections:chapters(),title:$('Title').value,
      author:$('Author').value,question:$('Question').value}));
    state('已在本机保存编辑。');
  };
  async function page(next){
    view=next;
    const rev=++revision;
    $('Spread').hidden=view==='write';$('Compose').hidden=view!=='write';
    for(const b of dlg.querySelectorAll('nav button'))b.setAttribute('aria-pressed',String(b.id.toLowerCase()==='nb'+next));
    if(next==='write')return compose();
    if(!entries.length){
      $('Spread').innerHTML='<article class="nb-leaf"><h3>第一页观测</h3><p>运行一条链路，或在探针、仪器与实验结果旁点击「记入手册」。</p></article>';return;
    }
    const ids=next==='compare'?[...new Set([...selected,active,...entries.map(x=>x.id)])].slice(0,2):[active];
    const data=await Promise.all(ids.map(id=>api('get',{id})));
    if(rev!==revision)return;
    $('Spread').replaceChildren(...data.map(leaf));
    if(data.length===2){
      const a=data[0].metrics,b=data[1].metrics;
      const delta=Object.keys(a).filter(k=>k in b).map(k=>(labels[k]||k)+' '+value(b[k]-a[k]));
      state('右页减左页  '+delta.join('   '));
    }else state('勾选两份记录并排对照  双击图表回到实验');
  }
  async function refresh(){
    entries=(await api('list')).items;
    selected=new Set([...selected].filter(id=>entries.some(x=>x.id===id)));
    if(!entries.some(e=>e.id===active))active=entries[0]?.id;
  }
  async function open(id){
    await refresh();
    if(id)active=id;
    if(!dlg.open)dlg.showModal();
    list();await page('pages');
  }
  async function ask(question){
    await refresh();
    if(!selected.size&&entries.length){
      const count=/比较|对比|两[份个次组]|差[异别]|更[好高低优]/.test(question)?2:1;
      selected=new Set(entries.slice(0,count).reverse().map(e=>e.id));
    }
    if(!entries.length)throw Error('先运行一次实验，再请谛听分析记录。');
    const ids=ordered();
    const data=await api('draft',{ids,question});
    return {ids,text:data.answer};
  }
  $('List').onclick=e=>{
    const row=e.target.closest('[data-id]');if(!row)return;
    const id=row.dataset.id;
    if(e.target.type==='checkbox'){
      if(e.target.checked)selected.add(id);else selected.delete(id);
      list();if(view!=='pages')page(view).catch(onError);
    }else{active=id;list();page('pages').catch(onError)}
  };
  $('Filter').oninput=$('Starred').onchange=list;
  $('Pages').onclick=()=>page('pages').catch(onError);
  $('Compare').onclick=()=>page('compare').catch(onError);
  $('Knowledge').onclick=()=>{dlg.close();window.ditingLibrary.open(active?'note_'+active:'')};
  $('Write').onclick=()=>page('write').catch(onError);
  $('Close').onclick=()=>dlg.close();
  $('Draft').onclick=()=>compose(true).catch(onError);
  $('Blank').onclick=async()=>{try{const r=await add(capture('note'));await open(r.id)}catch(e){onError(e)}};
  $('References').onclick=e=>{if(e.target.dataset.ref){active=e.target.dataset.ref;list();page('pages').catch(onError)}};
  $('Formats').onclick=async e=>{
    const format=e.target.dataset.format;if(!format)return;
    try{
      const sections=chapters().filter(s=>s.enabled);
      const {value:title}=$('Title'),ids=ordered();
      if(chapterKey!==ids.join(','))throw Error('请先根据所选记录更新草稿。');
      state('正在排版…');
      const response=await fetch('/api/communications/lab-report',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({session_id:ctx.session(),ids,format,title,author:$('Author').value,sections})});
      if(!response.ok)throw Error((await response.json()).error);
      const url=URL.createObjectURL(await response.blob()),a=document.createElement('a');a.href=url;a.download=title+'.'+format;a.click();
      setTimeout(()=>URL.revokeObjectURL(url),30000);state('已导出 '+format.toUpperCase()+'  '+ids.length+' 份记录');
    }catch(err){onError(err)}
  };
  window.communicationNotebook={add,open,ask,snapshot,restore,async write(question=''){
    await open();$('Question').value=question;chapterKey='';await page('write');
    if(question&&$('Question').value!==question){
      const reply=await api('draft',{ids:ordered(),question});
      $('Question').value=question;
      const conclusion=$('Sections').lastElementChild.querySelector('textarea');
      conclusion.value=(conclusion.value+'\n'+reply.answer).slice(0,12000);
      $('Compose').oninput();
    }
  }};
  const pin=(id,kind)=>button(id,'📌 记入手册',async()=>{
    const item=capture(kind);
    if(kind==='board')item.image=await boardImage();
    const r=await add(item);$(id).textContent='✓ 已记入';
    setTimeout(()=>$(id).textContent='📌 记入手册',1800);return r;
  });
  byId('cmManualReport').before(button('Open','📖 观测档案',()=>open()),pin('Run','run'));
  byId('cmManualOpen').after(button('Timeline','观测档案',()=>open()));
  byId('cmScopeHost').append(pin('Probe','probe'));
  byId('cmProbeWindow').after(pin('Window','window'));
  byId('cmSweepRun').after(pin('Sweep','sweep'));
  byId('cmBoardObserveHint').before(pin('Board','board'));
  byId('cmReportRefresh').before(button('All','多次实验报告',()=>{byId('cmReportDialog').close();return window.communicationNotebook.write()}));
  return {onResult};
};
