/* Stage-only, exact-path public cache. Never handles requests outside its scope. */
'use strict';
const base=new URL(self.registration.scope);
const prefix='raking-next-v1-'+encodeURIComponent(base.pathname)+'-';
const supplied=new URL(self.location.href).searchParams.get('v')||'';
const version=/^[0-9a-f]{64}$/.test(supplied)?supplied:'shell';
const CACHE=prefix+version;
const required=['index.html','manifest.webmanifest','icon-192.png','icon-512.png'];
const optional=['staging_snapshot.json','phase2_snapshot.json'];
const allowed=new Map([...required,...optional].map(file=>[new URL(file,base).href,file]));
const entry=new URL('index.html',base).href;
const MAX_BYTES=8*1024*1024;

function mimeOk(file, type) {
  if (file.endsWith('.html')) return /^text\/html(?:;|$)/i.test(type);
  if (file.endsWith('.png')) return /^image\/png(?:;|$)/i.test(type);
  if (file.endsWith('.json')||file.endsWith('.webmanifest')) return /^(?:application\/(?:json|manifest\+json|octet-stream)|text\/plain)(?:;|$)/i.test(type);
  return false;
}
async function network(url, file, cache) {
  const response=await fetch(url,{method:'GET',credentials:'omit',cache:'no-store',redirect:'error',mode:'same-origin'});
  if (!response.ok||response.redirected||response.url!==url||response.type!=='basic'||!mimeOk(file,response.headers.get('Content-Type')||'')) throw new Error('public shell unavailable');
  const declared=Number(response.headers.get('Content-Length'));
  if (declared>MAX_BYTES) throw new Error('public file too large');
  // Bound actual decompressed bytes without reading arbitrary paths. If too
  // large, do not store; also refuse malformed/mislabeled JSON.
  const reader=response.clone().body.getReader(), chunks=[];let length=0;
  while(true){const {done,value}=await reader.read();if(done)break;
    length+=value.byteLength;if(length>MAX_BYTES){reader.cancel().catch(()=>{});throw new Error('public file too large');}
    chunks.push(value);
  }
  const buffer=new Uint8Array(length);let offset=0;
  for(const chunk of chunks){buffer.set(chunk,offset);offset+=chunk.byteLength;}
  if(file.endsWith('.json')||file.endsWith('.webmanifest')){
    const data=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(buffer));
    if(!data||typeof data!=='object'||Array.isArray(data))throw new Error('invalid public JSON');
    if(file==='staging_snapshot.json'&&(!Number.isInteger(data.schema_version)||typeof data.content_sha256!=='string'||!data.ledger||!data.signals))throw new Error('invalid staging public snapshot');
  }
  await cache.put(url,copyFrom(response,buffer));return response;
}
function copyFrom(response,buffer){
  // A reconstructed public response carries no credentials or Set-Cookie,
  // and fixes content encoding/length after browser decompression.
  return new Response(buffer,{status:200,headers:{'Content-Type':response.headers.get('Content-Type'),'Cache-Control':'no-store'}});
}
self.addEventListener('install',event=>event.waitUntil((async()=>{
  const cache=await caches.open(CACHE);
  for(const file of required)await network(new URL(file,base).href,file,cache);
  // Snapshot add-ons may not exist on a pre-Phase-2 build. Do not make their
  // absence prevent the offline HTML shell from being installed.
  for(const file of optional){try{await network(new URL(file,base).href,file,cache);}catch(_){/* unavailable */}}
  await self.skipWaiting();
})()));
self.addEventListener('activate',event=>event.waitUntil((async()=>{
  for(const name of await caches.keys())if(name.startsWith(prefix)&&name!==CACHE)await caches.delete(name);
  await self.clients.claim();
})()));
self.addEventListener('fetch',event=>{
  const url=new URL(event.request.url);
  if(event.request.method!=='GET'||url.origin!==base.origin||url.search||!url.pathname.startsWith(base.pathname))return;
  // Do not intercept authentication, user input, source stores, sibling pages,
  // or arbitrary resources, even when they are same-origin.
  const key=event.request.mode==='navigate'&&url.pathname===base.pathname?entry:url.href;
  const file=allowed.get(key);if(!file)return;
  event.respondWith((async()=>{
    const cache=await caches.open(CACHE);
    try{return await network(key,file,cache);}catch(_){
      const cached=await cache.match(key);
      if(cached)return cached;
      return new Response('Offline public staging resource unavailable',{status:503,headers:{'Content-Type':'text/plain;charset=utf-8','Cache-Control':'no-store'}});
    }
  })());
});
