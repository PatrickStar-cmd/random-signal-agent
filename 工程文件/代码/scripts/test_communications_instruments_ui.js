const assert=require('node:assert/strict');
global.window={};
require('../web/communication-measurements.js');
require('../web/communication-instruments-v063.js');
require('../web/communication-instruments.js');
const {observations,outputs,csv,parseCSV}=window.CommunicationMeasurements;

const row=(id,kind,count=512)=>({id,kind,count,domain:'复基带符号',sample_rate:1000,i:[1],q:[0]});
const tx=row('encoder','mod_qpsk'),channel=row('channel','awgn'),rx=row('rx','rx_equalizer');
const rows=[tx,channel,rx].map(o=>({...o,id:'linear/'+o.id,local_id:o.id,scope:'linear'}));
assert.equal(outputs(rows,'channel').b,rows[0]);
assert.equal(outputs([tx,channel],'linear/channel').b,tx);
assert.equal(outputs([tx,channel],'rx2/channel').a,undefined);
assert.equal(outputs([tx],tx.id).b,undefined);
assert.equal(outputs([tx,row('short','gain',511)],'short').b,undefined);

const graph={prefix:[tx,channel],branches:['rx1','rx2'].map(id=>({id,blocks:[rx]})),tail:[{id:'sink'}]};
const result=(...observations)=>({experience:{observations,job_id:'graph-run'}});
const graphResult={
  branches:graph.branches.map((_,i)=>({result:result(tx,channel,{...rx,i:[i]})})),
  merged_result:result(tx,channel,rx,row('merge-output','branch_merge'),row('sink','sink'))
};
const graphRows=observations([tx,channel,rx],{graph,graphResult});
assert.deepEqual(graphRows.map(r=>r.id),['shared/encoder','shared/channel','rx1/rx','rx2/rx','merge','tail/sink']);
assert.equal(outputs(graphRows,'rx',{graphActiveBranch:'rx2'}).a.i[0],1);
assert.equal(outputs(graphRows,'rx1/rx',{graphActiveBranch:'rx2'}).a.i[0],0);
assert.equal(outputs(graphRows,'rx2/rx').b.id,'shared/encoder');
assert.equal(outputs(graphRows,'merge').a.job_id,'graph-run');
assert.equal(outputs(graphRows,'tail/sink').a.id,'tail/sink');
assert.equal(observations(graphRows,{graph,graphResult}),graphRows);
assert.equal(observations([],{graph,graphResult}).length,0);

const options={scheme:'qpsk',sps:4,phase:2,frame_size:64};
for(const rate of [44100,null]){
  const channels=Array.from({length:4},(_,k)=>({label:'实测 I/Q, '+k,sample_rate:rate,i:[.5,-k-1,Math.PI],q:[-2.1,8.2,k]}));
  const data={channels,sample_rate:rate,count:3,offset:17000};
  const parsed=parseCSV(csv(data,options),'capture.csv',4096);
  assert.equal(parsed.length,4);
  for(const [k,s] of parsed.entries()){
    assert.deepEqual(s.i,channels[k].i);
    assert.deepEqual(s.q,channels[k].q);
    assert.equal(s.label,channels[k].label);
    assert.equal(s.sample_rate,rate);
    assert.equal(s.origin,17000);
    assert.equal(s.phase,2);
    assert.equal(s.scheme,'qpsk');
  }
}
const old=parseCSV('index,seconds,A_I,A_Q,B_I,B_Q\n10,0.25,1,2,3,4\n11,0.275,5,6,7,8');
assert.equal(old.length,2);
assert.deepEqual(old[1].q,[4,8]);
assert(Math.abs(old[0].sample_rate-40)<1e-9);
assert.equal(old[1].origin,10);
const time=parseCSV('time,a,b,c,d\n10,1,2,3,4\n10.125,5,6,7,8');
assert.equal(time.length,4);
assert.equal(time[0].sample_rate,8);
assert.equal(time[0].startTime,10);
assert.equal(parseCSV('I,Q\n1,2\n2,3','test',2400)[0].sample_rate,2400);
assert.throws(()=>parseCSV('index,a\n1,2\n3,4'),/采样序号/);
assert.throws(()=>parseCSV('time,a\n1,2\n3,4\n4,5'),/等间隔/);
const restored=parseCSV(csv({channels:time.map(ch=>({...ch,q:[0,0]})),count:2,sample_rate:8,offset:0,start_time:10},options),'saved.csv');
assert.equal(restored[0].startTime,10);
assert.equal(restored[0].sample_rate,8);
assert.deepEqual(restored[3].i,[4,8]);
const bench=window.CommunicationBench;
assert.deepEqual(bench.tools.map(t=>t[0]),Object.keys(bench.plots({})));
const fields={Threshold:'0.25',Baud:'9600',Parity:'odd',Taps:'8',Numerator:'0.25 0.5 0.25',Denominator:'1,-0.5'};
const values=bench.settings(id=>({value:fields[id],valueAsNumber:Number(fields[id])}));
assert.deepEqual(values.analysis,{threshold:.25,baud:9600,parity:'odd',taps:8,num:[.25,.5,.25],den:[1,-.5]});
const station=window.CommunicationStation;
assert.deepEqual(station.tools.map(t=>t[0]),Object.keys(station.plots({})));
assert.equal(8+bench.tools.length+station.tools.length,22);
const a=[2,4,6],b=[0,1,2], math=op=>station.mathTrace(op,a,b,2);
assert.deepEqual(math('add'),[2,5,8]);
assert.deepEqual(math('sub'),[2,3,4]);
assert.deepEqual(math('mul'),[0,4,12]);
assert.deepEqual(math('div'),[null,4,3]);
assert.deepEqual(math('diff'),[0,2,2]);
assert.deepEqual(math('integral'),[0,1.5,4]);
console.log('PASS scoped Scratch outputs, A/B matching, complex CSV round trips, 22 instruments and math traces');
