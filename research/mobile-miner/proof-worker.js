"use strict";
let engine,ptr,key;
const bytes=s=>Uint8Array.from(s.match(/../g),x=>parseInt(x,16));
self.onmessage=async({data})=>{
 const progress=phase=>{if(data.diagnostics)self.postMessage({id:data.id,phase});};
 try{
  const binary=data.key instanceof Uint8Array&&data.raw instanceof Uint8Array;
  if(binary?(data.key.length!==32||data.raw.length!==120):(!/^[a-f0-9]{64}$/.test(data.key)||!/^[a-f0-9]{240}$/.test(data.raw)))throw Error("invalid frame");
  const k=binary?data.key:bytes(data.key),raw=binary?data.raw:bytes(data.raw);
  const starting=!engine;
  if(starting){
   progress("memuat skrip");
   if(!data.wasmBinary)importScripts("./mobile-probe.js");
   progress("memulai WebAssembly");
   engine=await createMobileProbe(data.wasmBinary?{wasmBinary:data.wasmBinary}:undefined);
   ptr=engine._malloc(184);if(!ptr)throw Error("allocation failed");
  }
  if(!key||!key.every((v,i)=>v===k[i])){
   progress("membuat cache RandomX");
   engine.HEAPU8.set(k,ptr);if(!engine._probe_init(ptr))throw Error("init failed");key=k.slice();
  }
  if(starting)progress("menghitung hash pertama");
  engine.HEAPU8.set(raw,ptr+32);
  if(!engine._probe_hash(ptr+32,ptr+152))throw Error("hash failed");
  const digest=engine.HEAPU8.slice(ptr+152,ptr+184);
  if(binary)self.postMessage({id:data.id,digest},[digest.buffer]);
  else self.postMessage({id:data.id,digest:Array.from(digest,x=>x.toString(16).padStart(2,"0")).join("")});
 }catch(e){self.postMessage({id:data.id,error:String(e)});self.close();}
};
