window.KnowledgeStudies = {
  mount(root, ctx) {
    'use strict';
    const $ = id => root.querySelector('#ks' + id);
    const esc = value => ctx.esc(String(value ?? ''));
    const fmt = v => Number.isFinite(v) ? String(+v.toPrecision(4)) : '—';
    const fields = {repeats:'每点次数', verify:'独立复验次数', rounds:'最多探索轮次', budget:'测量总预算',
                    seconds:'时间上限 (秒)', seed:'起始种子', target:'指标目标', precision:'区间半宽目标'};
    const names = {initial:'首轮测量', refine:'自动补测', verify:'独立复验', done:'已完成', timeout:'时间已到'};
    const colors = ['#0e9685','#cf643b','#7284d8','#b28322'];
    let owner = {id:ctx.session()};
    let state, recordId, source, busy = false, dirty = false, status = '', request = '';
    root.classList.add('ks-work');
    root.innerHTML = `<div class="dt-book">
      <section class="dt-leaf dt-notes">
        <div class="dt-heading"><h3>自主研究手册</h3><span class="dt-stamp" id="ksNumber"></span></div>
        <fieldset id="ksFields">
          <label>研究专题<select id="ksTopic">${ctx.topics.map(t=>`<option value="${esc(t.id)}">${esc(t.id)}  ${esc(t.title)}</option>`).join('')}
            <option value="current">从积木工程扫描信噪比</option></select></label>
          <label>研究问题<textarea id="ksQuestion" rows="2" placeholder="例如 Hamming 在 0 到 10 dB 时的编码增益"></textarea></label>
          <div class="ks-actions"><button id="ksSuggest">从问题生成计划</button><button id="ksCurrent">读取当前工程</button></div>
          <div id="ksTheory"></div>
          <label><span id="ksAxis"></span><input id="ksLevels" placeholder="用空格或逗号分隔"></label>
          <div class="ks-grid">${Object.entries(fields).map(([key,name])=>`<label>${name}<input type="number" step="any" id="ks${key}"></label>`).join('')}</div>
        </fieldset>
        <div class="ks-actions"><button id="ksPlan">更新计划</button><button id="ksStart" class="ks-primary">开始研究</button>
          <button id="ksPause">暂停</button><button id="ksStop">停止</button></div>
        <div id="ksNotice" role="status"></div>
        <details open><summary>研究步骤</summary><ol id="ksSteps"></ol></details>
        <details id="ksDetail" hidden><summary>逐次记录与复现</summary>
          <select aria-label="测量记录" id="ksPoint"></select><div id="ksPointResult"></div>
          <div class="ks-actions"><button id="ksReplay">按原种子复测</button><button id="ksProject">载入积木区</button></div>
        </details>
      </section>
      <section class="dt-leaf dt-record">
        <div class="dt-heading"><h3>测量与复验</h3><span id="ksStage"></span></div>
        <div id="ksProgress"></div><div id="ksSummary"></div><div id="ksDesign"></div>
        <div id="ksChart"></div><div id="ksRows"></div>
        <div class="ks-actions"><button id="ksSave">保存进度</button><button id="ksReport">下载研究报告</button>
          <button id="ksCompare">跨实验分析</button><button id="ksArchive">查看档案</button></div>
      </section></div>`;

    function controls() {
      $('Fields').disabled = busy;
      for (const key of ['Plan','Start','Save','Report','Replay','Project','Archive','Compare'])
        $(key).disabled = busy || !state || (dirty && !['Plan','Start'].includes(key));
      if (!recordId) $('Archive').disabled = $('Compare').disabled = true;
      $('Pause').disabled = $('Stop').disabled = !busy || request !== 'run';
      $('Start').textContent = !state || dirty || !state.points.length ? '开始研究' :
        state.queue.length && !['timeout','stopped'].includes(state.status) ? '继续研究' : '重新研究';
      $('Notice').textContent = {saved:'已存入实验档案', paused:'已暂停并保存进度', stopped:'已停止并保存测量',
        timeout:'已保存限时结果', run:'正在执行本轮测量', pause:'本批结束后暂停', stop:'本批结束后停止'}[request || status] || '';
    }
    async function scoped(call) {
      const start = owner;
      const result = await call();
      if (start !== owner || start.id !== ctx.session()) throw Error('已切换会话。');
      return result;
    }
    const api = data => scoped(()=>ctx.api('studies',data));
    async function exclusive(fn) {
      if (busy) return;
      const start = owner;
      busy = true;
      controls();
      try { await fn(); }
      catch (error) { if (owner===start) { status = ''; ctx.error(error); } }
      finally { if (owner===start) { busy = false; request = ''; controls(); } }
    }
    function populate() {
      $('Topic').value = state.topic;
      $('Number').textContent = state.topic === 'current' ? '当前工程' : '专题 '+state.topic;
      $('Question').value = state.question;
      $('Theory').innerHTML = `<p>${esc(state.theory)}</p><p><b>研究假设</b> ${esc(state.hypothesis)}</p>
        <p><b>对照条件</b> ${esc(state.control)}</p><p><b>统计方法</b> ${esc(state.strategy)}</p>`;
      $('Axis').textContent = state.axis + '  测量水平';
      $('Levels').value = state.settings.levels.join('  ');
      for (const key in fields) $(key).value = state.settings[key];
      dirty = false;
      render();
    }
    function chart() {
      const rows = state.rows.filter(r=>!r.verify);
      const xs = state.settings.levels;
      const min = xs[0], max = xs.at(-1), limit = state.settings.target;
      const peak = Math.max(...rows.map(r=>r.value), limit) || 1;
      const x = v=>64+(v-min)/(max-min)*364, y = v=>150-v/peak*127;
      return `<div class="ks-legend"><b>${esc(state.measure)}</b>${state.groups.map((g,i)=>
        `<span style="border-color:${colors[i]}">${esc(g)}</span>`).join('')}</div>
        <svg viewBox="0 0 450 186" role="img" aria-label="探索曲线  虚线为目标值">
          ${[0,.5,1].map(t=>`<path d="M64 ${y(t*peak)}H428" stroke="var(--dt-line)"/><text x="57" y="${y(t*peak)+4}" text-anchor="end">${fmt(t*peak)}</text>`).join('')}
          <path d="M64 ${y(limit)}H428" stroke="var(--dt-red)" stroke-dasharray="4 4"/>
          ${state.groups.map((g,i)=>{
            const data = rows.filter(r=>r.group===g);
            return `<polyline points="${data.map(r=>x(r.level)+','+y(r.value)).join(' ')}" stroke="${colors[i]}" stroke-width="2" fill="none"/>`+
              data.map(r=>`<circle cx="${x(r.level)}" cy="${y(r.value)}" r="3.4" fill="${colors[i]}">
              <title>${esc(g)}  ${fmt(r.level)}  ${fmt(r.value)}</title></circle>`).join('');
          }).join('')}
          <text x="64" y="174">${fmt(min)}</text><text x="246" y="174" text-anchor="middle">${esc(state.axis)}</text>
          <text x="428" y="174" text-anchor="end">${fmt(max)}</text>
        </svg><small>探索曲线  虚线为目标 ${fmt(limit)}  独立复验单独列出</small>`;
    }

    function render() {
      const cfg = state.settings, n = state.points.length;
      $('Stage').textContent = `${names[state.stage]}  第 ${state.round}/${cfg.rounds} 轮`;
      $('Progress').innerHTML = `<span>测量 ${n}/${esc(cfg.budget)} 次  当前阶段余 ${esc(state.queue.length)} 次  已用 ${state.elapsed.toFixed(2)}/${esc(cfg.seconds)} 秒</span>
        <progress aria-label="测量次数预算" max="${Number(cfg.budget)}" value="${n}"></progress>`;
      $('Summary').textContent = n || state.stage==='timeout' ? state.summary : '';
      $('Design').innerHTML = n ? (state.stage==='done' ? '<b>延伸研究</b> '+esc(state.follow_up) : '') :
        '<b>实验设计</b><ol>'+state.design.map(s=>`<li>${esc(s)}</li>`).join('')+'</ol>';
      $('Steps').innerHTML = state.steps.map(s=>`<li>${esc(s)}</li>`).join('');
      $('Chart').innerHTML = n ? chart() : '';
      const rows = state.rows.filter(r=>r.verify).concat(state.rows.filter(r=>!r.verify));
      const extra = { '01':['方差','variance'], '02':['时域相关','lag1'], '11':['识别结果','identified'] }[state.topic] || ['速率 (bit/s)','throughput'];
      $('Rows').innerHTML = rows.length ? `<table><thead><tr><th>方案</th><th>水平</th><th>次数</th>
        <th>实测值</th><th>95% 区间</th><th>${extra[0]}</th></tr></thead><tbody>`+
        rows.map(r=>`<tr class="${r.verify?'ks-verified':''}"><td>${r.verify?'复验 ':''}${esc(r.group)}</td>
          <td>${fmt(r.level)}</td><td>${esc(r.repeats)}</td><td>${fmt(r.value)}</td>
          <td>${r.ci?r.ci.map(fmt).join(' 至 '):'待复测'}</td><td>${esc(r.identified||fmt(r.metrics[extra[1]]))}</td></tr>`).join('')+
        '</tbody></table>' : '';
      $('Detail').hidden = !n;
      $('Project').hidden = !state.document;
      if (n && (request!=='run' || $('Detail').open)) {
        const index = $('Point').value;
        $('Point').innerHTML = state.points.map((p,i)=>`<option value="${i}">${names[p.stage]}  ${esc(p.label)}  种子 ${esc(p.seed)}</option>`).join('');
        $('Point').value = state.points[index] ? index : String(n-1);
        pointResult();
      }
    }
    function pointResult(point) {
      const p = state.points[$('Point').value], m = p.metrics;
      const counts = m.bit_count ? `  误码 ${m.bit_errors}/${m.bit_count}` : '';
      const calibration = m.ebn0_db == null ? '' : `  Es/N₀ ${fmt(m.esn0_db)} dB`;
      $('PointResult').textContent = `${state.measure} ${fmt(m[state.metric])}${counts}${calibration}`+
        (point ? `  复测 ${fmt(point.metrics[state.metric])}  ${point.input_hash===p.input_hash?'输入一致':'输入改变'}` : '');
    }
    async function plan(topic, question, settings) {
      state = await api({action:'plan',topic,question,settings,
        document:topic==='current' ? (source || ctx.current()) : undefined});
      source = state.topic==='current' ? state.document : null;
      recordId = null;
      status = '';
      populate();
    }
    function editPlan() {
      const levels = $('Levels').value.trim().split(/[,\s，、]+/).map(Number);
      const settings = {levels};
      for (const key in fields) settings[key] = $(key).valueAsNumber;
      return plan($('Topic').value, $('Question').value, settings);
    }
    async function save() {
      const record = await scoped(()=>ctx.save({id:recordId || undefined,kind:'research',title:state.title,
        seed:state.settings.seed,source:'自主研究手册',status:state.stage==='done'?'已复验':state.points.length?'验证中':'待验证',
        summary:state.summary,metrics:state.metrics,document:state.document,details:{state},
        points:state.points,tags:['自主研究',state.measure,state.verdict]}));
      recordId = record.id;
      status = state.status || 'saved';
    }
    async function start() {
      if (dirty || !state.queue.length || ['timeout','stopped'].includes(state.status)) await editPlan();
      request = 'run';
      state.status = '';
      controls();
      while (request==='run' && !['done','timeout'].includes(state.stage)) {
        state = await api({action:'step',state});
        render();
      }
      state.status = state.stage==='done' ? 'saved' : state.stage==='timeout' ? 'timeout' : request==='pause' ? 'paused' : 'stopped';
      request = '';
      render();
      await save();
    }
    function open({topic,question,document,state:resume,recordId:id}={}) {
      if (owner.id!==ctx.session()) {
        owner = {id:ctx.session()};
        state = recordId = source = null;
        busy = dirty = false;
        status = request = '';
        $('Question').value = '';
        for (const key of ['Theory','Summary','Design','Steps','Chart','Rows','Point','PointResult']) $(key).replaceChildren();
      }
      if (state && !topic && !question && !document && !resume) return;
      return exclusive(async()=>{
        source = resume?.topic==='current' ? resume.document : document;
        if (resume) {
          state = resume;
          recordId = id;
          status = resume.status;
          populate();
        } else await plan(topic || (document ? 'current' : question ? undefined : '04'),question || '');
      });
    }
    $('Fields').oninput = ()=>{dirty = true; status = ''; controls();};
    $('Topic').onchange = ()=>exclusive(()=>plan($('Topic').value,''));
    $('Suggest').onclick = ()=>exclusive(()=>plan(undefined,$('Question').value));
    $('Current').onclick = ()=>open({document:ctx.current()});
    $('Plan').onclick = ()=>exclusive(editPlan);
    $('Start').onclick = ()=>exclusive(start);
    $('Pause').onclick = ()=>{ request = 'pause'; controls(); };
    $('Stop').onclick = ()=>{ request = 'stop'; controls(); };
    $('Save').onclick = ()=>exclusive(save);
    $('Report').onclick = ()=>ctx.download(state.title+'.md',state.report);
    $('Archive').onclick = ()=>ctx.openRecord(recordId);
    $('Compare').onclick = ()=>ctx.compare([recordId]);
    $('Point').onchange = ()=>pointResult();
    $('Replay').onclick = ()=>exclusive(async()=>pointResult((await api({action:'replay',state,index:+$('Point').value})).point));
    $('Project').onclick = ()=>exclusive(async()=>{
      const index=+$('Point').value;
      const {document}=await api({action:'project',state,index});
      await window.ditingCapstone?.leaveStudy(state,recordId,index);
      await ctx.restore(document);
    });
    controls();
    return {open};
  }
};
