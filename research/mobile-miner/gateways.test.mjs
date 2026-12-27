import {test} from "node:test";
import assert from "node:assert/strict";
import {createGatewayClient,gatewayBases,readGatewayJSON,relayLabel,requestGateway} from "./gateways.mjs";

test("relay labels distinguish configured origins without exposing hostnames",()=>{
 const routes=["https://one.example:8443/api/v2/","https://one.example:10000/api/v2/"];
 assert.deepEqual(routes.map(route=>relayLabel(route,routes)),["Komunitas 1","Komunitas 2"]);
 assert.equal(relayLabel("/api/v2/"),"Coin");
 assert.equal(relayLabel("/backup/api/v2/"),"Cadangan");
});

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

for(const method of ["GET","POST"]){
 test("iMac TLS failure after successful sync returns to Coin safely · "+method,async t=>{
  const original=globalThis.fetch,calls=[];
  t.after(()=>{globalThis.fetch=original;});
  let cursor=0,failed=false;
  globalThis.fetch=async(url,init)=>{
   calls.push(init.method+" "+url);
   if(failed&&url.startsWith("/backup/"))return new Response(null,{status:525});
   return Response.json(url.endsWith("/status")?
    {database_ok:true,emission_version:4,genesis:"expected"}:{blocks:[]});
  };
  const client=createGatewayClient(["/api/v2/","/backup/api/v2/"],{
   genesis:()=>"expected",cursor:()=>cursor,signal:new AbortController().signal,
   check(){},onSwitch(){cursor=0;},onRetry(){},sleep:()=>assert.fail("unexpected sleep")
  });
  await client.tryBackup();
  await client.api("blocks",undefined,{retry:false});
  cursor=32;
  failed=true;
  calls.length=0;
  if(method==="POST"){
   assert.equal(await client.api("blocks",{data:"candidate"},{retry:false}),null);
   assert.deepEqual(calls,["POST /backup/api/v2/blocks"]);
  }
  assert.deepEqual(await client.api("blocks",undefined,{retry:false}),{blocks:[]});
  assert.equal(client.base(),"/api/v2/");
  assert.deepEqual(calls.slice(-2),["GET /api/v2/status","GET /api/v2/blocks?after=0"]);
 });
}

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

test("healthy primary and alternate forks compete by locally verified work only",async()=>{
 const {compareBranch}=await import("./gateways.mjs");
 const {HeaderChain,bytes,concat,sha,unhex,hex,GENESIS_TIME}=await import("./header-chain.mjs");
 const {nextLedger}=await import("./ledger.mjs");
 const chain=await HeaderChain.create(async()=>new Uint8Array(32),nextLedger);
 const enc=new TextEncoder(),payload=enc.encode(JSON.stringify(["a".repeat(64),0,[]]));
 const now=()=>GENESIS_TIME+900n;
 async function block(parent,n){
  const raw=concat(enc.encode("MSVPOW02"),unhex(parent),await sha(payload),
   bytes((await chain.context(parent)).target,32),bytes(GENESIS_TIME+BigInt(n),8),bytes(BigInt(n),8));
  return {id:hex(await sha(await sha(raw))),data:Buffer.from(concat(raw,payload)).toString("base64")};
 }
 const page=(common,b)=>async path=>{
  assert.ok(path.includes("id="+common));
  return {genesis:chain.id,common,blocks:[b],tip:b.id,cumulative_work:"999999999999999",local_height:999999};
 };
 const a=await block(chain.id,1),b=await block(chain.id,2);
 await compareBranch(chain,page(chain.id,a),now,()=>{});
 await compareBranch(chain,page(chain.id,b),now,()=>{});
 assert.equal(chain.tip,a.id);
 const c=await block(b.id,3);
 chain.hash=async()=>new Uint8Array(32).fill(255);
 await assert.rejects(compareBranch(chain,page(b.id,c),now,()=>{},b.id),/invalid proof/);
 assert.equal(chain.tip,a.id);
 chain.hash=async()=>new Uint8Array(32);
 await compareBranch(chain,page(b.id,c),now,()=>{},b.id);
 assert.equal(chain.tip,c.id);
 await assert.rejects(compareBranch(chain,page(chain.id,c),now,()=>{}),/linkage/);
});

