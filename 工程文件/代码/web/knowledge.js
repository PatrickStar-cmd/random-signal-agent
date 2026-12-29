window.createKnowledge = function(core,lab) {
  'use strict';
  const root=core.byId('knowledgePanel'), $=s=>core.byId('kl'+s), esc=t=>core.esc(String(t??''));
  const navigate=detail=>window.dispatchEvent(new CustomEvent('workspace-navigate',{detail}));
  const tabs={Archive:'📚 研究档案',Graph:'🪸 知识图谱',Ask:'🐳 研究助手',Lab:'🔬 自主研究',Compare:'📊 证据分析'};
  const opt=(key,name,sel)=>`<option value="${esc(key)}" ${sel===key?'selected':''}>${esc(name)}</option>`;
  const btn=(act,text,key='',cls='')=>`<button type="button" class="${cls}" data-kl="${act}" data-key="${esc(key)}">${esc(text)}</button>`;
  const date=t=>new Date(t).toLocaleString('zh-CN',{hour12:false});
  const val=x=>typeof x==='number'?Number(x.toPrecision(6)):x;
  const checked=new Set();
  let projects=[],items=[],events=[],rows=[],folder='',filter={},catalog,graph,studies,evidence,selected='',record,reply;
  let page='Archive',pending,session,lookup=0,read=0,limit=30,position=0;
  root.innerHTML=`
    <div class="kl-head">
      <div><span>DITING  /  RESEARCH ARCHIVE</span><h2>实验知识库</h2></div>
      <div class="kl-tools"><label><input type="checkbox" id="klOcr"> 扫描页识别</label>
        ${btn('material','导入资料')}${btn('import','导入成果')}
        <details><summary>管理</summary><div>${btn('backup','知识库备份')}${btn('rebuild','重建索引')}</div></details>
      </div>
      <input id="klSource" hidden type="file" multiple accept=".pdf,.docx,.md,.txt,.markdown">
      <input id="klBundle" hidden type="file" accept=".zip">
    </div>
    <nav class="kl-tabs" aria-label="知识库工作页">${Object.entries(tabs).map(([k,v])=>btn('tab',v,k)).join('')}</nav>
    <div class="kl-bar"><span id="klStatus" role="status"></span>
      <label>当前课题 <select id="klFolder"></select></label>${btn('folder','＋ 新建课题')}${btn('journal','写日志')}</div>
    <section id="klArchive">
      <aside class="kl-stack" id="klMenu"></aside>
      <div class="kl-shelf">
        <form id="klFind"><div class="kl-row"><input id="klQuery" type="search" placeholder="搜索资料、积木或 QPSK 误码率低于 1%" aria-label="检索知识库"><button class="kl-go">检索</button>${btn('reset','重置')}</div>
          <details><summary>筛选测量条件与日期</summary><div class="kl-row">
            <select id="klMetric" aria-label="指标"><option value="">全部指标</option>${Object.entries({ber:'BER',fer:'FER',snr_db:'SNR (dB)',ebn0_db:'Eb/N₀ (dB)',esn0_db:'Es/N₀ (dB)',evm_percent:'EVM (%)',sample_rate:'采样率',symbol_rate:'码元率',throughput:'吞吐率'}).map(([k,n])=>opt(k,n)).join('')}</select>
            <select id="klOp" aria-label="关系">${['<','<=','=','>=','>'].map(x=>opt(x,x)).join('')}</select>
            <input id="klValue" type="number" step="any" placeholder="数值" aria-label="数值">
            <label>起 <input type="date" id="klSince"></label><label>止 <input type="date" id="klUntil"></label>
            <label id="klSemanticLabel"><input type="checkbox" id="klSemantic"> 语义检索</label></div></details></form>
        <div id="klMatches" class="kl-chips"></div><div class="kl-row" id="klSelection"></div><div id="klRows"></div>
      </div>
      <article id="klLeaf" class="kl-paper"></article>
    </section>
    <section id="klAsk" hidden>
      <article class="kl-paper">
        <h3>研究助手</h3><div class="kl-chips">${btn('example','QPSK 的误码率与什么有关？')}${btn('example','比较 Hamming 编码前后的 BER')}${btn('example','OFDM 如何抵抗多径？')}</div>
        <form id="klQuestionForm">
          <textarea id="klQuestion" placeholder="向谛听提问，或为当前课题整理阶段小结" rows="3" aria-label="研究问题"></textarea>
          <div class="kl-row"><button class="kl-go">检索并回答</button>${btn('digest','阶段小结')}
            <label><input type="checkbox" id="klModel"> 连接已配置模型</label>
            <label id="klNarrow"><input type="checkbox" id="klRestrict"> <span></span></label></div>
        </form>
        <p id="klScope"></p><div id="klAnswer" aria-live="polite"></div>
      </article>
      <aside class="kl-stack" id="klTimeline"></aside>
    </section>
    <section id="klGraph" hidden></section><section id="klLab" hidden></section><section id="klCompare" hidden></section>
    <dialog id="klEditor"><form id="klEdit"></form></dialog>`;
  const status=(s,fail=false)=>{$('Status').textContent=s;$('Status').classList.toggle('kl-error',fail)};
  function error(e){status(e.message||String(e),true);if($('Editor').open)$('Issue').textContent=e.message}
  async function task(fn){try{return await fn()}catch(e){error(e)}}
  async function api(op,data={}){
    const form=data instanceof FormData;
    if(form)data.set('session_id',lab.session());
    const response=await fetch('/api/knowledge/'+op,{method:'POST',headers:form?{}:{'Content-Type':'application/json'},
      body:form?data:JSON.stringify({...data,session_id:lab.session()})});
    if(!response.ok)throw Error((await response.json()).error||response.statusText);
    return ['original','export'].includes(op)?response.blob():response.json();
  }
  function download(name,data){
    const blob=data instanceof Blob?data:new Blob([typeof data==='string'?data:JSON.stringify(data,null,2)],{type:'text/plain;charset=utf-8'});
    const url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
  }
  const project=()=>projects.find(p=>p.id===folder)||{};
  const find=id=>items.find(h=>h.id===id);
  const node=id=>catalog.atlas.nodes.find(n=>n.id===id);
  function subtree(key){
    const keys=[key];
    for(const k of keys)for(const p of projects)if(p.parent===k&&!keys.includes(p.id))keys.push(p.id);
    return keys;
  }
  const scope=()=>folder?subtree(folder):[];
  const scoped=()=>{const keys=scope();return items.filter(r=>!folder||keys.includes(r.project))};
  function dirs(current,first='全部课题',exclude=''){
    const walk=(key,depth)=>projects.filter(p=>p.parent===key&&p.id!==exclude)
      .map(p=>opt(p.id,'　'.repeat(depth)+p.title,current)+walk(p.id,depth+1)).join('');
    return opt('',first,current)+walk('',0);
  }
  const chips=ids=>ids.map(id=>node(id)?btn('node',node(id).title,id):'').join('');
  const refButtons=ids=>ids.map((id,i)=>find(id)?btn('open',`[${i+1}] ${find(id).title}`,id):`<small>[${i+1}] 来源已移除</small>`).join('');
  const metrics=m=>`<dl class="kl-metrics">${Object.entries(m).map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(val(v))}</dd></div>`).join('')}</dl>`;
  function selection(){
    $('Selection').innerHTML=rows.length?`<span>${rows.length} 份　已选 ${checked.size}</span>`+
      btn('all',checked.size?'清空选择':'全选结果')+btn('compare','分析')+btn('ask','提问')+
      (checked.size?btn('move','移入课题')+btn('export','导出成果'):''):'';
    $('Narrow').hidden=!checked.size;
    $('Narrow').querySelector('span').textContent='仅用已选 '+checked.size+' 份';
  }
  function menu(){
    const list=scoped(),tags=new Map();
    for(const h of list)for(const tag of h.tags){
      const parts=tag.split('/');
      parts.forEach((_,i)=>{const s=parts.slice(0,i+1).join('/');tags.set(s,(tags.get(s)||0)+1)});
    }
    $('Folder').innerHTML=dirs(folder);
    $('Menu').innerHTML=`<h3>${esc(project().title||'档案目录')}</h3>
      ${folder?`<p>${esc(project().goal)}</p>${btn('editFolder','编辑课题')}`:''}
      ${btn('kind','全部记录  '+list.length,'',!Object.keys(filter).length?'kl-active':'')}
      ${btn('star','☆ 收藏  '+list.filter(h=>h.star).length,'',filter.star?'kl-active':'')}
      ${Object.entries(catalog.kinds).map(([k,v])=>btn('kind',v+'  '+list.filter(h=>h.kind===k).length,k,filter.kind===k?'kl-active':'')).join('')}
      <h4>研究笔记</h4>${btn('conclusion','＋ 新结论')}${btn('digest','整理阶段小结')}
      ${tags.size?'<h4>标签</h4>'+Array.from(tags).sort().map(([t,n])=>btn('tag',t+'  '+n,t,filter.tag===t?'kl-active':'')).join(''):''}`;
    $('Timeline').innerHTML=`<h3>课题时间线</h3>${events.filter(e=>!folder||scope().includes(e.project)).map(e=>`<div><small>${date(e.at)}</small>${e.item?btn('open',e.message,e.item):`<p>${esc(e.message)}</p>`}</div>`).join('')||'<p>创建研究课题，保存提问、测量和结论。</p>'}`;
    $('Scope').textContent=`${project().title||'全部课题'}　${list.length} 份记录　${$('Since').value||'开始'} 至 ${$('Until').value||'今天'}`;
    selection();
  }
  async function sync(rebuild=false){
    ({projects,items,events}=await api(rebuild?'rebuild':'sync'));
    if(!project().id)folder='';
    for(const key of checked)if(!find(key))checked.delete(key);
    status(`${catalog.atlas.nodes.length} 个知识节点　${Object.keys(catalog.atlas.blocks).length} 种积木　${catalog.topics.length} 个研究专题`);
    menu();
  }
  async function save(data){
    const result=await api('save',{record:{project:find(data.id)?.project??folder,...data}});
    await sync();return result;
  }
  async function exportBundle(ids,settings={},format='zip',whole=false){
    const blob=await api('export',{ids,settings,format,project:folder,whole});
    download((whole?'谛听知识库':settings.title||project().title||'谛听研究成果')+'.'+format,blob);
  }


  function renderList(){
    selection();
    $('Rows').innerHTML=rows.slice(0,limit).map((h,i)=>`<div class="kl-record" aria-current="${h.id===selected}">
      <input type="checkbox" data-pick="${esc(h.id)}" aria-label="选择 ${esc(h.title)}" ${checked.has(h.id)?'checked':''}>
      <button data-kl="read" data-key="${i}"><small>${esc(catalog.kinds[h.kind])}　${esc(h.locator||date(h.created))}${h.star?'　★':''}</small>
        <strong>${esc(h.title)}${h.revision?'  v'+Number(h.revision):''}</strong>
        <span>${esc(h.preview||h.summary||h.tags.join('  ')||h.kinds.join(' → '))}</span>
        ${h.match_values?`<small>${esc(Object.entries(h.match_values).map(([k,v])=>k+' '+val(v)).join('　'))}</small>`:''}</button></div>`).join('')+
        (limit<rows.length?btn('more','再看 30 份'):'');
    if(!rows.length){
      $('Rows').innerHTML=items.length?'<h3>当前范围内 0 份记录</h3><p>试试调整筛选条件，或从知识图谱查找相关原理。</p>':
        `<h3>从一个问题开始</h3><p>运行研究专题，或导入讲义。保存的信号实验、观测档案和积木工程会自动归入这里。</p>`;
      $('Rows').innerHTML+=`<div class="kl-row">${btn('ask','向谛听提问')}${btn('tab','查知识图谱','Graph')}</div>
        <h4>研究专题</h4>`+catalog.topics.map(t=>btn('topic',t.id+'   '+t.title,t.id,'kl-topic')).join('');
    }
  }
  const period=()=>({since:$('Since').value,until:$('Until').value});
  async function search(preferred){
    const rev=++lookup;
    const data=await api('search',{query:$('Query').value,folder_ids:scope(),...period(),...filter,
      metric:$('Metric').value,op:$('Op').value,value:$('Value').value,semantic:$('Semantic').checked});
    if(rev!==lookup)return;
    rows=data.items;limit=30;
    $('Matches').innerHTML=esc([filter.node?node(filter.node).title:'',filter.similar?'相似于 '+find(filter.similar)?.title:'',
      ...data.filters.map(([k,op,v])=>`${k} ${op} ${v}`)].filter(Boolean).join('  '))+chips(data.nodes.slice(0,6));
    menu();
    const hit=rows.find(r=>r.id===preferred)||rows[0];
    if(hit)return showRecord(hit);
    read++;selected='';record=null;renderList();
    $('Leaf').innerHTML=`<div class="kl-intro"><img src="ocean-whale.webp" alt=""><small>FIELD NOTES　/　04</small>
      <h3>纠错编码何时起作用？</h3>
      <p>用相同的信息位，观察 Hamming 编码和未编码 QPSK 的误码曲线。谛听会在两条曲线接近的位置补测，再换一组种子复验。</p>
      ${btn('topic','查看研究方案 →','04','kl-go')}
      <h4>先读相关原理</h4><div class="kl-chips">${chips(['hamming','qpsk','ber'])}</div></div>`;
  }
  function clear(){filter={};$('Find').reset()}
  async function showRecord(hit,focus=false){
    const rev=++read;
    const r=await api('get',{id:hit.id});
    if(rev!==read)return;
    selected=r.id;record=r;renderList();
    const point=r.points[hit.point];
    if(point&&r.kind==='study')r.details.chosen=point.candidate;
    if(point&&r.kind==='research')record.point=hit.point;
    const other=items.filter(h=>r.series&&h.series===r.series&&h.id!==r.id);
    const editable=!r.original&&!/^(study|project)_/.test(r.id);
    const playable=r.details.replay||r.document||['study','experiment','research'].includes(r.kind)||r.subtype==='board'||r.subtype==='analysis';
    $('Leaf').innerHTML=`<div class="kl-row"><small>${esc(r.source)}　${date(r.created)}</small>${btn('bookmark',r.star?'★ 已收藏':'☆ 收藏')}</div>
      <h3>${esc(r.title)} ${r.revision?'v'+Number(r.revision):''}</h3>
      <div class="kl-row">${playable?btn('resume',r.kind==='research'?'继续研究':'恢复实验','','kl-go'):''}
        ${btn('similar','相似记录')}${btn('single','证据分析')}${btn('askOne','据此提问')}</div>
      ${r.status?`<strong>${esc(r.status)}</strong>`:''}
      ${r.kind!=='material'?`<p class="kl-text">${esc(r.summary)}</p>`:'<div id="klReader"></div>'}
      ${/^data:image\/(png|jpeg|webp);base64,/.test(r.image)?`<img src="${esc(r.image)}" alt="观测图">`:''}
      ${hit.point!=null?`<h4>命中测点 ${hit.point+1}</h4><p>${esc(point.label)}　种子 ${esc(point.seed)}</p>${metrics({...point.metrics,...hit.match_values})}`:''}
      ${metrics(r.metrics)}
      ${r.kinds.length||Object.keys(r.conditions).length?`<details><summary>实验条件与积木链路</summary>${metrics({...r.conditions,seed:r.seed,version:r.version})}<p>${esc(r.kinds.map(k=>catalog.atlas.blocks[k]?.label||k).join(' → '))}</p></details>`:''}
      ${other.length?`<details open><summary>版本对照</summary>${other.map(h=>btn('version','与 v'+h.revision+' 对照',h.id)).join('')}<div id="klDiff"></div></details>`:''}
      ${r.refs.length?`<h4>引用来源</h4><div class="kl-chips">${refButtons(r.refs)}</div>`:''}
      ${r.node_ids.length?`<h4>知识关联</h4><div class="kl-chips">${chips(r.node_ids)}</div>`:''}
      <h4>归档与批注</h4>
      <p><small>自动分类　${esc(r.auto_tags.join(' / '))}</small></p>
      <label>课题 <select id="klProject">${dirs(r.project,'未分组')}</select></label>
      <input id="klTags" placeholder="层级标签，如 通信/调制，多个用逗号分开" aria-label="层级标签" value="${esc(r.tags.join('，'))}">
      <textarea id="klNote" rows="3" aria-label="批注" placeholder="写下观察、分歧或待补测条件">${esc(r.note)}</textarea>
      ${r.kind==='conclusion'?`<label>结论状态 <select id="klLevel">${catalog.levels.map(s=>opt(s,s,r.status)).join('')}</select></label>`:''}
      <div class="kl-row">${btn('save','保存批注','','kl-go')}${btn('conclusion','记为结论')}${editable?btn('delete','移除记录'):''}</div>`;
    if(r.kind==='material')reader(hit.location??0);
    $('Leaf').scrollTop=0;
    if(focus&&matchMedia('(max-width:900px)').matches)$('Leaf').scrollIntoView();
  }
  function reader(i){
    const ls=record.details.locations,l=ls[i];
    position=i;
    $('Reader').innerHTML=`<div class="kl-row"><select id="klLocation" aria-label="资料位置">${ls.map((p,j)=>opt(j,p.label,j)).join('')}</select>${btn('original','查看原件')}</div>
      <small>${esc(l.method)}</small><div class="kl-text" id="klPassage">${esc(l.text)}</div>
      <textarea id="klMark" rows="2" aria-label="段落批注" placeholder="批注当前页或段落">${esc(l.note)}</textarea>
      <div class="kl-row">${btn('mark','保存此处批注')}${btn('quote','摘录到日志')}</div>`;
    $('Location').onchange=e=>reader(+e.target.value);
  }
  async function diff(key){
    const old=await api('get',{id:key}),a=old.document.program,b=record.document.program;
    const delta=Object.keys({...a,...b}).filter(k=>k!=='blocks'&&JSON.stringify(a[k])!==JSON.stringify(b[k]))
      .map(k=>k+'  '+JSON.stringify(a[k])+' → '+JSON.stringify(b[k]));
    for(let i=0;i<Math.max(a.blocks.length,b.blocks.length);i++){
      const fmt=x=>x?x.kind+' '+JSON.stringify(x.params):'空';
      if(fmt(a.blocks[i])!==fmt(b.blocks[i]))delta.push(`#${i+1}  ${fmt(a.blocks[i])} → ${fmt(b.blocks[i])}`);
    }
    $('Diff').innerHTML=`<p class="kl-text">${esc(delta.join('\n')||'主链路参数一致')}</p>`+btn('open','查看 v'+old.revision,key);
  }
  async function resume(){
    const r=record;
    if(r.kind==='research'){
      await show('Lab',{recordId:r.id,state:r.details.state});
      if(r.point!=null){
        const control=core.byId('ksPoint');control.value=r.point;control.onchange();
        core.byId('ksDetail').open=true;
      }
      return;
    }
    if(r.kind==='experiment'){
      const result=await api('open_signal',{id:r.id});
      navigate('templates');return window.openKnowledgeSignal(result.id,r.title);
    }
    if(r.kind!=='training')await window.ditingCapstone?.suspend();
    navigate('communications');
    if(r.kind==='training')return window.CommunicationTraining.replay(r.details.replay);
    if(r.kind==='study')return window.restoreCommunicationStudy(r.details);
    if(r.kind==='note')return window.communicationNotebook.restore({...r,kind:r.subtype});
    return lab.restoreDocument(r.document,true);
  }
  function edit(type,data={}){
    const isFolder=type==='folder',isMove=type==='move';
    const title=isFolder?'课题设置':isMove?'归入课题':catalog.kinds[type];
    $('Edit').innerHTML=`<h3>${title}</h3>${isMove?'':`<label>标题<input name="title" value="${esc(data.title)}" required maxlength="150"></label>`}
      <label>${isFolder?'上级目录':'归入课题'}<select name="parent">${dirs(data.parent??folder,isFolder?'顶层目录':'未分组',data.id)}</select></label>
      ${isMove?'':`<label>${isFolder?'研究目标':'正文'}<textarea name="summary" rows="6" ${isFolder?'':'required'}>${esc(data.goal||data.summary)}</textarea></label>`}
      ${type==='conclusion'?`<select name="level" aria-label="结论状态">${catalog.levels.map(s=>opt(s,s)).join('')}</select>`:''}
      ${data.refs?.length?`<small>引用 ${data.refs.length} 份记录</small>`:''}
      <div id="klIssue" role="alert"></div><div class="kl-row"><button class="kl-go">保存</button>${btn('cancel','取消')}</div>`;
    $('Edit').onsubmit=e=>{
      e.preventDefault();
      const {title,parent,summary,level}=Object.fromEntries(new FormData(e.target));
      task(async()=>{
        if(isFolder){
          const p=await api('folder',{id:data.id,parent,title,goal:summary});folder=p.id;
        }else if(isMove){
          for(const id of checked)await api('save',{record:{id,project:parent}});
          folder=parent;
        }else{
          const h=await api('save',{record:{kind:type,title,summary,project:parent,refs:data.refs||[],status:level||'',source:data.source||catalog.kinds[type]}});
          selected=h.id;folder=parent;
        }
        $('Editor').close();checked.clear();clear();await sync();await show('Archive',selected);
      });
    };
    $('Editor').showModal();
  }


  async function answer(digest=false){
    const query=digest?'':$('Question').value.trim();
    if(!query&&!digest)throw Error('请写下研究问题。');
    $('QuestionForm').inert=true;
    $('Answer').textContent='正在核对实验记录和原始资料…';
    try{
      reply=await api(digest?'digest':'ask',{query,folder_ids:scope(),project:folder,...period(),
        ids:$('Restrict').checked?[...checked]:[],model:$('Model').checked,semantic:$('Semantic').checked});
      reply.title=digest?(project().title||'研究')+' 阶段小结':query;
      $('Answer').innerHTML=`<h3>${esc(reply.title)}</h3><div class="kl-text">${esc(reply.text)}</div>
        <div class="kl-chips">${chips(reply.nodes)}</div><h4>查阅证据</h4>
        <div class="kl-chips">${reply.refs.map((h,i)=>btn('ref',`[${i+1}] ${h.title}  ${h.locator||''}`,i)).join('')||'可从相关知识节点开始测量。'}</div>
        <div class="kl-row">${btn('plan','生成研究方案','','kl-go')}${btn('write','存为日志')}${btn('resolve','形成结论')}${reply.refs.length?btn('evidence','对照证据'):''}</div>`;
      await sync();
    }catch(e){$('Answer').textContent=e.message;throw e}
    finally{$('QuestionForm').inert=false}
  }
  async function show(name,arg){
    page=name;
    for(const key in tabs)$(key).hidden=name!==key;
    root.querySelectorAll('.kl-tabs button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.key===name)));
    if(name==='Archive')await search(arg||selected);
    if(name==='Graph')await graph.open(arg||null);
    if(name==='Lab')await studies.open(arg||{});
    if(name==='Compare')await evidence.open(arg||[...checked]);
    if(name==='Ask'){
      selection();
      if(arg!==undefined)$('Question').value=arg;
      $('Question').focus({preventScroll:true});
    }
  }
  async function openRecord(id){
    clear();
    if(!scope().includes(find(id)?.project))folder=find(id)?.project||'';
    await show('Archive',id);
  }
  async function upload(files,op){
    for(const file of files){
      const data=new FormData();
      data.set('file',file);data.set('project',folder);data.set('ocr',$('Ocr').checked?'1':'0');
      status('正在导入 '+file.name);
      const result=await api(op,data);
      selected=result.id;folder=result.project||'';
    }
    clear();checked.clear();await sync();await show('Archive',selected);
  }
  async function operate(action,key,b){
    switch(action){
      case 'tab':return show(key);
      case 'reset':clear();checked.clear();break;
      case 'material':return $('Source').click();
      case 'import':return $('Bundle').click();
      case 'backup':return exportBundle([],{},'zip',true);
      case 'rebuild':await sync(true);break;
      case 'export':return exportBundle([...checked]);
      case 'cancel':return $('Editor').close();
      case 'editFolder':return edit('folder',project());
      case 'folder':case 'move':return edit(action);
      case 'journal':return edit(action,{refs:[...checked]});
      case 'conclusion':return edit(action,{refs:checked.size?[...checked]:selected?[selected]:[]});
      case 'all':if(checked.size)checked.clear();else rows.forEach(r=>checked.add(r.id));renderList();return;
      case 'kind':case 'tag':case 'star':
        filter=action==='star'?{star:!filter.star}:key?{[action]:key}:{};break;
      case 'more':limit+=30;return renderList();
      case 'node':return show('Graph',key);
      case 'topic':return show('Lab',{topic:key});
      case 'open':return openRecord(key);
      case 'read':return showRecord(rows[+key],true);
      case 'compare':return show('Compare',checked.size?[...checked]:selected?[selected]:[]);
      case 'single':return show('Compare',[selected]);
      case 'version':return diff(key);
      case 'resume':return resume();
      case 'similar':clear();filter.similar=selected;break;
      case 'bookmark':await save({id:selected,star:!record.star});break;
      case 'save':
        await save({id:selected,project:$('Project').value,note:$('Note').value,
          status:$('Level')?.value,tags:$('Tags').value.split(/[,，\n]/)});
        break;
      case 'delete':
        if(!confirm('移除「'+record.title+'」及对应资料？'))return;
        await api('remove',{id:selected});await sync();break;
      case 'original':{
        const blob=await api('original',{id:selected});
        if(blob.type==='application/pdf'){
          const url=URL.createObjectURL(blob);
          window.open(url+'#page='+(position+1),'_blank','noopener');
          setTimeout(()=>URL.revokeObjectURL(url),120000);
        }else download(record.details.filename,blob);
        return;
      }
      case 'mark':{
        record.details.locations[position].note=$('Mark').value;
        await save({id:selected,details:record.details});
        status('批注已存入 '+record.details.locations[position].label);return;
      }
      case 'quote':{
        const p=record.details.locations[position],sel=window.getSelection();
        const text=$('Passage').contains(sel.anchorNode)&&sel.toString()?sel.toString():p.text;
        return edit('journal',{title:record.title+'  '+p.label,summary:text+'\n'+$('Mark').value,refs:[selected],source:p.label});
      }
      case 'askOne':checked.clear();checked.add(selected);$('Restrict').checked=true;return show('Ask','分析这份记录，并建议下一次实验');
      case 'ask':$('Restrict').checked=!!checked.size;return show('Ask',$('Query').value);
      case 'example':$('Question').value=b.textContent;return answer();
      case 'digest':await show('Ask');return answer(true);
      case 'ref':{
        const h=reply.refs[+key];await openRecord(h.id);return showRecord(h,true);
      }
      case 'plan':return show('Lab',{topic:reply.topic,question:reply.title});
      case 'write':case 'resolve':return edit(action==='write'?'journal':'conclusion',
        {title:reply.title,summary:reply.text,refs:reply.refs.map(h=>h.id),source:'研究助手'});
      case 'evidence':return show('Compare',reply.refs.map(h=>h.id));
    }
    await show('Archive');
  }
  root.addEventListener('click',e=>{
    const b=e.target.closest('[data-kl]');if(b)task(()=>operate(b.dataset.kl,b.dataset.key,b));
  });
  $('Folder').onchange=e=>task(async()=>{
    folder=e.target.value;checked.clear();clear();menu();$('Answer').replaceChildren();
    if(page==='Archive'||page==='Compare')await show(page);
  });
  $('Rows').onchange=e=>{const id=e.target.dataset.pick;if(id){e.target.checked?checked.add(id):checked.delete(id);selection()}};
  $('Find').onsubmit=e=>{e.preventDefault();task(()=>search())};
  $('QuestionForm').onsubmit=e=>{e.preventDefault();task(()=>answer())};
  for(const key of ['Source','Bundle'])$(key).onchange=e=>{
    const files=[...e.target.files];e.target.value='';
    if(files.length)task(()=>upload(files,key==='Source'?'material':'import'));
  };
  async function init(){
    if(!catalog){
      catalog=await api('catalog');
      $('SemanticLabel').hidden=!catalog.semantic;
      const ctx={...catalog,session:lab.session,api,esc,error,save,download,openRecord,project,list:()=>items,export:exportBundle,
        current:lab.documentValue,related:id=>api('search',{node:id}).then(r=>r.items),
        ask:q=>show('Ask',q),compare:ids=>show('Compare',ids),
        restore:doc=>{navigate('communications');return lab.restoreDocument(doc,true)},
        addBlock:kind=>{navigate('communications');core.add(kind)},
        preset:key=>{
          navigate('communications');
          const sel=core.byId('cmPreset');sel.value=key;sel.dispatchEvent(new Event('change'));
        }};
      graph=window.KnowledgeAtlas.mount($('Graph'),ctx);
      studies=window.KnowledgeStudies.mount($('Lab'),ctx);
      evidence=window.KnowledgeEvidence.mount($('Compare'),ctx);
    }
    if(session!==lab.session()){
      folder=selected='';session=lab.session();checked.clear();clear();
      reply=record=null;$('Answer').replaceChildren();$('Question').value='';
      $('Leaf').replaceChildren();$('Rows').replaceChildren();
    }
    await sync();
  }
  function enter(fn){
    if(root.hidden)navigate('knowledge');
    if(!pending)pending=init().finally(()=>{pending=null});
    return task(async()=>{await pending;await fn()});
  }
  window.ditingLibrary={
    api,
    study:topic=>enter(()=>show('Lab',{topic})),
    graph:id=>enter(()=>show('Graph',id)),
    returnPoint:(state,recordId,index)=>enter(async()=>{
      await show('Lab',{state,recordId});
      core.byId('ksPoint').value=String(index);core.byId('ksPoint').onchange();
      core.byId('ksDetail').open=true;
    }),
    block:kind=>enter(()=>show('Graph',catalog.atlas.nodes.find(n=>n.blocks.includes(kind))?.id)),
    open:id=>enter(()=>openRecord(id)),ask:q=>enter(()=>show('Ask',q)),
    collect:r=>enter(async()=>openRecord((await save(r)).id))
  };
  new MutationObserver(()=>{if(!root.hidden&&!pending)enter(()=>show(page))}).observe(root,{attributes:true,attributeFilter:['hidden']});
  if(!root.hidden)enter(()=>show(page));
};
