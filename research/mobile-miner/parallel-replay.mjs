// Bounded two-worker replay. No consensus rule is implemented here.
// Only local worker output can be reused, and only for identical key AND header bytes.
import {hex,decode} from "./header-chain.mjs";
export async function replayPair(chain,frames,primary,secondary,clock,check=()=>{},onFallback=()=>{}){
 if(frames.length!==2)throw Error("replay pair size");
 const [first,second]=frames;
 const original=chain.hash;
 const accept=async(frame)=>{check();const entry=await chain.accept(frame.raw,frame.payload,clock());check();return entry;};
 const serial=async()=>[await accept(first),await accept(second)];
 // No speculative context calculation from unverified ancestors. If the first parent
 // is unknown, let the original validator reject it normally.
 const parent=decode(first.raw).parent;
 if(!chain.entries.has(parent))return serial();
 const {key}=await chain.context(parent);
 check();
 const settled=await Promise.allSettled([
  Promise.resolve().then(()=>primary(key,first.raw)),
  Promise.resolve().then(()=>secondary(key,second.raw))
 ]);
 check();
 if(settled.some(x=>x.status!=="fulfilled"||!(x.value instanceof Uint8Array)||x.value.length!==32)){
  onFallback();return serial();
 }
 const results=new Map([[hex(first.raw),settled[0].value],[hex(second.raw),settled[1].value]]);
 const expectedKey=hex(key);
 // The original validator still checks payload, time, parent, expected difficulty,
 // digest threshold, ledger, and cumulative work. At an epoch boundary or fork,
 // the key may differ; compute the exact requested hash instead.
 chain.hash=async(k,raw)=>hex(k)===expectedKey&&results.has(hex(raw))?results.get(hex(raw)):original(k,raw);
 try{return await serial();}finally{chain.hash=original;}
}
