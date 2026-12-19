/* Layout, per-endpoint readiness and source navigation for the board workspace. */
window.createCommunicationBoardWorkspace = function(core, board) {
  'use strict';
  const {field, hardware, device, choice, pins, switchPane, selectSource, openFile, project} = board;
  const {root, get, esc} = core;
  const panel = field('Panel'), handle = field('Resize');
  const compact = () => matchMedia('(max-width:1000px)').matches;
  const roles = () => hardware.pair() ? ['tx','rx'] : [''];
  const title = role => ({tx:'TX',rx:'RX',single:'单板','':'单板'})[role];
  const label = role => hardware.names[choice(role).board];
  let expanded = false, full = false;
  const storage = 'randomsign-board-';
  function width(px) {
    const max = root.querySelector('.cm-lab').clientWidth - (expanded ? 330 : 515);
    const n = Math.max(330,Math.min(max,px));
    root.style.setProperty('--cm-board-width',n+'px');
    handle.setAttribute('aria-valuenow',n);
    return n;
  }
  function layout(wide,fullscreen) {
    expanded=wide;
    full=fullscreen;
    root.classList.toggle('cm-board-wide',wide);
    root.classList.toggle('cm-board-full',full);
    field('Full').textContent=full?'退出全屏':'全屏';
    field('Expand').textContent=wide?'还原工作区':'展开工作区';
    field('Full').setAttribute('aria-pressed',String(full));
    field('Expand').setAttribute('aria-pressed',String(wide));
    const saved=Number(window.localStorage?.getItem(storage+'width-'+Number(wide)));
    if (saved) width(saved); else root.style.removeProperty('--cm-board-width');
  }
  const saveWidth=n=>window.localStorage?.setItem(storage+'width-'+Number(expanded),String(width(n)));
  handle.onpointerdown=e=>{
    handle.setPointerCapture(e.pointerId);
    const right=panel.getBoundingClientRect().right;
    handle.onpointermove=e=>width(Math.round(right-e.clientX));
    handle.onlostpointercapture=()=>{
      handle.onpointermove=null;
      saveWidth(panel.offsetWidth);
    };
  };
  handle.onkeydown=e=>{
    if (['ArrowLeft','ArrowRight'].includes(e.key)) {
      e.preventDefault();
      saveWidth(panel.offsetWidth+(e.key==='ArrowLeft'?24:-24));
    }
  };
  field('Expand').onclick=()=>layout(!expanded,false);
  field('Full').onclick=()=>layout(expanded,!full);
  root.addEventListener('keydown',e=>{
    if (full && e.key==='Escape') {layout(expanded,false);field('Full').focus();}
  });
  function resize(open) {
    if (open && !compact() && window.localStorage?.getItem(storage+'width-0')) layout(false,false);
    if (!open && (expanded || full)) layout(false,false);
  }

  const written = new Map();
  function serial(d) {
    return d?.serial_number ? d.family+'/'+d.serial_number : d?.id;
  }
  function remember(role) {
    const d=device(role);
    if (d?.kind==='bootsel') return;
    if (!d?.serial_number) {
      window.localStorage?.removeItem(storage+role+'-usb');
      return;
    }
    window.localStorage?.setItem(storage+role+'-usb',serial(d));
  }
  function reconnect(role,list) {
    const known=window.localStorage?.getItem(storage+role+'-usb');
    const matches=list.filter(d=>d.serial_number && serial(d)===known);
    return matches.length===1 ? matches[0].id : '';
  }
  const endpoint=role=>role ? project()?.endpoints?.[role] : project();
  function mark(role,verified) {
    const d=device(role);
    if (d) {
      written.set(role,{kind:d.kind,device:serial(d),id:endpoint(role)?.artifact_id,verified});
      if(verified)remember(role);
    }
  }
  function state(role) {
    const id=endpoint(role)?.artifact_id, d=device(role);
    const prev=written.get(role);
    // Pico changes USB identity after UF2 copy. Only a firmware handshake confirms its running port.
    if (id && prev?.id===id && prev.kind==='bootsel' && !prev.verified && d?.kind!=='bootsel')
      return ['written',d?'已写入 待核对':'已写入 待选串口'];
    if (!d) return ['idle','待选端口'];
    if (!id) return ['idle','待生成'];
    if (!prev || prev.device!==serial(d)) return ['ready','待核对'];
    if (prev.id!==id) return ['changed','待更新'];
    return prev.verified ? ['synced','✓ 已同步'] : ['written','已写入'];
  }
  const updates=()=>roles().filter(role=>!['synced','written'].includes(state(role)[0]));
  function endpoints(active,locked,local) {
    const p=project(), pair=hardware.pair(), medium=p?.hardware?.medium;
    const arrow=({wave:'I / Q',wifi:'Wi-Fi',ble:'BLE',module:'透传'})[medium] || 'UART';
    field('Roles').hidden=!active;
    if (!active) return;
    const dup=pair && device('tx') && device('tx').id===device('rx')?.id;
    const cards=roles().map(role=>{
      const [type,info]=dup?['changed','端口冲突']:state(role);
      const d=device(role), id=endpoint(role)?.artifact_id;
      const port=d?.label.match(/COM\d+|\/dev\/[\w.-]+/i)?.[0] || d?.label || '选择设备';
      return '<button type="button" data-end="'+role+'" data-state="'+type+'"><strong>'+title(role)+'  '+esc(label(role))+
        '</strong><b>'+info+'</b><small>'+ (choice(role).language==='cpp'?'C++':'MicroPython')+'  '+esc(port)+
        (id?'  固件 '+esc(id.slice(0,7)):'')+'</small></button>';
    });
    field('Roles').innerHTML=cards.join('<span>'+arrow+'<br>⟶</span>');
    const pending=updates(), names=pending.map(title).join(' 和 ');
    field('AllBuild').hidden=!pair || roles().every(r=>choice(r).language!=='cpp');
    field('AllBuild').disabled=locked || !local || !p;
    field('AllDeploy').hidden=!pair;
    field('AllDeploy').disabled=locked || !local || !p || !!dup || !(pending.length?pending:roles()).every(device);
    field('AllDeploy').textContent=pending.length===2?'构建并写入双端':pending.length?'仅更新 '+names:p?.autonomous?'读取双端记录':'核对双端';
    field('Plan').textContent=dup?'两个角色选择了同一 USB 设备，请分别指定端口。':pair && p ?
      (pending.length===1?'保留 '+title(pending[0]==='tx'?'rx':'tx')+'  仅更新 '+names:
        pending.length===2?'双端一起构建，确认目标后按 RX、TX 顺序写入。':'两端已写入相同版本，可直接核对。'):'';
    field('Reconnect').disabled=locked || !local;
    const next=!p ? ['Code','检查积木','查看工程'] : !local ? ['Observe','电脑参考已就绪','查看数据'] :
      !roles().every(device) || dup ? ['Device','按板型选择 USB 端口','部署与连接'] :
      p.autonomous ? ['Device','独立程序  部署后读取运行记录','打开记录'] :
      pending.length ? ['Device','核对 '+names+' 的固件和端口','核对设备'] :
      p.online ? ['Live','可在线设置运行参数','在线实验'] : ['Observe','运行后查看各节点输出','数据观察'];
    field('NextHint').textContent=next[1];
    field('Follow').textContent=next[2];
    field('Follow').onclick=()=>{
      switchPane(next[0]);
      if(next[0]!=='Device')return;
      field('Body').scrollTop=0;
      const missing=roles().find(role=>!device(role));
      const focus=dup?'rxDevice':missing!==undefined?missing+'Device':pending.length?(pair?'AllDeploy':field('Build').hidden?'Deploy':'Build'):'Records';
      field(focus).focus();
    };
  }
  field('Roles').onclick=e=>{
    const role=e.target.closest('[data-end]')?.dataset.end;
    if(role===undefined) return;
    switchPane('Device');
    field(role+'Device').focus();
  };

  function diagram(p) {
    const pair=!!p.endpoints, kind=p.hardware?.medium || 'uart';
    const tx=pair?'tx':'',rx=pair?'rx':'';
    const wave=kind==='wave', radio=['wifi','ble','module'].includes(kind);
    if (!(pair || wave || p.experiment==='uart')) return '';
    const pwm=choice(tx).board==='esp32s3'?['GPIO4','GPIO5']:['GP14','GP15'];
    const adc=choice(rx).board==='esp32s3'?['GPIO1','GPIO2']:['GP26','GP27'];
    const [t1,r1]=pins(choice(tx).board),[t2,r2]=pins(choice(rx).board);
    const wires=wave?[[pwm[0],'I   RC →',adc[0]],[pwm[1],'Q   RC →',adc[1]],['GND','共地','GND']]:
      radio?[['TX',kind==='wifi'?'Wi-Fi UDP':kind==='ble'?'BLE GATT':'串口透传','RX'],['DATA','→','DATA'],['ACK','←','ACK']]:
      [[t1.split(' ')[0],'TX → RX',r2.split(' ')[0]],...(pair && (p.online || p.batch_config?.arq)?[[r1.split(' ')[0],'RX ← TX',t2.split(' ')[0]]]:[]),['GND','共地','GND']];
    function chip(x,role,tag) {
      return '<g transform="translate('+x+',5)"><rect width="65" height="96" rx="7" fill="#17665e" stroke="#094e50" stroke-width="2"/>'+
        '<rect x="20" y="6" width="25" height="9" rx="2" fill="#bcd0d8"/><rect x="17" y="26" width="31" height="28" rx="4" fill="#253e4a"/>'+
        Array.from({length:7},(_,i)=>'<circle cx="5" cy="'+(13+i*12)+'" r="2.4" fill="#ffd670"/><circle cx="60" cy="'+(13+i*12)+'" r="2.4" fill="#ffd670"/>').join('')+
        '<text x="32" y="45" fill="white">'+tag+'</text><text font-size="10" x="32" y="76" fill="white">'+
        esc(label(role).replace('STM32 Nucleo ','').replace('Arduino Nano ESP32','Nano').replace(' N8',''))+'</text></g>';
    }
    return '<h4>🔌 '+(pair?'双板链路':'单板回环')+'  '+esc(p.hardware?.label || 'UART')+'</h4>'+
      '<svg viewBox="0 0 390 106" role="img" aria-label="'+esc(wires.map(w=>w.join(' ')).join('，'))+'">'+chip(3,tx,'TX')+chip(322,rx,'RX')+
      wires.map(([l,tag,r],i)=>{
        const color=['#087b81','#6253ac','#386087'][i];
        return '<g transform="translate(0,'+(22+i*32)+')" fill="'+color+'"><path d="M68 0H322" stroke="'+color+
          '" stroke-width="2" '+(radio?'stroke-dasharray="4 4"':'')+'/>'+[[99,l,58],[195,tag,83],[291,r,58]].map(([x,str,width])=>
            '<rect x="'+(x-width/2)+'" y="-11" width="'+width+'" height="22" rx="5" fill="white"/><text x="'+x+'" y="4">'+esc(str)+'</text>').join('')+'</g>';
      }).join('')+'</svg>'+(wave?'<p>每路串联 1 kΩ  采样端对地 100 nF</p>':'');
  }
  function resources(p) {
    field('Diagram').innerHTML=p?diagram(p):'';
    const pre=p?.preflight;
    if (!pre) return;
    const rows=Object.entries(pre.endpoints).flatMap(([k,v])=>[
      [title(k)+' 接口',v.pins],
      [title(k)+' 缓冲区与采集量',(v.buffer_bytes/1024).toFixed(1)+' KiB  '+v.trace_count+' / '+v.trace_limit]
    ]);
    if(pre.samples) rows.push(['波形采样',pre.samples+' / '+pre.sample_limit+' 点  '+pre.sample_rate+' Hz']);
    if(pre.payload_bits) rows.push(['传输载荷',pre.payload_bits+' / '+pre.payload_limit+' 位']);
    field('Resources').innerHTML='<dl class="cm-board-metrics">'+rows.map(([name,value])=>'<div><dt>'+name+'</dt><dd>'+esc(value)+'</dd></div>').join('')+'</dl>';
  }

  // Tokenize the original source. Escape both plain text and tokens before inserting spans.
  const cpp=/(\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$))|("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|(#\w+|\b(?:alignas|auto|bool|break|case|char|class|const|constexpr|continue|default|do|double|else|enum|extern|false|float|for|if|inline|int|long|namespace|new|nullptr|private|public|return|short|signed|sizeof|static|struct|switch|template|true|typedef|typename|union|unsigned|using|void|volatile|while|size_t|u?int(?:8|16|32|64)_t)\b)/g;
  const python=/(#[^\n]*)|([rubf]?(?:"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'))|(\b(?:and|as|assert|async|await|break|class|continue|def|del|elif|else|except|False|finally|for|from|global|if|import|in|is|lambda|None|nonlocal|not|or|pass|raise|return|True|try|while|with|yield)\b)/g;
  function syntax(file,source) {
    const pattern=/\.py$/.test(file)?python:/\.(cpp|cc|c|h|hpp|ino)$/.test(file)?cpp:null;
    if(!pattern)return esc(source).split('\n');
    let html='', offset=0;
    for(const match of source.matchAll(pattern)) {
      const token=match[0], kind=match[1]?'comment':match[2]?'string':'keyword';
      html+=esc(source.slice(offset,match.index))+token.split('\n').map(part=>
        '<span class="cm-syntax-'+kind+'">'+esc(part)+'</span>').join('\n');
      offset=match.index+token.length;
    }
    return (html+esc(source.slice(offset))).split('\n');
  }

  let prior, latest, search=[], hit=-1;
  function files(p) {
    if(latest && latest.artifact_id!==p.artifact_id) prior=latest;
    latest=p;
    field('Diff').disabled=!prior;
    field('Diff').setAttribute('aria-pressed','false');
    field('SearchInfo').textContent='';
    field('Search').value='';
    search=[];
    const groups={};
    for (const file of Object.keys(p.files)) {
      const dir=file.includes('/')?file.slice(0,file.lastIndexOf('/')):'工程';
      (groups[dir] ||= []).push(file);
    }
    field('Tree').innerHTML=Object.entries(groups).map(([dir,list])=>'<strong>'+esc(dir)+'</strong>'+list.map(file=>
      '<button type="button" data-file="'+esc(file)+'">'+esc(file.split('/').pop())+'</button>').join('')).join('');
    if (prior) {
      const changes=[];
      for (const file of new Set([...Object.keys(prior.files),...Object.keys(p.files)])) {
        if (p.files[file]===prior.files[file]) continue;
        const old=prior.files[file]?.split('\n') || [], now=p.files[file]?.split('\n') || [];
        let start=0, end=0;
        while(start<old.length && old[start]===now[start]) start++;
        while(end<Math.min(old.length,now.length)-start && old[old.length-1-end]===now[now.length-1-end])end++;
        changes.push('<h4>'+esc(file)+'  L'+(start+1)+'</h4><pre><del>'+esc(old.slice(start,old.length-end).join('\n'))+
          '</del><ins>'+esc(now.slice(start,now.length-end).join('\n'))+'</ins></pre>');
      }
      field('Changes').innerHTML=changes.join('') || '两个版本的源文件相同。';
    }
    field('Changes').hidden=true;
  }
  field('Tree').onclick=e=>{
    const file=e.target.dataset.file;
    if(file) openFile(file);
  };
  field('Diff').onclick=()=>{
    const box=field('Changes');
    box.hidden=!box.hidden;
    field('Diff').setAttribute('aria-pressed',String(!box.hidden));
  };
  function jump(file,start,end) {
    openFile(file);
    for(const row of field('Code').querySelectorAll('[data-line]')) {
      const n=Number(row.dataset.line);
      row.classList.toggle('found',n>=start && n<=end);
      if(n===start) field('Code').scrollTop=Math.max(0,row.offsetTop-field('Code').clientHeight/4);
    }
    field('Code').scrollIntoView({block:'nearest'});
  }
  field('Search').oninput=()=>{
    const term=field('Search').value.toLowerCase().trim();
    search=[];hit=-1;
    if(term) for(const [file,body] of Object.entries(project().files))
      body.split('\n').forEach((line,i)=>{if(line.toLowerCase().includes(term))search.push([file,i+1]);});
    field('SearchInfo').textContent=term?'匹配 '+search.length+' 行':'';
  };
  field('Find').onclick=()=>{
    if(!search.length)return;
    hit=(hit+1)%search.length;
    const [file,n]=search[hit];
    jump(file,n,n);
    field('SearchInfo').textContent=(hit+1)+' / '+search.length+'  '+file+'  L'+n;
  };
  field('Search').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();field('Find').onclick();}};
  field('Step').onclick=()=>selectSource(true);
  field('Algorithm').onclick=()=>{
    const {file,start,end}=project().algorithms[get().selectedId];
    jump(file,start,end);
  };
  field('Edition').onchange=()=>openFile(field('File').value);
  function signature() {
    const id=get().selectedId, p=project(), loc=p?.algorithms?.[id];
    field('Step').disabled=!p?.source_map[id];
    field('Algorithm').disabled=!loc;
    field('Signature').textContent=loc?'输入 '+loc.input_count+' → 输出 '+loc.count+'  '+loc.description:'';
  }
  return {resize,resources,endpoints,updates,mark,remember,reconnect,roles,files,signature,syntax};
};
