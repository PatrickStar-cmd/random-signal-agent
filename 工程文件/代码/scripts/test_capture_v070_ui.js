/* Slice a synthetic 1 GiB I/Q file without ever allocating the recording. */
const assert=require('node:assert/strict');
global.window={};
require('../web/communication-capture.js');
const {index,read}=window.CaptureWindows;

async function test(){
  const reads=[];
  const file={size:1024**3,name:'field.cf32',slice(a,b){
    assert.ok(b-a<=8192);
    reads.push([a,b]);
    return new Blob([Uint8Array.from({length:b-a},(_,j)=>(a+j)%239)]);
  }};
  const raw=index(file,null,'cf32_le'),offset=raw.stop-4096;
  const many=await read(raw,offset,512,8);
  assert.equal(reads.length,8);
  assert.equal(reads[0][0],file.size-4096*8);
  assert.equal(reads.at(-1)[1],file.size);
  const chunk=await read(raw,offset,1024,4);
  assert.equal(many.file.data,chunk.file.data);
  assert.equal(many.location.end,raw.stop);
  await assert.rejects(read(raw,0,65536,8),/262144/);

  const sample=Buffer.alloc(512*4);
  for(let j=0;j<512;j++)sample.writeInt16LE(j,j*4);
  const parts=[Buffer.alloc(4),sample.subarray(0,512),Buffer.alloc(8),sample.subarray(512),Buffer.alloc(2)];
  const record=Object.assign(new Blob(parts),{name:'river.sigmf-data'});
  const info=index(record,{global:{'core:datatype':'ci16_le','core:sample_rate':96000,'core:offset':100,'core:trailing_bytes':2},
    captures:[
      {'core:sample_start':100,'core:header_bytes':4,'core:frequency':6000},
      {'core:sample_start':228,'core:header_bytes':8,'core:frequency':6000},
      {'core:sample_start':356,'core:global_index':420,'core:frequency':6000},
      {'core:sample_start':484,'core:global_index':548,'core:frequency':8000}],
    annotations:[{'core:sample_start':230,'core:label':'pilot'},{'core:sample_start':356,'core:sample_count':40,'core:label':'data'}]});
  const first=await read(info,100,128,4);
  assert.equal(first.file.sample_rate,96000);
  assert.equal(first.location.end,356);
  assert.equal(first.location.boundary,true);
  assert.deepEqual(first.location.marks,[{start:230,end:356,label:'pilot'}]);
  assert.deepEqual(Buffer.from(first.file.data,'base64'),sample.subarray(0,1024));
  const second=await read(info,356,256);
  assert.equal(second.location.stream,420);
  assert.equal(second.location.gap,64);
  assert.equal(second.location.end,484);
  assert.equal(second.location.marks[0].label,'data');
  assert.deepEqual(Buffer.from(second.file.data,'base64'),sample.subarray(1024,1536));
  const last=await read(info,484,128);
  assert.equal(last.file.center_hz,8000);
  assert.equal(last.location.boundary,false);
  console.log('PASS 1 GiB local slicing, SigMF headers, offset, annotations, gaps and retuning');
}
test().catch(e=>{console.error(e);process.exitCode=1});
