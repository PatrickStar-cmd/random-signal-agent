/* Evidence stays attached to the immutable observations selected in the archive. */
window.KnowledgeEvidence = {
  mount(root,ctx) {
    'use strict';
    const $=id=>root.querySelector('#ke'+id);
    const esc=t=>ctx.esc(String(t??'')), fmt=n=>Number.isFinite(n)?String(+n.toPrecision(5)):'—';
    const interval=ci=>ci?'['+ci.map(fmt).join(', ')+']':'—';
    const cite=(ref,title)=>`<button type="button" data-cite="${ref}" class="ke-cite">[${ref}] ${esc(title)}</button>`;
    let result,selection=[],revision=0;
    root.classList.add('ke-desk');
    root.innerHTML=`<div class="ke-strip">
      <strong>📐 跨实验分析</strong><button id="kePick">选择记录</button>
      <label>观察指标 <select id="keMetric" aria-label="观察指标"></select></label>
      <button id="keRefresh">重新分析</button><span role="status" id="keState"></span></div>
      <div class="ke-picker" id="kePicker" hidden>
        <div class="ke-strip"><input type="search" id="keFilter" placeholder="按名称或来源查找">
        <button id="keAll">选中匹配项</button><button id="keNone">清空</button>
        <button id="keApply" class="ke-primary">对照所选记录</button></div><div id="keItems"></div>
      </div>
      <div class="ke-book" id="keBook" hidden>
        <article class="ke-sheet">
          <h3>测量与复验</h3><div class="ke-tabs" id="keGraphs"></div>
          <figure id="keChart"></figure>
          <h4>指标明细</h4><div class="ke-table" id="keRows"></div>
          <h4>配对比较</h4><div class="ke-table" id="kePairs"></div>
          <details><summary>统计方法与判读</summary><p id="keMethod"></p></details>
        </article>
        <aside class="ke-sheet">
          <h3>证据与引用</h3>
          <div id="keRefs"></div><h4>条件核对</h4><div id="keChecks"></div>
          <h4>趋势核查</h4><div id="keConflicts"></div>
          <h4>研究结论</h4>
          <label>报告标题<input id="keTitle" maxlength="100"></label>
          <label>作者<input id="keAuthor" maxlength="80"></label>
          <label>研究结论与适用条件<textarea id="keConclusion" maxlength="10000" rows="7"></textarea></label>
          <div class="ke-strip"><button id="keSave" class="ke-primary">收录结论及引用</button></div>
          <h4>研究报告与复现</h4><div class="ke-strip" id="keFormats">
          ${Object.entries({pdf:'PDF',docx:'Word',md:'Markdown',html:'HTML',zip:'📦 研究成果包'}).map(([id,t])=>`<button data-format="${id}">${t}</button>`).join('')}</div>
          <small>成果包包含本页所选记录、工程、数据、图表、报告、参考清单与复现条件。</small>
        </aside>
      </div>
      <dialog id="keZoom" aria-label="查看研究图表"><form method="dialog"><button>关闭</button></form>
        <div><img alt=""></div></dialog>`;
    const names={source_kind:'信源',channel:'信道',sample_rate:'采样率 Hz',symbol_rate:'码元率 Bd',domain:'来源',scheme:'调制',
      code_rate:'编码率',ebn0_db:'Eb/N₀ dB',esn0_db:'Es/N₀ dB',snr_db:'SNR dB',version:'版本',denominator:'统计分母'};
    function picker(){
      const items=ctx.list(), index=new Map(items.map(r=>[r.id,r]));
      const ordered=[...selection.filter(id=>index.has(id)), ...items.map(i=>i.id).filter(id=>!selection.includes(id))];
      $('Items').innerHTML=ordered.map(id=>{
        const r=index.get(id);
        return `<label><input type="checkbox" value="${esc(id)}" ${selection.includes(id)?'checked':''}>
          <span>${esc(r.title)}<small>${esc(r.source)}　${esc(r.created?.slice(0,10))}</small></span></label>`;
      }).join('')||'将观测或专题结果收录到知识库后，可在这里选择。';
      $('Filter').value='';
      $('Picker').hidden=false;
    }
    $('Pick').onclick=()=>{if($('Picker').hidden)picker();else $('Picker').hidden=true};
    $('Filter').oninput=e=>{
      const query=e.target.value.toLowerCase();
      for(const el of $('Items').children)el.hidden=!el.textContent.toLowerCase().includes(query);
    };
    $('All').onclick=()=>{for(const el of $('Items').querySelectorAll('label:not([hidden]) input'))el.checked=true};
    $('None').onclick=()=>{for(const el of $('Items').querySelectorAll('input'))el.checked=false};
    $('Apply').onclick=()=>open([...$('Items').querySelectorAll('input:checked')].map(el=>el.value));
    function chart(i){
      const c=result.charts[i];
      for(const el of $('Graphs').children)el.setAttribute('aria-pressed',+el.dataset.chart===i);
      $('Chart').innerHTML=`${c.image?`<img src="${esc(c.image)}" alt="${esc(c.title)}">`:''}<figcaption>${esc(c.note)}
        ${c.image?`<button class="ke-cite">放大图表</button><a href="${esc(c.image)}" download="${esc(c.title)}.png">下载 PNG</a>`:''}</figcaption>`;
    }
    $('Chart').onclick=e=>{
      if(!e.target.matches('button,img'))return;
      const zoom=$('Zoom'),img=$('Chart').querySelector('img');
      Object.assign(zoom.querySelector('img'),{src:img.src,alt:img.alt});
      zoom.showModal();
      zoom.querySelector('div').scrollTo(0,0);
    };
    $('Graphs').onclick=e=>{if(e.target.dataset.chart!=null)chart(+e.target.dataset.chart)};
    const table=(heads,rows)=>`<table><thead><tr>${heads.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${
      rows.map(row=>`<tr>${row.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    function render(){
      const {available,metric,rows,pairs,conditions,refs,summary,charts,method,conflicts,checks}=result;
      $('Metric').innerHTML=Object.entries(available).map(([k,t])=>`<option value="${esc(k)}">${esc(t)}</option>`).join('');
      $('Metric').value=metric;
      $('Graphs').innerHTML=charts.map((c,i)=>`<button data-chart="${i}">${esc(c.title)}</button>`).join('');
      chart(charts.findIndex(c=>c.image));
      const cols=[...new Set([metric,'ber','evm_percent','throughput','resources','latency_ms',...Object.keys(available)])].filter(k=>available[k]&&k!==metric).slice(0,5);
      $('Rows').innerHTML=rows.length?table(['观测与条件',available[metric],'次数','95% 区间',...cols.map(k=>available[k])],
        rows.map(r=>[cite(r.ref,r.group)+'<small>'+esc([r.axis,r.level,r.stage==='verify'?'复验':''].join(' '))+'</small>',fmt(r.value),r.n,
          interval(r.ci)+(r.method?' '+r.method:''),...cols.map(k=>fmt(r.metrics[k]))])):'选中带指标的测量记录即可比较。';
      $('Pairs').innerHTML=pairs.length?table(['后者减前者','均值差','配对数','95% 区间','效应量 dz','双侧 p'],
        pairs.map(p=>[esc(rows[p.b].tag+' − '+rows[p.a].tag),fmt(p.delta),p.n,interval(p.ci),fmt(p.dz),fmt(p.p)])):
          '选择包含共同种子与相同输入标识的重复实验，如专题 04。';
      $('Method').textContent=method;
      $('Refs').innerHTML=refs.map((r,i)=>{
        const details=Object.entries(conditions[i].conditions).map(([k,v])=>`${names[k]||k} ${typeof v==='number'?fmt(v):v}`);
        if(r.seed!=null&&r.seed!=='')details.push('种子 '+r.seed);
        return `<div>${cite(i+1,r.title)}<small>${esc(r.source)}　${esc(r.created?.slice(0,10))}　${esc(details.join('，'))}</small></div>`;
      }).join('');
      $('Checks').textContent=checks.join('\n')||'请结合引用中的信源、能量口径和测量位置解读结果。';
      $('Conflicts').textContent=conflicts.join('\n')||'逐点查看差值的方向及其 95% 区间。';
      $('Conclusion').value=[summary,...conflicts].join('\n').slice(0,10000);
      $('Book').hidden=false;
      $('State').textContent=`${refs.length} 份来源　${rows.length} 组测量　${pairs.length} 组配对`;
    }
    $('Book').addEventListener('click',e=>{
      const ref=e.target.closest('[data-cite]')?.dataset.cite;
      if(ref)ctx.openRecord(result.refs[+ref-1].id);
    });
    async function open(ids=[],metric=''){
      const current=++revision;
      selection=[...new Set(ids)];
      $('Picker').hidden=$('Book').hidden=true;
      $('Metric').disabled=true;
      if(!selection.length){
        $('State').textContent='选择一份专题或多条记录，首条作为比较基准。';
        return picker();
      }
      $('State').textContent='正在匹配输入并汇总测量…';
      try{
        const report=await ctx.api('analyze',{ids:selection,settings:{metric}});
        if(current!==revision)return;
        result=report;
        if(!metric)$('Title').value=(ctx.project()?.title||result.refs[0].title).slice(0,88)+'  研究报告';
        render();
        $('Metric').disabled=!result.metric;
      }catch(e){
        if(current===revision){$('State').textContent=e.message;picker();ctx.error(e)}
      }
    }
    $('Refresh').onclick=()=>open(selection,$('Metric').value);
    $('Metric').onchange=e=>open(selection,e.target.value);
    function settings(){
      return {title:$('Title').value.trim(),author:$('Author').value.trim(),metric:result.metric,conclusion:$('Conclusion').value.trim()};
    }
    $('Save').onclick=async()=>{
      const {title,metric,conclusion}=settings();
      $('Save').disabled=true;
      try{
        await ctx.save({kind:'conclusion',title:title||'研究结论',project:ctx.project()?.id||'',source:'跨实验分析',
          summary:conclusion||result.summary,refs:[...selection],details:{metric,pairs:result.pairs,checks:result.checks,conflicts:result.conflicts},
          status:result.conflicts.length?'存在分歧':'待验证'});
        $('State').textContent='结论与引用已收录。';
      }catch(e){ctx.error(e)}finally{$('Save').disabled=false}
    };
    $('Formats').onclick=async e=>{
      const fmt=e.target.dataset.format;
      if(!fmt)return;
      $('Formats').inert=true;$('State').textContent='正在整理研究成果…';
      try{
        await ctx.export(selection,settings(),fmt);$('State').textContent='已生成 '+fmt.toUpperCase()+' 文件。';
      }catch(e){$('State').textContent=e.message;ctx.error(e)}finally{$('Formats').inert=false}
    };
    return {open};
  }
};
