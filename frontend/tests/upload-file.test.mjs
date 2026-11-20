import test from 'node:test';
import assert from 'node:assert/strict';
import {uploadFile} from '../src/upload-file.ts';

function upload(t){
  let xhr;
  class TestRequest{
    upload={};
    constructor(){xhr=this}
    open(method,url){assert.equal(method,'POST');assert.equal(url,'/upload')}
    send(form){assert.equal(form.get('file').name,'demo.csv')}
  }
  const previous=globalThis.XMLHttpRequest;
  globalThis.XMLHttpRequest=TestRequest;
  t.after(()=>{if(previous)globalThis.XMLHttpRequest=previous;else delete globalThis.XMLHttpRequest});
  const updates=[];
  const result=uploadFile('/upload',new File(['hello'],'demo.csv'),p=>updates.push(p),()=>updates.push('processing'));
  return {xhr,updates,result};
}

test('reports measured multipart bytes, coalesces updates and leaves 100% for processing',async t=>{
  const {xhr,updates,result}=upload(t);
  for(const loaded of [123,124,960,1000]){
    xhr.upload.onprogress({lengthComputable:true,total:1000,loaded});
  }
  xhr.upload.onload();
  xhr.upload.onprogress({lengthComputable:true,total:1000,loaded:990});
  assert.deepEqual(updates,[{loaded:123,total:1000},{loaded:960,total:1000},'processing']);
  xhr.status=200;xhr.response={id:'candidate'};xhr.onload();
  assert.deepEqual(await result,{id:'candidate'});
});

test('unknown transfer length stays indeterminate',async t=>{
  const {xhr,updates,result}=upload(t);
  xhr.upload.onprogress({lengthComputable:false,total:0,loaded:70});
  assert.deepEqual(updates,[{loaded:70,total:undefined}]);
  xhr.upload.onload();
  xhr.status=422;xhr.response={detail:'Missing bucket_start'};xhr.onload();
  await assert.rejects(result,/Missing bucket_start/);
});

for(const [event,expected] of [['onerror',/Connection lost/],['ontimeout',/timed out/],['onabort',/interrupted/]]){
  test('handles '+event,async t=>{
    const {xhr,result}=upload(t);
    xhr[event]();
    await assert.rejects(result,expected);
  });
}
