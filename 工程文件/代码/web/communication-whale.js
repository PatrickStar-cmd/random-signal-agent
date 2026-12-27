/* The whale follows the Scratch selection. The porthole uses the run's sample preview. */
window.createCommunicationWhale=function(core,ctx){
  'use strict';
  const {root,byId,get}=core, host=byId('cmScopeHost'), editor=root.querySelector('.cm-editor');
  const screws=Array.from({length:8},(_,i)=>'<i style="top:'+(50-45.8*Math.cos(i*Math.PI/4))+'%;left:'+(50+45.8*Math.sin(i*Math.PI/4))+'%"></i>').join('');
  host.innerHTML='<div id="cmWhaleScope">'+
    '<button type="button" class="cw-dial" aria-label="在虚拟仪器中查看此处的信号"><span class="cw-glass">'+
    '<canvas></canvas><span class="cw-title"></span><span class="cw-meter"></span></span>'+screws+'</button>'+
    '<div class="cw-switch"><output aria-live="polite"><strong></strong><span></span></output>'+
    '<button type="button" data-cw-view="0"></button><button type="button" data-cw-view="1"></button></div>'+
    '<button type="button" class="cw-open">接入虚拟仪器 ↗</button></div>';
  const probe=document.createElement('button');
  probe.type='button';probe.id='cmWhaleProbe';probe.hidden=true;
  probe.innerHTML='<img draggable="false" alt="" src="ocean-whale.webp"><span>鲸鱼探针</span>';
  editor.append(probe);
  const find=s=>host.querySelector(s), canvas=find('canvas'), switches=[...host.querySelectorAll('[data-cw-view]')];
  const graph=()=>ctx.graphEditor.active(), key=el=>el.dataset.key || el.dataset.cmId;
  const cards=()=>[...root.querySelectorAll(graph()?'#cmGraphStage [data-key]:not([data-lane="analysis"])':'#cmProgram [data-cm-id]')]
    .filter(el=>el.getClientRects().length);
  const view={bits:0,iq:0,real:0};
  let active,drag,skip=false,frame=0;
  const fmt=v=>Number(v.toPrecision(4));
  function draw(a,b,type,mode){
    const size=canvas.clientWidth;
    if(!size)return;
    canvas.width=canvas.height=Math.round(size*Math.min(2,devicePixelRatio));
    const c=canvas.getContext('2d'),scale=canvas.width/240,signal='#6df8d9',ref='#ffd083';
    c.scale(scale,scale);
    function line(x,y,x1,y1){
      c.beginPath();c.moveTo(x,y);c.lineTo(x1,y1);c.stroke();
    }
    const bits=type==='bits',iq=type==='iq' && mode===0;
    if(!bits || !a){
      for(let j=-3;j<=3;j++){
        c.strokeStyle=j?'#b1f2ff21':'#b1f2ff6b';
        line(120+j*42,0,120+j*42,240);line(0,120+j*42,240,120+j*42);
      }
    }
    c.font='13px Consolas, monospace';
    if(!a?.i.length){
      c.fillStyle='#cefaff';c.textAlign='center';c.font='600 16px system-ui';
      c.fillText(get().busy?'采集中…':'Run 后观察信号',120,106);
      return;
    }
    const n=Math.min(a.i.length,b?.i.length ?? Infinity);
    if(bits){
      const count=Math.min(n,mode?32:16),d=184/count;
      if(b)for(let j=0;j<count;j++){
        if(a.i[j]!==b.i[j]){c.fillStyle='#ffb96240';c.fillRect(28+d*j,52,d,134);}
      }
      for(const [row,color,y] of [[a,signal,b?100:138],[b,ref,170]]){
        if(!row)continue;
        c.strokeStyle=color;c.fillStyle=color;c.lineWidth=2;c.beginPath();
        for(let j=0;j<count;j++){
          const x=28+d*j,v=y-row.i[j]*36;
          c.lineTo(x,v);c.lineTo(x+d,v);
          if(d>10)c.fillText(row.i[j],x+2,y+15);
        }
        c.stroke();
      }
      return;
    }
    const peak=Math.max(a.peak,b?.peak||0) || 1;
    if(iq){
      const unit=91/peak;
      c.fillStyle='#ecfcff';c.fillText('I',222,113);c.fillText('Q',127,50);
      c.fillStyle='#6df8d9cc';c.strokeStyle=ref;c.lineWidth=1.8;
      for(let j=0;j<n;j++){
        c.beginPath();c.arc(120+a.i[j]*unit,120-a.q[j]*unit,2.2,0,Math.PI*2);c.fill();
      }
      if(b)for(let j=0;j<n;j++){
        const x=120+b.i[j]*unit,y=120-b.q[j]*unit;
        line(x-5,y,x+5,y);line(x,y-5,x,y+5);
      }
    }else{
      const count=Math.min(n,type==='real' && mode?128:32);
      for(const [values,color] of [[b?.i || (type==='iq'?a.q:null),ref],[a.i,signal]]){
        if(!values)continue;
        c.beginPath();c.strokeStyle=color;c.lineWidth=2;
        for(let j=0;j<count;j++)c.lineTo(24+192*j/Math.max(1,count-1),120-values[j]*65/peak);
        c.stroke();
      }
    }
  }
  let comparison;
  function fullSymbols(a,b){
    const channels=[a,b].map(o=>({source:'job',id:o.job_id,block_id:o.id,branch:o.branch}));
    const key=JSON.stringify(channels);
    if(comparison?.key!==key){
      const pending=comparison={key};
      ctx.request('instruments',{mode:'probe',channels,count:a.count}).then(data=>{
        if(comparison===pending){Object.assign(pending,data);observe();}
      }).catch(error=>{
        if(comparison===pending){pending.error=error.message;observe();}
      });
    }
    return comparison;
  }
  function readout(a,b,type,mode,full,metrics){
    if(!a)return '等待采样';
    if(type==='bits'){
      const ones=a.i.filter(Boolean).length;
      return '1 占比 '+fmt(ones*100/a.i.length)+'%';
    }
    if(type==='iq' && !mode && b && b.kind.startsWith('mod_')){
      if(full?.error)return '请重新运行';
      if(full && !full.channels)return '测量中…';
      let evm=full?.evm;
      if(!full){
        let power=0,error=0;
        for(let j=0;j<Math.min(a.i.length,b.i.length);j++){
          power+=b.i[j]**2+b.q[j]**2;
          error+=(a.i[j]-b.i[j])**2+(a.q[j]-b.q[j])**2;
        }
        if(power)evm=100*Math.sqrt(error/power);
      }
      if(evm!=null){
        const differs=Number.isFinite(metrics?.evm_percent) && Math.abs(metrics.evm_percent-evm)>1e-6;
        const label=!full && a.count>a.i.length?'窗内 ':differs?'本级 ':'';
        return label+'EVM '+fmt(evm)+'%';
      }
    }
    return 'RMS '+fmt(a.rms);
  }
  function observe(){
    if(frame)return;
    frame=requestAnimationFrame(()=>{
      frame=0;
      const list=cards(),selected=graph() && ctx.graphEditor.selectedKey();
      active=list.find(el=>selected?key(el)===selected:key(el).split('/').at(-1)===get().selectedId) || list[0];
      locate();
      let {a,b}=active?ctx.selected(key(active)):{};
      const title=a?.label || active?.querySelector('.cm-block-select strong,[data-node-title]')?.textContent || '鲸鱼探针';
      probe.setAttribute('aria-label','当前观察 '+title+'，拖到积木或点击查看下一级');
      const type=a?.domain==='比特'?'bits':a?.domain?.includes('复')?'iq':'real',mode=view[type];
      find('.cw-title').textContent=title;
      const full=type==='iq' && b?.kind.startsWith('mod_') && a.job_id && b.job_id && a.count>a.i.length ? fullSymbols(a,b) : null;
      if(full?.channels){
        a={...a,...full.channels[0]};
        b={...b,...full.channels[1]};
      }
      const graphResult=ctx.meta().graphResult;
      const result=graphResult && (a?.scope==='merge' || a?.scope==='tail' ? graphResult.merged_result :
        graphResult.branches.find(branch=>branch.id===a?.scope)?.result);
      const metrics=(result || get().result)?.metrics;
      find('.cw-meter').textContent=readout(a,b,type,mode,full,metrics);
      const ber=a && Number.isFinite(metrics?.ber);
      find('output strong').textContent=ber?'信宿误码率 '+fmt(metrics.ber*100)+'%':a?a.domain+'  '+a.count+' 点':'拖动鲸鱼到积木';
      find('output span').textContent=ber && Number.isFinite(metrics.bit_errors)?metrics.bit_errors+' / '+metrics.bit_count+' 位有误':
        a?'观察前 '+a.i.length+' 点':'点击鲸鱼查看下一级';
      switches.forEach((button,k)=>{
        button.hidden=!a;
        button.textContent={bits:['16 位','32 位'],iq:['星座','波形'],real:['32 点','128 点']}[type][k];
        button.setAttribute('aria-pressed',String(k===mode));
        button.onclick=()=>{view[type]=k;observe();};
      });
      const label=full?.error || (a?'A '+a.label+(b?'   B '+b.label:'')+'   预览前 '+a.i.length+' 点':'打开虚拟仪器');
      find('.cw-dial').title=label;
      find('.cw-open').title=label;
      draw(a,b,type,mode);
    });
  }
  find('.cw-dial').onclick=find('.cw-open').onclick=()=>ctx.open(active && ctx.selected(key(active)).a?key(active):undefined);

  function locate(){
    if(drag)return;
    probe.hidden=!active;
    if(!active)return;
    const rect=active.getBoundingClientRect(),area=editor.getBoundingClientRect();
    const y=rect.top+rect.height*.5;
    const clip=active.closest('.cm-code-area')?.getBoundingClientRect() || area;
    probe.hidden=y<Math.max(clip.top,area.top) || y>Math.min(clip.bottom,area.bottom) || !rect.width;
    if(probe.hidden)return;
    const x=Math.min(area.right-probe.offsetWidth*.6-6,rect.right+7);
    const scale=Math.max(.6,Math.min(1,(area.right-x-6)/probe.offsetWidth));
    probe.style.transform='translate('+(x-area.left-editor.clientLeft+editor.scrollLeft)+'px,'+
      (y-area.top-editor.clientTop+editor.scrollTop-probe.offsetHeight*.5*scale)+'px) scale('+scale+')';
  }
  function pick(card){
    if(!card || get().busy)return;
    if(graph())ctx.graphEditor.select(key(card),true);
    else {
      core.selectBlock(key(card));
      card.scrollIntoView({block:'nearest',inline:'nearest'});
    }
    ctx.layout.showProbe();
    observe();
  }
  probe.onpointerdown=e=>{
    if(e.button!==0 || get().busy)return;
    skip=false;drag={id:e.pointerId,x:e.clientX,y:e.clientY};
    probe.setPointerCapture(e.pointerId);
  };
  probe.onpointermove=e=>{
    if(e.pointerId!==drag?.id || (!skip && Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<5))return;
    skip=true;probe.classList.add('cw-drag');
    const area=editor.getBoundingClientRect();
    const x=e.clientX-area.left+editor.scrollLeft-probe.offsetWidth/2,y=e.clientY-area.top+editor.scrollTop-probe.offsetHeight/2;
    probe.style.transform='translate('+x+'px,'+y+'px)';
    const target=cards().find(el=>{
      const r=el.getBoundingClientRect();
      return e.clientY>=r.top && e.clientY<=r.bottom && e.clientX>=r.left && e.clientX<=r.right+probe.offsetWidth;
    });
    if(target!==drag.target){
      drag.target?.classList.remove('cw-target');drag.target=target;
      target?.classList.add('cw-target');
    }
  };
  probe.onpointerup=probe.onpointercancel=probe.onlostpointercapture=e=>{
    if(e.pointerId!==drag?.id)return;
    const {target}=drag;
    drag=null;probe.classList.remove('cw-drag');target?.classList.remove('cw-target');
    if(e.type==='pointerup' && skip)pick(target);
    locate();
  };
  probe.onclick=e=>{
    if(!skip || e.detail===0){
      const list=cards();
      pick(list[(list.indexOf(active)+1)%list.length]);
    }
    skip=false;
  };
  const resize=new ResizeObserver(observe);
  for(const el of [editor,host,byId('cmProgram'),byId('cmGraphStage')])resize.observe(el);
  editor.addEventListener('scroll',locate,true);
  for(const event of ['cm-state','cm-select','cm-scratch-render'])root.addEventListener(event,observe);
  observe();
  return {observe};
};
