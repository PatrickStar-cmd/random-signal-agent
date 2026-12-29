window.KnowledgeAtlas = {
  mount(root, ctx) {
    'use strict';
    const {nodes, domains, blocks, presets, faults, instruments} = ctx.atlas;
    const index = new Map(nodes.map(node => [node.id, node]));
    const $ = id => root.querySelector('#ka' + id);
    const esc = s => ctx.esc(String(s));
    const names = {concept:'原理',algorithm:'算法',block:'积木',fault:'故障',preset:'示例',record:'实验',material:'资料',conclusion:'结论'};
    const hues = {concept:'#7fe6dd',algorithm:'#a6cfff',block:'#c8b7ff',fault:'#ffad91',preset:'#ffe19d',record:'#a6ecc0',material:'#f0c8ff',conclusion:'#ffd682'};
    const records = {experiment:'随机信号', project:'工程版本', study:'扫描优化', note:'通信手册', training:'已揭晓实训', material:'参考资料', conclusion:'研究结论', research:'多轮专题', journal:'日志'};
    let current, links = [], route = [], page = 0, serial = 0, narrow = false;
    let zoom, offsetX, offsetY, drag, moved = false;
    const option = n => `<option value="${n.id}">${esc(n.title)}  ${esc(n.aliases[0])}</option>`;
    const groups = domains.map(d => `<optgroup label="${esc(d)}">${nodes.filter(n => n.domain === d).map(option).join('')}</optgroup>`).join('');
    root.classList.add('ka-desk');
    root.innerHTML = `<div class="ka-chart">
      <div class="ka-tools">
        <select id="kaDomain" aria-label="知识领域"><option value="">全部 ${domains.length} 个领域</option>${domains.map(d => `<option>${esc(d)}</option>`).join('')}</select>
        <input id="kaSearch" type="search" aria-label="搜索知识节点" placeholder="搜索原理、积木或故障">
        <select id="kaResult" aria-label="知识节点"></select>
      </div>
      <div class="ka-ocean">
        <div class="ka-tools"><select id="kaType" aria-label="筛选关联类型"></select>
          <span class="ka-space"></span><button id="kaMinus" aria-label="缩小">−</button>
          <button id="kaReset" title="复位视图">100%</button><button id="kaPlus" aria-label="放大">＋</button>
          <button id="kaSvg" title="导出矢量星图">SVG</button><button id="kaPng" title="导出星图图片">PNG</button>
        </div>
        <svg xmlns="http://www.w3.org/2000/svg" id="kaGraph" role="group" aria-label="深海知识星图"></svg>
        <div class="ka-tools"><span id="kaCount" class="ka-space" role="status"></span>
          <button id="kaPrev" aria-label="上一组关联">上一组</button><button id="kaNext" aria-label="下一组关联">下一组</button>
        </div>
      </div>
      <div id="kaPeek" hidden></div>
      <div class="ka-tools"><label for="kaTarget">从当前节点到</label>
        <select id="kaTarget">${groups}</select><button id="kaPath">查看路径</button>
      </div>
    </div>
    <article class="ka-sheet"><div id="kaDetail"></div><div id="kaHistory"></div></article>`;
    const graph = $('Graph');
    $('Target').value = 'ber';

    function results(selectFirst) {
      const q = $('Search').value.trim().toLowerCase();
      const d = $('Domain').value;
      const ranked = nodes.filter(n => !d || n.domain === d).map(n => {
        const terms = [n.id, n.title, ...n.aliases, ...n.blocks, ...n.blocks.map(k=>blocks[k].label), ...n.faults.map(k=>faults[k].name)].map(s=>s.toLowerCase());
        const rank = terms.includes(q) ? 1 : terms.some(s=>s.includes(q)) ? 2 : n.summary.toLowerCase().includes(q) ? 3 : 0;
        return {n, rank};
      }).filter(hit => hit.rank).sort((a,b)=>a.rank-b.rank);
      $('Result').innerHTML = ranked.length ? ranked.map(hit=>option(hit.n)).join('') : '<option value="">暂无匹配节点</option>';
      $('Result').disabled = !ranked.length;
      if (selectFirst && ranked.length) focusNode(ranked[0].n.id);
      else if (current && ranked.some(hit=>hit.n === current)) $('Result').value = current.id;
    }
    function shortestPath(target) {
      const queue = [[current.id]], visited = new Set([current.id]);
      for (const path of queue) {
        const tail = path[path.length-1];
        if (tail === target) return path.map(k=>index.get(k));
        for (const id of index.get(tail).related) {
          if (visited.has(id)) continue;
          visited.add(id);
          queue.push([...path, id]);
        }
      }
    }
    function faultInfo(key) {
      const f = faults[key];
      return `<div class="ka-fault"><strong>${esc(f.name)}</strong> ${esc(f.symptom)}
        <small>观测 ${f.instruments.map(k=>esc(instruments[k])).join('　')}</small>${esc(f.principle)}</div>`;
    }
    function add(key) {
      return `<button type="button" data-add="${key}" title="${esc(blocks[key].description)}">＋ ${esc(blocks[key].label)}</button>`;
    }
    function renderDetail() {
      const n = current;
      $('Detail').innerHTML = `<div class="ka-tools"><span class="ka-space">${esc(n.domain)}　${names[n.type]}</span><button id="kaAsk">向助手提问</button></div>
        <h3>${esc(n.title)}</h3><small>${n.aliases.map(esc).join('　')}</small>
        <p>${esc(n.summary)}</p><div class="ka-equation">${esc(n.formula)}</div>
        <h4>实验示例</h4><p>${esc(n.experiment)}</p>
        <div class="ka-tools">${n.presets.map(k => `<button data-preset="${k}" class="ka-main">载入 ${esc(presets[k])}</button>`).join('')}</div>
        <h4>添加到积木区</h4><div class="ka-tools">${n.blocks.map(add).join('')}</div>
        ${n.faults.length ? `<h4>故障与观测</h4>${n.faults.map(faultInfo).join('')}` : ''}
        <h4>相关知识</h4><div class="ka-tools">${n.related.map(id => `<button data-node="${id}">${esc(index.get(id).title)}</button>`).join('')}</div>`;
      $('Detail').parentNode.scrollTop = 0;
      $('History').innerHTML = '<h4>关联研究</h4><small>读取实验记录中…</small>';
    }
    function setLinks(rows) {
      const n = current;
      const lists = [
        n.related.map(id=>index.get(id)),
        n.blocks.map(id=>({type:'block',id,title:blocks[id].label})),
        n.faults.map(id=>({type:'fault',id,title:faults[id].name})),
        n.presets.map(id=>({type:'preset',id,title:presets[id]})),
        rows.map(r=>({...r,type:['material','conclusion'].includes(r.kind) ? r.kind : 'record'}))
      ];
      links = [];
      while (lists.some(list=>list.length)) {
        lists.forEach(list=>{if(list.length) links.push(list.shift());});
      }
      const keep = $('Type').value;
      $('Type').innerHTML = `<option value="">全部关联 ${links.length}</option>` + Object.entries(names).map(([type,name])=>{
        const count = links.filter(l=>l.type===type).length;
        return `<option value="${type}" ${count ? '' : 'disabled'}>${name} ${count}</option>`;
      }).join('');
      $('Type').value = keep;
      draw();
    }
    async function focusNode(id) {
      const request = ++serial;
      current = index.get(id);
      $('Result').value = id;
      $('Type').value = '';
      $('Peek').hidden = true;
      route = [];
      page = 0;
      renderDetail();
      setLinks([]);
      reset();
      try {
        const rows = await ctx.related(id);
        if (request !== serial) return;
        setLinks(rows);
        $('History').innerHTML = `<h4>关联研究 ${rows.length}</h4>` + (rows.length ?
          rows.map(r=>`<button data-record="${esc(r.id)}" title="${esc(r.summary)}">${esc(records[r.kind])}　${esc(r.title)}</button>`).join('') :
          '<small>保存相关实验、资料或结论后可从此处回看。</small>');
      } catch (error) {
        if (request === serial) {
          $('History').textContent = '关联研究读取失败';
          ctx.error(error);
        }
      }
    }
    function open(id) {
      $('Domain').value = $('Search').value = '';
      results(false);
      return focusNode(id || current?.id || 'qpsk');
    }
    function view() {
      graph.querySelector('#kaScene').setAttribute('transform',`translate(${offsetX} ${offsetY}) scale(${zoom})`);
      $('Reset').textContent = Math.round(zoom*100) + '%';
    }
    function reset() {
      offsetX = offsetY = 0;
      zoom = 1;
      view();
    }
    function scale(factor, center) {
      const box = graph.viewBox.baseVal;
      const {x,y} = center || {x:box.width/2,y:box.height/2};
      const next = Math.min(3,Math.max(.6,zoom*factor));
      offsetX = x - (x-offsetX)*next/zoom;
      offsetY = y - (y-offsetY)*next/zoom;
      zoom = next;
      view();
    }
    function draw() {
      const path = route.length > 0;
      const w = narrow ? 420 : 750, cols = narrow ? 2 : 3;
      const h = path ? Math.max(narrow ? 310 : 340, Math.ceil(route.length/cols)*119 + 50) : narrow ? 500 : 450;
      const ring = narrow ? [[210,63],[210,430],[106,151],[314,151],[106,342],[314,342]]
        : [[375,59],[125,222],[625,222],[375,380],[134,89],[616,89],[134,357],[616,357]];
      const filtered = links.filter(l=>!$('Type').value || l.type === $('Type').value);
      const pages = Math.ceil(filtered.length/ring.length);
      const start = page*ring.length;
      const items = path ? route : [current, ...filtered.slice(start,start+ring.length)];
      const points = path ? route.map((_,i)=>{
        const row = Math.floor(i/cols), col = row%2 ? cols-1-i%cols : i%cols;
        return [(col+.5)*w/cols, (row+.5)*(h-35)/Math.ceil(route.length/cols)];
      }) : [[w/2,h/2-6],...ring];
      const stars = Array.from({length:86}, (_,i)=>`<circle cx="${(19*i*i+37*i+9)%w}" cy="${(i*107+9)%h}" r="${i%9 ? 0.85:1.65}" fill="#c0fffb" opacity=".35"/>`).join('');
      const waves = [0,7,14,21,28].map(y=>`<path d="M0 ${h-32+y} q${w*.22} -24 ${w*.49} -1 t${w*.51} -5" stroke="#439eaa" opacity=".3" fill="none"/>`).join('');
      const edges = items.slice(1).map((l,i)=>{
        const [x,y] = points[path ? i : 0], [a,b] = points[i+1];
        return `<path d="M${x} ${y} Q${(x+a)/2} ${(y+b)/2+(path?0:14)} ${a} ${b}" fill="none" stroke="${hues[l.type]}" stroke-width="${path ? 2 : 1.6}" stroke-dasharray="${path ? 'none':'5 4'}" opacity=".85"/>`;
      }).join('');
      const labels = items.map((l,i)=>{
        const [x,y] = points[i], color = hues[l.type], center = !i;
        const tag = l.domain || (l.kind ? records[l.kind] : names[l.type]);
        const action = l.domain ? `data-node="${l.id}"` : `data-link="${links.indexOf(l)}"`;
        const title = [...l.title];
        const limit = narrow ? 10 : 12;
        return `<g transform="translate(${x} ${y})" tabindex="0" role="button" aria-label="${esc(l.title)}" ${action} style="cursor:pointer">
          <title>${esc(l.title)}</title>
          <rect x="-${w/(cols*2)-6}" width="${w/cols-12}" y="-44" height="91" fill="#082941" fill-opacity=".01"/>
          <circle r="${center ? 24 : 17}" fill="${color}" opacity=".14"/>
          <circle r="${center ? 14 : 10}" stroke="${color}" fill="#104c66" stroke-width="1.8"/>
          <circle r="${center ? 7 : 4.5}" fill="${color}"/>
          <text fill="${color}" y="-23" font-size="14">${path ? (i+1)+'　' : ''}${esc(tag)}</text>
          <text fill="#f3ffff" font-size="${center ? 18 : 16}" font-weight="600" y="37" stroke="#0b314b" stroke-width="4" paint-order="stroke">${esc(title.slice(0,limit).join('')+(title.length>limit ? '…':''))}</text></g>`;
      }).join('');
      graph.setAttribute('viewBox',`0 0 ${w} ${h}`);
      graph.innerHTML = `<defs><radialGradient id="kaDepth"><stop stop-color="#115e70"/><stop offset="1" stop-color="#082941"/></radialGradient></defs>
        <rect width="100%" height="100%" fill="url(#kaDepth)"/>${stars}${waves}
        <g id="kaScene" text-anchor="middle" font-family="Microsoft YaHei, sans-serif">${edges}${labels}</g>`;
      if (zoom) view();
      $('Path').textContent = path ? '返回星图' : '查看路径';
      $('Count').textContent = path ? `${route.length} 个节点  最短路径` : `${current.title}　第 ${page+1} 组 共 ${pages} 组`;
      $('Next').hidden = $('Prev').hidden = path || pages < 2;
      $('Prev').disabled = !page;
      $('Next').disabled = page+1 >= pages;
    }
    function download(blob, ext) {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `谛听 知识星图 ${current.title}.${ext}`;
      a.click();
      setTimeout(()=>URL.revokeObjectURL(a.href), 1000);
    }
    async function save(format) {
      const svg = graph.cloneNode(true);
      const {width,height} = graph.viewBox.baseVal;
      svg.setAttribute('width',width); svg.setAttribute('height',height);
      const blob = new Blob([new XMLSerializer().serializeToString(svg)], {type:'image/svg+xml;charset=utf-8'});
      if (format === 'svg') return download(blob, 'svg');
      const img = new Image();
      img.src = URL.createObjectURL(blob);
      try {
        await img.decode();
        const canvas = document.createElement('canvas');
        canvas.width = width*3; canvas.height = height*3;
        canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);
        download(await new Promise(resolve=>canvas.toBlob(resolve)), 'png');
      } finally { URL.revokeObjectURL(img.src); }
    }
    function inspect(l) {
      const panel = $('Peek');
      panel.hidden = false;
      if (l.type === 'block') panel.innerHTML = `${add(l.id)} ${esc(blocks[l.id].description)}`;
      else if (l.type === 'fault') panel.innerHTML = faultInfo(l.id);
      else if (l.type === 'preset') panel.innerHTML = `<button data-preset="${l.id}">载入 ${esc(l.title)}</button> ${esc(current.experiment)}`;
      else panel.innerHTML = `<button data-record="${esc(l.id)}">打开 ${esc(l.title)}</button> ${esc(l.summary)}`;
    }
    $('Domain').onchange = $('Search').oninput = ()=>results(true);
    $('Result').onchange = ()=>focusNode($('Result').value);
    $('Type').onchange = ()=>{ route=[]; page=0; $('Peek').hidden=true; draw(); reset(); };
    $('Path').onclick = ()=>{
      route = route.length ? [] : shortestPath($('Target').value);
      $('Peek').hidden=true; draw(); reset();
    };
    $('Target').onchange = ()=>{ if (route.length) { route=shortestPath($('Target').value); draw(); reset(); } };
    $('Prev').onclick = ()=>{ page--; draw(); reset(); };
    $('Next').onclick = ()=>{ page++; draw(); reset(); };
    $('Plus').onclick = ()=>scale(1.2);
    $('Minus').onclick = ()=>scale(1/1.2);
    $('Reset').onclick = reset;
    $('Svg').onclick = ()=>save('svg').catch(ctx.error);
    $('Png').onclick = ()=>save('png').catch(ctx.error);
    root.addEventListener('click',async e=>{
      if (moved && graph.contains(e.target)) return;
      const btn = e.target.closest('button, [role="button"]');
      if (!btn) return;
      const {node,add,preset,record,link} = btn.dataset;
      try {
        if (node) await open(node);
        if (add) await ctx.addBlock(add);
        if (preset) await ctx.preset(preset);
        if (record) await ctx.openRecord(record);
        if (link !== undefined) inspect(links[link]);
        if (btn.id === 'kaAsk') await ctx.ask(`如何通过实验验证${current.title}？${current.experiment}`);
      } catch(error) { ctx.error(error); }
    });
    graph.onkeydown = e=>{
      if (e.key === 'Enter' || e.key === ' ') {
        moved = false; e.preventDefault(); e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}));
      }
    };
    const position = e => new DOMPoint(e.clientX,e.clientY).matrixTransform(graph.getScreenCTM().inverse());
    graph.onwheel = e=>{ e.preventDefault(); scale(e.deltaY>0 ? 1/1.12 : 1.12,position(e)); };
    graph.onpointerdown = e=>{ moved=false; drag=position(e); };
    graph.onpointermove = e=>{
      if (!drag) return;
      const p = position(e);
      if (!moved && Math.hypot(p.x-drag.x,p.y-drag.y)<5) return;
      graph.setPointerCapture(e.pointerId);
      moved=true;
      offsetX += p.x-drag.x; offsetY += p.y-drag.y;
      drag=p; view();
    };
    graph.onpointerup = graph.onpointercancel = graph.onpointerleave = ()=>{ drag=null; };
    new ResizeObserver(([entry])=>{
      const w = entry.contentRect.width;
      if (w && narrow !== (w<550)) {
        narrow=w<550; page=0;
        if (current) { draw(); reset(); }
      }
    }).observe(graph.parentElement);
    return {open};
  }
};
