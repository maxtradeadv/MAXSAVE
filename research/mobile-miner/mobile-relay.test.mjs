import assert from "node:assert/strict";
import {test} from "node:test";
import relay from "./mobile-relay.mjs";
import {createGatewayClient} from "./gateways.mjs";

const worker = "https://mobile.example";
const token = "a".repeat(64);
const env = {
 IMAC_RELAY_URL:"https://backup.example.ts.net:8443",
 IMAC_RELAY_TOKEN:token,
 COIN:{fetch:async()=>Response.json({error:"quota"},{status:503})},
};
const request = (path,init)=>new Request(worker + path,init);

test("backup is advertised even if Coin fails and stays hidden without credentials",async()=>{
 const configured = await relay.fetch(request("/api/v2/status"),env);
 assert.equal(configured.status,503);
 assert.equal(configured.headers.get("X-MAXSAVE-Backup-Route"),"/backup/api/v2/");
 const unconfigured = {...env,IMAC_RELAY_TOKEN:undefined};
 const primary = await relay.fetch(request("/api/v2/status"),unconfigured);
 assert.equal(primary.headers.get("X-MAXSAVE-Backup-Route"),null);
 assert.equal((await relay.fetch(request("/backup/api/v2/status"),unconfigured)).status,503);
});

test("same-origin first failure applies the announced backup and checks its genesis",async()=>{
 const original = globalThis.fetch;
 const requests = [];
 globalThis.fetch = async url=>{
  requests.push(url);
  if(url.startsWith("/api/v2/")){
   return Response.json({error:"quota"},{status:503,headers:{"X-MAXSAVE-Backup-Route":"/backup/api/v2/"}});
  }
  return Response.json(url.endsWith("/status")
   ?{genesis:"expected",emission_version:4,database_ok:true}
   :{blocks:[]});
 };
 let cursor = 31;
 try {
  const api = createGatewayClient(["/api/v2/"],{
   genesis:()=>"expected",cursor:()=>cursor,signal:new AbortController().signal,
   check(){},sleep:async()=>{},onSwitch(){cursor=0;},onRetry(){},
  }).api;
  assert.deepEqual(await api("blocks",undefined,{retry:false}),{blocks:[]});
  assert.deepEqual(requests,["/api/v2/status","/backup/api/v2/status","/backup/api/v2/blocks?after=0"]);
 } finally {
  globalThis.fetch = original;
 }
});

test("only allowed routes reach the relay and it receives the Worker credential",async()=>{
 const original = globalThis.fetch;
 const requests = [];
 globalThis.fetch = async(url,init)=>{
  requests.push({url:url.href,init});
  return new Response(null,{status:302,headers:{Location:"https://outside.example"}});
 };
 try {
  assert.equal((await relay.fetch(request("/backup/api/v2/block"),env)).status,400);
  assert.equal((await relay.fetch(request("/backup/api/v2/status?after=0"),env)).status,400);
  assert.equal((await relay.fetch(request("/api/v2/mempool",{method:"POST",body:"a"}),env)).status,405);
  assert.equal((await relay.fetch(request("/backup/api/v2/branch?id="+"a".repeat(64)+"&after=0"),env)).status,400);
  assert.equal((await relay.fetch(request("/backup/api/v2/blocks",{method:"POST",body:"a".repeat(90001)}),env)).status,413);
  assert.equal(requests.length,0);
  const response = await relay.fetch(request("/backup/api/v2/blocks",{method:"POST",body:"{}",
   headers:{Authorization:"Bearer public-input"}}),env);
  assert.equal(response.status,502);
  assert.equal(requests[0].url,"https://backup.example.ts.net:8443/api/v2/blocks");
  assert.equal(requests[0].init.headers.Authorization,"Bearer " + token);
  assert.equal(requests[0].init.redirect,"manual");
  assert.equal(new TextDecoder().decode(requests[0].init.body),"{}");
 } finally {
  globalThis.fetch = original;
 }
});

