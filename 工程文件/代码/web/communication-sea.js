/* The sea is scenery. The visible shapes belong to the editable Scratch blocks. */
window.createCommunicationSea=function(core,ctx){
  'use strict';
  const {root,byId,get}=core,find=s=>root.querySelector(s);
  const lab=find('.cm-lab'), palette=find('.cm-palette'), categories=byId('cmCategories');
  const small=matchMedia('(max-width:1000px)');
  function action(id,title,click){
    const b=document.createElement('button');
    b.type='button';b.id=id;b.textContent=title;b.onclick=click;
    return b;
  }
  function reveal(yes){
    lab.classList.toggle('cm-seeking',yes);
    search.setAttribute('aria-expanded',String(yes));
    if(yes&&small.matches)ctx.layout.mobilePane('palette');
  }
  const search=action('cmSeek','⌕ 找积木',()=>{reveal(true);byId('cmSearch').focus()});
  const tray=document.createElement('div');tray.className='cm-sea-tray';
  for(const e of [...palette.children])if(e!==categories&&!e.matches('header'))tray.append(e);
  palette.append(search,tray);
  tray.prepend(action('cmFold','收起 ↑',()=>{reveal(false);ctx.layout.mobilePane('chain')}));
  categories.addEventListener('click',e=>{if(e.target.closest('[data-cm-filter]'))reveal(true)});
  root.addEventListener('cm-block-added',()=>reveal(false));
  const run=async()=>{
    if(!byId('cmForm').reportValidity())return;
    try{const result=await ctx.runDocument();core.status('Run 完成  '+result.result.summary);ctx.layout.showProbe();}
    catch(e){core.status(e.message,true);}
  };
  const heading=find('.cm-editor > header');
  const tools=document.createElement('div');tools.className='cm-context-tools';
  tools.append(action('cmEditSelection','参数',()=>ctx.layout.edit()),
    action('cmAskBlock','解释',()=>ctx.copilot.quick('explain')),
    action('cmTuneBlock','调参',()=>ctx.copilot.quick('tune')),
    action('cmBitPath','追踪',()=>window.openCommunicationTrace()),
    action('cmCheckLink','诊断',()=>ctx.copilot.quick('diagnose')));
  heading.append(tools);
  const help=document.createElement('dialog');help.className='cm-keymap';
  help.setAttribute('aria-label','画布快捷键');root.append(help);
  help.innerHTML='<h3>画布快捷键</h3>';
  const keys=[
    ['Ctrl + Enter','构建并运行',run],['Ctrl + B','构建','cmBuild'],['Ctrl + S','保存','cmProjectSave'],
    ['Ctrl + Z','撤销','cmUndo'],['Ctrl + Shift + Z','重做','cmRedo'],
    ['Ctrl + K','找积木','cmSeek'],['Alt + I','虚拟仪器','cmInstruments'],['Alt + A','实验助手','cmAssistant']
  ];
  for(const [key,label,id] of keys){
    const p=document.createElement('p');p.innerHTML=label+'<kbd>'+key+'</kbd>';help.append(p);
    if(typeof id==='string')byId(id).title=label+'  '+key;
  }
  help.append(action('cmKeysClose','关闭',()=>help.close()));
  find('.ca-launch').prepend(action('cmManualOpen','📖 实验手册',()=>window.openCommunicationManual('overview')));
  find('.ca-launch').append(action('cmKeys','⌨ 快捷键',()=>help.showModal()));
  document.addEventListener('keydown',e=>{
    if(root.hidden||e.isComposing||e.defaultPrevented||document.querySelector('dialog[open]'))return;
    if(e.key==='Escape'&&lab.classList.contains('cm-seeking')){reveal(false);ctx.layout.mobilePane('chain');return;}
    if(e.target.matches('input,textarea,select')||e.target.isContentEditable||e.repeat)return;
    const key=(e.ctrlKey||e.metaKey?'Ctrl + ':'')+(e.altKey?'Alt + ':'')+(e.shiftKey?'Shift + ':'')+
      (e.key.length===1?e.key.toUpperCase():e.key);
    const command=keys.find(k=>k[0]===key)?.[2];
    if(!command)return;
    e.preventDefault();
    if(!get().busy)typeof command==='string'?byId(command).click():command();
  });
  const ports=action('cmPortToggle','端口',()=>{
    ports.setAttribute('aria-pressed',String(lab.classList.toggle('cm-show-ports')));
  });
  ports.setAttribute('aria-pressed','false');ports.title='显示端口类型、样本数与采样率';
  find('.cm-canvas-tools').append(ports);
  const sizes=new ResizeObserver(entries=>{
    for(const {target:b} of entries){
      const w=b.offsetWidth,h=b.offsetHeight;
      if(!w||!h)continue;
      const cap=b.classList.contains('cm-start'),svg=b.querySelector('.cm-cut');
      svg.setAttribute('viewBox','0 0 '+w+' '+(h+12));
      const top=cap?'M0 21 Q28 -9 74 9 H'+(w-7)+' Q'+w+' 9 '+w+' 16':
        'M0 7 Q0 0 7 0 H19 C24 0 24 7 29 7 H45 C50 7 50 0 55 0 H'+(w-7)+' Q'+w+' 0 '+w+' 7';
      const end=' V'+(h-7)+' Q'+w+' '+h+' '+(w-7)+' '+h+
        (b.classList.contains('cm-sink')?'':' H55 c-5 0 -5 7 -10 7 H29 c-5 0 -5 -7 -10 -7')+' H7 Q0 '+h+' 0 '+(h-7)+' Z';
      for(const path of svg.children)path.setAttribute('d',path===svg.lastElementChild?top:top+end);
    }
  });
  function draw(){
    sizes.disconnect();
    const empty=find('#cmProgram .cm-empty');
    if(empty&&!byId('cmTryLink')){
      empty.innerHTML='<strong>从一段信号开始</strong><p>在积木工坊选一种信源，或运行一条完整链路。</p>';
      empty.append(action('cmTryLink','⚑ 试跑 Hamming 编码与 QPSK',()=>ctx.copilot.quick('example')));
    }
    const blocks=byId('cmProgram').querySelectorAll('.cm-start,.cm-block');
    blocks.forEach((b,i)=>{
      if(b.classList.contains('cm-start')){
        b.replaceChildren(action('cmFlag','当 🚩 被点击',run));
        byId('cmFlag').title='构建并运行  Ctrl + Enter';
      }
      b.style.zIndex=String(blocks.length-i);
      if(!b.querySelector('.cm-cut'))b.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" class="cm-cut" preserveAspectRatio="none"><path transform="translate(0,2.5)"/><path/><path transform="translate(0,1.5)"/></svg>');
      sizes.observe(b);
    });
  }
  root.addEventListener('cm-state',()=>{
    for(const b of [...tools.children,byId('cmFlag'),byId('cmTryLink')])if(b)b.disabled=get().busy;
  });
  root.addEventListener('cm-scratch-render',draw);
  draw();
};
