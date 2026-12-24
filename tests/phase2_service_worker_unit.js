/* Execute the real worker script in a controlled cache/fetch sandbox, no network. */
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const base='https://example.test/project/next/';
const handlers={};
const stores=new Map();
const requests=[];
let online=true, invalid=false;
const state={skipped:false,claimed:false};
const store=(name)=>{
  if(!stores.has(name))stores.set(name,new Map());
  const data=stores.get(name);
  return {put:async(k,v)=>data.set(k,v.clone()),match:async(k)=>data.get(k)?.clone(),keys:async()=>[...data.keys()]};
};
const resources={'index.html':['text/html','<h1>paper only</h1>'],'manifest.webmanifest':['application/manifest+json','{}'],
  'icon-192.png':['image/png','test icon'],'icon-512.png':['image/png','test icon'],
  'staging_snapshot.json':['application/json','{"schema_version":3,"content_sha256":"known","ledger":{},"signals":{}}']};
async function fetchMock(url, options){
  requests.push([url,options]);
  assert.equal(options.credentials,'omit');assert.equal(options.mode,'same-origin');
  if(!online)throw Error('offline');
  const name=url.slice(base.length), value=resources[name];
  if(!value)return new Response('missing',{status:404});
  const data=invalid&&name==='staging_snapshot.json'?'bad JSON':value[1];
  const response=new Response(data,{status:200,headers:{'Content-Type':value[0]}});
  Object.defineProperty(response,'url',{value:url});Object.defineProperty(response,'type',{value:'basic'});
  return response;
}
const self={registration:{scope:base},location:{href:base+'service-worker.js?v='+('a'.repeat(64))},
  addEventListener:(key,value)=>handlers[key]=value, skipWaiting:async()=>{state.skipped=true;},clients:{claim:async()=>{state.claimed=true;}}};
const caches={open:async name=>store(name),keys:async()=>[...stores.keys()],delete:async name=>stores.delete(name)};
vm.runInNewContext(fs.readFileSync(process.argv[2],'utf-8'),{self,caches,fetch:fetchMock,URL,Response,TextDecoder,Uint8Array,Map,Number});
function life(name){let promise;handlers[name]({waitUntil:p=>promise=p});return promise;}
function request(url,method='GET',mode='navigate'){
  let answer;
  handlers.fetch({request:{url,method,mode},respondWith:p=>answer=p});
  return answer;
}
(async()=>{
  await life('install');assert.ok(state.skipped);
  const currentName=[...stores.keys()][0];assert.ok(currentName.endsWith('a'.repeat(64)));
  const values=[...stores.get(currentName).keys()];
  assert.deepEqual(values.sort(),Object.keys(resources).map(file=>base+file).sort());
  await caches.open(currentName.replace(/a{64}$/,'old'));await caches.open('unrelated-cache');
  await life('activate');assert.ok(state.claimed);assert.deepEqual([...stores.keys()].sort(),[currentName,'unrelated-cache'].sort());
  const count=requests.length;
  for(const path of [base+'?query=secret',base+'../../source.json',base+'other.json','https://different.test/project/next/'])assert.equal(request(path),undefined);
  assert.equal(request(base+'index.html','POST'),undefined);assert.equal(requests.length,count);
  let answer=await request(base);assert.ok((await answer.text()).includes('paper only'));
  invalid=true;answer=await request(base+'staging_snapshot.json','GET','cors');assert.equal(JSON.parse(await answer.text()).schema_version,3);
  online=false;answer=await request(base);assert.ok((await answer.text()).includes('paper only'));
  answer=await request(base+'phase2_snapshot.json','GET','cors');assert.equal(answer.status,503);
  console.log('Worker cache scope, exact allowlist, validation, version cleanup and offline fallback passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