test("backup serves desktop branch lookups and forwards signed mempool packages",async()=>{
 const original = globalThis.fetch;
 const requests = [];
 globalThis.fetch = async (url,init)=>{
  requests.push({url,init});
  return Response.json({ok:true});
 };
 try {
  const id = "1".repeat(64);
  const lookup = "/api/v2/branch?id=" + id + "&id=" + "2".repeat(64);
  const mempool = "/api/v2/mempool";
  assert.equal((await relay.fetch(request("/backup" + lookup),env)).status,200);
  assert.equal((await relay.fetch(request("/backup/api/v2/block?id=" + id),env)).status,200);
  assert.equal((await relay.fetch(request("/backup" + mempool,{method:"POST",body:"{}"}),env)).status,200);
  assert.deepEqual(requests.map(({url,init})=>[url.pathname+url.search,init.method,init.headers.Authorization]),[
   [lookup,"GET","Bearer "+token],["/api/v2/block?id="+id,"GET","Bearer "+token],[mempool,"POST","Bearer "+token],
  ]);
 } finally {
  globalThis.fetch = original;
 }
});

test("monitor statistics route is read-only, authenticated upstream, and query-free",async()=>{
 const original = globalThis.fetch;
 const requests = [];
 globalThis.fetch = async (url,init)=>{
  requests.push({url,init});
  return Response.json({source:"node-reported",ledger_authority:false});
 };
 try {
  const path = "/backup/api/v2/monitor-stats";
  assert.equal((await relay.fetch(request("/api/v2/monitor-stats"),env)).status,405);
  assert.equal((await relay.fetch(request(path,{method:"POST",body:"{}"}),env)).status,405);
  assert.equal((await relay.fetch(request(path+"?after=0"),env)).status,400);
  assert.equal((await relay.fetch(request(path),{...env,IMAC_RELAY_TOKEN:undefined})).status,503);
  assert.equal(requests.length,0);
  const response = await relay.fetch(request(path),env);
  assert.equal(response.status,200);
  assert.equal(response.headers.get("Cache-Control"),"no-store");
  assert.deepEqual(await response.json(),{source:"node-reported",ledger_authority:false});
  assert.equal(requests.length,1);
  assert.equal(requests[0].url.pathname,"/api/v2/monitor-stats");
  assert.equal(requests[0].init.method,"GET");
  assert.equal(requests[0].init.headers.Authorization,"Bearer "+token);
 } finally {globalThis.fetch=original;}
});

test("monitor statistics ETag revalidates exact content without masking outages",async()=>{
 const original = globalThis.fetch;
 let height=12, unavailable=false;
 globalThis.fetch = async()=>unavailable
  ? Response.json({error:"offline"},{status:503})
  : Response.json({source:"node-reported",ledger_authority:false,height});
 try {
  const path="/backup/api/v2/monitor-stats";
  const first=await relay.fetch(request(path),env);
  assert.equal(first.status,200);
  const etag=first.headers.get("ETag");
  assert.match(etag,/^"[0-9a-f]{64}"$/);
  assert.equal((await first.json()).height,12);
  const conditional=()=>relay.fetch(request(path,{headers:{"If-None-Match":etag}}),env);
  const unchanged=await conditional();
  assert.equal(unchanged.status,304);
  assert.equal(await unchanged.text(),"");
  assert.equal(unchanged.headers.get("ETag"),etag);
  height++;
  const changed=await conditional();
  assert.equal(changed.status,200);
  assert.notEqual(changed.headers.get("ETag"),etag);
  assert.equal((await changed.json()).height,13);
  unavailable=true;
  assert.equal((await conditional()).status,503);
 } finally {globalThis.fetch=original;}
});

