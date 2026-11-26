// Offline browser proof integration; lab target is never used by a network client.
import {HeaderChain,unhex,hex,decode} from "./header-chain.mjs";
import {nextLedger,selectPackages,balance} from "./ledger.mjs";
import {replayPair} from "./parallel-replay.mjs";
import {openCache} from "./block-cache.mjs";
import {makeKey,sealCheckpoint,restoreCheckpoint} from "./verified-checkpoint.mjs";
export async function runProofTest(){
 const v=await (await fetch("./proof-vectors.json")).json();
 const worker=new Worker("./proof-worker.js");
 let seq=0;
 const hash=(key,raw,binary=true)=>new Promise((resolve,reject)=>{
  const id=++seq;
  const timer=setTimeout(()=>{worker.terminate();reject(Error("proof timeout"));},120000);
  worker.onmessage=e=>{clearTimeout(timer);if(e.data.id!==id||e.data.error)reject(Error(e.data.error||"unexpected response"));else resolve(e.data.digest instanceof Uint8Array?e.data.digest:unhex(e.data.digest));};
  worker.onerror=e=>{clearTimeout(timer);reject(Error(e.message));};
  worker.postMessage(binary?{id,key,raw}:{id,key:hex(key),raw:hex(raw)});
 });
 try{
  const chain=await HeaderChain.create(hash,nextLedger);
  if(chain.id!==v.genesis)throw Error("genesis mismatch");
  // Explicit isolated fixture override; no live target or network submission.
  chain.entries.get(chain.id).target=BigInt(v.target);
  let accepted=0,rejected=0,binaryMs=0,legacyMs=0;
  for(const row of v.rows){
   const raw=unhex(row.raw),payload=unhex(row.payload),ctx=await chain.context(decode(raw).parent);
   if(hex(ctx.key)!==v.key)throw Error("epoch key mismatch");
   let start=performance.now();const legacy=await hash(ctx.key,raw,false);legacyMs+=performance.now()-start;
   start=performance.now();const digest=await hash(ctx.key,raw);binaryMs+=performance.now()-start;
   if(hex(legacy)!==hex(digest))throw Error("binary/legacy transport mismatch");
   if(hex(digest)!==row.digest)throw Error("native/WASM proof mismatch");
   const previous=chain.tip;
   try{await chain.accept(raw,payload,decode(raw).timestamp);}
   catch(e){if(row.valid||e.message!=="invalid proof"||chain.tip!==previous)throw e;rejected++;continue;}
   if(!row.valid)throw Error("invalid proof accepted");
   accepted++;
  }
  if(accepted!==4)throw Error("unexpected height");
  const key=unhex(v.key),samples=v.rows.slice(0,4);
  const second=new Worker("./proof-worker.js");
  function other(raw){return new Promise((resolve,reject)=>{
   const id=++seq,timer=setTimeout(()=>reject(Error("dual benchmark timeout")),120000);
   second.onmessage=e=>{clearTimeout(timer);if(e.data.id!==id||e.data.error)reject(Error(e.data.error||"dual response"));else resolve(e.data.digest);};
   second.onerror=e=>{clearTimeout(timer);reject(Error(e.message));};
   second.postMessage({id,key,raw});
  });}
  let singleMs=0,dualMs=0,replaySerialMs=0,replayParallelMs=0;
  try{
   await other(unhex(samples[0].raw));
   const check=(digest,row)=>{if(hex(digest)!==row.digest)throw Error("dual/native mismatch");};
   let start=performance.now();
   for(const row of samples)check(await hash(key,unhex(row.raw)),row);
   singleMs=performance.now()-start;
   start=performance.now();
   for(let i=0;i<samples.length;i+=2){
    const pair=await Promise.all([hash(key,unhex(samples[i].raw)),other(unhex(samples[i+1].raw))]);
    check(pair[0],samples[i]);check(pair[1],samples[i+1]);
   }
   dualMs=performance.now()-start;
   const make=async()=>{const c=await HeaderChain.create(hash,nextLedger);c.entries.get(c.id).target=BigInt(v.target);return c;};
   const serial=await make(),parallel=await make();
   const frames=v.rows.filter(row=>row.valid).map(row=>({raw:unhex(row.raw),payload:unhex(row.payload)}));
   const clock=()=>decode(frames[frames.length-1].raw).timestamp;
   start=performance.now();for(const frame of frames)await serial.accept(frame.raw,frame.payload,clock());replaySerialMs=performance.now()-start;
   start=performance.now();for(let i=0;i<frames.length;i+=2)await replayPair(parallel,frames.slice(i,i+2),hash,(k,raw)=>{if(hex(k)!==hex(key))throw Error("unexpected fixture epoch");return other(raw);},clock);replayParallelMs=performance.now()-start;
   const snapshot=c=>JSON.stringify([...c.entries].map(([id,e])=>[id,e.parent,e.height,String(e.work),String(e.state?.issued),e.state?.pendingMiner,[...(e.state?.coins||[])].map(([id,coin])=>[id,coin.owner,String(coin.atoms),coin.unlock])]));
   if(serial.tip!==parallel.tip||snapshot(serial)!==snapshot(parallel))throw Error("parallel replay state mismatch");
   const fallback=await make();let fell=false;
   await replayPair(fallback,frames.slice(0,2),hash,()=>Promise.reject(Error("injected failure")),clock,()=>{fell=true;});
   if(!fell||fallback.tip!==hex(await import("./header-chain.mjs").then(async m=>m.sha(await m.sha(frames[1].raw)))))throw Error("parallel fallback mismatch");
  }finally{second.terminate();}
  const payment=await (await fetch("./payment-vectors.json")).json();
  const payChain=await HeaderChain.create(hash,nextLedger);
  if(payChain.id!==payment.genesis)throw Error("payment genesis");
  payChain.entries.get(payChain.id).target=BigInt(payment.target);
  for(const [i,row] of payment.rows.entries()){
   const raw=unhex(row.raw),data=unhex(row.payload),ctx=await payChain.context(decode(raw).parent);
   if(hex(await hash(ctx.key,raw))!==row.digest)throw Error("payment native proof mismatch");
   if(i===payment.rows.length-1){
    // Direct ledger validation reports the real signature/UTXO error before selection can hide it.
    await nextLedger(payChain,payChain.entries.get(payChain.tip),data,payment.block);
    const selected=await selectPackages(payChain.entries.get(payChain.tip),[unhex(payment.package)],payChain.id,payment.sender);
    if(hex(selected)!==row.payload)throw Error("payment selection mismatch");
   }
   await payChain.accept(raw,data,decode(raw).timestamp);
  }
  if(payChain.tip!==payment.block||balance(payChain.entries.get(payChain.tip),payment.receiver).spendable!==BigInt(payment.atoms))throw Error("independent payment confirmation mismatch");
  // Reload a locally authenticated checkpoint from IndexedDB, then verify incremental proof.
  const local=await HeaderChain.create(hash,nextLedger);local.entries.get(local.id).target=BigInt(payment.target);
  const initial=payment.rows.slice(0,-1);
  for(const row of initial){const raw=unhex(row.raw);await local.accept(raw,unhex(row.payload),decode(raw).timestamp);}
  const storeId=local.id+"-isolated-checkpoint-test-"+crypto.randomUUID();
  const db=await openCache(storeId);const k=await makeKey();await db.addKey(k);
  const record=await sealCheckpoint(local,initial.length,k);await db.writeResume(record);db.close();
  const reopened=await openCache(storeId);
  try{
   const fresh=await HeaderChain.create(hash,nextLedger);fresh.entries.get(fresh.id).target=BigInt(payment.target);
   const {record:stored,key:storedKey,floor}=await reopened.readBundle();
   if(floor!==initial.length)throw Error("checkpoint floor");
   const restored=await restoreCheckpoint(fresh,stored,storedKey);
   if(!restored||restored.cursor!==initial.length||restored.chain.tip!==local.tip)throw Error("checkpoint restore");
   const corrupt={...stored,data:stored.data.slice()};corrupt.data[0]^=1;
   if(await restoreCheckpoint(fresh,corrupt,storedKey))throw Error("corrupt checkpoint accepted");
   if(await restoreCheckpoint(fresh,stored,await makeKey()))throw Error("foreign checkpoint accepted");
   const encode=new TextEncoder(),decodeText=new TextDecoder();
   for(const kind of ["work","reward","utxo","header","network","cursor"]){
    const v=JSON.parse(decodeText.decode(stored.data)),r=v[4].at(-1);
    if(kind==="work")r[5]=String(BigInt(r[5])+1n);
    if(kind==="reward")r[8]=String(BigInt(r[8])+1n);
    if(kind==="utxo"){const coin=v[4].find(x=>x[11].length)?.[11][0];if(!coin)throw Error("fixture missing reward");coin[2]=String(BigInt(coin[2])+1n);}
    if(kind==="header")r[0]="f".repeat(64);
    if(kind==="network")v[1]="0".repeat(64);
    if(kind==="cursor")v[2]++;
    const data=encode.encode(JSON.stringify(v));
    if(await restoreCheckpoint(fresh,{...stored,data},storedKey))throw Error("tampering accepted "+kind);
    const mac=new Uint8Array(await crypto.subtle.sign("HMAC",storedKey,data));
    let accepted=false;try{accepted=!!await restoreCheckpoint(fresh,{...stored,data,mac},storedKey);}catch{}
    if(accepted)throw Error("structural tampering accepted "+kind);
   }
   const row=payment.rows.at(-1),raw=unhex(row.raw);
   await restored.chain.accept(raw,unhex(row.payload),decode(raw).timestamp);
   if(restored.chain.tip!==payChain.tip||balance(restored.chain.entries.get(restored.chain.tip),payment.receiver).spendable!==BigInt(payment.atoms))throw Error("incremental payment parity");
   const latest=await sealCheckpoint(restored.chain,payment.rows.length,storedKey);
   const competing=await openCache(storeId);
   try{if(!await reopened.writeResume(latest)||await competing.writeResume(stored))throw Error("stale tab rollback");const bundle=await competing.readBundle();if(bundle.floor!==latest.cursor||bundle.record.cursor!==latest.cursor)throw Error("atomic checkpoint floor");
   const conflicting={...latest,data:latest.data.slice()};conflicting.data[0]^=1;
   if(await competing.writeResume(conflicting))throw Error("equal-cursor conflict accepted");
   if(!await competing.writeResume(latest))throw Error("idempotent write rejected");
   const future={...latest,cursor:latest.cursor+1};
   let aborted=false;try{await competing.writeResume(future,{abortBeforeCommit:true});}catch{aborted=true;}
   const after=await reopened.readBundle();
   if(!aborted||after.floor!==latest.cursor||after.record.cursor!==latest.cursor)throw Error("aborted checkpoint changed durable state");}finally{competing.close();}
  }finally{await reopened.clearResume();reopened.close();}
  return {checkpointResume:true,accepted,rejected,height:chain.entries.get(chain.tip).height,binaryMs,legacyMs,singleMs,dualMs,benchmarkHashes:samples.length,paymentConfirmed:true,paymentHeight:payment.height,replaySerialMs,replayParallelMs,replayParity:true};
 }finally{worker.terminate();}
}
