import {readFileSync} from "node:fs";
const expected=JSON.parse(readFileSync(new URL("../../tests/release_expectations.json",import.meta.url)));
import {test} from "node:test";
import assert from "node:assert/strict";
import {HeaderChain,bytes,concat,sha,unhex} from "./header-chain.mjs";
import {nextLedger} from "./ledger.mjs";
import {chainstateCache,reuseVerifiedHistory,matchesBoundary} from "./chainstate-cache.mjs";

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
 await cache.save(original,4,first.id);
 const raw=concat(encoder.encode("MSVPOW02"),unhex(first.parent),payloadHash,
  bytes(first.target,32),bytes(first.timestamp,8),bytes(first.nonce,8));
 const boundary={seq:4,id:first.id,data:Buffer.from(concat(raw,payload)).toString("base64")};
 const restored=await HeaderChain.create(()=>{throw Error("Unexpected proof calculation");},nextLedger);
 assert.equal(await cache.restore(restored),4);
 assert.equal(restored.tip,original.tip);
 assert.equal(cache.boundary(),first.id);
 assert.equal(await matchesBoundary(restored,4,cache.boundary(),boundary),true);
 assert.equal(await matchesBoundary(restored,5,first.id,boundary),false);
 assert.equal(await matchesBoundary(restored,4,original.tip,boundary),false);
 assert.equal(await matchesBoundary(restored,4,first.id,{...boundary,data:boundary.data.slice(0,-4)}),false);
 assert.equal(await matchesBoundary(restored,4,first.id,null),false);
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

test("Coin restart reuses authenticated backup blocks without borrowing its cursor",async()=>{
 const secret=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
 const rows=new Map();
 const db={saveCheckpoint:async(value,key)=>rows.set(key,value),checkpoint:async key=>rows.get(key)};
 const source=await HeaderChain.create(async()=>new Uint8Array(32),nextLedger);
 const store=base=>chainstateCache(db,secret,source.id,"revision",base);
 const coin="/api/v2/",backup="/backup/api/v2/";
 const encoder=new TextEncoder(),payload=encoder.encode(JSON.stringify(["a".repeat(64),0,[]]));
 const frames=[];
 for(let i=1;i<=3;i++){
  const time=source.entries.get(source.tip).timestamp+1n;
  const {target}=await source.context(source.tip);
  const raw=concat(encoder.encode("MSVPOW02"),unhex(source.tip),await sha(payload),bytes(target,32),bytes(time,8),bytes(BigInt(i),8));
  frames.push({raw,time});
  await source.accept(raw,payload,time);
  if(i===1)await store(coin).save(source,1);
  if(i===2)await store(backup).save(source,98);
 }
 let hashes=0;
 const chain=await HeaderChain.create(async()=>{hashes++;return new Uint8Array(32);},nextLedger);
 const cursor=await store(coin).restore(chain);
 assert.equal(await reuseVerifiedHistory(chain,store,coin,[coin,backup]),1);
 assert.equal(chain.entries.get(chain.tip).height,2);
 assert.equal(cursor,1);
 await assert.rejects(chain.accept(frames[1].raw,new Uint8Array(),frames[1].time),/payload commitment/);
 for(const {raw,time} of frames.slice(cursor))await chain.accept(raw,payload,time);
 assert.equal(hashes,1);
 assert.equal(chain.tip,source.tip);
 rows.get("chainstate:"+backup).data[0]^=1;
 const fresh=await HeaderChain.create(async()=>new Uint8Array(32),nextLedger);
 assert.equal(await reuseVerifiedHistory(fresh,store,coin,[coin,backup]),0);
 assert.equal(fresh.entries.size,1);
});

test("release pin restores the exact journal boundary with no historical proof calls",async()=>{
 const {readFile}=await import("node:fs/promises");
 const {restoreRelease,RELEASE_COIN,RELEASE_BACKUP}=await import("./chainstate-cache.mjs");
 const data=new Uint8Array(await readFile(new URL("../../maxsave/mining-checkpoint-v1.json",import.meta.url)));
 const snapshot=JSON.parse(new TextDecoder().decode(data));
 const chain=await HeaderChain.create(()=>assert.fail("unexpected historical proof"),nextLedger);
 const row={seq:RELEASE_COIN,id:snapshot.lastId,data:snapshot.frames[RELEASE_COIN-1]};
 assert.equal(await restoreRelease(chain,data,RELEASE_COIN,{...row,id:"0".repeat(64)}),null);
 const corrupt=data.slice();corrupt[50]^=1;
 assert.equal(await restoreRelease(chain,corrupt,RELEASE_COIN,row),null);
 assert.equal(chain.tip,chain.id);
 assert.equal(await restoreRelease(chain,data,RELEASE_COIN,row),snapshot.cursor);
 const tip=chain.entries.get(chain.tip);
 const {stateCommitment}=await import("./chainstate-cache.mjs");
 const vector={id:chain.id,entries:chain.entries,tip:chain.ancestor(chain.tip,60).id};
 assert.equal(await stateCommitment(vector),"a9b84b0a372621adb3ebdd665ec97407d420511873b087d73e93afa416a666ce");
 assert.equal(tip.height,expected.height);
 assert.equal(tip.state.issued,BigInt(expected.issued));
 assert.equal(chain.entries.size,snapshot.entries.length+1);
 assert.equal(await restoreRelease(chain,data,RELEASE_BACKUP,row),null);
 assert.equal(await restoreRelease(chain,data,RELEASE_BACKUP,{...row,seq:snapshot.backupOrder.length}),snapshot.backupOrder.length);
 assert.equal(chain.entries.get(chain.tip),tip);
});