test("private telemetry requires distinct credentials and bounds worker reports",async()=>{
 const {MonitorTelemetry}=await import("./monitor-telemetry.mjs");
 const data=new Map();
 const storage={transaction:async fn=>fn({get:async k=>data.get(k),put:async(k,v)=>data.set(k,structuredClone(v))})};
 const object=new MonitorTelemetry({storage});
 const read="b".repeat(64),write="c".repeat(64);
 const privateEnv={...env,MONITOR_TELEMETRY_READ_TOKEN:read,MONITOR_TELEMETRY_WRITE_TOKEN:write,
  MONITOR_TELEMETRY:{idFromName:x=>x,get:()=>({fetch:r=>object.fetch(r)})}};
 const path="/api/v2/monitor-telemetry";
 const call=(method,token,body,extra="")=>relay.fetch(request(path+extra,{method,
  headers:token?{Authorization:"Bearer "+token}:{},body:body===undefined?undefined:JSON.stringify(body)}),privateEnv);
 const report={schema:1,source:"miner-reported",ledger_authority:false,worker:"iMac",address:"d".repeat(64),
  timestamp:Math.floor(Date.now()/1000),total_hashes:500,rate_10s:100,rate_60s:null,rate_15m:null,peak_hs:120};
 assert.equal((await relay.fetch(request(path),env)).status,503);
 assert.equal((await call("GET")).status,401);
 assert.equal((await call("POST",read,report)).status,401);
 assert.equal((await call("GET",write)).status,401);
 assert.equal((await call("GET",read,undefined,"?token=x")).status,400);
 assert.equal((await call("POST",write,{...report,total_hashes:-1})).status,400);
 assert.equal((await call("POST",write,{...report,extra:"x".repeat(3000)})).status,400);
 assert.equal((await call("POST",write,report)).status,200);
 assert.equal((await call("POST",write,report)).status,429);
 const snapshot=await (await call("GET",read)).json();
 assert.equal(snapshot.ledger_authority,false);
 assert.equal(snapshot.workers.length,1);
 assert.equal(snapshot.workers[0].total_hashes,500);
 assert.equal(snapshot.workers[0].worker,"iMac");
 assert.equal(Object.hasOwn(snapshot.workers[0],"Authorization"),false);
 data.get("workers")[0].received_at-=901;
 assert.deepEqual((await (await call("GET",read)).json()).workers,[]);
});

test("backup diagnostics classify failures without leaking credentials or retrying writes",async()=>{
 const original=globalThis.fetch, warn=console.warn, logs=[];
 console.warn=(...args)=>logs.push(args);
 let calls=0;
 try {
  for(const [error,reason] of [[new TypeError("secret "+token),"fetch-error"],
   [new DOMException("secret "+token,"TimeoutError"),"timeout"],[new Error("secret "+token),"other-error"]]){
   globalThis.fetch=async()=>{calls++;throw error;};
   const response=await relay.fetch(request("/backup/api/v2/blocks",{method:"POST",body:"{}"}),env);
   assert.equal(response.status,502);
   assert.equal(response.headers.get("Cache-Control"),"no-store");
   assert.deepEqual(await response.json(),{error:"Backup relay unavailable",reason});
   assert.equal(logs.at(-1)[1].reason,reason);
   assert.equal(logs.at(-1)[1].route,"blocks");
  }
  assert.equal(calls,3);
  assert.ok(!JSON.stringify(logs).includes(token));
  assert.ok(!JSON.stringify(logs).includes("backup.example"));
 } finally {globalThis.fetch=original;console.warn=warn;}
});

