import {test} from "node:test";
import assert from "node:assert/strict";
import {HeaderChain,bytes,concat,sha,unhex} from "./header-chain.mjs";
import {nextLedger} from "./ledger.mjs";
import {chainstateCache} from "./chainstate-cache.mjs";

test("authenticated checkpoint restores branches and ledger, and rejects invalid data",async()=>{
 const secret=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
 const hash=async()=>new Uint8Array(32);
 const original=await HeaderChain.create(hash,nextLedger);
 const encoder=new TextEncoder();
 const payload=encoder.encode(JSON.stringify(["a".repeat(64),0,[]]));
 const payloadHash=await sha(payload);
 async function append(parent,nonce){
  const {target}=await original.context(parent);
  const time=original.entries.get(parent).timestamp+1n;
  const raw=concat(encoder.encode("MSVPOW02"),unhex(parent),payloadHash,
   bytes(target,32),bytes(time,8),bytes(nonce,8));
  return original.accept(raw,payload,time);
 }
 const first=await append(original.id,1n);
 await append(first.id,2n);
 await append(first.id,3n);
 await append(original.tip,4n);
 let row;
 const storage={saveCheckpoint:async value=>{row=value;},checkpoint:async()=>row};
 const cache=chainstateCache(storage,secret,original.id,"revision","/api/v2/");
 await cache.save(original,4);
 const restored=await HeaderChain.create(()=>{throw Error("Unexpected proof calculation");},nextLedger);
 assert.equal(await cache.restore(restored),4);
 assert.equal(restored.tip,original.tip);
 assert.deepEqual(restored.entries,original.entries);
 const wrong=chainstateCache(storage,secret,original.id,"revision-2","/api/v2/");
 assert.equal(await wrong.restore(restored),null);
 const wrongGateway=chainstateCache(storage,secret,original.id,"revision","https://peer.example/api/v2/");
 assert.equal(await wrongGateway.restore(restored),null);
 row.data[0]^=1;
 assert.equal(await cache.restore(restored),null);
 assert.equal(restored.tip,original.tip);
 const slots=new Map();
 const db={saveCheckpoint:async (value,slot)=>slots.set(slot,value),checkpoint:async slot=>slots.get(slot)};
 const primary=chainstateCache(db,secret,original.id,"revision","/api/v2/");
 const backup=chainstateCache(db,secret,original.id,"revision","/backup/api/v2/");
 await primary.save(original,4);
 await backup.save(original,2285);
 assert.equal(slots.size,2);
 const reboot=await HeaderChain.create(hash,nextLedger);
 assert.equal(await backup.resume(reboot),2285);
 assert.deepEqual(reboot.entries,original.entries);
 await append(original.tip,5n);
 const localTip=original.tip;
 assert.equal(await backup.resume(original),2285);
 assert.equal(original.tip,localTip);
 assert.equal(await primary.restore(reboot),4);
 slots.set("chainstate:/backup/api/v2/",slots.get("chainstate"));
 assert.equal(await backup.resume(original),null);
 assert.equal(original.tip,localTip);
});
