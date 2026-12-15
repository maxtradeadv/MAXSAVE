import {test} from "node:test";
import assert from "node:assert/strict";
import worker,{validMessage,inspectBlock,DiscoveryRelay,validPackageShape} from "./worker.mjs";
import {createHash} from "node:crypto";
const d=b=>createHash("sha256").update(createHash("sha256").update(b).digest()).digest();
const payload=Buffer.from("MAXSAVE discovery testnet v1");
const anchor=Buffer.alloc(112);anchor.write("MSVLOCAL");d(payload).copy(anchor,40);anchor.fill(255,72,104);
const genesis=d(anchor).toString("hex");
test("native discovery header commitment",async()=>{
 const b=Buffer.alloc(112);b.write("MSVLOCAL");d(anchor).copy(b,8);d(Buffer.from("lab")).copy(b,40);b.fill(255,72,104);b[72]=15;
 for(let i=0;i<10000;i++){b.writeBigUInt64BE(BigInt(i),104);if(d(b)[0]<16)break;}
 const raw=Buffer.concat([b,Buffer.from("lab")]);
 assert.equal((await inspectBlock(raw.toString("base64"))).parent,genesis);
 raw[112]^=1;await assert.rejects(inspectBlock(raw.toString("base64")));
});
test("public routes do not require founder token",async()=>{
 const env={ASSETS:{fetch:()=>new Response("PWA")},RELAY:{idFromName:()=>1,get:()=>({fetch:()=>new Response("public")})}};
 assert.equal(await (await worker.fetch(new Request("https://coin.example/"),env)).text(),"PWA");
 assert.equal((await worker.fetch(new Request("https://coin.example/api/blocks"),env)).status,200);
 assert.equal((await worker.fetch(new Request("https://coin.example/v1/discovery"),env)).status,426);
 assert.equal((await worker.fetch(new Request("https://coin.example/v1/discovery",{headers:{Upgrade:"websocket"}}),env)).status,200);
 assert.equal((await worker.fetch(new Request("https://coin.example/api/blocks",{method:"POST"}),env)).status,405);
});
test("database status queries SQL",async()=>{
 let queries=0;
 const sql={exec(){queries++;return {one:()=>({n:0})}}};
 const relay=new DiscoveryRelay({storage:{sql}},{});
 const res=await relay.fetch(new Request("https://coin.example/api/status"));
 const value=await res.json();
 assert.equal(value.database_ok,true);assert.equal(value.genesis,genesis);assert.equal(value.ledger_authority,false);assert.equal(queries,2);assert.equal(value.token_required,false);
});