test("telemetry falls back only after authenticated storage outage",async()=>{
 const original=globalThis.fetch,calls=[];
 const read="b".repeat(64),write="c".repeat(64);
 let primaryStatus=503;
 const e={...env,MONITOR_TELEMETRY_READ_TOKEN:read,MONITOR_TELEMETRY_WRITE_TOKEN:write,
  MONITOR_TELEMETRY:{idFromName:x=>x,get:()=>({fetch:async()=>Response.json({error:"primary"},{status:primaryStatus})})}};
 globalThis.fetch=async(url,init)=>{calls.push({url,init});return Response.json(init.method==="POST"?{ok:true}:{schema:1,source:"miner-reported",ledger_authority:false,ttl_seconds:900,workers:[]});};
 const call=(method,secret,body)=>relay.fetch(request("/api/v2/monitor-telemetry",{method,
  headers:{Authorization:"Bearer "+secret},body:body?JSON.stringify(body):undefined}),e);
 try{
  assert.equal((await call("GET",write)).status,401);
  assert.equal(calls.length,0);
  const response=await call("GET",read);
  assert.equal(response.status,200);
  assert.equal(response.headers.get("X-MAXSAVE-Telemetry-Source"),"imac");
  assert.equal(calls[0].url.href,"https://backup.example.ts.net:8443/api/v2/monitor-telemetry");
  assert.equal(calls[0].init.headers.Authorization,"Bearer "+token);
  assert.equal(calls[0].init.redirect,"error");
  const report={schema:1,source:"miner-reported",ledger_authority:false,worker:"iMac",address:"d".repeat(64),
   timestamp:Math.floor(Date.now()/1000),total_hashes:500,rate_10s:100,rate_60s:null,rate_15m:null,peak_hs:120};
  assert.equal((await call("POST",write,report)).status,200);
  assert.equal(JSON.parse(calls[1].init.body).worker,"iMac");
  primaryStatus=429;
  assert.equal((await call("POST",write,report)).status,429);
  assert.equal(calls.length,2);
  primaryStatus=200;
  assert.equal((await call("GET",read)).status,200);
  assert.equal(calls.length,2);
 }finally{globalThis.fetch=original;}
});


test("public mining telemetry is anonymous and does not require wallet or bearer token",async()=>{
 const calls=[];
 const publicBinding={idFromName:name=>name,get:id=>({fetch:async request=>{
  calls.push({id,request});
  return Response.json({schema:1,source:"miner-reported",ledger_authority:false});
 }})};
 const publicEnv={...env,IMAC_RELAY_TOKEN:undefined,PUBLIC_TELEMETRY:publicBinding};
 const response=await relay.fetch(request("/telemetry/v1/reports"),publicEnv);
 assert.equal(response.status,200);
 assert.deepEqual(await response.json(),{schema:1,source:"miner-reported",ledger_authority:false});
 assert.equal(calls.length,1);
 assert.equal(calls[0].id,"maxsave-public-mining-telemetry-v1");
 assert.equal(calls[0].request.headers.get("Authorization"),null);
 assert.equal((await relay.fetch(request("/telemetry/v1/reports"),{...publicEnv,PUBLIC_TELEMETRY:undefined})).status,503);
});


test("public telemetry failure cannot intercept existing iMac mining and payment failover",async()=>{
 const original=globalThis.fetch,requests=[];
 const isolated={...env,PUBLIC_TELEMETRY:{idFromName:()=>1,get:()=>({fetch:async()=>{throw Error("telemetry storage down");}})}};
 globalThis.fetch=async(url,init)=>{
  if(url.pathname.startsWith("/telemetry/v1/"))throw Error("local telemetry down");
  requests.push({path:url.pathname+url.search,method:init.method,authorization:init.headers.Authorization});
  return Response.json({ok:true});
 };
 try{
  assert.equal((await relay.fetch(request("/telemetry/v1/reports"),isolated)).status,503);
  assert.equal(requests.length,0);
  const primary=await relay.fetch(request("/api/v2/status"),isolated);
  assert.equal(primary.status,503);
  assert.equal(primary.headers.get("X-MAXSAVE-Backup-Route"),"/backup/api/v2/");
  const routes=[["/api/v2/status","GET"],["/api/v2/blocks?after=0","GET"],["/api/v2/blocks?after=9&limit=60","GET"],["/api/v2/blocks","POST"],["/api/v2/mempool","GET"],["/api/v2/mempool","POST"],["/api/v2/branch?id="+"1".repeat(64),"GET"],["/api/v2/block?id="+"2".repeat(64),"GET"]];
  for(const [route,method] of routes){
   const response=await relay.fetch(request("/backup"+route,{method,...(method==="POST"?{body:"{}"}:{})}),isolated);
   assert.equal(response.status,200);
  }
  for(const path of ["blocks?after=0&limit=61","blocks?after=0&limit=60&extra=1","mempool?after=0&limit=60"])
   assert.equal((await relay.fetch(request("/backup/api/v2/"+path),isolated)).status,400);
  assert.deepEqual(requests,routes.map(([path,method])=>({path,method,authorization:"Bearer "+token})));
  assert.equal((await relay.fetch(request("/backup/api/v2/status"),{...isolated,IMAC_RELAY_TOKEN:undefined})).status,503);
  assert.equal(requests.length,routes.length);
 }finally{globalThis.fetch=original;}
});

