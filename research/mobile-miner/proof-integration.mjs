// Offline browser proof integration; lab target is never used by a network client.
import {HeaderChain,unhex,hex,decode} from "./header-chain.mjs";
import {nextLedger,selectPackages,balance} from "./ledger.mjs";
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
  let singleMs=0,dualMs=0;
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
  return {accepted,rejected,height:chain.entries.get(chain.tip).height,binaryMs,legacyMs,singleMs,dualMs,benchmarkHashes:samples.length,paymentConfirmed:true,paymentHeight:payment.height};
 }finally{worker.terminate();}
}