test("independent audit resumes at 60 and compares release ledger",async()=>{
 const {readFile}=await import("node:fs/promises");
 const {restoreRelease,RELEASE_COIN,auditCache,auditRelease,AuditMismatch}=await import("./chainstate-cache.mjs");
 const data=new Uint8Array(await readFile(new URL("../../maxsave/mining-checkpoint-v1.json",import.meta.url)));
 const snapshot=JSON.parse(new TextDecoder().decode(data));
 const active=await HeaderChain.create(()=>assert.fail("foreground proof"),nextLedger);
 const row={seq:RELEASE_COIN,id:snapshot.lastId,data:snapshot.frames[RELEASE_COIN-1]};
 await restoreRelease(active,data,RELEASE_COIN,row);
 const secret=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
 let saved,receipt,calls=0;
 const storage={
  saveCheckpoint:(row,key,extra)=>{saved=structuredClone(row);receipt=structuredClone(extra.row);},
  checkpoint:key=>key==="chainstate:audit"?saved:receipt
 };
 const slot=auditCache(storage,secret,active.id,"test");
 const fresh=()=>HeaderChain.create(()=>{calls++;return new Uint8Array(32);},nextLedger);
 let elapsed=0;
 await assert.rejects(auditRelease(data,active,await fresh(),slot,()=>{elapsed+=10000;},
  h=>{if(h===3)throw Error("short session");},()=>elapsed),/short session/);
 assert.equal(await slot.restore(await fresh()),3);
 await assert.rejects(auditRelease(data,active,await fresh(),slot,()=>{},h=>{if(h===60)throw Error("pause");}),/pause/);
 saved.data[0]^=1;
 assert.equal(await slot.restore(await fresh()),null);
 assert.equal(await slot.restore(await fresh(),active),60);
 const otherSecret=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
 for(const badSlot of [auditCache(storage,otherSecret,active.id,"test"),auditCache(storage,secret,active.id,"other")])
  assert.equal(await badSlot.restore(await fresh(),active),null);
 const original=structuredClone(receipt);
 for(const bad of [null,{...original,complete:true},{...original,tip:active.tip},{...original,tag:new ArrayBuffer(32)}]){
  receipt=bad;
  const untouched=await fresh();
  assert.equal(await slot.restore(untouched,active),null);
  assert.equal(untouched.tip,untouched.id);
 }
 receipt=original;
 const at60=active.entries.get(receipt.tip);
 at60.state.issued++;
 assert.equal(await slot.restore(await fresh(),active),null);
 at60.state.issued--;
 const alternate={id:active.id,entries:active.entries,tip:at60.parent};
 assert.equal(await slot.restore(await fresh(),alternate),null);
 await assert.rejects(auditRelease(data,active,await fresh(),slot,()=>{},h=>{if(h===2160)throw Error("reopen");}),/reopen/);
 const restored=await fresh();
 saved=null;
 assert.equal(await slot.restore(restored,active),2160);
 assert.equal(restored.entries.size,2114);
 assert.equal([...restored.entries.values()].filter(e=>e.state).length,1);
 assert.equal(await auditRelease(data,active,await fresh(),slot,()=>{},()=>{}),true);
 assert.equal(calls,expected.height);
 const noDownload=()=>assert.fail("completed audit should not download the release");
 assert.equal(await auditRelease(noDownload,active,await fresh(),slot,()=>{},()=>{}),true);
 const completed=saved;
 saved=null;
 assert.equal(await auditRelease(noDownload,active,await fresh(),slot,()=>{},()=>{}),true);
 saved=completed;
 active.entries.get(active.tip).state.issued++;
 await assert.rejects(auditRelease(noDownload,active,await fresh(),slot,()=>{},()=>{}),AuditMismatch);
 await assert.rejects(auditRelease(data,active,await fresh(),slot,()=>{},()=>{}),AuditMismatch);
 assert.equal(calls,expected.height);
 saved.data[0]^=1;
 assert.equal(await slot.restore(await fresh()),null);
});