test("local public telemetry bypasses Durable Object and keeps internal credentials private",async()=>{
 const original=globalThis.fetch,calls=[];
 const e={...env,PUBLIC_TELEMETRY:{idFromName(){throw Error("must not access cloud storage");}}};
 globalThis.fetch=async(url,init)=>{calls.push({url,init});return Response.json({accepted:true});};
 try{
  for(const path of ["/descriptor","/snapshot?limit=20&wallet="+"b".repeat(64),"/history?identity="+"c".repeat(64)]){
   assert.equal((await relay.fetch(request("/telemetry/v1"+path,{headers:{Authorization:"untrusted"}}),e)).status,200);
  }
  for(const path of ["/challenge","/submit"]){
   assert.equal((await relay.fetch(request("/telemetry/v1"+path,{method:"POST",body:"{}"}),e)).status,200);
  }
  assert.equal(calls.length,5);
  for(const {url,init} of calls){
   assert.equal(url.origin,env.IMAC_RELAY_URL);
   assert.equal(init.headers.Authorization,"Bearer "+token);
   assert.equal(init.redirect,"manual");
   assert.equal(init.cache,"no-store");
  }
  assert.equal((await relay.fetch(request("/telemetry/v1/submit"),e)).status,405);
  assert.equal((await relay.fetch(request("/telemetry/v1/unknown"),e)).status,404);
  assert.equal((await relay.fetch(request("/telemetry/v1/challenge",{method:"POST",body:"x".repeat(2049)}),e)).status,413);
  assert.equal(calls.length,5);
 }finally{globalThis.fetch=original;}
});

test("public telemetry forwarding classifies errors without exposing credentials",async()=>{
 const original=globalThis.fetch,warn=console.warn,logs=[];
 console.warn=(...args)=>logs.push(args);
 const call=()=>relay.fetch(request("/telemetry/v1/snapshot"),env);
 try{
  for(const [make,reason] of [
   [()=>{throw new DOMException("secret "+token,"TimeoutError");},"timeout"],
   [()=>{throw new TypeError("secret "+token);},"fetch-error"],
   [()=>new Response(null,{status:302,headers:{Location:"https://outside.example"}}),"upstream-redirect"],
   [()=>new Response(""),"invalid-response-size"],
   [()=>new Response("invalid json"),"response-json"],
  ]){
   globalThis.fetch=async()=>make();
   const response=await call();
   assert.equal(response.status,503);
   assert.deepEqual(await response.json(),{error:"Local public telemetry unavailable",reason});
  }
  globalThis.fetch=async()=>new Response('{"reports":[],"active_identities":0}',{status:200,headers:{Authorization:"Bearer "+token}});
  const ok=await call();
  assert.equal(ok.status,200);
  assert.equal(ok.headers.get("Authorization"),null);
  assert.equal(await ok.text(),'{"reports":[],"active_identities":0}');
  assert.ok(!JSON.stringify(logs).includes(token));
 }finally{globalThis.fetch=original;console.warn=warn;}
});

test("same URL public telemetry reads bypass stale origin cache",async()=>{
 const original=globalThis.fetch,cache=new Map();
 let stamp=100;
 globalThis.fetch=async(url,init)=>{
  const key=url.href;
  if(init.cache!=="no-store"&&cache.has(key))return Response.json(cache.get(key));
  const value={observed_at:stamp};
  cache.set(key,value);
  return Response.json(value);
 };
 try{
  for(const path of ["/descriptor","/snapshot?limit=20","/history?identity="+"c".repeat(64)]){
   const call=()=>relay.fetch(request("/telemetry/v1"+path),env);
   const first=await call();assert.equal(first.status,200);
   assert.equal((await first.json()).observed_at,stamp);
   stamp+=3600;
   const second=await call();assert.equal(second.status,200);
   assert.equal((await second.json()).observed_at,stamp);
  }
 }finally{globalThis.fetch=original;}
});

