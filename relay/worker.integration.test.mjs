import {test} from "node:test";
import assert from "node:assert/strict";
import {Miniflare} from "miniflare";
import {mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {createHash} from "node:crypto";

test("SQLite Durable Object survives local runtime restart",async()=>{
 const dir=await mkdtemp(join(tmpdir(),"maxsave-do-"));
 let mf;
 const start=()=>new Miniflare({
  modules:true,scriptPath:"relay/worker.mjs",compatibilityDate:"2026-08-06",
  durableObjects:{RELAY:{className:"DiscoveryRelay",useSQLite:true}},
  durableObjectsPersist:dir
 });
 const url="http://localhost/api/v2/mempool";
 const genesis=createHash("sha256").update("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest("hex");
 const post=(i)=>{const data=Buffer.from(JSON.stringify([[i.toString(16).padStart(64,"0")+":reward",[["a".repeat(64),1]],"b".repeat(128)]])).toString("base64");
  const body=JSON.stringify({genesis,emission_version:4,data});
  return mf.dispatchFetch(url,{method:"POST",headers:{"content-type":"application/json","content-length":String(Buffer.byteLength(body))},body});
 };
 try {
  mf=start();
  const res=await post(0);assert.equal(res.status,200,await res.clone().text());
  const first=await res.json();assert.equal(first.validated_ledger,false);
  assert.equal((await (await post(0)).json()).id,first.id);
  for(let i=1;i<16;i++)assert.equal((await post(i)).status,200);
  assert.equal((await post(16)).status,429);
  const page=await (await mf.dispatchFetch(url)).json();
  assert.equal(page.packages.length,8);
  await mf.dispose();mf=null;
  mf=start();
  const next=await (await mf.dispatchFetch(url+"?after="+page.packages[7].seq)).json();
  assert.equal(next.packages.length,8);
  assert.equal((await (await post(0)).json()).id,first.id);
  assert.equal((await mf.dispatchFetch(url+"?after=-1")).status,400);
 }finally{if(mf)await mf.dispose();await rm(dir,{recursive:true,force:true});}
});

test("signed payment crosses local HTTP relay into independent miner",async()=>{
 const {execFile}=await import("node:child_process");
 const {promisify}=await import("node:util");
 const mf=new Miniflare({modules:true,scriptPath:"relay/worker.mjs",compatibilityDate:"2026-08-06",host:"127.0.0.1",port:0,durableObjects:{RELAY:{className:"DiscoveryRelay",useSQLite:true}}});
 try{
  const url=await mf.ready;
  const {stdout}=await promisify(execFile)("python",["-m","relay.local_payment_e2e",url.href],{timeout:30000});
  assert.match(stdout,/PASS: local HTTP relay/);
 }finally{await mf.dispose();}
});

// Synthetic archive rows test storage migration and raw retrieval, not proof validity.
test("online archive preserves legacy rows and supports indexed lookup",async()=>{
 const mf=new Miniflare({modules:true,scriptPath:"relay/worker.mjs",compatibilityDate:"2026-08-06",durableObjects:{RELAY:{className:"DiscoveryRelay",useSQLite:true}}});
 try{
  const base="http://localhost/api/v2/",status=await (await mf.dispatchFetch(base+"status")).json();
  assert.equal(status.archive_bytes,0);assert.ok(status.cache_limit>1024);assert.equal(status.ledger_authority,false);
  const payload=Buffer.from("archive fixture"),raw=Buffer.alloc(120);raw.write("MSVPOW02");Buffer.from(status.genesis,"hex").copy(raw,8);createHash("sha256").update(payload).digest().copy(raw,40);
  const id=createHash("sha256").update(createHash("sha256").update(raw).digest()).digest("hex"),data=Buffer.concat([raw,payload]).toString("base64");
  const body=JSON.stringify({genesis:status.genesis,emission_version:4,data});
  const post=()=>mf.dispatchFetch(base+"blocks",{method:"POST",headers:{"content-type":"application/json","content-length":String(Buffer.byteLength(body))},body});
  assert.equal((await post()).status,200);assert.equal((await post()).status,200);
  const result=await (await mf.dispatchFetch(base+"block?id="+id)).json();assert.equal(result.block.data,data);assert.equal(result.validated_ledger,false);
  const next=await (await mf.dispatchFetch(base+"status")).json();assert.equal(next.cached_blocks,1);assert.equal(next.archive_bytes,data.length);
  assert.equal((await mf.dispatchFetch(base+"block?id=invalid")).status,400);
 }finally{await mf.dispose();}
});