test("public mempool persists bounded advisory packages, deduplicates and paginates",async()=>{
 const rows=[];let seq=0, admission=null;
 const result=a=>({toArray:()=>a,one:()=>a[0]});
 const sql={exec(q,...p){
  if(q.startsWith("CREATE TABLE"))return result([]);
  if(q.startsWith("INSERT OR IGNORE INTO mempool_admission")){if(!admission)admission={window:p[0],count:0};return result([]);}
  if(q.startsWith("UPDATE mempool_admission SET window")){if(admission.window!==p[0])admission={window:p[0],count:0};return result([]);}
  if(q.startsWith("SELECT count FROM mempool_admission"))return result([admission]);
  if(q.startsWith("UPDATE mempool_admission SET count")){admission.count++;return result([]);}
  if(q.startsWith("DELETE FROM mempool")){for(let i=rows.length-1;i>=0;i--)if(rows[i].expires<=p[0])rows.splice(i,1);return result([]);}
  if(q.startsWith("SELECT 1 FROM mempool"))return result(rows.filter(x=>x.id===p[0]));
  if(q.startsWith("SELECT COUNT(*) AS n FROM mempool"))return result([{n:rows.length}]);
  if(q.startsWith("INSERT OR IGNORE INTO mempool")){if(!rows.some(x=>x.id===p[0]))rows.push({seq:++seq,id:p[0],data:p[1],expires:p[2]});return result([]);}
  if(q.startsWith("SELECT seq,id,data FROM mempool"))return result(rows.filter(x=>x.seq>p[0]).slice(0,8).map(({seq,id,data})=>({seq,id,data})));
  throw Error("unexpected SQL: "+q);
 }};
 const relay=new DiscoveryRelay({storage:{sql}},{});
 const url="https://coin.example/api/v2/mempool";
 const anchor=createHash("sha256").update("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest("hex");
 const post=(i,g=anchor)=>{const body=JSON.stringify({genesis:g,emission_version:4,data:Buffer.from(JSON.stringify([[i.toString(16).padStart(64,"0")+":reward",[["a".repeat(64),1]],"b".repeat(128)]])).toString("base64")});return relay.fetch(new Request(url,{method:"POST",body,headers:{"Content-Length":String(Buffer.byteLength(body))}}));};
 assert.equal((await post(0,"bad")).status,400);
 const first=await (await post(0)).json();assert.equal(first.cached,true);assert.equal(first.validated_ledger,false);
 assert.equal((await (await post(0)).json()).id,first.id);
 for(let i=1;i<16;i++)assert.equal((await post(i)).status,200);
 assert.equal((await post(16)).status,429);
 for(let i=16;i<64;i++){if(i%16===0)admission.window=-1;assert.equal((await post(i)).status,200);}
 admission.window=-1;
 assert.equal(rows.length,64);assert.equal((await post(64)).status,507);
 const page=await (await relay.fetch(new Request(url))).json();
 assert.equal(page.packages.length,8);assert.equal(page.genesis,anchor);
 const second=await (await relay.fetch(new Request(url+"?after="+page.packages[7].seq))).json();
 assert.equal(second.packages[0].seq,9);
 rows[0].expires=0;assert.equal((await post(64)).status,200);assert.equal(rows.length,64);
 assert.equal((await relay.fetch(new Request(url+"?after=-1"))).status,400);
});

test("relay rejects malformed package shapes",()=>{
 const input="a".repeat(64)+":reward", output=["b".repeat(64),1], sig="c".repeat(128);
 assert.equal(validPackageShape([[input,[output],sig]]),true);
 assert.equal(validPackageShape([[[input,input],[output],[sig,sig]]]),false);
 assert.equal(validPackageShape([[input,[],sig]]),false);
 assert.equal(validPackageShape([[input,[output],"bad"]]),false);
 assert.equal(validPackageShape([[input,[[output[0],-1]],sig]]),false);
});


test("coin worker exposes independent public telemetry without credentials and with CORS",async()=>{
 const calls=[];
 const env={ASSETS:{fetch:()=>new Response("PWA")},RELAY:{idFromName:()=>1,get:()=>({fetch:()=>new Response("public")})},
  PUBLIC_TELEMETRY:{idFromName:name=>name,get:id=>({fetch:async request=>{
   calls.push({id,request});
   return Response.json({schema:1,source:"miner-reported",ledger_authority:false});
  }})}};
 const response=await worker.fetch(new Request("https://coin.example/telemetry/v1/reports"),env);
 assert.equal(response.status,200);
 assert.equal(response.headers.get("Access-Control-Allow-Origin"),"*");
 assert.equal((await response.json()).source,"miner-reported");
 assert.equal(calls[0].id,"maxsave-public-mining-telemetry-v1");
 assert.equal(calls[0].request.headers.get("Authorization"),null);
 const preflight=await worker.fetch(new Request("https://coin.example/telemetry/v1/submit",{method:"OPTIONS"}),env);
 assert.equal(preflight.status,204);
 assert.equal(preflight.headers.get("Access-Control-Allow-Methods"),"GET,POST,OPTIONS");
});

test("online status uses a single tail lookup on every poll",async()=>{
 let reads=0;
 const sql={exec(query){
  if(query.startsWith("CREATE TABLE"))return;
  assert.equal(query,"SELECT seq FROM cache ORDER BY seq DESC LIMIT 1");
  reads++;
  return {toArray:()=>[{seq:2222}]};
 }};
 const relay=new DiscoveryRelay({storage:{sql}},{});
 for(let i=0;i<10;i++){
  const status=await (await relay.fetch(new Request("https://coin.example/api/v2/status"))).json();
  assert.equal(status.cached_blocks,2222);
 }
 assert.equal(reads,10);
});
