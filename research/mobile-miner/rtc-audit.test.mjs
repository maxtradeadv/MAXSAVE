import {test} from "node:test";
import assert from "node:assert/strict";
import {HeaderChain,bytes,concat,unhex,sha,GENESIS_TIME} from "./header-chain.mjs";
import {auditBlock,auditSeries,manualAudit} from "./rtc-audit.mjs";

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

test("transport error after receipt preserves the queued block",async t=>{
 const {chain,data}=await fixture();
 let pc;
 const previous=globalThis.RTCPeerConnection;
 t.after(()=>{
  if(previous===undefined)delete globalThis.RTCPeerConnection;
  else globalThis.RTCPeerConnection=previous;
 });
 globalThis.RTCPeerConnection=class{
  constructor(){pc=this;this.iceGatheringState="complete";}
  setRemoteDescription(){}
  createAnswer(){return {sdp:"a=candidate:test"};}
  setLocalDescription(desc){this.localDescription=desc;}
  close(){}
 };
 const ctl=new AbortController();
 t.after(()=>ctl.abort());
 const audit=manualAudit(ctl.signal,{charge(){}});
 await audit.api.answer("m=application test");
 const dc={label:"maxsave-block-v1",ordered:true,send:msg=>assert.equal(msg,"received")};
 pc.ondatachannel({channel:dc});
 dc.onmessage({data:data.buffer});
 dc.onmessage({data:"end"});
 dc.onerror();
 assert.equal(audit.api.status(),"queued");
 await audit.drain(chain,now);
 assert.equal(audit.api.status().height,1);
 assert.equal(chain.entries.size,1);
});

test("series audit checks continuity and leaves the active chain untouched",async()=>{
 const {chain,data}=await fixture();
 const {chain:author}=await fixture();
 const first=await author.accept(data.slice(0,120),data.slice(120),now);
 const {target}=await author.context(first.id);
 const next=concat(data.slice(0,8),unhex(first.id),data.slice(40,72),
  bytes(target,32),bytes(now+1n,8),bytes(1n,8),data.slice(120));
 const result=await auditSeries(chain,[data,next],now);
 assert.equal(result.height,2);
 assert.equal(result.count,2);
 await assert.rejects(auditSeries(chain,[data,data],now),/Discontinuous/);
 await assert.rejects(auditSeries(chain,Array(9).fill(data),now),/Invalid/);
 assert.equal(chain.entries.size,1);
});
