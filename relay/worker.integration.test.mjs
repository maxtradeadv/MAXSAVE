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

test("online relay accepts 4096 frames and serves them when full", async () => {
  const dir=await mkdtemp(join(tmpdir(),"maxsave-frame-count-"));
  const start=()=>new Miniflare({
    durableObjectsPersist:dir,
    modules: true, scriptPath: "relay/worker.mjs", compatibilityDate: "2026-08-06",
    durableObjects: {RELAY: {className: "DiscoveryRelay", useSQLite: true}},
  });
  let mf=start();
  const base = "http://localhost/api/v2/";
  const count=async()=> (await (await mf.dispatchFetch(base+"status")).json()).cached_blocks;
  const sha = bytes => createHash("sha256").update(bytes).digest();
  const genesis = sha("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").toString("hex");
  const payloadDigest = sha(Buffer.alloc(0));
  const post = body => mf.dispatchFetch(base + "blocks", {
    method: "POST", headers: {"content-length": String(Buffer.byteLength(body))}, body,
  });

  let parent = genesis;
  let lastAccepted;
  try {
    assert.equal(await count(),0);
    for (let seq = 1; seq <= 4097; seq++) {
      // Synthetic frames exercise relay admission without mining consensus blocks.
      const header = Buffer.alloc(120);
      header.write("MSVPOW02");
      Buffer.from(parent, "hex").copy(header, 8);
      const payload=seq>100&&seq<=112?Buffer.alloc(65536):Buffer.alloc(0);
      (payload.length?sha(payload):payloadDigest).copy(header, 40);
      header.writeUInt32BE(seq, 116);
      const body = JSON.stringify({genesis, emission_version: 4, data: Buffer.concat([header,payload]).toString("base64")});
      const response = await post(body);
      const result = await response.json();
      if (seq === 4097) {
        assert.equal(response.status, 507);
        assert.equal(result.error, "capacity reached");
      } else {
        assert.equal(response.status, 200, `frame ${seq}: ${JSON.stringify(result)}`);
        parent = sha(sha(header)).toString("hex");
        assert.equal(result.id, parent);
        lastAccepted = body;
        if(seq===1 || seq===2222){
          assert.equal((await post(body)).status,200);
          assert.equal(await count(),seq);
          if(seq===2222){
            await mf.dispose();
            mf=start();
            assert.equal(await count(),seq);
          }
        }
      }
    }
    assert.equal((await post(lastAccepted)).status, 200);
    const status = await (await mf.dispatchFetch(base + "status")).json();
    assert.equal(status.cache_limit, 4096);
    assert.equal(status.cached_blocks, 4096);
    const large=await (await mf.dispatchFetch(base+"blocks?after=100&limit=60")).text();
    assert.ok(Buffer.byteLength(large)<800000);
    const clipped=JSON.parse(large).blocks;
    assert.ok(clipped.length>=8&&clipped.length<12);
    const next=await (await mf.dispatchFetch(base+"blocks?after="+clipped.at(-1).seq+"&limit=60")).json();
    assert.equal(next.blocks[0].seq,101+clipped.length);
    const oldBoundary = await (await mf.dispatchFetch(base + "blocks?after=1024")).json();
    assert.equal(oldBoundary.blocks[0].seq, 1025);
    assert.equal(oldBoundary.blocks.length,8);
    assert.equal(status.block_page_limit,60);
    const bulk=await (await mf.dispatchFetch(base+"blocks?after=1024&limit=60")).json();
    assert.deepEqual(bulk.blocks.map(row=>row.seq),Array.from({length:60},(_,i)=>1025+i));
    const oversized=await (await mf.dispatchFetch(base+"blocks?after=1024&limit=6000")).json();
    assert.equal(oversized.blocks.length,8);
    const tail = await (await mf.dispatchFetch(base + "blocks?after=4095")).json();
    assert.deepEqual(tail.blocks.map(({seq, id}) => ({seq, id})), [{seq: 4096, id: parent}]);
    const end = await (await mf.dispatchFetch(base + "blocks?after=4096")).json();
    assert.deepEqual(end.blocks, []);
  } finally {
    await mf.dispose();
    await rm(dir,{recursive:true,force:true});
  }
});
