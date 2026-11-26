"use strict";
let engine,ptr,key;
self.onmessage=async({data})=>{
 try{
  if(!/^[a-f0-9]{64}$/.test(data.key)||!/^[a-f0-9]{240}$/.test(data.raw))throw Error("invalid frame");
  const bytes=s=>Uint8Array.from(s.match(/../g),x=>parseInt(x,16));
  if(!engine){importScripts("./mobile-probe.js");engine=await createMobileProbe();ptr=engine._malloc(184);if(!ptr)throw Error("allocation failed");}
  if(key!==data.key){engine.HEAPU8.set(bytes(data.key),ptr);if(!engine._probe_init(ptr))throw Error("init failed");key=data.key;}
  engine.HEAPU8.set(bytes(data.raw),ptr+32);
  if(!engine._probe_hash(ptr+32,ptr+152))throw Error("hash failed");
  const digest=Array.from(engine.HEAPU8.slice(ptr+152,ptr+184),x=>x.toString(16).padStart(2,"0")).join("");
  self.postMessage({id:data.id,digest});
 }catch(e){self.postMessage({id:data.id,error:String(e)});self.close();}
};
