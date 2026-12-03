import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {runInNewContext} from "node:vm";

const script=readFileSync(new URL("./proof-worker.js",import.meta.url),"utf8");
const input={id:1,key:new Uint8Array(32),raw:new Uint8Array(120)};

function worker(importScripts){
 const messages=[];
 const self={postMessage:message=>messages.push(message),close(){self.closed=true;}};
 runInNewContext(script,{self,importScripts,Uint8Array,createMobileProbe:async()=>({
  HEAPU8:new Uint8Array(256),_malloc:()=>1,_probe_init:()=>1,_probe_hash:()=>1,
 })});
 return {self,messages};
}

test("worker identifies the startup stage before a script load failure",async()=>{
 const {self,messages}=worker(()=>{throw Error("missing script");});
 await self.onmessage({data:{...input,diagnostics:true}});
 assert.equal(messages[0].id,input.id);
 assert.equal(messages[0].phase,"memuat skrip");
 assert.match(messages[1].error,/missing script/);
 assert.equal(self.closed,true);
});

test("startup progress is opt-in and ends with the usual binary digest",async()=>{
 const {self,messages}=worker(()=>{});
 await self.onmessage({data:{...input,diagnostics:true}});
 assert.deepEqual(messages.slice(0,-1).map(message=>message.phase),[
  "memuat skrip","memulai WebAssembly","membuat cache RandomX","menghitung hash pertama",
 ]);
 assert.deepEqual(messages.at(-1).digest,new Uint8Array(32));

 const plain=worker(()=>{});
 await plain.self.onmessage({data:input});
 assert.equal(plain.messages.length,1);
 assert.deepEqual(plain.messages[0].digest,new Uint8Array(32));
});