test("previous release audit resumes on the same branch without claiming completion",async()=>{
 const {readFile}=await import("node:fs/promises");
 const {restoreRelease,RELEASE_COIN,auditCache,auditRelease}=await import("./chainstate-cache.mjs");
 const data=new Uint8Array(await readFile(new URL("../../maxsave/mining-checkpoint-v1.json",import.meta.url)));
 const snapshot=JSON.parse(new TextDecoder().decode(data));
 let calls=0,saved;
 const fresh=()=>HeaderChain.create(()=>{calls++;return new Uint8Array(32);},nextLedger);
 const active=await fresh();
 const row={seq:RELEASE_COIN,id:snapshot.lastId,data:snapshot.frames[RELEASE_COIN-1]};
 await restoreRelease(active,data,RELEASE_COIN,row);
 const secret=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
 const storage={saveCheckpoint:r=>{saved=r;},checkpoint:key=>key==="chainstate:audit"?saved:null};
 const slot=auditCache(storage,secret,active.id,"test");
 const oldTip=active.ancestor(active.tip,expected.previousHeight).id;
 await slot.save({tip:oldTip,entries:active.entries},true);
 const previous=expected.previousPin;
 const domain=new TextEncoder().encode(JSON.stringify(["audit-v1",active.id,"test",previous]));
 saved.tag=await crypto.subtle.sign("HMAC",secret,concat(domain,saved.data));
 const audit=await fresh();
 assert.equal(await slot.restore(audit,{id:active.id,entries:active.entries,tip:active.id}),null);
 assert.equal(audit.tip,audit.id);
 assert.equal(await slot.restore(audit,active),expected.previousHeight);
 assert.equal(audit.auditComplete,false);
 assert.equal(await auditRelease(()=>data,active,await fresh(),slot,()=>{},()=>{}),true);
 assert.equal(calls,expected.height-expected.previousHeight);
 assert.equal(await auditRelease(()=>assert.fail("should reuse completion"),active,await fresh(),slot,()=>{},()=>{}),true);
});

test("branch coins match Map across rotations, deletion and forks",async()=>{
 const {BranchCoins}=await import("./ledger.mjs");
 let coins=new BranchCoins(),reference=new Map(),seed=43;
 const snapshots=[];
 for(let i=0;i<5000;i++){
  if(i%250===0){
   snapshots.push([coins,new Map(reference)]);
   coins=new BranchCoins(coins);
  }
  seed=(Math.imul(seed,1664525)+1013904223)>>>0;
  const key=String((seed>>>8)%321);
  if(seed%3===0)assert.equal(coins.delete(key),reference.delete(key));
  else{coins.set(key,i);reference.set(key,i);}
  assert.equal(coins.size,reference.size);
  assert.equal(coins.get(key),reference.get(key));
 }
 for(const [branch,expected] of [...snapshots,[coins,reference]]){
  assert.deepEqual(new Map(branch),expected);
  assert.ok((branch.root?.depth??0)<=2*Math.log2(branch.size+1));
 }
});

test("over 10k active blocks plus fork survive authenticated restore without new proofs",async()=>{
 const secret=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
 const chain=await HeaderChain.create(()=>new Uint8Array(32),nextLedger);
 const enc=new TextEncoder(),payload=enc.encode(JSON.stringify(["a".repeat(64),0,[]]));
 const digest=await sha(payload);
 async function append(parent,nonce){
  const {target}=await chain.context(parent);
  const time=chain.entries.get(parent).timestamp+60n;
  const raw=concat(enc.encode("MSVPOW02"),unhex(parent),digest,bytes(target,32),bytes(time,8),bytes(nonce,8));
  return chain.accept(raw,payload,time);
 }
 for(let i=0;i<10001;i++)await append(chain.tip,1n);
 const fork=await append(chain.entries.get(chain.tip).parent,2n);
 assert.equal(chain.entries.get(chain.tip).height,10001);
 assert.notEqual(chain.tip,fork.id);
 let row;
 const cache=chainstateCache({saveCheckpoint:r=>{row=r;},checkpoint:()=>row},secret,chain.id,"growth","/api/v2/");
 assert.equal(await cache.save(chain,10002,fork.id),true);
 assert.ok(row.data.length>4*1024*1024);
 const restored=await HeaderChain.create(()=>assert.fail("historical hash"),nextLedger);
 assert.equal(await cache.restore(restored),10002);
 assert.equal(cache.boundary(),fork.id);
 assert.equal(restored.tip,chain.tip);
 for(const id of [fork.id,chain.tip]){
  const state=restored.entries.get(id).state;
  assert.deepEqual(new Map(state.coins),new Map(chain.entries.get(id).state.coins));
  assert.equal(state.issued,chain.entries.get(id).state.issued);
 }
});
