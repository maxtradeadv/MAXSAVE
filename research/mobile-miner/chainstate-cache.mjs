// The checkpoint is local replay state, authenticated only within this PWA origin.
import {concat} from "./header-chain.mjs";

const encoder=new TextEncoder();
const MAX_BYTES=4*1024*1024;
const EMPTY_COINS=new Map();

export function chainstateCache(storage,secret,genesis,revision,gateway){
 const slot=gateway==="/api/v2/"?"chainstate":"chainstate:"+gateway;
 const domain=encoder.encode(JSON.stringify(["maxsave-mobile-chainstate-v1",genesis,revision,gateway])+"\0");

 async function save(chain,cursor){
  if(!Number.isSafeInteger(cursor)||cursor<1||chain.tip===genesis)return false;
  const entries=[];
  for(const [id,entry] of chain.entries){
   if(id===genesis)continue;
   const previous=chain.entries.get(entry.parent).state?.coins||EMPTY_COINS;
   const {issued,coins,pendingMiner}=entry.state;
   const spent=[...previous.keys()].filter(coin=>!coins.has(coin));
   const added=[];
   for(const [coin,value] of coins){
    if(previous.get(coin)!==value)added.push([coin,value.owner,String(value.atoms),value.unlock]);
   }
   entries.push([id,entry.parent,entry.payloadHash,String(entry.timestamp),String(entry.target),
    String(entry.nonce),String(entry.work),issued.toString(),pendingMiner,spent,added]);
  }
  const data=encoder.encode(JSON.stringify({cursor,tip:chain.tip,entries}));
  if(data.byteLength>MAX_BYTES)return false;
  const tag=await crypto.subtle.sign("HMAC",secret,concat(domain,data));
  await storage.saveCheckpoint({data,tag},slot);
  return true;
 }

 async function restore(chain){
  const row=await storage.checkpoint(slot);
  if(!(row?.data instanceof Uint8Array)||row.data.byteLength>MAX_BYTES||
     !(row.tag instanceof ArrayBuffer)||row.tag.byteLength!==32||
     !await crypto.subtle.verify("HMAC",secret,row.tag,concat(domain,row.data)))return null;
  const {cursor,tip,entries}=JSON.parse(new TextDecoder().decode(row.data));
  if(!Number.isSafeInteger(cursor)||cursor<1||!Array.isArray(entries)||entries.length>=10000)return null;
  const restored=new Map([[genesis,chain.entries.get(genesis)]]);
  let best=restored.get(genesis);
  for(const [id,parent,payloadHash,timestamp,target,nonce,work,issued,pendingMiner,spent,added] of entries){
   const ancestor=restored.get(parent);
   if(!ancestor||restored.has(id))return null;
   const coins=new Map(ancestor.state?.coins);
   for(const coin of spent)coins.delete(coin);
   for(const [coin,owner,atoms,unlock] of added)coins.set(coin,{owner,atoms:BigInt(atoms),unlock});
   const entry={id,parent,payloadHash,timestamp:BigInt(timestamp),target:BigInt(target),
    nonce:BigInt(nonce),work:BigInt(work),height:ancestor.height+1,state:{issued:BigInt(issued),coins,pendingMiner}};
   restored.set(id,entry);
   if(entry.work>best.work)best=entry;
  }
  // Equal-work tips are history-dependent. Restore the authenticated choice.
  if(tip===genesis||restored.get(tip)?.work!==best.work)return null;
  chain.entries=restored;
  chain.tip=tip;
  return cursor;
 }
 // A relay switch must retain verified local branches, including unsent work.
 async function resume(chain){
  const snapshot={entries:chain.entries};
  const cursor=await restore(snapshot);
  if(cursor===null)return null;
  let size=chain.entries.size;
  for(const id of snapshot.entries.keys())if(!chain.entries.has(id)&&++size>10000)return null;
  for(const [id,entry] of snapshot.entries)if(!chain.entries.has(id))chain.entries.set(id,entry);
  if(chain.entries.get(snapshot.tip).work>chain.entries.get(chain.tip).work)chain.tip=snapshot.tip;
  return cursor;
 }
 return {save,restore,resume};
}

// Import only authenticated entries. Other journals have independent sequences:
// a shared block ID does not imply a shared prefix or cursor.
export async function reuseVerifiedHistory(chain,checkpointFor,active,bases){
 const initialSize=chain.entries.size;
 for(const base of new Set(bases)){
  if(base===active)continue;
  try{await checkpointFor(base).resume(chain);}
  catch{/* A missing or unreadable secondary snapshot cannot invalidate the primary. */}
 }
 return chain.entries.size-initialSize;
}