test("shorter branch with higher work wins across locator pages",async()=>{
 const {compareBranch}=await import("./gateways.mjs");
 const {HeaderChain,bytes,concat,sha,unhex,GENESIS_TIME}=await import("./header-chain.mjs");
 const {nextLedger}=await import("./ledger.mjs");
 const digest=async()=>new Uint8Array(32);
 const local=await HeaderChain.create(digest,nextLedger);
 const peer=await HeaderChain.create(digest,nextLedger);
 const payload=new TextEncoder().encode(JSON.stringify(["a".repeat(64),0,[]]));
 const now=()=>GENESIS_TIME+15000n;
 async function build(chain,length,seconds){
  const frames=[];
  for(let i=1;i<=length;i++){
   const raw=concat(new TextEncoder().encode("MSVPOW02"),unhex(chain.tip),await sha(payload),
    bytes((await chain.context(chain.tip)).target,32),bytes(GENESIS_TIME+BigInt(i*seconds),8),bytes(BigInt(i),8));
   const {id}=await chain.accept(raw,payload,now());
   frames.push({id,data:Buffer.from(concat(raw,payload)).toString("base64")});
  }
  return frames;
 }
 await build(local,63,180);
 const old=local.entries.get(local.tip);
 const frames=await build(peer,61,15);
 const read=async path=>{
  const ids=new URLSearchParams(path.split("?")[1]).getAll("id");
  const common=ids.find(id=>peer.entries.has(id));
  const after=peer.entries.get(common).height;
  return {common,genesis:peer.id,tip:peer.tip,blocks:frames.slice(after,after+8)};
 };
 let progress;
 do{progress=await compareBranch(local,read,now,()=>{},progress?.anchor);}while(progress.more);
 assert.equal(local.tip,peer.tip);
 assert.ok(local.entries.get(local.tip).height<old.height);
 assert.ok(local.entries.get(local.tip).work>old.work);
 const boundary=frames[59].id;
 const known=checkpoint=>async path=>{
  const ids=new URLSearchParams(path.split("?")[1]).getAll("id");
  assert.ok(ids.includes(boundary)&&ids.length<=12);
  return {common:peer.tip,genesis:peer.id,tip:peer.tip,blocks:[],checkpoint};
 };
 await compareBranch(local,known({height:60,id:boundary}),now,()=>{});
 for(const bad of [null,{height:60,id:old.id},{height:61,id:peer.tip}]){
  await assert.rejects(compareBranch(local,known(bad),now,()=>{}),/checkpoint mismatch/);
  assert.equal(local.tip,peer.tip);
 }
});

test("release bootstrap selects the cursor before the first page and retains newer positions",async t=>{
 const original=globalThis.fetch,paths=[];
 t.after(()=>{globalThis.fetch=original;});
 globalThis.fetch=async url=>{
  paths.push(url);
  return Response.json(url.endsWith("status")?{genesis:"network",emission_version:4,database_ok:true}:{blocks:[]});
 };
 for(let start of [0,3175]){
  const client=createGatewayClient(["/api/v2/"],{genesis:()=>"network",cursor:()=>start,
   signal:new AbortController().signal,check(){},prepareResume:async()=>{start=Math.max(start,3160);}});
  await client.api("blocks");
 }
 assert.deepEqual(paths,["/api/v2/status","/api/v2/blocks?after=3160","/api/v2/status","/api/v2/blocks?after=3175"]);
});

test("catch-up negotiates only bounded pages, downgrades old bridges and never jumps the cursor",async t=>{
 const original=globalThis.fetch;
 t.after(()=>{globalThis.fetch=original;});
 for(const mode of ["legacy","bridge","bulk","oversize"]){
  let cursor=0,requests=0,rejected=0;
  const client=createGatewayClient(["/api/v2/"],{genesis:()=>"test",cursor:()=>cursor,
   signal:new AbortController().signal,check(){},prepareResume:async()=>{}});
  globalThis.fetch=async url=>{
   if(url.endsWith("status"))return Response.json({database_ok:true,genesis:"test",
    emission_version:4,cached_blocks:1000,block_page_limit:mode==="legacy"?undefined:60});
   const params=new URL(url,"https://test.example").searchParams;
   assert.equal(Number(params.get("after")),cursor);
   const large=params.has("limit");
   if(large){
    assert.equal(params.get("limit"),"60");
    assert.notEqual(mode,"legacy");
    if(mode==="bridge"){rejected++;return new Response(null,{status:400});}
   }
   requests++;
   const n=Math.min(mode==="oversize"?61:large?60:8,1000-cursor);
   return Response.json({blocks:Array.from({length:n},(_,i)=>({seq:cursor+i+1}))});
  };
  if(mode==="oversize"){
   await assert.rejects(client.api("blocks"),/Invalid relay page/);
   assert.equal(cursor,0);
   continue;
  }
  while(cursor<1000){
   const {blocks}=await client.api("blocks");
   assert.ok(blocks.length);
   for(const row of blocks)assert.equal(row.seq,++cursor);
  }
  assert.equal(requests,mode==="bulk"?17:125);
  assert.equal(rejected,mode==="bridge"?1:0);
  assert.deepEqual((await client.api("blocks")).blocks,[]);
 }
});

