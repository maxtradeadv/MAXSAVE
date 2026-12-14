import {test} from "node:test";
import assert from "node:assert/strict";
import {createGatewayClient,gatewayBases,readGatewayJSON,requestGateway} from "./gateways.mjs";

test("gateway configuration accepts the local API and explicit HTTPS peers",()=>{
 assert.deepEqual(gatewayBases(["/api/v2/","/backup/api/v2/","https://peer.example/api/v2/","/api/v2/"]),
  ["/api/v2/","/backup/api/v2/","https://peer.example/api/v2/"]);
 for(const value of ["http://peer.example/api/v2/","https://user@peer.example/api/v2/",
  "https://peer.example/api/v2/?mode=redirect","https://peer.example/api/"]){
  assert.throws(()=>gatewayBases([value]),/Invalid mobile gateway/);
 }
});

test("handshake validates the network before sending a block",async()=>{
 const original=globalThis.fetch, calls=[];
 const base="https://peer.example/api/v2/";
 let network="wrong";
 globalThis.fetch=async(url,options)=>{
  calls.push([url,options]);
  return Response.json(url.endsWith("/status")?
   {genesis:network,emission_version:4,database_ok:true}:{cached:true});
 };
 try {
  let verified=false;
  const options={genesis:"expected",body:{data:"test"},markVerified:()=>{verified=true;}};
  await assert.rejects(requestGateway(base,"blocks",options),/Wrong network/);
  assert.equal(verified,false);
  assert.equal(calls.length,1);
  network="expected";
  assert.deepEqual(await requestGateway(base,"blocks",options),{cached:true});
  assert.ok(verified);
  assert.equal(calls[2][0],base+"blocks");
  assert.equal(calls[2][1].credentials,"omit");
  assert.equal(calls[2][1].redirect,"error");
 } finally {
  globalThis.fetch=original;
 }
});

test("JSON reads enforce a byte limit for streamed gateway responses",async()=>{
 const bytes=new TextEncoder().encode('{"value":"é"}');
 assert.deepEqual(await readGatewayJSON(new Response(bytes),bytes.length),{value:"é"});
 await assert.rejects(readGatewayJSON(new Response(bytes),bytes.length-1),/too large/);
});

for (const [method,status] of [["GET",503],["POST",503],["POST",507]]) {
 test(method+" HTTP "+status+" switches journals and reads the backup from cursor zero",async()=>{
  const original=globalThis.fetch, requests=[];
  let cursor=25, resets=0;
  globalThis.fetch=async(url,options)=>{
   requests.push(options.method+" "+url);
   if(url.endsWith("/status")){
    return Response.json({genesis:"expected",emission_version:4,database_ok:true});
   }
   if(url.startsWith("/api/"))return new Response(null,{status});
   if(options.method==="POST")return Response.json({cached:true});
   return Response.json({blocks:[{seq:1}]});
  };
  try {
   const client=createGatewayClient(["/api/v2/","https://backup.example/api/v2/"],{
    genesis:()=>"expected",cursor:()=>cursor,signal:new AbortController().signal,
    check(){},sleep:async()=>{},onRetry(){},
    onSwitch(){cursor=0;resets++;},
   });
   await client.api("status");
   if(method==="POST"){
    assert.equal(await client.api("blocks",{data:"candidate"}),null);
    assert.equal(requests.length,2);
   }
   assert.deepEqual(await client.api("blocks"),{blocks:[{seq:1}]});
   assert.equal(resets,1);
   assert.deepEqual(requests,[
    "GET /api/v2/status",
    method+(method==="POST"?" /api/v2/blocks":" /api/v2/blocks?after=25"),
    "GET https://backup.example/api/v2/status",
    "GET https://backup.example/api/v2/blocks?after=0",
   ]);
   if(method==="POST"){
    assert.deepEqual(await client.api("blocks",{data:"candidate"}),{cached:true});
    assert.equal(requests.at(-1),"POST https://backup.example/api/v2/blocks");
   }
  } finally {
   globalThis.fetch=original;
  }
 });
}

test("a single full gateway reports HTTP 507 and keeps its journal cursor",async()=>{
 const original=globalThis.fetch;
 globalThis.fetch=async(url)=>url.endsWith("/status")
  ?Response.json({genesis:"expected",emission_version:4,database_ok:true})
  :new Response(null,{status:507});
 try {
  const client=createGatewayClient(["/api/v2/"],{
   genesis:()=>"expected",cursor:()=>25,signal:new AbortController().signal,
   check(){},sleep:async()=>{},onRetry(){},
   onSwitch(){assert.fail("Single gateway switched journals");},
  });
  await assert.rejects(client.api("blocks",{data:"candidate"},{retry:false}),{status:507});
 } finally {
  globalThis.fetch=original;
 }
});

