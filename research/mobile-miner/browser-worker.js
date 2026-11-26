"use strict";
let engine, ptr, stopped=false;
self.onmessage=async ({data})=>{
 if(data.type==="stop"){stopped=true;return;}
 if(data.type!=="start"||engine)return;
 try {
   importScripts("./mobile-probe.js");
   engine=await createMobileProbe();
   ptr=engine._malloc(184);
   if(!ptr)throw Error("allocation failed");
   const key=Uint8Array.from({length:32},(_,i)=>i*17&255);
   const header=Uint8Array.from({length:120},(_,i)=>i*13&255);
   header.set(new TextEncoder().encode("MSVPOW02"));
   engine.HEAPU8.set(key,ptr);
   const init=performance.now();
   if(!engine._probe_init(ptr))throw Error("RandomX init failed");
   const initMs=performance.now()-init;
   engine.HEAPU8.set(header,ptr+32);
   if(!engine._probe_hash(ptr+32,ptr+152))throw Error("hash failed");
   const digest=Array.from(engine.HEAPU8.slice(ptr+152,ptr+184),x=>x.toString(16).padStart(2,"0")).join("");
   if(digest!=="87772fddacf7992a645b074c9d4e651565c102ad7b4b55cf6c124744610d7943")throw Error("reference hash mismatch");
   self.postMessage({type:"ready",initMs,digest});
   let count=0, elapsed=0;
   // Fixed small benchmark, explicit start, yield between hashes; never mine continuously.
   while(!stopped&&count<8){
     const start=performance.now();
     if(!engine._probe_hash(ptr+32,ptr+152))throw Error("hash failed");
     elapsed+=performance.now()-start;count++;
     self.postMessage({type:"sample",count,hashesPerSecond:count*1000/elapsed});
     await new Promise(resolve=>setTimeout(resolve,250));
   }
   self.postMessage({type:"done",count});
 }catch(e){self.postMessage({type:"error",message:String(e)});}
 finally{if(engine){engine._probe_close();if(ptr)engine._free(ptr);}self.close();}
};
