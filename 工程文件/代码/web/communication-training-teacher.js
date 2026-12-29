/* Private teacher material lives in this workspace, outside the student project. */
window.CommTrainingTeacher = {
  mount(root, {catalog, api, program, preview, download, read, esc, chart, report, status, error}) {
    const {cases, faults, blocks, instruments, weights} = catalog;
    const scoreNames = {diagnosis:'定位', evidence:'取证', control:'对照', repair:'维修', validation:'复验', reflection:'反思'};
    const levels = ['入门','进阶','综合','挑战'];
    const modes = {guide:'引导练习', practice:'自主实训', exam:'课堂考核'};
    const locations = {tx:'发送端',channel:'传输环境',rx:'接收端'};
    const $ = name => root.querySelector('#tt'+name);
    const all = (selector, box=root) => [...box.querySelectorAll(selector)];
    const option = (key,label) => `<option value="${esc(key)}">${esc(label)}</option>`;
    const options = obj => Object.entries(obj).map(([k,v])=>option(k,v)).join('');
    const button = (id,text,go=false) => `<button id="tt${id}" type="button" class="${go?'tt-go':''}">${text}</button>`;
    const picks = (group,items) => `<div class="tt-grid">${items.map(([key,label])=>
      `<label><input type="checkbox" name="${group}" value="${esc(key)}" checked>${esc(label)}</label>`).join('')}</div>`;
    const picked = name => all(`[name="${name}"]:checked`).map(el=>el.value);
    const num = name => Number($(name).value);
    const pct = n => (100*n).toFixed(2)+'%';
    const faultName = id => id==='normal'?'正常链路':faults.find(f=>f.id===id)?.name||id;
    const meterName = id => instruments.find(i=>i.id===id)?.name||id;
    const blockName = kind => blocks.find(b=>b.kind===kind)?.label||kind;
    const weightsHTML = (name, values, limits) => `<div class="tt-grid">${Object.entries(scoreNames).map(([key,label])=>
      `<label>${label}${limits?' / '+esc(limits[key]):''}
         <input type="number" min="0" max="${esc(limits?limits[key]:100)}" step="${limits?'any':'1'}"
          name="${name}" data-key="${key}" value="${esc(values[key])}" required></label>`).join('')}</div>`;
    const points = group => Object.fromEntries(all(`[name="${group}"]`).map(el=>[el.dataset.key,Number(el.value)]));
    const total = values => +Object.values(values).reduce((a,b)=>a+b,0).toFixed(2);
    const chain = list => list.map(b=>blockName(b.kind)).join(' → ')||'保留基础接收机';
    const filename = text => String(text).replace(/[\\/:*?"<>|]/g,'_').slice(0,80);
    const binder = (title,body) => `<section class="dt-leaf dt-notes"><div class="dt-title"><span class="dt-stamp">谛听</span><h3>${title}</h3></div>${body}</section>`;
    const record = (title,body) => `<section class="dt-leaf dt-record"><div class="dt-heading"><h3>${title}</h3></div>${body}</section>`;
    let source, publication, batch, keys=[], submissions=[];
    let index=0;

    root.innerHTML=`
      <nav class="tt-tabs" aria-label="教师工作台">
        ${button('AuthorTab','出题与分发')}${button('GradeTab','批量评阅')}${button('StatsTab','班级分析')}
      </nav>
      <div id="ttAuthor" class="dt-book">
        ${binder('编写实训任务',`
          <label>题目来源<select id="ttCase">
            ${cases.map(c=>option(c.id,c.id+'  '+c.title)).join('')}
            ${option('custom','自定义故障组合')}${option('random','随机出题')}
          </select></label>
          <div class="tt-row">${button('Convert','从当前积木工程出题')}<small>支持 BPSK 和 QPSK</small></div>
          <p class="tt-note">提取信源、码元率、干扰和接收积木，使用导频、Hamming 与 CRC 帧。</p>
          <p id="ttSource" class="tt-chain" hidden></p>
          <div class="tt-grid">
            <label class="tt-line">学生题名<input type="text" id="ttTitle" maxlength="64" placeholder="使用默认题名"></label>
            <label class="tt-line">任务目标<textarea rows="2" id="ttGoal" maxlength="300" placeholder="使用默认目标"></textarea></label>
            <label>难度<select id="ttLevel">${levels.map((l,i)=>option(i+1,l)).join('')}</select></label>
            <label>教学模式<select id="ttMode">${options(modes)}</select></label>
          </div>
          <h4>故障条件</h4>
          <div class="tt-grid">
            <label>总帧数<input id="ttFrames" type="number" min="2" max="16" value="8" required></label>
            <label>复现种子<input id="ttSeed" type="number" min="0" max="2147483647" placeholder="自动生成"></label>
          </div>
          <div id="ttRandom" hidden>
            <label>每题随机抽取<select id="ttFaultCount">${options({1:'1 种故障',2:'2 种故障',3:'3 种故障'})}</select></label>
            <details><summary>抽取范围</summary>${picks('choices',faults.map(f=>[f.id,f.name]))}</details>
          </div>
          <div id="ttFixed">
            <p id="ttAuto" class="tt-chain"></p>
            <div id="ttEvents"></div>
            <div class="tt-row">${button('Edit','调整故障和时间')}${button('Add','＋ 注入故障')}${button('Normal','正常对照')}</div>
          </div>`)}
        ${record('实训与验收设置',`
          <div class="tt-grid">
            <label>可用提示<select id="ttHints">${options({0:'关闭',1:'一级',2:'二级',3:'三级'})}</select></label>
            <label>提交上限 0 为不限<input type="number" id="ttAttempts" min="0" max="100" value="1" required></label>
          </div>
          <details><summary>可用仪器</summary>${picks('instruments',instruments.map(i=>[i.id,i.name]))}</details>
          <details><summary>维修区域与可调参数</summary>
            <p class="tt-note">勾选允许拼接的积木与可调整的参数，保留其余初始积木。</p>
            ${blocks.map(b=>`<div class="tt-event"><label><input type="checkbox" name="allowed" value="${esc(b.kind)}" checked>${esc(b.label)}</label>
              ${picks('editable',Object.entries(b.params).map(([k,p])=>[b.kind+'.'+k,p.label]))}</div>`).join('')}
          </details>
          <details id="ttRubric"><summary>评分权重 <output id="ttTotal">100</output> / 100</summary>
            ${weightsHTML('weights',weights)}
            <p class="tt-note">维修与复验权重同时设为 0 时，按纯辨识任务出题。</p>
            <div class="tt-row">${button('Identify','纯辨识权重')}${button('Defaults','恢复默认权重')}</div>
          </details>
          <h4>生成变式</h4>
          <div class="tt-row">
            <label>题目份数<input type="number" min="1" max="64" required id="ttCount" value="1"></label>
            ${button('Publish','验题并生成',true)}
          </div>
          <p class="tt-note" id="ttCheck" role="status">每份题目保留独立采样与复验数据。</p>
          <div id="ttDistribute" hidden>
            <label>选择分发编号<select id="ttVariant"></select></label>
            <div id="ttSheet"></div>
            <div class="tt-row">${button('Preview','学生视角')}${button('Student','下载学生题目',true)}
              ${button('Directory','批量保存题目')}</div>
            <div class="tt-row">${button('Key','保存教师答案包')}${button('ReviewNow','转到评阅 →')}</div>
            <small>教师答案包用于复验整批作答，请单独保管。</small>
          </div>`)}
      </div>
      <div id="ttGrade" class="dt-book" hidden>
        ${binder('批量评阅',`
          <p>选择教师答案包与学生提交文件，按题号配对，使用独立样本复验。</p>
          <div class="tt-row">${button('Keys','选取教师答案包')}<span id="ttKeyCount">0 份</span>
            <input id="ttKeyFiles" type="file" accept=".json" multiple hidden></div>
          <div class="tt-row">${button('Answers','选择学生提交')}<span id="ttAnswerCount">0 / 64 份</span>
            <input id="ttFiles" type="file" accept=".json" multiple hidden></div>
          <div class="tt-row">${button('Evaluate','批量复验',true)}${button('Restore','打开评阅记录')}
            <input id="ttRecord" type="file" accept=".json" hidden></div>
          <p id="ttProgress" role="status" class="tt-note"></p>
          <div id="ttResults" hidden>
            <div id="ttRoster"></div>
            <div class="tt-row">${button('Save','保存评阅记录')}${button('Csv','成绩 CSV')}${button('Analytics','班级分析 →')}</div>
          </div>`)}
        ${record('作答与复核',`<div id="ttStudentDetail"><p>复验后选择学生，核对判断、证据和维修过程。</p></div>`)}
      </div>
      <div id="ttStats" class="dt-book" hidden></div>`;

    function open(page) {
      for (const id of ['Author','Grade','Stats']) {
        $(id).hidden=id!==page;
        $(id+'Tab').setAttribute('aria-pressed',String(id===page));
      }
      root.scrollTop=0;
    }
    for (const page of ['Author','Grade','Stats']) $(page+'Tab').onclick=()=>open(page);
    function action(name,run) {
      $(name).onclick=async()=>{
        status('');
        $(name).disabled=true;
        try { await run(); }
        catch (e) { error(e); }
        finally { $(name).disabled=false; }
      };
    }
    function valid(box) {
      return !all('input,select,textarea',box).some(el=>{
        if (el.closest('[hidden]') || el.checkValidity()) return false;
        el.closest('details')?.setAttribute('open','');
        el.reportValidity();
        return true;
      });
    }

    function invalidate() {
      publication=null;
      $('Distribute').hidden=true;
      $('Check').textContent='每份题目保留独立采样与复验数据。';
    }
    function setMode() {
      const exam=$('Mode').value==='exam';
      $('Hints').value=exam?0:3;
      $('Attempts').value=exam?1:0;
    }
    function updateTotal() {
      const n=total(points('weights'));
      $('Total').textContent=n;
      $('Total').toggleAttribute('data-alert',n!==100);
    }
    function selectCase() {
      invalidate();
      source=null;
      $('Source').hidden=true;
      const id=$('Case').value, c=cases.find(item=>item.id===id);
      $('Level').value=c?.level||1;
      $('Fixed').hidden=id==='random';
      $('Random').hidden=id!=='random';
      $('Events').replaceChildren();
      $('Auto').textContent='预设故障  '+(c?.faults.map(faultName).join(' + ')||'正常链路');
      editState(!c);
    }
    function editState(editing) {
      $('Auto').hidden=editing;
      $('Edit').hidden=editing;
      $('Add').hidden=!editing;
      $('Add').disabled=$('Events').childElementCount>=faults.length;
      if (editing && !$('Events').childElementCount) {
        $('Auto').hidden=false;
        $('Auto').textContent='正常链路';
      }
    }
    function inject(event) {
      const list=$('Events');
      const f=event?faults.find(item=>item.id===event.id):faults.find(item=>!pickedFaults().includes(item.id));
      const row=document.createElement('div');
      row.className='tt-event';
      row.innerHTML=`
        <div class="tt-row"><label>故障类型<select data-event="id">${faults.map(item=>option(item.id,item.name)).join('')}</select></label>
          <button type="button">移除</button></div>
        <div class="tt-grid">
          <label>起始帧<input data-event="start" type="number" min="1" max="${num('Frames')}" required value="${event?.start||1}"></label>
          <label>结束帧<input data-event="end" type="number" min="1" max="${num('Frames')}" required value="${event?.end||num('Frames')}"></label>
          <label>强度设置<select data-event="mode">${options({fixed:'指定强度',range:'区间随机',auto:'自动选取'})}</select></label>
          <label><span data-unit></span><input data-event="value" type="number" step="any" required></label>
          <label hidden>区间下限<input data-event="min" type="number" step="any" required></label>
          <label hidden>区间上限<input data-event="max" type="number" step="any" required></label>
        </div><small></small>`;
      const field=key=>row.querySelector('[data-event="'+key+'"]');
      const updateMode=()=>{
        field('value').parentElement.hidden=field('mode').value!=='fixed';
        for(const k of ['min','max'])field(k).parentElement.hidden=field('mode').value!=='range';
      };
      function updateFault(item,value=item.value) {
        row.querySelector('[data-unit]').textContent='强度 '+item.unit;
        for (const k of ['min','max','value']) {
          field(k).step=item.id==='coding'?'1':'any';
          field(k).min=item.min;
          field(k).max=item.max;
          field(k).value=k==='value'?value:item[k];
        }
        row.querySelector('small').textContent=locations[item.location]+'  '+item.min+' 至 '+item.max+' '+item.unit+'  '+item.symptom;
      }
      field('id').value=f.id;
      updateFault(f,event?.value);
      field('mode').onchange=updateMode;
      field('id').onchange=()=>updateFault(faults.find(item=>item.id===field('id').value));
      row.querySelector('button').onclick=()=>{row.remove();editState(true);invalidate();};
      list.append(row);
      editState(true);
      invalidate();
    }
    const pickedFaults=()=>all('[data-event="id"]').map(el=>el.value);
    $('Case').onchange=selectCase;
    $('Mode').value='exam';
    $('Mode').onchange=setMode;
    $('Author').oninput=()=>{invalidate();updateTotal();};
    $('Frames').onchange=()=>{
      for (const el of all('[data-event="start"],[data-event="end"]')) {
        if (el.value===el.max && el.dataset.event==='end') el.value=num('Frames');
        el.max=num('Frames');
      }
    };
    $('Edit').onclick=()=>{
      const items=cases.find(c=>c.id===$('Case').value).faults;
      const half=Math.floor(num('Frames')/2);
      items.forEach((id,i)=>inject(id==='burst'?{id,start:half,end:half+1}:{id,start:1+i*half}));
      editState(true);
      invalidate();
    };
    $('Add').onclick=()=>inject();
    $('Normal').onclick=()=>{$('Events').replaceChildren();editState(true);invalidate();};
    function setWeights(values) {
      for(const el of all('[name="weights"]')) el.value=values[el.dataset.key];
      updateTotal();invalidate();
    }
    $('Defaults').onclick=()=>setWeights(weights);
    $('Identify').onclick=()=>setWeights({diagnosis:50,evidence:40,control:0,repair:0,validation:0,reflection:10});
    action('Convert',async()=>{
      const {config}=await api('convert',{program:program()});
      $('Case').value='custom';
      selectCase();
      source=config;
      $('Frames').value=config.frames;
      $('Source').hidden=false;
      $('Source').textContent=`${config.scheme.toUpperCase()}  ${config.symbol_rate} Bd  接收区  ${chain(config.initial)}`;
      config.faults.forEach(inject);
    });
    function configuration() {
      const id=$('Case').value;
      const config={...source,case_id:id==='custom'?'01':id,level:num('Level'),frames:num('Frames'),
        mode:$('Mode').value,hints:num('Hints'),max_attempts:num('Attempts'),weights:points('weights'),
        allowed_blocks:picked('allowed'),instruments:picked('instruments'),
        locked_params:all('[name="editable"]:not(:checked)').map(el=>el.value)};
      if($('Seed').value!=='')config.seed=num('Seed');
      for(const field of ['Title','Goal']){
        const value=$(field).value.trim();
        if(value) config[field.toLowerCase()]=value;
      }
      if(total(config.weights)!==100) {
        $('Rubric').open=true;
        throw Error('请将六项权重总和调整为 100 分。');
      }
      if(id==='random') {
        config.choices=picked('choices');
        config.fault_count=num('FaultCount');
        if(config.choices.length<config.fault_count)throw Error('请在抽取范围中勾选更多故障。');
      } else if($('Edit').hidden) {
        config.faults=all('.tt-event',$('Events')).map(row=>{
          const p=Object.fromEntries(all('[data-event]',row).map(el=>[el.dataset.event,el.value]));
          if(+p.start>+p.end)throw Error('起始帧应早于或等于结束帧。');
          if(p.mode==='range'&&+p.min>+p.max)throw Error('强度区间下限应小于或等于上限。');
          const value=p.mode==='fixed'?{value:+p.value}:p.mode==='range'?{min:+p.min,max:+p.max}:{};
          return {id:p.id,start:+p.start,end:+p.end,...value};
        });
      }
      return config;
    }
    function sheet(){
      const i=num('Variant'), task=publication.tasks[i], spec=publication.key.assignments[i].spec;
      $('Sheet').innerHTML=`<h4>${esc(task.title)}</h4><p>${esc(task.goal)}</p>
        <p class="tt-chain">${esc(task.scheme.toUpperCase())}  ${task.frames} 帧  ${modes[task.mode]}  ${levels[task.level-1]}<br>接收区  ${esc(chain(task.initial))}</p>
        <details><summary>核对教师答案</summary><p>种子 ${esc(spec.seed)}\n${esc(describe(spec.faults))}</p>
          <p>参考接收链  ${esc(chain(spec.solution))}</p></details>`;
    }
    action('Publish',async()=>{
      if (!valid($('Author')))return;
      const config=configuration(), count=num('Count');
      invalidate();
      $('Check').textContent='正在检验参考方案与复验样本…';
      $('Author').inert=true;
      try {
        publication=await api('publish',{config,count});
        $('Check').textContent=publication.check;
        $('Distribute').hidden=false;
        $('Variant').innerHTML=publication.tasks.map((t,i)=>option(i,`${i+1}  ${t.id}`)).join('');
        $('Directory').hidden=count===1||!window.showDirectoryPicker;
        sheet();
        $('Distribute').scrollIntoView({block:'nearest'});
      } catch (e) {
        $('Check').textContent=e.message;
        throw e;
      } finally { $('Author').inert=false; }
    });
    $('Variant').onchange=sheet;
    $('Preview').onclick=()=>preview(publication.tasks[num('Variant')]);
    const studentFile = (t,i) => `实训题目-${String(i+1).padStart(2,'0')}-${filename(t.id)}.json`;
    $('Student').onclick=()=>{
      const i=num('Variant'), task=publication.tasks[i];
      download(studentFile(task,i),task);
    };
    action('Directory',async()=>{
      const tasks=publication.tasks;
      const folder=await window.showDirectoryPicker({mode:'readwrite'});
      for (const [i,t] of tasks.entries()){
        const handle=await folder.getFileHandle(studentFile(t,i),{create:true});
        const stream=await handle.createWritable();
        await stream.write(JSON.stringify(t));await stream.close();
      }
      $('Check').textContent=`已将 ${tasks.length} 份题目写入 ${folder.name}。`;
    });
    $('Key').onclick=()=>download('教师答案包-'+filename(publication.tasks[0].id)+'.json',publication.key);

    function showFiles(){
      $('KeyCount').textContent=keys.length+' 个答案包';
      $('AnswerCount').textContent=submissions.length+' / 64 份';
      $('Evaluate').disabled=!keys.length||!submissions.length;
    }
    $('ReviewNow').onclick=()=>{keys=[publication.key];showFiles();open('Grade');};
    function importJSON(trigger,field,type,accept,max=64) {
      $(trigger).onclick=()=>$(field).click();
      $(field).onchange=async()=>{
        status('');
        const files=[...$(field).files];
        $(field).value='';
        if (!files.length) return;
        try {
          if(files.length>max) throw Error(`每批可选择 ${max} 份文件。`);
          const values=await Promise.all(files.map(f=>read(f)));
          if(values.some(v=>v.schema!==type))throw Error('文件类型有误，请重新选择。');
          accept(values);
          showFiles();
        } catch(e) {error(e);}
      };
    }
    importJSON('Keys','KeyFiles','diting-training-key-1',values=>{keys=values;});
    importJSON('Answers','Files','diting-training-submission-1',values=>{submissions=values;});
    importJSON('Restore','Record','diting-training-class-1',([value])=>{
      loadBatch(value);
      $('Progress').textContent='已恢复评阅记录，可继续复核。';
    },1);
    action('Evaluate',async()=>{
      $('Progress').textContent='正在重放提交方案，计算各项分数…';
      $('Grade').inert=true;
      try {
        const result=await api('grade',{key:keys,submissions});
        loadBatch({schema:'diting-training-class-1',...result});
        $('Progress').textContent=`已复验 ${result.reviews.length} 份作答。`;
      } catch(e) {
        $('Progress').textContent=e.message;
        throw e;
      } finally { $('Grade').inert=false; }
    });
    function loadBatch(result) {
      batch=result;index=0;
      $('Results').hidden=false;
      renderList();
      renderStudent();
      renderStats();
    }
    function renderList(){
      $('Roster').innerHTML=`<div class="tt-scroll"><table>
        <thead><tr><th>学生</th><th>实得</th><th>复验</th><th>用时</th></tr></thead>
        <tbody>${batch.reviews.map((r,i)=>`<tr><td><button data-review="${i}" type="button" class="${index===i?'tt-go':''}">${esc(r.student)}</button></td>
          <td>${esc(r.score)}</td><td>${esc(r.validation.passed)} / ${esc(r.validation.total)}</td><td>${esc(r.answer.elapsed)} 秒</td></tr>`).join('')}</tbody>
      </table></div>`;
    }
    $('Roster').onclick=e=>{
      const button=e.target.closest('[data-review]');
      if (!button) return;
      index=Number(button.dataset.review);
      all('[data-review]').forEach(el=>el.classList.toggle('tt-go',button===el));
      renderStudent();
    };
    $('Save').onclick=()=>download('通信实训评阅记录.json',batch);
    $('Analytics').onclick=()=>open('Stats');
    $('Csv').onclick=()=>{
      const rows=[['任务编号','学生','原始分','总分',...Object.values(scoreNames),'通过组数','复验组数','作答秒数','提交次数','使用提示','教师评语']];
      for(const r of batch.reviews) rows.push([r.id,r.student,r.auto_score??r.score,r.score,
        ...Object.keys(scoreNames).map(k=>r.scores[k]),r.validation.passed,r.validation.total,r.answer.elapsed,r.answer.attempts,r.answer.hints,r.comment||'']);
      const cell=value=>{
        const text=String(value);
        return '"'+(/^\s*[=+@-]/.test(text)?"'":'')+text.replaceAll('"','""')+'"';
      };
      download('通信实训成绩.csv','\ufeff'+rows.map(row=>row.map(cell).join(',')).join('\r\n'));
    };
    const describe = items => items.map(f=>
      `${faultName(f.id)}  ${locations[f.location||faults.find(item=>item.id===f.id).location]}  第 ${f.start} 至 ${f.end} 帧`+
      (f.confidence!=null?'  置信度 '+f.confidence+'%':'  '+Number(f.value.toPrecision(5))+' '+faults.find(item=>item.id===f.id).unit)).join('\n')||'正常链路';
    function renderStudent() {
      const r=batch.reviews[index], a=r.answer;
      $('StudentDetail').innerHTML=`
        <strong>${esc(r.student)}</strong> <small>${esc(r.id)}</small>
        <h4>学生判断</h4><p>${esc(describe(a.guesses))}</p>
        <div class="tt-chain">${esc(chain(a.blocks))}</div>
        <h4>故障与参考方案</h4><p>${esc(describe(r.faults))}</p>
        <div class="tt-chain">${esc(chain(r.solution))}</div>
        <p>BER  ${pct(r.baseline.ber)} → ${pct(r.repaired.ber)}  参考 ${pct(r.reference.ber)}</p>
        <details><summary>取证、对照与总结  ${a.evidence.length} 条证据</summary>
          ${a.evidence.map(e=>`<div class="tt-event"><strong>${esc(meterName(e.instrument))}  ${e.frame?'第 '+esc(e.frame)+' 帧':'整段'}</strong>
            <p>${esc(chain(e.blocks))}</p><p>${esc(e.note)} ${esc(e.claim)}</p>
            ${chart(e.plot)}
            <small>导频 EVM ${Number(e.metrics.evm_percent).toFixed(2)}%　锁定率 ${pct(e.metrics.lock_rate)}　CRC 通过率 ${pct(e.metrics.crc_rate)}</small>
          </div>`).join('')}
          <h4>单变量对照</h4><p>${esc(a.control)}</p><h4>实验总结</h4><p>${esc(a.reflection)}</p>
        </details>
        <details><summary>回放操作  ${a.history.length} 步</summary>
          ${a.history.length?`<label>时间线<input id="ttMoment" type="range" min="0" max="${a.history.length-1}" value="0"></label>
            <p class="tt-chain" id="ttStep"></p><div class="tt-row">${button('Back','上一步')}${button('Next','下一步')}</div>`:'本次作答共 0 步'}
        </details>
        <p class="tt-note">${esc(r.feedback)}</p>
        <h4>复核得分 <output id="ttScore">${esc(r.score)}</output> / 100</h4>
        ${weightsHTML('scores',r.scores,r.weights)}
        <label>教师评语<textarea id="ttComment" rows="2" maxlength="2000">${esc(r.comment||'')}</textarea></label>
        <div class="tt-row">${button('Apply','保存复核',true)}${button('Reveal','导出揭晓包')}${button('Report','下载实训报告')}</div>
        <p role="status" id="ttSaved"></p>`;
      if(a.history.length) {
        const step=i=>{
          const h=a.history[i];
          $('Moment').value=i;
          $('Step').textContent=`第 ${i+1} 步  ${h.time} 秒  ${h.event}`+(h.blocks?'\n'+chain(h.blocks):'');
          $('Back').disabled=i===0;
          $('Next').disabled=i===a.history.length-1;
        };
        $('Moment').oninput=()=>step(num('Moment'));
        $('Back').onclick=()=>step(num('Moment')-1);
        $('Next').onclick=()=>step(num('Moment')+1);
        step(0);
      }
      const dirty=()=>{
        $('Score').textContent=total(points('scores'));
        $('Saved').textContent='请保存本次复核后再导出。';
        $('Reveal').disabled=$('Report').disabled=true;
      };
      all('[name="scores"],#ttComment').forEach(el=>el.oninput=dirty);
      $('Apply').onclick=()=>{
        if(!valid($('StudentDetail')))return;
        r.auto_score??=r.score;
        r.scores=points('scores');
        r.score=total(r.scores);
        r.comment=$('Comment').value.trim();
        $('Saved').textContent='已更新本次评阅，保存评阅记录可带走全班成绩。';
        $('Reveal').disabled=$('Report').disabled=false;
        renderList();renderStats();
      };
      $('Reveal').onclick=()=>download('揭晓-'+filename(r.student)+'-'+filename(r.id)+'.json',r);
      action('Report',()=>report(r));
    }
    function bars(entries,format=String,limit=Math.max(1,...entries.map(([,n])=>n))) {
      return entries.map(([key,num])=>`<div class="tt-bar"><span>${esc(key)}</span>
        <i style="--amount:${100*num/limit}%"></i><span>${esc(format(num))}</span></div>`).join('')||'<p class="tt-note">暂无记录</p>';
    }
    function matrix(confusion) {
      const ids=[...new Set([...Object.keys(confusion),...Object.values(confusion).flatMap(row=>Object.keys(row))])];
      return `<div class="tt-scroll"><table class="tt-matrix"><thead><tr><th>实际 ＼ 判断</th>
        ${ids.map(id=>`<th scope="col">${esc(faultName(id))}</th>`).join('')}</tr></thead>
        <tbody>${Object.entries(confusion).map(([a,row])=>`<tr><th scope="row">${esc(faultName(a))}</th>
          ${ids.map(b=>`<td style="background:${row[b]?(a===b?'#1bc6a134':'#f48e5150'):'transparent'}">${esc(row[b]||0)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
    }
    function edits(row) {
      let previous, count=0;
      for (const event of row.answer.history) {
        if (!event.blocks) continue;
        const snapshot=JSON.stringify(event.blocks);
        if (previous && previous!==snapshot) count++;
        previous=snapshot;
      }
      return count;
    }
    function renderStats(){
      if(!batch){
        $('Stats').innerHTML=binder('班级分析','<p>先在批量评阅中复验全班作答，或打开已有评阅记录。</p>')+
          record('班级记录','<p>复验后可查看各知识点的正确率、混淆矩阵与共性问题。</p>');
        return;
      }
      const {stats:s,reviews}=batch;
      const mean=f=>reviews.reduce((sum,row)=>sum+f(row),0)/reviews.length;
      $('Stats').innerHTML=binder('班级实训记录',`
        <strong>${reviews.length} 份作答  平均 ${mean(r=>r.score).toFixed(2)} 分  类型全对 ${pct(s.accuracy)}</strong>
        <p>平均用时 ${Math.round(s.mean_elapsed)} 秒  提交 ${s.mean_attempts.toFixed(1)} 次  接收链调整 ${mean(edits).toFixed(1)} 步</p>
        <h4>平均误码率</h4>${bars([['维修前',s.mean_ber_before],['维修后',s.mean_ber_after]],pct,Math.max(.0001,s.mean_ber_before,s.mean_ber_after))}
        <h4>故障类型识别率</h4>${bars(s.knowledge.map(k=>[faultName(k.id)+'  '+k.correct+'/'+k.count,k.accuracy]),pct,1)}
        <h4>各项平均得分率</h4>${bars(Object.entries(scoreNames).filter(([k])=>mean(r=>r.weights[k])>0)
          .map(([k,name])=>[name,mean(r=>r.scores[k])/mean(r=>r.weights[k])]),pct,1)}`)+
      record('误判与仪器取证',`
        <h4>故障混淆矩阵</h4>${matrix(s.confusion)}
        <small>每行表示实际故障，每列表示学生判断。绿色为正确次数，橙色为混淆次数。</small>
        <h4>仪器取证次数</h4>${bars(Object.entries(s.instruments).map(([id,n])=>[meterName(id),n]).sort((a,b)=>b[1]-a[1]))}
        <h4>自动评阅中的常见问题</h4>${bars(Object.entries(s.errors).sort((a,b)=>b[1]-a[1]))}`);
    }
    selectCase();setMode();showFiles();renderStats();open('Author');
  }
};