test("primary outage immediately reads iMac backup and keeps healthy journal",async()=>{
 const original=globalThis.fetch,calls=[];
 let cursor=25,resets=0;
 globalThis.fetch=async(url,options)=>{
  calls.push([options.method,url]);
  if(url.startsWith("/api/"))return Response.json({error:"quota"},{status:502,headers:{"X-MAXSAVE-Backup-Route":"/backup/api/v2/"}});
  return Response.json(url.endsWith("status")?{genesis:"expected",emission_version:4,database_ok:true}:{blocks:[]});
 };
 try{
  const client=createGatewayClient(["/api/v2/"],{genesis:()=>"expected",cursor:()=>cursor,
   signal:new AbortController().signal,check(){},sleep:async()=>assert.fail("Healthy backup must not wait"),
   onSwitch(){cursor=0;resets++;},onRetry(){}});
  assert.deepEqual(await client.api("blocks",undefined,{retry:false}),{blocks:[]});
  cursor=9;
  assert.deepEqual(await client.api("blocks",undefined,{retry:false}),{blocks:[]});
  assert.equal(client.base(),"/backup/api/v2/");
  assert.equal(resets,1);
  assert.deepEqual(calls.map(x=>x[1]),["/api/v2/status","/backup/api/v2/status",
   "/backup/api/v2/blocks?after=0","/backup/api/v2/blocks?after=9"]);
 }finally{globalThis.fetch=original;}
});

test("both unavailable gateways are bounded during nonretrying reads",async()=>{
 const original=globalThis.fetch,calls=[];
 globalThis.fetch=async url=>{calls.push(url);return new Response(null,{status:502,
  headers:{"X-MAXSAVE-Backup-Route":"/backup/api/v2/"}});};
 try{
  const client=createGatewayClient(["/api/v2/"],{genesis:()=>"expected",cursor:()=>0,
   signal:new AbortController().signal,check(){},sleep:async()=>assert.fail("Unexpected sleep"),onSwitch(){},onRetry(){}});
  assert.equal(await client.api("blocks",undefined,{retry:false}),null);
  assert.deepEqual(calls,["/api/v2/status","/backup/api/v2/status"]);
 }finally{globalThis.fetch=original;}
});

test("502 waits for the backup's authenticated cursor before requesting blocks",async t=>{
 let cursor=17;
 const calls=[];
 t.mock.method(globalThis,"fetch",async url=>{
  calls.push(url);
  if(url.startsWith("/api/"))return Response.json({}, {status:502,headers:{"X-MAXSAVE-Backup-Route":"/backup/api/v2/"}});
  return Response.json(url.endsWith("status")?{genesis:"expected",emission_version:4,database_ok:true}:{blocks:[]});
 });
 const client=createGatewayClient(["/api/v2/"],{genesis:()=>"expected",cursor:()=>cursor,
  signal:new AbortController().signal,check(){},sleep:async()=>assert.fail(),onRetry(){},
  async onSwitch(){cursor=0;await new Promise(resolve=>setTimeout(resolve,5));cursor=2285;}});
 await client.api("blocks",undefined,{retry:false});
 assert.deepEqual(calls,["/api/v2/status","/backup/api/v2/status","/backup/api/v2/blocks?after=2285"]);
});

test("healthy backup skips a failing primary on reopen, expires and cannot inject peers",async t=>{
 let stamp=1000000;
 t.mock.method(Date,"now",()=>stamp);
 const store=new Map(),health={getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
 let retries=0,switches=0,coinDown=true,backupDown=false;
 const calls=[];
 t.mock.method(globalThis,"fetch",async url=>{
  calls.push(url);
  if(url.startsWith("/api/")?coinDown:backupDown)return new Response(null,{status:502,headers:{"X-MAXSAVE-Backup-Route":"/backup/api/v2/"}});
  return Response.json(url.endsWith("status")?{genesis:"expected",emission_version:4,database_ok:true}:{blocks:[]});
 });
 async function session(){
  calls.length=0;
  const client=createGatewayClient(["/api/v2/"],{genesis:()=>"expected",cursor:()=>0,health,
   signal:new AbortController().signal,check(){},sleep:async()=>assert.fail(),onSwitch(){},onRetry(){retries++;},onFailover(){switches++;}});
  await client.resumeRelay();
  const page=await client.api("blocks",undefined,{retry:false});
  if(page)client.synced();
  return calls[0];
 }
 assert.equal(await session(),"/api/v2/status");
 assert.equal(switches,1);
 stamp+=600000;
 assert.equal(await session(),"/backup/api/v2/status");
 assert.equal(retries,0);
 stamp+=300001;
 assert.equal(await session(),"/api/v2/status");
 coinDown=false;backupDown=true;
 assert.equal(await session(),"/backup/api/v2/status");
 assert.equal(calls.at(-1),"/api/v2/blocks?after=0");
 assert.equal(store.size,0);
 store.set("maxsave-relay-v1:expected",JSON.stringify({base:"https://untrusted.example/api/v2/",at:stamp}));
 assert.equal(await session(),"/api/v2/status");
 coinDown=true;
 await session();
 assert.equal(retries,1);
 assert.equal(store.size,0);
});
