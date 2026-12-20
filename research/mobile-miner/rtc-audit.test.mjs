import {test} from "node:test";
import assert from "node:assert/strict";
import {HeaderChain,bytes,concat,unhex,sha,GENESIS_TIME} from "./header-chain.mjs";
import {auditBlock,manualAudit} from "./rtc-audit.mjs";

const now=GENESIS_TIME+1n;
async function fixture(){
 const chain=await HeaderChain.create(()=>new Uint8Array(32),()=>({}));
 const {target}=await chain.context(chain.id);
 const payload=new Uint8Array([42]);
 const raw=concat(new TextEncoder().encode("MSVPOW02"),unhex(chain.id),
  await sha(payload),bytes(target,32),bytes(now,8),bytes(0n,8));
 return {chain,data:concat(raw,payload)};
}
test("trial validates proof and ledger without importing the peer tip",async()=>{
 const {chain,data}=await fixture();
 const entry=await auditBlock(chain,data,now);
 assert.equal(entry.height,1);
 assert.equal(entry.known,false);
 chain.nextState=()=>{throw Error("ledger rejected");};
 await assert.rejects(auditBlock(chain,data,now),/ledger rejected/);
 chain.hash=()=>new Uint8Array(32).fill(255);
 await assert.rejects(auditBlock(chain,data,now),/invalid proof/);
 data[120]^=1;
 await assert.rejects(auditBlock(chain,data,now),/payload commitment/);
 assert.equal(chain.tip,chain.id);
 assert.equal(chain.entries.size,1);
});
test("bounded input, no sharing after stop or without a public block",async()=>{
 const {chain,data}=await fixture();
 await assert.rejects(auditBlock(chain,new Uint8Array(65657),now));
 const ctl=new AbortController();
 const audit=manualAudit(ctl.signal,{});
 await assert.rejects(audit.api.offer(),/No recent/);
 audit.remember({raw:data.slice(0,120),payload:data.slice(120)});
 ctl.abort();
 await assert.rejects(audit.api.offer(),/unavailable/);
});