test("backup forwards bounded peer announcements without changing Coin routes",async()=>{
 const original = globalThis.fetch;
 const requests = [];
 globalThis.fetch = async (url,init)=>{
  requests.push({url,init});
  return Response.json({ok:true});
 };
 try {
  const path = "/api/v2/peers";
  assert.equal((await relay.fetch(request(path),env)).status,405);
  assert.equal((await relay.fetch(request("/backup"+path+"?after=0"),env)).status,400);
  assert.equal((await relay.fetch(request("/backup"+path,{method:"POST",body:"x".repeat(1025)}),env)).status,413);
  assert.equal(requests.length,0);
  assert.equal((await relay.fetch(request("/backup"+path),env)).status,200);
  assert.equal((await relay.fetch(request("/backup"+path,{method:"POST",body:"{}"}),env)).status,200);
  assert.deepEqual(requests.map(({url,init})=>[url.pathname,init.method,init.headers.Authorization]),[
   [path,"GET","Bearer "+token],[path,"POST","Bearer "+token],
  ]);
 } finally {
  globalThis.fetch = original;
 }
});

test("Coin guide can read only the public backup status via CORS",async t=>{
 t.mock.method(globalThis,"fetch",async()=>Response.json({database_ok:true}));
 for(const path of ["/backup/api/v2/status","/backup/api/v2/peers","/api/v2/status"]){
  const result=await relay.fetch(request(path),env);
  assert.equal(result.headers.get("Access-Control-Allow-Origin"),
    path==="/backup/api/v2/status"?"https://coin.maxsave.workers.dev":null);
  assert.equal(result.headers.has("Access-Control-Allow-Credentials"),false);
 }
});

test("monitor GET retries one timeout on the same origin, preserving wallet scope",async()=>{
 const original=globalThis.fetch, wallet="c".repeat(64);
 try{
  for(const path of ["/backup/api/v2/monitor-stats","/backup/api/v2/monitor-history?period=24h",
                     "/telemetry/v1/snapshot?limit=20&wallet="+wallet,"/telemetry/v1/history?identity="+wallet]){
   const calls=[];
   globalThis.fetch=async(url,init)=>{
    calls.push([url.href,init]);
    if(calls.length===1)throw new DOMException("late","TimeoutError");
    return Response.json({source:"node-reported",ledger_authority:false});
   };
   const response=await relay.fetch(request(path),env);
   assert.equal(response.status,200);
   assert.equal(calls.length,2);
   assert.equal(calls[0][0],calls[1][0]);
   assert.ok(calls[1][0].endsWith(path.replace(/^\/backup/,"")));
   assert.notEqual(calls[0][1].signal,calls[1][1].signal);
   assert.equal(calls[1][1].cache,"no-store");
  }
 }finally{globalThis.fetch=original;}
});

test("retry is bounded and excludes telemetry writes, mining and HTTP errors",async()=>{
 const original=globalThis.fetch,warn=console.warn;
 console.warn=()=>{};
 try{
  for(const [path,method,expected] of [["/telemetry/v1/snapshot","GET",2],
   ["/backup/api/v2/monitor-stats","GET",2],["/backup/api/v2/status","GET",1],
   ["/telemetry/v1/submit","POST",1],["/telemetry/v1/challenge","POST",1]]){
   let calls=0;
   globalThis.fetch=async()=>{calls++;throw new DOMException("late","TimeoutError");};
   const res=await relay.fetch(request(path,method==="POST"?{method,body:"{}"}:{}),env);
   assert.equal((await res.json()).reason,"timeout");
   assert.equal(calls,expected);
  }
  let calls=0;
  globalThis.fetch=async()=>{calls++;return Response.json({error:"busy"},{status:429});};
  assert.equal((await relay.fetch(request("/telemetry/v1/snapshot"),env)).status,429);
  assert.equal(calls,1);
 }finally{globalThis.fetch=original;console.warn=warn;}
});
