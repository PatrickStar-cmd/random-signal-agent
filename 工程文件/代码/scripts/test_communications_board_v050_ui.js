/* Exercise board selection, source mapping and real-device result handling with controlled USB responses. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = ['communication-board-hardware.js','communication-board-lab.js','communication-board-workspace.js','communication-board-experiments.js','communication-joint-measure.js','communication-joint.js','communication-board.js']
  .map(file=>fs.readFileSync(path.join(__dirname, '../web',file), 'utf8')).join('\n');

function fixture(hostname = 'localhost') {
  const fields = new Map(), cards = new Map(), events = new Map(), calls = [];
  class Element {
    constructor() {
      this.dataset = {}; this.value = ''; this.hidden = false; this.disabled = false;
      this.rows = []; this.attrs = {}; this.classes = new Set();
      this.classList = {add:k=>this.classes.add(k), remove:k=>this.classes.delete(k),
        toggle:(k,on)=>on?this.classes.add(k):this.classes.delete(k)};
    }
    set id(v) {this._id=v;fields.set(v,this);}
    get id() {return this._id;}
    set innerHTML(html) {
      this.html=html;
      this.rows = [...html.matchAll(/data-board-block="([^"]+)"/g)].map(m=>{
        const el=new Element();el.dataset.boardBlock=m[1];return el;
      });
      if (html.includes('<option')) this.value=/<option value="([^"]*)"/.exec(html)[1];
    }
    get innerHTML(){return this.html || '';}
    after() {}
    closest(){return null;}
    focus() {}
    reportValidity(){return true;}
    scrollIntoView(){this.located=true;}
    setAttribute(k,v){this.attrs[k]=v;}
    removeAttribute(k){delete this.attrs[k];}
    querySelector(){return null;}
    querySelectorAll(selector){return selector==='[data-cm-id]'?[...cards.values()]:selector==='[data-board-block]'?this.rows:[];}
    addEventListener(name,fn){events.set(name,fn);}
  }
  function byId(id) {if(!fields.has(id)){const el=new Element();el.id=id;}return fields.get(id);}
  const field = name=>byId('cmBoard'+name);
  field('Panel').hidden=true;field('Language').value='cpp';field('Target').value='pico';
  const root=new Element(); root.dataset.mobilePane='chain';
  const board_capabilities=Object.fromEntries(['pico','pico_w','esp32s3','nucleo_f446re','arduino_nano_esp32'].map(name=> {
    const basic=['cpp','micropython'], radio=['pico_w','esp32s3'].includes(name)?basic:[];
    return [name,{wifi:radio,ble:radio,uart:basic,single:basic,wave:basic,module:basic}];
  }));
  const state={catalog:{board_capabilities,presets:{}},selectedId:'s',program:{blocks:[{id:'s',kind:'source'},{id:'z',kind:'sink'}]},busy:false,
    definitions:{source:{label:'信源'},sink:{label:'信宿'}}};
  for(const b of state.program.blocks){const e=new Element();e.dataset.cmId=b.id;cards.set(b.id,e);}
  const sample=(board,language)=>({language,board,experiment:'uart',entry_file:'main',files:{main:'input\noutput',notes:'readme'},
    source_map:{s:{file:'main',start:1,end:1},z:{file:'main',start:2,end:2}},
    steps:[{id:'s',label:'信源'},{id:'z',label:'信宿'}],expected:{nodes:{s:[1,0],z:[1,0]}}});
  let response=async(name,body)=>{
    if(name==='generate')return sample(body.board,body.language);
    if(name==='devices')return {devices:[{id:'serial:A',kind:'serial',label:'COM8'},{id:'bootsel:B',kind:'bootsel',label:'RPI-RP2'}],tools:{serial:true}};
    if(name==='build')return {build_id:'fw-1',filename:'board.uf2',size:1024};
    if(name==='deploy')return {status:'written'};
    if(name==='run')return {device_id:body.device_id,status:'timeout',nodes:{s:[1,0]},metrics:{compared_bits:0,ber:null,bit_errors:0,received_frames:0,expected_frames:1,lost_frames:1}};
  };
  let confirmation=true, ui;
  const prompts=[], waits=[], saved=new Map();
  const runtime={window:{confirm:s=>{prompts.push(s);return confirmation;},localStorage:{
    getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v),removeItem:k=>saved.delete(k)
  }},location:{hostname},TextDecoder,document:{createElement:()=>new Element()},
    matchMedia:()=>({matches:false}),setTimeout:(fn,ms)=>{if(ms===750){waits.push(ms);fn();}return 1;},clearTimeout(){},
    fetch:async(url,options)=>{
      const name=url.split('/board-')[1],body=JSON.parse(options.body);calls.push({name,body});
      const data=await response(name,body);
      return {ok:!data.error, status:data.error?400:200, json:async()=>data};
    }};
  vm.runInNewContext(source,runtime);
  const core={root,byId,get:()=>state,esc:v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'),setBusy(v){state.busy=v;ui.buttons();},
    selectBlock(id){state.selectedId=id;events.get('cm-select')();}};
  ui=runtime.window.createCommunicationBoard(core,{meta:()=>({}),documentValue:()=>({document_schema:2,program:state.program})});
  byId('cmBoardOpen').onclick();
  return {field,ui,state,calls,cards,sample,core,prompts,waits,generate:()=>field('Generate').onclick(),
    setResponse:v=>response=v,allow:v=>confirmation=v};
}
test('block selection and source rows link both ways and alternate files remain selectable',async()=>{
  const f=fixture();await f.generate();
  assert.equal(f.field('NodeTitle').textContent,'信源 输出');
  const rows=f.field('Code').rows;assert.equal(rows[0].classes.has('selected'),true);
  f.field('Code').onclick({target:{closest:()=>rows[1]}});
  assert.equal(f.state.selectedId,'z');assert.equal(f.cards.get('z').located,true);
  assert.equal(rows[1].classes.has('selected'),true);
  f.field('File').value='notes';f.field('File').onchange();assert.match(f.field('Code').innerHTML,/readme/);
  f.core.selectBlock('s');assert.equal(f.field('File').value,'main');
});
test('new targets supersede pending source requests and failed nodes are located',async()=>{
  const f=fixture();let release;
  f.setResponse(()=>new Promise(resolve=>release=resolve));const first=f.generate();
  f.field('Target').value='pico_w';f.field('Language').value='micropython';f.ui.render();
  f.setResponse(async()=>({error:'调整该积木',block_ids:['s']}));await f.generate();
  release(f.sample('pico','cpp'));await first;
  assert.equal(f.field('Source').hidden,true);assert.equal(f.field('Status').textContent,'调整该积木');
  assert.match(f.field('Issues').innerHTML,/定位 信源/);assert.equal(f.cards.get('s').classes.has('cm-board-issue'),true);
  assert.equal(f.calls.at(-1).body.language,'micropython');assert.equal(f.calls.at(-1).body.board,'pico_w');
});
test('C++ uses a selected boot drive and matching build then measures through a serial port',async()=>{
  const f=fixture();await f.generate();await f.field('Refresh').onclick();
  f.field('Device').value='bootsel:B';f.field('Device').onchange();assert.equal(f.field('Deploy').disabled,true);
  await f.field('Build').onclick();assert.equal(f.field('Deploy').disabled,false);
  assert.match(f.field('Firmware').href,/fw-1$/);assert.equal(f.field('Measure').disabled,true);
  f.allow(false);await f.field('Deploy').onclick();assert.equal(f.calls.some(c=>c.name==='deploy'),false);
  f.allow(true);await f.field('Deploy').onclick();
  assert.equal(f.calls.find(c=>c.name==='deploy').body.build_id,'fw-1');
  f.field('Device').value='serial:A';f.field('Device').onchange();
  assert.equal(f.field('Deploy').disabled,true);assert.equal(f.field('Measure').disabled,false);
  await f.field('Measure').onclick();
  assert.match(f.field('Status').textContent,/超时/);assert.match(f.field('Metrics').innerHTML,/无可比较数据/);
  assert.equal(f.field('Actual').textContent,'1 0');
  f.core.selectBlock('z');assert.equal(f.field('Actual').textContent,'本次未收到样本');
  f.field('Device').value='bootsel:B';f.field('Device').onchange();
  assert.equal(f.field('Result').hidden,true);assert.equal(f.field('Actual').textContent,'待板端实测');
});
test('MicroPython selects the right interpreter and changing project clears measurements and firmware',async()=>{
  const f=fixture();await f.generate();await f.field('Refresh').onclick();await f.field('Build').onclick();
  f.field('Language').value='micropython';f.field('Target').value='pico_w';f.ui.render();
  assert.equal(f.field('Firmware').hidden,true);await f.generate();
  f.field('Device').value='serial:A';f.field('Device').onchange();
  assert.equal(f.field('Build').hidden,true);assert.match(f.field('FirmwareHelp').href,/RPI_PICO_W\//);
  assert.equal(f.field('Deploy').textContent,'上传程序');assert.equal(f.field('Deploy').disabled,false);
  await f.field('Measure').onclick();assert.equal(f.field('Result').hidden,false);
  f.state.program.blocks[0].params={pattern:'01'};f.ui.invalidate();
  assert.equal(f.field('Result').hidden,true);assert.equal(f.field('Source').hidden,true);
});
test('remote users can generate and download code while device calls stay local',async()=>{
  const f=fixture('example.test');await f.generate();await f.field('Refresh').onclick();
  assert.equal(f.calls.some(c=>c.name==='devices'),false);assert.equal(f.field('Build').disabled,true);
  assert.equal(f.field('Export').disabled,false);assert.match(f.field('Tools').textContent,/本地工作台/);
});
test('an unsuccessful regeneration discards the previous source and firmware',async()=>{
  const f=fixture();await f.generate();await f.field('Build').onclick();
  f.setResponse(async()=>({error:'无法生成当前工程'}));await f.generate();
  assert.equal(f.field('Source').hidden,true);assert.equal(f.field('Export').disabled,true);
  assert.equal(f.field('Firmware').hidden,true);assert.equal(f.field('Build').disabled,true);
});

test('QPSK keeps both axes and shows the chosen symbol before and after a measurement',async()=>{
  const f=fixture();
  const s=Math.SQRT1_2;
  const base=f.sample('pico','cpp');
  const iq=[[s,s],[s,-s],[-s,-s],[-s,s]];
  base.steps[0]={id:'s',kind:'mod_qpsk',label:'QPSK 调制',format:'iq'};
  base.experiment='qpsk';base.expected.nodes.s=iq;
  f.setResponse(async name=>name==='generate'?base:
    name==='devices'?{devices:[{id:'serial:A',kind:'serial',label:'COM8'}],tools:{}}:
    {device_id:'serial:A',nodes:{s:iq,z:[1,0]},status:'ok',matches_reference:true,
      metrics:{compared_bits:2,bit_errors:0,ber:0,received_frames:1,lost_frames:0,expected_frames:1}});
  await f.generate();
  f.field('Index').value=4;f.field('Index').onchange();
  assert.equal(f.field('Symbols').hidden,false);
  assert.match(f.field('ReferenceDetail').textContent,/I = -0.707107  Q = 0.707107  判决比特 10/);
  assert.equal(f.field('MeasuredDetail').textContent,'待板端实测');
  await f.field('Refresh').onclick();f.field('Device').value='serial:A';f.field('Device').onchange();
  await f.field('Measure').onclick();
  assert.match(f.field('MeasuredDetail').textContent,/判决比特 10/);
  assert.match(f.field('Scatter').innerHTML,/绿点 板端/);
});

test('Hamming displays the received codeword, syndrome and recovered data',async()=>{
  const f=fixture(),base=f.sample('pico','cpp');
  base.steps[1]={id:'z',kind:'hamming_decode',label:'Hamming 译码',format:'bits'};
  base.expected={nodes:{s:[0,1,1,0,1,1,1],z:[1,0,1,1]},syndromes:{z:[5]}};
  f.setResponse(async()=>base);await f.generate();f.core.selectBlock('z');
  assert.match(f.field('ReferenceDetail').textContent,/收到 0110111  综合征 5  纠正第 5 位  数据 1011/);
});

test('UTF-8 text is decoded from the selected node bits including the sink',async()=>{
  const f=fixture(),base=f.sample('pico','cpp');
  const bits=Array.from(Buffer.from('你好，Pico'),byte=>byte.toString(2).padStart(8,'0')).join('').split('').map(Number);
  f.state.program.blocks[0].kind='text';f.state.definitions.text={category:'source',label:'文本信源'};
  base.steps[0].kind='text';base.steps[1].kind='sink';base.expected.nodes={s:bits,z:bits};
  f.setResponse(async()=>base);await f.generate();f.core.selectBlock('z');
  assert.equal(f.field('ReferenceDetail').textContent,'你好，Pico');
  assert.equal(f.field('MeasuredDetail').textContent,'待板端实测');
});

test('dual deployment binds each build to its own role and compares the reported UART frame', async()=>{
  const f=fixture(), base=f.sample('pico','cpp');
  f.state.program.blocks.splice(1,0,{id:'link',kind:'uart_link'});
  for(const [role,name] of [['tx','pico'],['rx','esp32s3']]){
    f.field(role+'Target').value=name;
    f.field(role+'Language').value='cpp';
  }
  const ep={source_map:{},files:{}};
  const pair={...base, experiment:'link', endpoints:{tx:ep,rx:ep}};
  const ports=[{id:'B',family:'pico',kind:'bootsel',label:'BOOTSEL'},
    {id:'P',family:'pico',kind:'serial',label:'P USB'},
    {id:'E',family:'esp32s3',kind:'serial',label:'E USB'}];
  f.setResponse(async(name,body)=>{
    if(name==='generate')return pair;
    if(name==='devices')return {tools:{esp_idf:true},devices:ports};
    if(name==='build')return {build_id:body.role,filename:'board.bin',size:123};
    if(name==='deploy')return {status:'written'};
    return {status:'crc_error',device_ids:body.device_ids,nodes:{},matches_reference:false,
      frame:{sequence:5,rx_sequence:5,crc_ok:false,crc16:0x1111,sent:[1,0],received:[0,0],status:'crc_error'},
      metrics:{received_frames:0,expected_frames:1,lost_frames:1,compared_bits:0,bit_errors:0,ber:null}};
  });
  await f.generate();
  assert.equal(f.field('SingleTargets').hidden,true);
  assert.equal(f.calls.at(-1).body.targets.rx.board,'esp32s3');
  await f.field('Refresh').onclick();
  f.field('rxDevice').value='E';f.field('rxDevice').onchange();
  await f.field('rxBuild').onclick(); await f.field('rxDeploy').onclick();
  const write=f.calls.find(c=>c.name==='deploy').body;
  assert.equal(write.role,'rx');assert.equal(write.device_id,'E');assert.equal(write.build_id,'rx');
  assert.equal(f.field('txDeploy').disabled,true);
  f.field('txDevice').value='P';f.field('txDevice').onchange();
  assert.equal(f.field('Measure').disabled,false);await f.field('Measure').onclick();
  assert.match(f.field('Frame').innerHTML,/CRC 错误  0x1111/);
  assert.match(f.field('Frame').innerHTML,/接收  0 0/);
  f.field('rxTarget').value='pico';f.field('rxTarget').onchange();
  assert.equal(f.field('Result').hidden,true);
  f.field('rxDevice').value='P';f.field('rxDevice').onchange();await f.generate();
  assert.equal(f.field('Measure').disabled,true);
});

test('batch timeline selects the logical frame, exports its events and clears on edits', async()=>{
  const f=fixture(), ep={source_map:{},files:{}}, base=f.sample('pico','cpp');
  f.state.program.blocks.splice(1,0,{id:'link',kind:'uart_link'});
  const option={disabled:false};
  f.field('BatchSource').querySelector=()=>option;
  const frame={index:1,sequence:65535,attempts:2,delivered:true,confirmed:true,
    delivery_attempt:1,source_hex:'80',sink_hex:'80',events:[
      {role:'rx',attempt:1,event:'drop_ack',ms:1},{role:'tx',attempt:1,event:'timeout',ms:51},
      {role:'rx',attempt:2,event:'duplicate',ms:53},{role:'tx',attempt:2,event:'acked',ms:54}]};
  const second={...frame,index:2,sequence:0,attempts:1,events:[]};
  const batch={frames:[frame,second],metrics:{first_success_rate:1,delivery_rate:1,received_frames:2,
    expected_frames:2,attempts:3,retransmissions:1,duplicates:1,crc_errors:0,confirmed_frames:2,
    exhausted_frames:0,ber:0,bit_errors:0,compared_bits:2,goodput_bps:30}};
  f.setResponse(async()=>({...base,experiment:'link',batch_config:{arq:1},batch_reference:batch,endpoints:{tx:ep,rx:ep}}));
  await f.generate();
  assert.equal(f.field('Batch').hidden,false);assert.equal(option.disabled,true);
  assert.match(f.field('BatchMetrics').innerHTML,/参考有效吞吐率/);
  assert.match(f.field('BatchEvents').innerHTML,/识别重复帧/);
  f.field('BatchGrid').onclick({target:{closest:()=>({dataset:{batchIndex:'1'}})}});
  assert.match(f.field('BatchSelected').textContent,/第 2 帧  序号 0/);
  let csv;
  f.core.download=(name,data)=>{csv=data;};
  f.field('BatchCsv').onclick();
  assert.equal(csv.charCodeAt(0),65279);
  assert.equal(csv.trimEnd().split('\r\n').length,3);
  assert.match(csv,/电脑参考,1,65535,2,1,1,1,80,80,.+drop_ack/);
  f.state.program.blocks[1].params={arq:0};f.ui.invalidate();
  assert.equal(f.field('Batch').hidden,true);
});

function onlineFixture() {
  const f=fixture(), ep={source_map:{},files:{}};
  f.state.program.blocks.splice(1,0,{id:'link',kind:'uart_link'});
  f.field('BatchSource').querySelector=()=>({disabled:false});
  f.field('SweepSource').value='reference';
  const steps=[{id:'s',kind:'mod_qpsk',label:'QPSK 调制'},{id:'link',kind:'uart_link'},
    {id:'d',kind:'demod_qpsk'},{id:'z',kind:'conv_decode',label:'卷积码译码'}];
  f.online=body=>{
    const settings={snr:6,frames:2,trace_frame:1,...body.settings};
    const trace={index:settings.trace_frame || 1,attempt:1,errors:[2],timings_us:{z:17},
      nodes:{s:[[.7,.7]],link:[[.6,.6]],d:[0,1],z:[0,1]},viterbi:{z:[[2,1,3,0]]}};
    const metrics={expected_frames:settings.frames,received_frames:settings.frames,first_success_rate:1,
      delivery_rate:1,attempts:settings.frames,retransmissions:0,fer:1,ber:.5,evm_percent:14};
    const frames=[1,2].map(index=>({index,attempts:1,sequence:index,delivered:true,events:[]}));
    const controls=['snr','frames','trace_frame'].map(key=>({key,label:key,type:'number',
      min:key==='frames'?1:-1,max:100,step:1,value:settings[key]}));
    return {...f.sample('pico','cpp'),artifact_id:'online',online:true,steps,settings,controls,
      endpoints:{tx:ep,rx:ep},batch_reference:{frames,metrics,trace:settings.trace_frame===-1?null:trace}};
  };
  f.setResponse(async(_,body)=>f.online(body));
  return f;
}

test('joint inspection uses the selected attempt and retains the original probe',async()=>{
  const f=onlineFixture(),el=f.field;
  await f.generate();
  await el('Reference').onclick();
  el('BatchGrid').onclick({target:{closest:()=>({dataset:{batchIndex:'1'}})}});
  assert.match(el('VerifyHint').textContent,/第 2 帧/);
  const captured=f.ui.currentRecord();
  assert.equal(captured.selection.index,2);
  assert.equal(captured.selection.attempt,1);
  assert.equal(captured.reference.trace.index,1);
  el('TraceFrame').onclick();
  assert.equal(f.ui.currentRecord().selection,undefined);
  assert.equal(captured.selection.index,2);
});

test('the front-end model keeps the board panel in simulation mode',()=>{
  const f=fixture();
  f.state.program.blocks.splice(1,0,{id:'model',kind:'tx_identified_model'});
  f.ui.render();
  assert.match(f.field('Status').textContent,/载入原工程/);
  assert.equal(f.field('Generate').disabled,true);
  assert.equal(f.field('Source').hidden,true);
});

test('online controls use the captured frame and preserve probe detail and source in an offline record',async()=>{
  const f=onlineFixture(), el=f.field;
  await f.generate();
  el('LiveTab').onclick();
  el('Controls').oninput({target:{dataset:{runtime:'snr'},value:'4'}});
  el('TraceAt').value='2';el('TraceAt').oninput();
  await el('Reference').onclick();
  assert.equal(f.calls.at(-1).body.settings.snr,4);
  assert.equal(f.calls.at(-1).body.settings.trace_frame,2);
  assert.match(el('TraceErrors').textContent,/错误位.*2/);
  assert.match(el('TraceSteps').innerHTML,/17 μs/);
  assert.match(el('TraceSteps').innerHTML,/发射 EVM 14\.2857%/);
  assert.match(el('TracePlots').innerHTML,/发射点.*扰动后.*判决点/);
  el('TraceSteps').onclick({target:{closest:()=>({dataset:{traceId:'z'}})}});
  assert.match(el('ReferenceDetail').textContent,/2 \/ 1 \/ 3 \/ 0/);
  let saved;
  f.core.download=(_,raw)=>{saved=raw;};
  el('Pack').onclick();
  assert.equal(JSON.parse(saved).settings.snr,4);
  const before=f.calls.length;
  await el('ReplayFile').onchange({target:{files:[{text:async()=>saved}]}});
  el('ReplayNode').value='z';el('ReplayNode').onchange();el('LocateTrace').onclick();
  assert.match(el('ReplayCode').textContent,/output/);
  assert.equal(f.calls.length,before);
  el('ExitReplay').onclick();
  el('TraceMode').value='performance';el('TraceMode').onchange();
  await el('Reference').onclick();
  assert.match(el('TraceTitle').textContent,/仅含帧统计/);
});

test('sweep stops between groups, resumes pending values and retries only failures',async()=>{
  const f=onlineFixture(), el=f.field, values=[];
  await f.generate();
  el('AnalysisTab').onclick();
  assert.equal(el('SweepKey').value,'snr');
  assert.equal(el('SweepValues').value.split(',').length,11);
  el('SweepValues').value='0, 2, 4';
  f.setResponse(async(_,body)=>{
    values.push(body.settings.snr);
    assert.equal(body.settings.frames,100);
    if(values.length===1)el('Stop').onclick();
    if(values.length===2)return {error:'测试超时'};
    return f.online(body);
  });
  await el('SweepStart').onclick();
  assert.match(el('SweepStatus').textContent,/已停止/);
  assert.equal(el('SweepResume').hidden,false);
  await el('SweepResume').onclick();
  assert.match(el('SweepStatus').textContent,/失败 1/);
  assert.equal(el('SweepRetry').hidden,false);
  await el('SweepRetry').onclick();
  assert.deepEqual(values,[0,2,4,2]);
  assert.match(el('SweepStatus').textContent,/完成 3 \/ 3/);
  assert.equal((el('Chart').innerHTML.match(/<circle/g)||[]).length,3);
  let raw;
  f.core.download=(_,data)=>{raw=data;};
  el('SweepCsv').onclick();
  assert.match(raw,/误码率 BER.*平均重传次数.*EVM/);
  el('SweepJSON').onclick();
  await el('ReplayFile').onchange({target:{files:[{text:async()=>raw}]}});
  assert.match(el('SweepStatus').textContent,/离线回放/);
});

test('wireless selection allows C++ and MicroPython, then enables PlatformIO one-click upload',async()=>{
  const f=fixture(), el=f.field;
  const link={id:'u',kind:'uart_link',params:{medium:1,radio_port:49550}};
  f.state.program.blocks.splice(1,0,link);
  f.state.definitions.uart_link={params:{
    medium:{type:'select',label:'介质',choices:[0,1],choice_labels:{0:'UART',1:'Wi-Fi'}},
    radio_port:{label:'UDP 端口',type:'integer',min:1,max:65535}
  }};
  const project={...f.sample('pico','cpp'),endpoints:{tx:{source_map:{}},rx:{source_map:{}}},
    hardware:{label:'Wi-Fi UDP',pins:{tx:'UDP 49550'},guide:['准备 rs_wifi.json']}};
  f.setResponse(async(name,body)=>{
    if(name==='generate')return project;
    if(name==='devices')return {tools:{platformio:true},devices:[
      {id:'A',kind:'serial',family:'arduino_nano_esp32',label:'Nano'},
      {id:'B',kind:'serial',family:'nucleo_f446re',label:'Nucleo'}]};
    if(name==='build')return {build_id:'pio-'+body.role,filename:'firmware.bin',size:2000};
    if(name==='deploy')return {status:'written'};
  });
  f.ui.render();await f.generate();
  assert.equal(el('txTarget').value,'pico_w');assert.equal(el('rxTarget').value,'esp32s3');
  for(const role of ['tx','rx']){
    assert.equal(el(role+'Language').disabled,false);
    el(role+'Language').value='cpp';
  }
  assert.match(el('PinsGuide').innerHTML,/UDP 49550/);
  link.params.medium=0;
  f.ui.render();
  el('txTarget').value='arduino_nano_esp32';el('txTarget').onchange();
  el('rxTarget').value='nucleo_f446re';el('rxTarget').onchange();
  await f.generate();await el('Refresh').onclick();
  assert.equal(el('txLanguage').value,'cpp');assert.equal(el('rxLanguage').disabled,true);
  assert.match(el('Tools').textContent,/PlatformIO/);
  assert.doesNotMatch(el('txDevice').innerHTML,/Nucleo/);
  el('txDevice').value='A';el('txDevice').onchange();
  assert.equal(el('txDeploy').textContent,'编译并烧录');
  f.allow(false);await el('txDeploy').onclick();assert(!f.calls.some(c=>c.name==='build'));
  f.allow(true);await el('txDeploy').onclick();
  const deploy=f.calls.find(c=>c.name==='deploy').body;
  assert.equal(deploy.device_id,'A');assert.equal(deploy.build_id,'pio-tx');
  assert.equal(deploy.targets.tx.board,'arduino_nano_esp32');
  assert.equal(el('txFirmware').textContent,'下载 BIN');
});

test('PWM capture supports one or two boards, a zero-based ADC cursor, receiver metrics and replay',async()=>{
  const f=fixture(), el=f.field, wave={id:'wave',kind:'wave_link',params:{dual:false}};
  f.state.program.blocks.splice(1,0,wave);
  const samples=[[0,0],[.1,-.1],[.6,-.3],[.7,-.7]];
  const trace={index:1,attempt:1,nodes:{s:[1],wave:samples,z:[1]},wave:{
    samples,sent:samples,rate:50,sps:4,offset:2,locked:true,score:.97,clipped:0,
    frequency_hz:.5,phase_deg:25,gain:.8,evm_before:24,evm_after:3,taps:[[1,0],[.1,-.3]]
  }};
  const project={...f.sample('pico','cpp'),online:true,steps:f.state.program.blocks,
    expected:{trace,nodes:trace.nodes,metrics:{ber:0,compared_bits:1}}};
  f.setResponse(async()=>project);f.ui.render();await f.generate();
  assert.equal(el('SingleTargets').hidden,false);
  assert.equal(el('Wave').hidden,false);
  assert.equal((el('WavePlot').innerHTML.match(/<polyline/g)||[]).length,4);
  assert.match(el('WavePlot').innerHTML,/同步点 n = 2/);
  assert.match(el('WaveSample').textContent,/10 ms.*0.6.*-0.3/);
  el('WaveCursor').value='0';el('WaveCursor').oninput();
  assert.match(el('WaveSample').textContent,/n = 0/);
  el('WaveLocate').onclick();assert.match(el('WaveSample').textContent,/n = 2/);
  assert.match(el('WaveMetrics').innerHTML,/0.5 Hz.*25°/);
  assert.match(el('WaveEvm').innerHTML,/24%.*3%/);
  assert.equal(el('WaveFilter').hidden,false);
  let raw;f.core.download=(_,data)=>{raw=data;};el('Pack').onclick();
  await el('ReplayFile').onchange({target:{files:[{text:async()=>raw}]}});
  assert.equal(el('ReplayBanner').hidden,false);assert.match(el('WavePlot').innerHTML,/接收 ADC/);
  el('ExitReplay').onclick();el('CodeTab').onclick();
  wave.params.dual=true;f.ui.render();await f.generate();
  assert.equal(el('PairTargets').hidden,false);
  assert.equal(f.calls.at(-1).body.targets.tx.board,'pico');
});

test('dual retry keeps a completed Pico after BOOTSEL becomes serial, revalidates builds and polls the handshake',async()=>{
  const f=onlineFixture(), el=f.field;
  el('rxTarget').value='pico';el('txTarget').value='esp32s3';
  el('txLanguage').value=el('rxLanguage').value='cpp';
  f.ui.render();
  let boot=true,fail=true,checks=0,builds=0,port='A';
  const writes=[];
  f.setResponse(async(action,body)=>{
    if(action==='generate'){
      const p=f.online(body);
      p.endpoints={rx:{artifact_id:'rxone'},tx:{artifact_id:'txone'}};
      return p;
    }
    if(action==='devices')return {tools:{},devices:[
      {kind:'serial',family:'esp32s3',id:port,label:'ESP',serial_number:'ESP-SN'},
      boot?{kind:'bootsel',id:'boot',label:'Pico'}:{kind:'serial',family:'pico',id:'B',label:'Pico',serial_number:'PICO-SN'}
    ]};
    if(action==='build'){
      assert(el('Trigger').disabled && el('Period').disabled);
      return {build_id:++builds,filename:'image',size:123};
    }
    if(action==='deploy'){
      writes.push([body.role,body.build_id]);
      if(body.role==='rx')boot=false;
      else if(fail){fail=false;return {error:'写入失败'};}
      return {status:'written'};
    }
    if(action==='check'){
      assert.deepEqual(body.device_ids,{tx:port,rx:'B'});
      if(++checks===1)return {error:'等待端口'};
      return {ok:checks>=3,checks:[]};
    }
  });
  await f.generate();await el('Refresh').onclick();
  const select=(r,value)=>{el(r+'Device').value=value;el(r+'Device').onchange();};
  select('tx','A');select('rx','boot');
  await el('AllBuild').onclick();await el('AllDeploy').onclick();
  assert.match(el('Status').textContent,/写入失败/);
  select('rx','B');
  assert.match(el('AllDeploy').textContent,/仅更新 TX/);
  await el('AllDeploy').onclick();
  assert.deepEqual(writes,[['rx',3],['tx',4],['tx',5]]);
  assert.equal(f.prompts.length,2);
  assert.match(f.prompts[0],/接收端.*Pico.*rxone\n发送端.*ESP.*txone/);
  assert.doesNotMatch(f.prompts[1],/接收端/);
  assert.equal(checks,3);assert.equal(f.waits.length,3);
  assert.equal((el('Roles').innerHTML.match(/已同步/g)||[]).length,2);
  port='C';await el('Reconnect').onclick();
  assert.equal(el('txDevice').value,'C');assert.equal(checks,4);
});

test('wave sessions freeze on a missing trigger, resume, compare and export the selected frame',async()=>{
  const f=fixture(),el=f.field;
  f.state.program.blocks.splice(1,0,{id:'w',kind:'wave_link',params:{dual:false}});
  const samples=[[0,0],[.6,-.3],[.7,-.7]];
  const indices=[];
  f.setResponse(async(name,body)=>{
    const i=body.capture?.index;
    if(i)indices.push([i,body.settings.seed,body.capture.trigger]);
    const wave={samples,sent:samples,rate:50,sps:4,offset:1,locked:true,score:.97,clipped:0,
      frequency_hz:0,phase_deg:0,gain:1,evm_before:24,evm_after:3,taps:[],
      window:{start:0,end:3,triggered:i!==2,trigger_index:i===2?null:1}};
    const trace={wave,nodes:{s:[1],w:samples,z:[1]}};
    return {...f.sample('pico','cpp'),online:true,artifact_id:'scope',steps:f.state.program.blocks,
      controls:[{key:'seed',label:'seed',type:'number',min:1,max:100,step:1,value:1}],
      expected:{trace,nodes:trace.nodes,metrics:{fer:0,ber:0,compared_bits:1,bit_errors:0,evm_percent:3}}};
  });
  f.ui.render();await f.generate();
  for(const [key,value] of Object.entries({Count:3,Gap:0,Trigger:'level',Level:.3,Pre:1,Length:3}))el('Capture'+key).value=value;
  el('Freeze').checked=true;
  await el('CaptureRef').onclick();
  assert.match(el('CaptureSummary').textContent,/2 \/ 3 帧  已暂停/);
  assert.match(el('CaptureStats').innerHTML,/平均 EVM.*3%.*异常帧.*1/);
  el('PinA').onclick();
  await el('Continue').onclick();
  assert.deepEqual(indices,[[1,1,'level'],[2,2,'level'],[3,3,'level']]);
  assert.equal(el('Continue').hidden,true);
  el('CaptureGrid').onclick({target:{dataset:{frame:'0'}}});el('PinB').onclick();
  assert.match(el('Delta').innerHTML,/B − A.*EVM/);
  let html;
  f.core.download=(_,data)=>{html=data;};
  el('ABReport').onclick();
  assert.match(html,/设备与接线.*积木与参数.*测量数据.*接收采样波形.*工程源码.*input/s);
  el('ExitReplay').onclick();assert(el('Captures').hidden);
});

test('preflight and algorithm navigation follow regenerated source files and reveal changes',async()=>{
  const f=fixture(),el=f.field;
  let n=0;
  f.setResponse(async()=>({...f.sample('pico','cpp'),artifact_id:'file'+(++n),
    preflight:{endpoints:{single:{buffer_bytes:1024,trace_count:16,trace_limit:4096,pins:'GP0'}}},
    algorithms:{s:{file:'tx/filter',start:1,end:1,input_count:2,count:4,description:'上采样'}},
    files:{main:'input\noutput','tx/filter':'interp '+n}}));
  await f.generate();
  assert.match(el('Resources').innerHTML,/GP0.*1.0 KiB.*16 \/ 4096/);
  assert.match(el('Signature').textContent,/输入 2 → 输出 4  上采样/);
  el('Algorithm').onclick();assert.equal(el('File').value,'tx/filter');
  el('Search').value='OUTPUT';el('Search').oninput();el('Find').onclick();
  assert.match(el('SearchInfo').textContent,/main  L2/);
  await f.generate();el('Diff').onclick();
  assert.match(el('Changes').innerHTML,/<del>interp 1<\/del><ins>interp 2/);
});

test('firmware syntax coloring escapes C++ and Python tokens and keeps mapped line numbers',async()=>{
  const f=fixture(),el=f.field;
  const files={'main.cpp':'const char* p="<tag>"; /* a\nb */','main.py':'def demo():\n    return "# value" # <tag>'};
  f.setResponse(async()=>({...f.sample('pico','cpp'),entry_file:'main.cpp',files,
    source_map:{s:{file:'main.cpp',start:1,end:1},z:{file:'main.py',start:2,end:2}}}));
  await f.generate();
  for(const id of ['s','z']){
    f.core.selectBlock(id);
    const html=el('Code').innerHTML;
    assert.match(html,/cm-syntax-keyword.*cm-syntax-string.*cm-syntax-comment/);
    assert.doesNotMatch(html,/<tag>/);assert.match(html,/&lt;tag&gt;/);
    assert.equal((html.match(/data-line=/g)||[]).length,2);
    assert.equal(el('Code').rows[0].dataset.boardBlock,id);
    assert(el('Code').rows[0].classes.has('selected'));
  }
});
