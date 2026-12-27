/* The notebook reuses live analysis controls and their original event listeners. */
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  function spread(host, title, heading) {
    const book = document.createElement('div');
    book.className = 'dt-book';
    book.innerHTML = `<section class="dt-leaf dt-notes"><div class="dt-title"><span class="dt-stamp" aria-hidden="true">谛听</span><h3></h3></div></section>
      <section class="dt-leaf dt-record"><div class="dt-heading"><h3></h3></div></section>`;
    const [left, right] = book.children;
    left.querySelector('h3').textContent = title;
    right.querySelector('h3').textContent = heading;
    host.append(book);
    return {left, right};
  }
  function button(label, id, action) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    b.id = id;
    b.onclick = action;
    return b;
  }
  function printSheet(sheet) {
    sheet.classList.add('dt-printing');
    window.addEventListener('afterprint', () => sheet.classList.remove('dt-printing'), {once:true});
    window.print();
  }

  // The signal analysis books remain usable even when the communications catalog is offline.
  const reportPanel = el('reportPanel');
  const report = spread(reportPanel, '分析报告', '摘要与章节');
  report.left.append(reportPanel.querySelector('.wb-hint'), el('reportForm'), el('reportPicker'), el('reportStatus'));
  report.right.append(el('reportSummary'), el('reportDownload'));
  report.right.insertAdjacentHTML('beforeend', '<p class="dt-blank">预览后可核对章节、实验参数和统计结果。</p>');

  const comparison = el('comparisonPanel');
  const compare = spread(comparison, '跨实验对比', '观测记录');
  const actions = comparison.querySelector('.studio-actions');
  compare.left.append(comparison.querySelector('.studio-hint'), el('compareChoices'), actions, el('compareStatus'));
  compare.right.append(el('compareResult'));
  compare.right.insertAdjacentHTML('beforeend', '<p class="dt-blank">选择实验快照后，对比波形、频谱与测量值。</p>');
  const printCompare = button('打印对比页', 'dtComparePrint', () => printSheet(comparison));
  actions.append(printCompare, button('编写 PDF 报告 →', 'dtSignalReport', () => {
    window.dispatchEvent(new CustomEvent('workspace-navigate', {detail:'templates'}));
    el('wbPanel').open = reportPanel.open = true;
    reportPanel.scrollIntoView({block:'start'});
  }));
  const canPrint = () => printCompare.disabled = el('compareExport').disabled;
  new MutationObserver(canPrint).observe(el('compareExport'), {attributes:true, attributeFilter:['disabled']});
  canPrint();

  window.createCommunicationManual = ({root, get, esc, selectBlock}, {layout, report}) => {
    const dock = el('cmAnalysisDock');
    const tabs = dock.querySelector('[role=tablist]');
    const pages = Array.from(tabs.children);
    const current = () => pages.findIndex(b => b.getAttribute('aria-selected') === 'true');
    const toolbar = dock.querySelector('header > div');
    dock.querySelector('header h3').textContent = '实验手册';
    const edit = button('编排报告', 'cmManualReport', report.open);
    const print = button('打印当前页', 'cmManualPrint', () => printSheet(dock));
    toolbar.prepend(edit, print);
    const turn = offset => layout.showAnalysis(pages[current() + offset].dataset.analysis);
    const index = document.createElement('output');
    index.id = 'cmManualIndex';
    const prev = button('← 上一页', 'cmManualPrev', () => turn(-1));
    const next = button('下一页 →', 'cmManualNext', () => turn(1));
    const pageNav = document.createElement('div');
    pageNav.className = 'dt-page-nav';
    pageNav.append(prev, index, next);
    toolbar.before(pageNav);
    function showIndex() {
      const n = current();
      index.value = String(n + 1).padStart(2, '0') + ' / ' + String(pages.length).padStart(2, '0');
      prev.disabled = n === 0;
      next.disabled = n === pages.length - 1;
      print.disabled = pageNav.hidden = dock.querySelector('.cm-dock-body').hidden;
    }
    const changes = new MutationObserver(showIndex);
    changes.observe(tabs, {attributes:true, subtree:true, attributeFilter:['aria-selected']});
    changes.observe(dock.querySelector('.cm-dock-body'), {attributes:true, attributeFilter:['hidden']});
    showIndex();

    const overview = dock.querySelector('.cm-results');
    const {left, right} = spread(overview, '通信实验', '观测记录');
    left.insertAdjacentHTML('beforeend', `<div class="dt-chain">
      <div class="dt-flag">⚑ 传输链路</div>
      <div id="cmManualChain"></div></div>
      <div class="dt-conditions" id="cmManualProbe" hidden><span></span></div>
      <div class="dt-conditions"><span id="cmManualSettings"></span></div>`);
    const run = button('▶ 运行', 'cmManualRun', () => el('cmRun').click());
    el('cmManualSettings').after(run);
    left.append(overview.querySelector('.cm-trace'));
    right.querySelector('.dt-heading').insertAdjacentHTML('beforeend', '<span id="cmManualState"></span>');
    right.append(...overview.querySelectorAll('.cm-analysis-tabs'));
    const chart = document.createElement('div');
    chart.className = 'dt-chart';
    chart.append(el('cmAnalysisCanvas'));
    right.append(chart, el('cmAnalysisCaption'), el('cmAnalogWarnings'), el('cmMetrics'), el('cmBoardTimelineLink'));

    const chain = el('cmManualChain');
    const probe = el('cmManualProbe');
    const inspect = button('观察此处 →', 'cmManualInspect', () => {
      const select = el('cmProbeA');
      select.value = inspect.value;
      select.dispatchEvent(new Event('change'));
      layout.showAnalysis('signals');
    });
    probe.append(inspect);
    chain.onclick = e => {
      const b = e.target.closest('[data-manual-block]');
      if (b) selectBlock(b.dataset.manualBlock);
    };
    function markBlock() {
      const {selectedId, result, busy} = get();
      for (const b of chain.children) b.setAttribute('aria-pressed', String(b.dataset.manualBlock === selectedId));
      const values = result?.experience?.observations || [];
      const i = values.findIndex(v => v.id === selectedId);
      probe.hidden = i < 0;
      if (i >= 0) {
        const {label, domain, count} = values[i];
        probe.firstElementChild.textContent = `${label}   ${domain}   ${count}`;
        inspect.value = String(i);
        inspect.disabled = busy;
      }
    }
    function title() {
      left.querySelector('h3').textContent = el('cmDocumentName').value.trim() || '我的通信工程';
    }
    function render() {
      const {program, definitions, busy, compiled, result} = get();
      title();
      run.disabled = busy || !compiled;
      edit.disabled = busy;
      el('cmManualState').textContent = busy ? '处理中' : result ? '已运行' : compiled ? '已构建' : '草稿';
      const rate = result?.transport === 'analog' ? program.sample_rate + ' Hz' : program.symbol_rate + ' Baud';
      el('cmManualSettings').textContent = `种子 ${program.seed}   ${rate}`;
      chain.innerHTML = program.blocks.map(({id, kind, params}) => {
        const def = definitions[kind];
        const values = Object.entries(def.params).slice(0, 2).map(([key, spec]) => {
          const raw = params[key] ?? spec.default;
          const value = spec.type === 'boolean' ? (raw ? '开启' : '关闭') : spec.choice_labels?.[raw] ?? raw;
          if (key === 'data' || value == null || value === '') return '';
          const text = String(value);
          const unit = spec.label.endsWith('dB') ? ' dB' : '';
          return `<span title="${esc(spec.label)}">${esc(text.length > 24 ? text.slice(0, 24) + '…' : text)}${unit}</span>`;
        }).join('');
        return `<button type="button" class="dt-block dt-${def.category}" data-manual-block="${esc(id)}" ${busy?'disabled':''}>${esc(def.label)}${values}</button>`;
      }).join('');
      markBlock();
    }
    root.addEventListener('cm-state', render);
    root.addEventListener('cm-select', markBlock);
    el('cmDocumentName').addEventListener('input', title);
    render();
    window.openCommunicationManual = (id = 'overview') => {
      window.dispatchEvent(new CustomEvent('workspace-navigate', {detail:'communications'}));
      layout.showAnalysis(id);
      dock.scrollIntoView({block:'start'});
    };
  };
})();
