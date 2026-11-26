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
