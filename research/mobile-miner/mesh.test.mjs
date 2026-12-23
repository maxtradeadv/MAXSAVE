import test from "node:test";
import assert from "node:assert/strict";
import {singleMiner,powerPolicy,sessionBudget} from "./worker-policy.mjs";
import {readGatewayJSON,createGatewayClient} from "./gateways.mjs";
import {readReplica} from "./public-telemetry-mobile.mjs";

test("session budget includes streamed payloads across requests",async()=>{
 const budget=sessionBudget(5);
 assert.deepEqual(await readGatewayJSON(new Response("{}"),100,budget),{});
 await assert.rejects(readGatewayJSON(new Response("true"),100,budget),/Batas/);
 assert.throws(budget.check,/Batas/);
});
test("lock contention cannot start a second miner",async()=>{
 const locks={request:(name,opts,callback)=>{
  assert.deepEqual(opts,{mode:"exclusive",ifAvailable:true});
  return callback(null);
 }};
 await assert.rejects(singleMiner(locks,()=>assert.fail()),/tab lain/);
 assert.equal(await singleMiner(undefined,()=>42),42);
});
test("power stop ignores charging and cleans listeners on stop",async()=>{
 const battery=Object.assign(new EventTarget(),{level:.2,charging:true});
 const ctl=new AbortController();
 let n=0;
 await powerPolicy({getBattery:async()=>battery},ctl.signal,()=>n++);
 battery.charging=false;
 battery.dispatchEvent(new Event("chargingchange"));
 ctl.abort();
 battery.dispatchEvent(new Event("levelchange"));
 assert.equal(n,1);
});
test("only configured peers rotate and untrusted health hints are ignored",async()=>{
 const bases=["a","b","c"].map(name=>"https://"+name+".example/api/v2/");
 const client=createGatewayClient(bases,{genesis:()=>"g",health:{getItem:()=>JSON.stringify({at:Date.now(),base:"https://unknown.example/api/v2/"})}});
 await client.resumeRelay();
 assert.equal(client.base(),bases[0]);
 assert.deepEqual([client.rotate(),client.rotate(),client.rotate()],[bases[1],bases[2],bases[1]]);
});
test("monitor fails over without credentials and respects disabled telemetry",async()=>{
 const routes=["https://a.example","https://b.example"];
 const request=async(url,options)=>{
  assert.equal(options.credentials,"omit");
  assert.equal(options.redirect,"error");
  return new Response(url,{status:url.startsWith(routes[0])?503:200});
 };
 assert.equal(await (await readReplica(routes,"/status",{},request)).text(),routes[1]+"/status");
 await assert.rejects(readReplica([],"/status",{},()=>assert.fail()),/dikonfigurasi/);
});

test("without Web Locks concurrent tabs elect one miner and release after cleanup",async()=>{
 globalThis.window={};
 let started=0;
 const run=async()=>{started++;await new Promise(resolve=>setTimeout(resolve,300));};
 try{
  const results=await Promise.allSettled([singleMiner(null,run),singleMiner(null,run)]);
  assert.equal(started,1);
  assert.match(results.find(r=>r.status==="rejected").reason.message,/tab lain/);
  assert.equal(await singleMiner(null,()=>42),42);
 }finally{delete globalThis.window;}
});

test("discharging conserves at 30% before stopping at 20%",async()=>{
 const battery=Object.assign(new EventTarget(),{level:.3,charging:true});
 const ctl=new AbortController(),events=[];
 await powerPolicy({getBattery:async()=>battery},ctl.signal,()=>events.push("stop"),()=>events.push("single"));
 battery.charging=false;
 battery.dispatchEvent(new Event("chargingchange"));
 battery.level=.2;
 battery.dispatchEvent(new Event("levelchange"));
 ctl.abort();
 assert.deepEqual(events,["single","stop"]);
});

test("storage fence stops a resumed miner even without BroadcastChannel",async()=>{
 const channel=globalThis.BroadcastChannel,values=new Map();
 globalThis.window={localStorage:{getItem:key=>values.get(key),setItem:(key,v)=>values.set(key,v)}};
 globalThis.BroadcastChannel=undefined;
 try{
  await singleMiner(null,async check=>{
   check();
   await singleMiner(null,next=>{
    next();
    assert.throws(check,/tab lain/);
   });
  });
  delete window.localStorage;
  await assert.rejects(singleMiner(null,()=>assert.fail()),/tidak tersedia/);
 }finally{globalThis.BroadcastChannel=channel;delete globalThis.window;}
});

test("losing storage ownership stops the old session and removes the listener",async()=>{
 const channel=globalThis.BroadcastChannel;
 let value,lost=0;
 globalThis.window=Object.assign(new EventTarget(),{localStorage:{getItem:()=>value,setItem:(k,v)=>{value=v;}}});
 globalThis.BroadcastChannel=undefined;
 const event=Object.assign(new Event("storage"),{key:null});
 try{
  await singleMiner(null,()=>{
   value="replacement";
   window.dispatchEvent(event);
  },()=>lost++);
  window.dispatchEvent(event);
  assert.equal(lost,1);
 }finally{globalThis.BroadcastChannel=channel;delete globalThis.window;}
});
