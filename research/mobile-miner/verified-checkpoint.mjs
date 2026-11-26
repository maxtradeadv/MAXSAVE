// Local resume only: authenticate previously verified state, never import a relay snapshot.
// Trust boundary: same-origin app + browser storage. Not protection against hostile same-origin
// scripts, compromised browsers, or rollback of the entire local database.
// Bump VERSION whenever validation rules or persisted interpretation change.
import {HeaderChain,hex} from "./header-chain.mjs";
const VERSION=1,MAX_BYTES=16*1024*1024,MAX_ENTRIES=10000;
const enc=new TextEncoder(),dec=new TextDecoder("utf-8",{fatal:true});
export async function makeKey(){return crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256",length:256},false,["sign","verify"]);}
export async function sealCheckpoint(chain,cursor,key){
 if(!Number.isSafeInteger(cursor)||cursor<1||chain.entries.size>MAX_ENTRIES)throw Error("checkpoint bounds");
 const rows=[];
 for(const [id,e] of chain.entries){
  if(id===chain.id)continue;
  const parent=chain.entries.get(e.parent);
  if(!parent||!e.state)throw Error("checkpoint state");
  const prior=parent.state?.coins||new Map(),coins=e.state.coins;
  const removed=[],added=[];
  for(const k of prior.keys())if(!coins.has(k))removed.push(k);
  for(const [k,c] of coins)if(prior.get(k)!==c)added.push([k,c.owner,String(c.atoms),c.unlock]);
  rows.push([id,e.parent,e.height,String(e.timestamp),String(e.target),String(e.work),e.payloadHash,String(e.nonce),String(e.state.issued),e.state.pendingMiner,removed,added]);
 }
 const data=enc.encode(JSON.stringify([VERSION,chain.id,cursor,chain.tip,rows]));
 if(data.length>MAX_BYTES)throw Error("checkpoint too large");
 return {data,mac:new Uint8Array(await crypto.subtle.sign("HMAC",key,data))};
}
export async function restoreCheckpoint(fresh,record,key){
 if(!record||!key||!(record.data instanceof Uint8Array)||record.data.length>MAX_BYTES||!(record.mac instanceof Uint8Array)||record.mac.length!==32)return null;
 if(!await crypto.subtle.verify("HMAC",key,record.mac,record.data))return null;
 const [version,genesis,cursor,tip,rows]=JSON.parse(dec.decode(record.data));
 if(version!==VERSION||genesis!==fresh.id||!Number.isSafeInteger(cursor)||cursor<1||!Array.isArray(rows)||rows.length>=MAX_ENTRIES||rows.length>cursor)throw Error("checkpoint identity");
 const chain=new HeaderChain(fresh.id,fresh.hash,fresh.nextState);
 chain.entries.set(fresh.id,fresh.entries.get(fresh.id));
 for(const [id,parent,height,timestamp,target,work,payloadHash,nonce,issued,pendingMiner,removed,added] of rows){
  const p=chain.entries.get(parent);
  if(!p||chain.entries.has(id)||height!==p.height+1||!/^[0-9a-f]{64}$/.test(id))throw Error("checkpoint ancestry");
  const e={id,parent,height,timestamp:BigInt(timestamp),target:BigInt(target),work:BigInt(work),payloadHash,nonce:BigInt(nonce)};
  if(e.timestamp<=p.timestamp||e.target<=0n||e.work!==p.work+(1n<<256n)/(e.target+1n))throw Error("checkpoint work");
  const coins=new Map(p.state?.coins||[]);
  for(const k of removed)if(!coins.delete(k))throw Error("checkpoint spend");
  for(const [k,owner,atoms,unlock] of added){const amount=BigInt(atoms);if(amount<=0n||!/^[0-9a-f]{64}$/.test(owner)||!Number.isSafeInteger(unlock))throw Error("checkpoint coin");coins.set(k,{owner,atoms:amount,unlock});}
  e.state={coins,issued:BigInt(issued),pendingMiner};
  chain.entries.set(id,e);
  if(e.work>chain.entries.get(chain.tip).work)chain.tip=id;
 }
 if(chain.tip!==tip)throw Error("checkpoint tip");
 return {chain,cursor};
}