test("release tail is single-use and bound to the matching relay and cursor",async t=>{
 const original=globalThis.fetch;
 t.after(()=>{globalThis.fetch=original;});
 const base="/api/v2/";
 const blocks=[{seq:3161}];
 for(const tail of [{base,after:3160,blocks},{base,after:3159,blocks},
  {base:"/backup/api/v2/",after:3160,blocks},{base,after:3160,blocks:[]},
  {base,after:3160,blocks:Array(8).fill({})}]){
  const paths=[];
  let cursor=0;
  globalThis.fetch=async url=>{
   paths.push(url);
   return Response.json(url.endsWith("status")?
    {genesis:"network",emission_version:4,database_ok:true}:{blocks:[]});
  };
  const client=createGatewayClient([base],{genesis:()=>"network",cursor:()=>cursor,
   signal:new AbortController().signal,check(){},prepareResume:async()=>{cursor=3160;return tail;}});
  const page=await client.api("blocks");
  if(tail.base===base&&tail.after===3160&&tail.blocks===blocks){
   assert.deepEqual(page.blocks,blocks);
   assert.deepEqual(paths,[base+"status"]);
   cursor++;
   await client.api("blocks");
   assert.equal(paths.at(-1),base+"blocks?after=3161");
  }else assert.deepEqual(paths,[base+"status",base+"blocks?after=3160"]);
 }
});

test("standalone restart prefers a different host, rechecks genesis and expires outages",async t=>{
 let now=2000000;
 t.mock.method(Date,"now",()=>now);
 const urls=["https://a.example/api/v2/","https://a.example:8443/api/v2/","https://b.example/api/v2/"];
 const saved=new Map(), calls=[];
 const health={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
 let down=true;
 t.mock.method(globalThis,"fetch",async url=>{
  calls.push(url);
  if(down&&url.startsWith(urls[0]))throw new TypeError("offline");
  return Response.json(url.endsWith("status")?{genesis:"test",database_ok:true,emission_version:4}:{blocks:[]});
 });
 async function start(values=urls){
  calls.length=0;
  let cursor=10;
  const client=createGatewayClient(values,{health,genesis:()=>"test",cursor:()=>cursor,
   signal:new AbortController().signal,check(){},sleep:async()=>assert.fail(),
   onRetry(){},onSwitch(){cursor=0;}});
  await client.resumeRelay();
  await client.api("blocks");
  client.synced();
  return client.base();
 }
 assert.equal(await start(),urls[2]);
 assert.equal(await start(),urls[2]);
 assert.deepEqual(calls,[urls[2]+"status",urls[2]+"blocks?after=0"]);
 assert.equal(await start(urls.slice(0,2)),urls[1]);
 down=false;
 now+=900000;
 assert.equal(await start(),urls[0]);
 assert.ok([...saved.values()].every(v=>!v.includes("https")));
});

test("mesh rejects broken sequence before replay and resets to the alternate journal",async t=>{
 const bases=["https://one.example/api/v2/","https://two.example/api/v2/"];
 let cursor=30;
 const calls=[];
 t.mock.method(globalThis,"fetch",async url=>{
  calls.push(url);
  if(url.endsWith("status"))return Response.json({genesis:"g",emission_version:4,database_ok:true});
  return Response.json({blocks:url.startsWith(bases[0])?[{seq:31},{seq:33}]:[{seq:1}]});
 });
 const client=createGatewayClient(bases,{genesis:()=>"g",cursor:()=>cursor,
  signal:new AbortController().signal,check(){},onSwitch(){cursor=0;},onRetry:assert.fail});
 assert.deepEqual(await client.api("blocks",undefined,{retry:false}),{blocks:[{seq:1}]});
 assert.deepEqual(calls,[bases[0]+"status",bases[0]+"blocks?after=30",bases[1]+"status",bases[1]+"blocks?after=0"]);
});

test("expired read route switches operators and resets the cursor",async t=>{
 const bases=["a","alias","b"].map(h=>"https://"+h+".example/api/v2/");
 let cursor=25;
 const calls=[];
 t.mock.method(globalThis,"fetch",async url=>{
  calls.push(url);
  if(url.endsWith("status"))return Response.json({genesis:"g",emission_version:4,database_ok:true});
  return url.startsWith(bases[0])?new Response(null,{status:410}):Response.json({blocks:[]});
 });
 const client=createGatewayClient(bases,{operators:["one","one","two"],genesis:()=>"g",cursor:()=>cursor,
  signal:new AbortController().signal,check(){},onSwitch(){cursor=0;},onRetry:assert.fail});
 await client.api("blocks",undefined,{retry:false});
 assert.deepEqual(calls,[bases[0]+"status",bases[0]+"blocks?after=25",bases[2]+"status",bases[2]+"blocks?after=0"]);
});
