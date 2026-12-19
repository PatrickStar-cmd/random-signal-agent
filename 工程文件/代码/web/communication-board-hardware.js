/* Target selection follows the link block. Runtime values still come from the generator. */
window.createCommunicationBoardHardware = function(core, field) {
  'use strict';
  const {esc, get} = core;
  const names = {
    pico:'Pico', pico_w:'Pico W', esp32s3:'ESP32-S3 N8',
    nucleo_f446re:'STM32 Nucleo F446RE', arduino_nano_esp32:'Arduino Nano ESP32'
  };
  const platform = board => board==='nucleo_f446re' || board==='arduino_nano_esp32';
  const link = () => get().program?.blocks.find(b=>b.kind==='uart_link' || b.kind==='wave_link');
  const pair = () => link()?.kind==='uart_link' || !!link()?.params?.dual;
  const radio = () => [1,2].includes(link()?.params?.medium);
  const wave = () => link()?.kind==='wave_link';
  const locked = role => radio() || platform(field(role+'Target').value);
  const format = choice => names[choice.board]+' '+(choice.language==='cpp'?'C++':'MicroPython');
  const option = (value,label,disabled=false) => '<option value="'+esc(String(value))+'"'+
    (disabled?' disabled':'')+'>'+esc(label)+'</option>';
  const targets = ['', 'tx', 'rx'];
  const defaults = {tx:'pico',rx:'esp32s3','':'pico'};
  const selectable = board => radio() ? board==='pico_w' || board==='esp32s3' : !(wave() && platform(board));
  let selectedPreset='';

  function presetHint() {
    const preset = get().catalog?.presets[field('Preset').value];
    const hint = preset?.target ? format(preset.target) : preset?.targets ?
      format(preset.targets.tx)+' → '+format(preset.targets.rx) : '';
    field('PresetHint').textContent = hint ? '示例配置  '+hint : '';
    field('PresetHint').hidden = !hint || field('Presets').hidden || field('Preset').value===selectedPreset;
  }
  field('Preset').onchange = presetHint;
  function preset(key) {
    const value = get().catalog.presets[key];
    selectedPreset=key;
    if (key.startsWith('board_')) field('Preset').value = key;
    for (const role of targets) {
      const selected = role ? value.targets?.[role] : value.target;
      if (selected) {
        field(role+'Target').value = selected.board;
        field(role+'Language').value = selected.language;
      }
    }
    presetHint();
  }

  function normalize() {
    const kind = radio()?'radio':wave()?'wave':'serial';
    const pairMode = pair();
    let changed = false;
    for (const role of targets) {
      const target = field(role+'Target'), language = field(role+'Language');
      const active = !!role===pairMode;
      const board = target.value || defaults[role];
      const scope = active ? kind : 'serial';
      if (target.dataset.scope!==scope) {
        target.dataset.scope=scope;
        target.innerHTML=Object.entries(names).map(([key,label])=>option(key,label,active && !selectable(key))).join('');
        target.value=board;
      }
      if (!active) continue;
      if (!selectable(board)) {
        target.value=radio() ? role==='rx'?'esp32s3':'pico_w' : defaults[role];
        changed=true;
      }
      if (locked(role)) language.value=radio()?'micropython':'cpp';
    }
    return changed;
  }
  normalize();

  function config() {
    const item=link();
    const specs=get().definitions[item?.kind]?.params;
    if (!specs) return '';
    const keys = wave() ? ['dual'] : ['medium',...(item.params.medium===1?['radio_port']:item.params.medium===2?['radio_id']:[])];
    return keys.map(key=>{
      const spec = specs[key], value = item.params[key] ?? spec.default;
      const data=' data-link-param="'+key+'"';
      let control;
      if (key==='dual') {
        control='<select'+data+'>'+option(0,'单板回环')+option(1,'双板收发')+'</select>';
      } else if (spec.type==='select') {
        control='<select'+data+'>'+spec.choices.map(v=>option(v,String(spec.choice_labels[v]))).join('')+'</select>';
      } else {
        const attrs=spec.type==='text'?'type="text"':'type="number" min="'+spec.min+'" max="'+spec.max+'" step="1"';
        control='<input '+attrs+data+' value="'+esc(String(value))+'" required>';
      }
      return '<label>'+esc(key==='dual'?'PWM / ADC 信道':spec.label)+control+'</label>';
    }).join('');
  }
  field('LinkConfig').onchange = event => {
    const input=event.target, key=input.dataset.linkParam;
    if (!key || !input.reportValidity()) return;
    const block=link(), spec=get().definitions[block.kind].params[key];
    const value = key==='dual' ? input.value==='1' : spec.type==='text' ? input.value : Number(input.value);
    core.mutate(()=>{block.params[key]=value;},'已更新'+spec.label+'，重新构建后可观察结果。');
  };
  function showSettings(visible) {
    presetHint();
    const item=link(), container=field('LinkConfig');
    const signature=JSON.stringify(item);
    if (container.dataset.item!==signature) {
      container.dataset.item=signature;
      container.innerHTML=config();
      if (item) for (const select of container.querySelectorAll('select')) {
        const key=select.dataset.linkParam;
        const value=item.params[key] ?? get().definitions[item.kind].params[key].default;
        select.value=String(key==='dual'?Number(value):value);
      }
    }
    container.hidden=!visible || !container.innerHTML;
    const selected=(pair()?['tx','rx']:['']).map(role=>field(role+'Target').value);
    const platforms=[...new Set(selected.filter(platform))].map(board=>names[board]);
    field('PairTargets').dataset.platform=String(!!platforms.length);
    const hint=radio() ? 'Pico W 或 ESP32-S3 N8  双端 MicroPython' :
      wave() ? 'Pico、Pico W、ESP32-S3 N8  支持 C++ 与 MicroPython' :
      platforms.length ? platforms.join(' / ')+'  C++  PlatformIO' :
      item?.params?.medium===3 ? '外置无线模块  两端串口使用相同波特率' : '';
    field('TargetHint').textContent=hint;
    field('TargetHint').hidden=!visible || !hint;
  }

  function guide(info) {
    field('Hardware').hidden=!info;
    field('Wiring').hidden=!!info;
    if (!info) return;
    field('LinkName').textContent=info.label;
    const roles={tx:'发送端',rx:'接收端',single:'单板'};
    field('PinsGuide').innerHTML=Object.entries(info.pins || {}).filter(([,value])=>value)
      .map(([role,value])=>'<div><dt>'+roles[role]+'</dt><dd>'+esc(value)+'</dd></div>').join('');
    field('Guide').innerHTML=info.guide.map(text=>'<li>'+esc(text)+'</li>').join('');
  }
  function drawWave(data) {
    field('Wave').hidden=!data;
    if (!data) return;
    const {samples,sent,locked,offset,rate,sps,taps}=data;
    const value=(v,unit='')=>Number.isFinite(v)?Number(v.toPrecision(5))+unit:'—';
    const position=Number.isInteger(offset) && offset>=0 && offset<samples.length;
    const source=field('BatchSource').value==='device'?'板端回读':'电脑参考';
    field('WaveState').textContent=source+'  '+(locked?'已锁定':'同步失锁')+'  '+rate+' Baud  '+sps+' 点/符号';
    field('WaveState').dataset.locked=String(locked);
    const end=Math.max(samples.length,sent.length,2)-1;
    let peak=1;
    for (const stream of [sent,samples]) for (const [i,q] of stream) peak=Math.max(peak,Math.abs(i),Math.abs(q));
    const x=i=>Number((22+i*382/end).toFixed(2));
    const colors=['#6254ae','#127b71'];
    let svg='<text x="294" y="16" style="fill:'+colors[0]+'">━ I</text><text x="340" y="16" style="fill:'+colors[1]+'">━ Q</text>';
    function signal(values,center,label) {
      svg+='<text x="12" y="'+(center-40)+'">'+label+'  '+values.length+' 点</text>'+
        '<path d="M22 '+center+'H404" stroke="#90acbf"/>';
      for (const [axis,color] of colors.entries()) {
        const points=values.map((v,i)=>x(i)+','+(center-34*v[axis]/peak).toFixed(2)).join(' ');
        svg+='<polyline fill="none" stroke="'+color+'" stroke-width="1.4" points="'+points+'"/>';
      }
    }
    signal(sent,56,'发送 PWM');
    signal(samples,164,'接收 ADC');
    if (position && locked) {
      svg+='<path d="M'+x(offset)+' 129V204" stroke="#bf641f" stroke-width="4" stroke-dasharray="5 3"/>'+
        '<path d="M'+x(offset)+' 136l-5 -8h10z" fill="#bf641f"/>'+
        '<text x="245" y="124" style="fill:#965027">同步点 n = '+offset+'</text>';
    }
    svg+='<line id="cmBoardWaveLine" y1="129" y2="204" stroke="#243f60" stroke-width="1.5"/>'+
      '<text x="22" y="226">0</text><text x="210" y="226" text-anchor="middle">采样序号 n</text>'+
      '<text x="404" y="226" text-anchor="end">'+end+'</text>';
    field('WavePlot').innerHTML=svg;
    const cursor=field('WaveCursor');
    cursor.disabled=!samples.length;
    cursor.max=Math.max(0,samples.length-1);
    cursor.oninput=()=>{
      const index=Number(cursor.value), sample=samples[index];
      const tick=field('WaveLine');
      tick.setAttribute('x1',x(index));
      tick.setAttribute('x2',x(index));
      field('WaveSample').textContent=sample?'n = '+index+'  '+value(index*1000/(rate*sps),' ms')+
        '  I = '+value(sample[0])+'  Q = '+value(sample[1]):'等待 ADC 数据';
    };
    field('WaveLocate').disabled=!position || !locked;
    field('WaveLocate').onclick=()=>{cursor.value=offset;cursor.oninput();};
    cursor.value=position && locked?offset:0;
    cursor.oninput();
    const metrics=[
      ['同步相关值',value(data.score)],['同步采样序号',position && locked?String(offset):'—'],
      ['估计频偏',value(data.frequency_hz,' Hz')],['估计相偏',value(data.phase_deg,'°')],
      ['估计增益',value(data.gain)],['削顶采样数',value(data.clipped)]
    ];
    field('WaveMetrics').innerHTML=metrics.map(([label,v])=>'<div><dt>'+label+'</dt><dd>'+v+'</dd></div>').join('');
    const action=taps?.length?'均衡':'校正';
    const evm=[[action+'前 EVM',data.evm_before],[action+'后 EVM',data.evm_after]];
    const max=Math.max(...evm.map(([,n])=>n || 0)) || 1;
    field('WaveEvm').innerHTML=evm.map(([label,n])=>'<div>'+label+'<span style="width:'+
      (Number.isFinite(n)?100*n/max:0)+'%"></span><strong>'+value(n,'%')+'</strong></div>').join('');
    field('WaveFilter').hidden=!taps?.length;
    field('WaveTaps').innerHTML=(taps || []).map(([i,q])=>'<li>'+value(i)+(q<0?' − ':' + ')+value(Math.abs(q))+'j</li>').join('');
  }
  return {platform,pair,locked,normalize,preset,showSettings,guide,drawWave};
};
