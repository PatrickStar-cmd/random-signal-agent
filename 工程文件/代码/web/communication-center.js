window.createExperimentCenter=function(core,lab,ctx){
  'use strict';
  const {byId,get}=core,{api,option,button,esc,task,nav}=ctx,$=id=>byId('cp'+id);
  const panel=byId('capstonePanel'),ref=r=>r.type+'/'+r.key;
  const types={mission:'综合设计',course:'课程实验',lesson:'自主接收实验',training:'故障实训',study:'研究专题',preset:'积木示例',board:'板端实验'};
  const sites=['海岸观测站','浅海珊瑚区','开阔海域','深海观测区','深海探测站','科考基地','研究档案馆'];
  const key=()=>`diting-center-${lab.session()}`;
  let prefs,projects=[],limit=16,which='',target='',session;
  const save=()=>localStorage.setItem(key(),JSON.stringify(prefs));

  const stations=[[115,150],[400,225],[203,310],[432,394],[168,475],[386,562],[159,650]];
  const route=ctx.stages.map((name,i)=>{
    const [x,y]=stations[i];
    return `<button type="button" data-cp="station" data-id="${i+1}" style="--x:${x/6}%;--y:${y/7.6}%"><em>0${i+1}</em><span><b>${sites[i]}</b><small>${name}</small></span></button>`;
  }).join('');
  const options=(items,selected)=>Object.entries(items).map(([k,v])=>option(k,v,selected)).join('');
  const path='M115 150C115 237 400 130 400 225S192 227 203 310S443 310 432 394S159 371 168 475S395 469 386 562S155 543 159 650';
  const spark={
    modulation:'M0 14Q4 1 8 14T16 14T24 14T32 14T40 14T48 14T56 14T64 14T72 14',
    sync:'M0 18L9 20L15 17L23 21L27 16L31 19L36 2L41 18L47 15L51 22L60 18L66 20L72 18',
    equalizer:'M0 16C12-21 32 51 49 14S69 22 72 14M0 17C18 41 30-15 49 14S64 0 72 14',
    coding:'M0 21H8V6H24V21H40V6H48V21H56V6H72',
    ofdm:'M0 23H6V15H8V23H16V8H18V23H26V4H28V23H36V8H38V23H46V6H48V23H56V10H58V23H66V16H68V23H72',
    system:'M1 4C16 4 25 5 33 14S53 23 71 23M1 22L16 20L28 17L40 9L53 6L71 5'
  };
  const trace=k=>`<svg viewBox="0 0 72 28" aria-hidden="true"><path d="${spark[k]}" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>`;
  panel.innerHTML=`<input type="file" hidden id="cpImport" accept=".zip"><div id="cpNotice" role="status"></div>
    <div class="cp-folio">
      <section id="cpSea">
        <div class="cp-chart"><strong>谛听海域图</strong>${button('map','阶段列表')}</div>
        <nav id="cpRoute" aria-label="七个学习阶段">
          <svg viewBox="0 0 600 760" preserveAspectRatio="none" aria-hidden="true"><path d="${path}" fill="none" stroke="#fff8d8" stroke-width="4.5"/><path d="${path}" fill="none" stroke="#c4492c" stroke-width="2.3" stroke-dasharray="6 5"/></svg>
          ${route}
        </nav>
        <div class="cp-legend"><span id="cpVoyage"></span>${button('filter','全海域')}</div>
      </section>
      <div class="cp-spine" aria-hidden="true"></div>
      <section class="cp-leaf">
        <div class="cp-title"><h2>实验中心</h2><div>${button('receive','接收任务')}${button('teacher','课堂管理')}${button('new','＋ 新建实验','','cp-go')}</div></div>
        <nav class="cp-leaves" aria-label="实验手册">${button('leaf','实验目录','Index')}${button('leaf','我的项目','Archive')}${button('leaf','联合仪器','Instruments')}
          <select id="cpMode" aria-label="实验指导模式">${options(ctx.modes,'guided')}</select></nav>
        <div id="cpIndex" class="cp-page">
          <div class="cp-find"><label><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/></svg><input id="cpSearch" type="search" placeholder="实验、算法、积木或知识点" aria-label="检索实验"><kbd>Ctrl K</kbd></label>
            <select id="cpType" aria-label="选择实验类型"><option value="">全部类型</option>${options(types)}</select></div>
          <nav class="cp-filters">${button('filter','全部')}${button('filter','综合设计','mission')}${button('filter','收藏','fav')}${button('filter','最近打开','recent')}<span id="cpResult"></span></nav>
          <div id="cpList"></div>
        </div>
        <div id="cpArchive" class="cp-page" hidden><div class="cp-top"><h3>航海日志</h3>${button('import','导入项目 ZIP')}</div><div id="cpRecent"></div></div>
        <div id="cpInstruments" class="cp-page" hidden><div class="cp-instruments">${Object.entries(ctx.rigs).map(([k,v])=>`<button type="button" data-cp="rig" data-id="${k}">${trace(k)}<span><b>${v}</b><small>${({modulation:'波形、星座、眼图与误码',sync:'相关峰、定时与相位',equalizer:'训练序列、抽头与残差',coding:'比特、软信息与校验',ofdm:'信道估计、子载波与 EVM',system:'误码、吞吐率与时延'})[k]}</small></span><em>↗</em></button>`).join('')}</div></div>
        <div class="cp-foot">${button('import','导入项目')}${button('kb','研究档案')}${button('canvas','自由拼接 ↗')}<span id="cpHelp"></span></div>
      </section>
    </div>
    <dialog id="cpNew" class="cp-dialog" aria-label="自定义实验"><header><h3>新建实验</h3>${button('close','关闭')}</header>
      <form id="cpForm"><label>起点<select id="cpSource"><option value="current">当前画布</option><option value="blank">空白画布</option>
        <optgroup label="综合设计">${ctx.missions.map(m=>option('mission/'+m.id,m.title)).join('')}</optgroup>
        <optgroup label="研究专题">${ctx.resources.filter(r=>r.type==='study').map(r=>option('topic/'+r.key,r.key+'  '+r.title+({'01':'  高斯信源','02':'  白噪声对照','11':'  QPSK 发射链路'}[r.key]||''))).join('')}</optgroup>
        <optgroup id="cpStudies" label="已保存的研究工程" hidden></optgroup></select></label>
      <label>实验名称<input id="cpTitle" required maxlength="100"></label><label>实验目标<textarea id="cpGoal" required maxlength="1000" rows="3"></textarea></label>
      <label>验收指标</label><div class="cp-row"><select id="cpMetric" aria-label="指标">${options({'':'跟随积木断言',ber:'BER',bit_errors:'错误位数',fer:'FER',throughput:'吞吐率',evm_percent:'EVM (%)',rmse:'RMSE'})}</select>
      <select id="cpOp" aria-label="比较方式">${options({'<=':'≤','>=':'≥'})}</select><input type="number" step="any" aria-label="目标值" required id="cpValue" value="0.01"></div>
      <p data-cp-error role="alert"></p><button class="cp-go">创建并进入画布</button></form></dialog>`;
  const reset=()=>{prefs.stage=0;which='';$('Type').value=$('Search').value=target='';limit=16};
  function draw(){
    const {stage,list,fav,recent}=prefs;
    const terms=$('Search').value.toLowerCase().trim().split(/\s+/);
    const rows=ctx.resources.filter(r=>(!target||target===ref(r))&&(!stage||stage===r.stage)&&
      (!$('Type').value||r.type===$('Type').value)&&(!which||(which==='mission'?r.type===which:prefs[which].includes(ref(r))))&&
      terms.every(t=>(r.search+' '+types[r.type]+' '+ctx.stages[r.stage-1]).toLowerCase().includes(t)));
    if(which==='recent')rows.sort((a,b)=>recent.indexOf(ref(a))-recent.indexOf(ref(b)));
    $('Sea').classList.toggle('cp-flat',list);
    $('Sea').querySelector('[data-cp=map]').textContent=list?'查看海图':'阶段列表';
    $('Route').querySelectorAll('button').forEach((b,i)=>b.setAttribute('aria-pressed',stage===i+1));
    panel.querySelectorAll('[data-cp=filter]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.id===which&&!stage&&!target));
    $('Voyage').textContent=stage?ctx.stages[stage-1]:'七个学习阶段';
    $('Result').textContent=(stage?sites[stage-1]+'  ':'')+rows.length+' 项';
    $('List').innerHTML=rows.slice(0,limit).map((r,i)=>{
      const k=ref(r),star=fav.includes(k),m=r.type==='mission'?ctx.missions.find(m=>m.id===r.key):null;

      return `<article><button type="button" data-cp="open" data-id="${esc(k)}"><em>${m?m.id:String(i+1).padStart(2,'0')}</em>
        <span><b>${esc(r.title)}</b><small>${esc(r.summary)}</small></span>
        <span class="cp-meta">${m?trace(m.rig)+m.hours+' 学时':types[r.type]}</span></button>
        <button type="button" data-cp="star" data-id="${esc(k)}" aria-label="${star?'取消收藏':'收藏'} ${esc(r.title)}" aria-pressed="${star}">${star?'★':'☆'}</button></article>`;
    }).join('')+(rows.length>limit?button('more','再看 16 项'):rows.length?'':'<p>试试调整关键词或阶段</p>'+button('filter','显示全部'));
    $('Help').textContent={guided:'观察、原理、操作与讲解',independent:'观察、原理与操作提示',design:'观察与原理提示',exam:'独立完成设计与答辩'}[$('Mode').value];
  }
  function leaf(name){
    for(const b of panel.querySelectorAll('[data-cp=leaf]')){
      const key=b.dataset.id;b.setAttribute('aria-pressed',key===name);
      $(key).hidden=key!==name;
    }
  }
  async function show(){
    if(session!==lab.session()){
      session=lab.session();
      prefs={stage:0,list:false,recent:[],fav:[],mode:'guided',...JSON.parse(localStorage.getItem(key())||'{}')};
      $('Mode').value=prefs.mode;
    }
    leaf('Index');draw();
    projects=(await api('list')).items;
    panel.querySelector('[data-id=Archive]').textContent='我的项目'+(projects.length?'  '+projects.length:'');
    $('Recent').innerHTML=projects.map(p=>`<button type="button" data-cp="resume" data-id="${esc(p.id)}"><b>${esc(p.title)}</b>
      <span>${ctx.steps[p.step]}　${p.count} 份证据</span><progress max="5" value="${p.completed.length}"></progress><small>${esc(ctx.modes[p.mode])}　${new Date(p.updated).toLocaleString()}</small></button>`).join('')||'<p>选择综合设计或新建实验后，可以在这里继续上次的项目。</p>';
  }
  async function launch(r){
    const k=ref(r);
    prefs.recent=[k,...prefs.recent.filter(v=>v!==k)].slice(0,30);save();
    if(r.type==='mission')return ctx.start({mission:r.key,mode:prefs.mode});
    if(r.type==='study')return window.ditingLibrary.study(r.key);
    if(r.type==='training'){nav('communications');return window.CommunicationTraining.pick(r.key)}
    await ctx.suspend();nav('communications');
    if(r.type==='lesson')return window.ditingLesson(+r.key);
    if(r.type==='course'){
      const {document}=await lab.request('delivery-course',{id:r.key});
      await ctx.restore(document);
      byId('cmDeliveryCourse').value=r.key;byId('cmPreset').value=byId('cmScenario').value='';
      lab.layout.showAnalysis('learning');byId('cmDelivery412').scrollIntoView({block:'center'});return;
    }
    await ctx.restore({document_schema:2,name:r.title,program:get().catalog.presets[r.key].program});
    byId('cmDeliveryCourse').value='';
    byId('cmPreset').value=byId('cmScenario').value=r.key;
    if(r.type==='board')byId('cmBoardPreset').value=r.key;
    lab.layout.mobilePane('chain');
    core.root.dispatchEvent(new CustomEvent('cm-preset-loaded',{detail:r.key}));
    if(r.type==='board'&&byId('cmBoardPanel').hidden)byId('cmBoardOpen').click();
  }
  async function custom(){
    $('Form').reset();$('New').showModal();
    const {items}=await window.ditingLibrary.api('sync');
    const saved=items.filter(i=>i.kind==='research'&&i.kinds?.length);
    $('Studies').replaceChildren(...saved.map(i=>new Option(i.title,'study/'+i.id)));
    $('Studies').hidden=!saved.length;
  }
  async function fromTopic(topic){
    const plan=await window.ditingLibrary.api('studies',{action:'plan',topic});
    if(plan.document)return plan.document;
    // Signal-only studies start from the white-noise control or the QPSK transmitter.
    const {catalog}=get(),{seed,level}=plan.queue[0],digital=topic==='11';
    const kinds=digital?['random_bits','mod_qpsk','awgn','demod_qpsk','sink']:
      ['gaussian','pcm_encode','mod_bpsk','ideal','demod_bpsk','pcm_decode','sink'];
    const params=digital?[{count:2048},{},{esn0_db:level}]:[{std:1},{bits:8,full_scale:4},{},{},{},{bits:8,full_scale:4}];
    const blocks=kinds.map((kind,i)=>({id:'block-'+i,kind,params:params[i]||{}}));
    return {document_schema:2,name:plan.title,program:{schema:catalog.schema,...catalog.defaults,seed,
      sample_count:digital?catalog.defaults.sample_count:level,blocks}};
  }
  $('Form').onsubmit=e=>{
    e.preventDefault();
    task(async()=>{
      const [k,v]=$('Source').value.split('/'),{catalog}=get();
      const title=$('Title').value.trim(),goal=$('Goal').value.trim();
      if(!title||!goal)throw Error('请填写实验名称和目标。');
      let doc;
      if(k==='current')doc=ctx.current();
      if(k==='blank')doc={document_schema:2,program:{schema:catalog.schema,...catalog.defaults,blocks:[{id:'sink',kind:'sink',params:{}}]}};
      if(k==='topic')doc=await fromTopic(v);
      if(k==='study')doc=(await window.ditingLibrary.api('get',{id:v})).document;
      if(k==='mission')doc=(await api('mission',{action:'start',mission:v})).document;
      if(!doc?.program)throw Error('请选择含有积木工程的研究专题。');
      await ctx.start({title,goal,mode:prefs.mode,document:doc,
        rule:{metric:$('Metric').value,op:$('Op').value,value:+$('Value').value}});
      $('New').close();
    });
  };
  $('Import').onchange=e=>task(async()=>{
    if(!e.target.files.length)return;
    const data=new FormData();data.set('file',e.target.files[0]);e.target.value='';
    await ctx.resume((await api('import',data)).id);
  });
  $('Search').oninput=$('Type').onchange=()=>{target='';limit=16;draw();$('List').scrollTop=0};
  $('Mode').onchange=()=>{prefs.mode=$('Mode').value;save();draw()};
  panel.addEventListener('click',e=>task(async()=>{
    const b=e.target.closest('[data-cp]');if(!b)return;
    const k=b.dataset.id;
    $('Notice').textContent='';
    switch(b.dataset.cp){
      case 'leaf':return leaf(k);
      case 'map':prefs.list=!prefs.list;break;
      case 'station':{leaf('Index');const stage=prefs.stage;reset();prefs.stage=stage===+k?0:+k;
        if(innerWidth<=920)$('Index').scrollIntoView({block:'start'});break}
      case 'star':prefs.fav=prefs.fav.includes(k)?prefs.fav.filter(i=>i!==k):[...prefs.fav,k];break;
      case 'filter':leaf('Index');reset();which=k;break;
      case 'more':limit+=16;break;
      case 'import':return $('Import').click();
      case 'new':return custom();
      case 'close':return $('New').close();
      case 'open':return launch(ctx.resources.find(r=>ref(r)===k));
      case 'resume':return ctx.resume(k);
      case 'teacher':return ctx.teacher().open();
      case 'receive':return ctx.teacher().importTask();
      case 'rig':return ctx.rigLab().open(k,{example:true});
      case 'kb':return nav('knowledge');
      case 'canvas':await ctx.suspend();return nav('communications');
    }
    save();draw();if(b.dataset.cp!=='more'&&b.dataset.cp!=='star')$('List').scrollTop=0;
  }));
  return {show,search(){leaf('Index');$('Search').focus()},focus(k){reset();target=k;save();nav('center');draw()}};
};
