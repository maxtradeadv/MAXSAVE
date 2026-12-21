// The checkpoint is local replay state, authenticated only within this PWA origin.
import {BranchCoins} from "./ledger.mjs";
import {concat,hex,sha,unhex} from "./header-chain.mjs";

const encoder=new TextEncoder();
const MAX_BYTES=4*1024*1024;
const LOCAL_BYTES=32*1024*1024;
const EMPTY_COINS=new Map();

export function chainstateCache(storage,secret,genesis,revision,gateway){
 const slot=gateway==="/api/v2/"?"chainstate":"chainstate:"+gateway;
 const domain=encoder.encode(JSON.stringify(["maxsave-mobile-chainstate-v1",genesis,revision,gateway])+"\0");

 let boundary=null;
 async function save(chain,cursor,lastId=null){
  if(lastId!==null&&(!chain.entries.has(lastId)||lastId===genesis))return false;
  if(!Number.isSafeInteger(cursor)||cursor<1||chain.tip===genesis)return false;
  const entries=[];
  for(const [id,entry] of chain.entries){
   if(id===genesis)continue;
   const previous=chain.entries.get(entry.parent).state?.coins||EMPTY_COINS;
   const {issued,coins,pendingMiner}=entry.state;
   const spent=[],added=[];
   const keys=coins instanceof BranchCoins?coins.changed:new Set([...previous.keys(),...coins.keys()]);
   for(const coin of keys){
    const value=coins.get(coin);
    if(!value){
     if(previous.has(coin))spent.push(coin);
    }else if(previous.get(coin)!==value)added.push([coin,value.owner,String(value.atoms),value.unlock]);
   }
   entries.push([id,entry.parent,entry.payloadHash,String(entry.timestamp),String(entry.target),
    String(entry.nonce),String(entry.work),issued.toString(),pendingMiner,spent,added]);
  }
  const data=encoder.encode(JSON.stringify({cursor,tip:chain.tip,entries,lastId}));
  if(data.byteLength>LOCAL_BYTES)return false;
  const tag=await crypto.subtle.sign("HMAC",secret,concat(domain,data));
  await storage.saveCheckpoint({data,tag},slot);
  return true;
 }

 async function restore(chain){
  boundary=null;
  const row=await storage.checkpoint(slot);
  if(!(row?.data instanceof Uint8Array)||row.data.byteLength>LOCAL_BYTES||
     !(row.tag instanceof ArrayBuffer)||row.tag.byteLength!==32||
     !await crypto.subtle.verify("HMAC",secret,row.tag,concat(domain,row.data)))return null;
  const value=JSON.parse(new TextDecoder().decode(row.data));
  const result=restoreVerified(chain,genesis,value);
  if(result!==null)boundary=value.lastId??null;
  return result;
 }
 // A relay switch must retain verified local branches, including unsent work.
 async function resume(chain){
  const snapshot={entries:chain.entries};
  const cursor=await restore(snapshot);
  if(cursor===null)return null;
  for(const [id,entry] of snapshot.entries)if(!chain.entries.has(id))chain.entries.set(id,entry);
  if(chain.entries.get(snapshot.tip).work>chain.entries.get(chain.tip).work)chain.tip=snapshot.tip;
  return cursor;
 }
 return {save,restore,resume,boundary:()=>boundary};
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

// The last relay row need not be the highest-work tip. Older authenticated
// snapshots lack lastId, so also support a known, locally verified boundary.
export async function matchesBoundary(chain,seq,lastId,row){
 if(!row||row.seq!==seq||!chain.entries.has(row.id)||row.id===chain.id||
    (lastId!==null&&row.id!==lastId)||typeof row.data!=="string"||row.data.length>100000)return false;
 try{
  const data=Uint8Array.from(atob(row.data),c=>c.charCodeAt(0));
  const entry=chain.entries.get(row.id);
  return data.length>=120&&hex(await sha(await sha(data.slice(0,120))))===row.id&&
   hex(await sha(data.slice(120)))===entry.payloadHash&&
   (row.parent===undefined||row.parent===entry.parent);
 }catch{return false;}
}


// Invoked only after local HMAC verification or a byte-exact release pin check.
function restoreVerified(chain,genesis,snapshot){
  const {cursor,tip,entries,lastId=null}=snapshot;
  if(!Number.isSafeInteger(cursor)||cursor<1||!Array.isArray(entries))return null;
  const restored=new Map([[genesis,chain.entries.get(genesis)]]);
  let best=restored.get(genesis);
  for(const [id,parent,payloadHash,timestamp,target,nonce,work,issued,pendingMiner,spent,added] of entries){
   const ancestor=restored.get(parent);
   if(!ancestor||restored.has(id))return null;
   const coins=new BranchCoins(ancestor.state?.coins);
   for(const coin of spent)coins.delete(coin);
   for(const [coin,owner,atoms,unlock] of added)coins.set(coin,{owner,atoms:BigInt(atoms),unlock});
   const entry={id,parent,payloadHash,timestamp:BigInt(timestamp),target:BigInt(target),
    nonce:BigInt(nonce),work:BigInt(work),height:ancestor.height+1,state:{issued:BigInt(issued),coins,pendingMiner}};
   restored.set(id,entry);
   if(entry.work>best.work)best=entry;
  }
  // Equal-work tips are history-dependent. Restore the authenticated choice.
  if(tip===genesis||restored.get(tip)?.work!==best.work)return null;
  if(lastId!==null&&(!restored.has(lastId)||lastId===genesis))return null;
  chain.entries=restored;
  chain.tip=tip;
  return cursor;
 }

export const RELEASE_SHA256="8db9c2ba2f8ab61680ece12a31f7f02441f6d8049028ea1d7def57394b59e514";
export const RELEASE_COIN=3383,RELEASE_BACKUP=3386;

export async function restoreRelease(chain,bytes,seq,row){
 if(!(bytes instanceof Uint8Array)||bytes.length>MAX_BYTES||hex(await sha(bytes))!==RELEASE_SHA256)return null;
 const value=JSON.parse(new TextDecoder().decode(bytes));
 if(value.genesis!==chain.id||value.schema!==1||![RELEASE_COIN,RELEASE_BACKUP].includes(seq))return null;
 const index=seq===RELEASE_COIN?seq-1:value.backupOrder[seq-1];
 if(row?.seq!==seq||row.id!==value.entries[index][0]||row.data!==value.frames[index])return null;
 const snapshot={entries:chain.entries};
 if(restoreVerified(snapshot,chain.id,value)===null)return null;
 if(!await matchesBoundary(snapshot,seq,row.id,row))return null;
 for(const [id,e] of snapshot.entries)if(!chain.entries.has(id))chain.entries.set(id,e);
 if(chain.entries.get(snapshot.tip).work>chain.entries.get(chain.tip).work)chain.tip=snapshot.tip;
 return seq;
}

// One authenticated ledger and the header window needed for the next epoch.
const AUDIT_WINDOW=2113;
// Audit migration only. This hash is never valid for loading a release.
const PREVIOUS_AUDIT_PIN="466a6273172526e6346ea4e410f08e725364c5e7b25e8f9dd85d09343f47ed42";
export function auditCache(storage,secret,genesis,revision){
 const auditDomain=pin=>encoder.encode(JSON.stringify(["audit-v1",genesis,revision,pin]));
 const domain=auditDomain(RELEASE_SHA256);
 const slot="chainstate:audit";
 const receiptSlot=slot+":receipt";
 function serialize(chain,tip,complete){
  const head=chain.entries.get(tip);
  const {coins,issued,pendingMiner}=head.state;
  const recent=[];
  for(let e=head;recent.length<AUDIT_WINDOW&&e.height;e=chain.entries.get(e.parent))
   recent.push([e.id,e.parent,String(e.timestamp)]);
  return encoder.encode(JSON.stringify({complete:complete===true,height:head.height,work:String(head.work),target:String(head.target),
   recent,issued:String(issued),pendingMiner,coins:Array.from(coins,([id,c])=>[id,c.owner,String(c.atoms),c.unlock])}));
 }
 async function valid(row,binding=domain){
  return row?.data instanceof Uint8Array&&row.data.length<=MAX_BYTES&&
   row.tag instanceof ArrayBuffer&&row.tag.byteLength===32&&
   await crypto.subtle.verify("HMAC",secret,row.tag,concat(binding,row.data));
 }
 async function rebuild(active,binding){
  const receipt=await storage.checkpoint(receiptSlot);
  if(!(receipt?.tag instanceof ArrayBuffer)||receipt.tag.byteLength!==32||
     typeof receipt.complete!=="boolean"||typeof receipt.tip!=="string"||
     !/^[a-f0-9]{64}$/.test(receipt.tip)||active.id!==genesis)return null;
  const head=active.entries.get(receipt.tip);
  if(!head?.state||head.height>active.entries.get(active.tip).height||
     active.ancestor(active.tip,head.height).id!==receipt.tip)return null;
  // Never sign the foreground ledger. It must reproduce the original audit MAC.
  const row={data:serialize(active,receipt.tip,receipt.complete),tag:receipt.tag};
  return await valid(row,binding)?row:null;
 }
 return {
  async save(chain,complete=false){
   const tip=chain.tip;
   const data=serialize(chain,tip,complete);
   if(data.length>MAX_BYTES)return false;
   const tag=await crypto.subtle.sign("HMAC",secret,concat(domain,data));
   await storage.saveCheckpoint({data,tag},slot,{slot:receiptSlot,row:{tip,complete:complete===true,tag}});
   return true;
  },
  async restore(chain,active){
   let row=await storage.checkpoint(slot);
   let migrated=false;
   if(!await valid(row)){
    if(!active||active.id!==genesis)return null;
    const current=await rebuild(active,domain);
    if(current)row=current;
    else{
     const previous=auditDomain(PREVIOUS_AUDIT_PIN);
     if(!await valid(row,previous))row=await rebuild(active,previous);
     if(!row)return null;
     migrated=true;
    }
   }
   const s=JSON.parse(new TextDecoder().decode(row.data));
   if(migrated){
    const tip=active.entries.get(active.tip);
    if(!tip||s.height>tip.height||active.ancestor(active.tip,s.height)?.id!==s.recent[0]?.[0])return null;
   }
   if(s.recent.length!==Math.min(s.height,AUDIT_WINDOW))return null;
   for(const [i,[id,parent,time]] of s.recent.entries())
    chain.entries.set(id,{id,parent,timestamp:BigInt(time),height:s.height-i});
   chain.tip=s.recent[0][0];
   // A previous release can establish progress, never completion of this release.
   chain.auditComplete=!migrated&&s.complete===true;
   const head=chain.entries.get(chain.tip);
   head.target=BigInt(s.target);head.work=BigInt(s.work);
   head.state={issued:BigInt(s.issued),pendingMiner:s.pendingMiner,
    coins:new Map(s.coins.map(([id,owner,atoms,unlock])=>[id,{owner,atoms:BigInt(atoms),unlock}]))};
   return s.height;
  }
 };
}

// Independent active-path verification. Never consume the foreground proof cache.
export class AuditMismatch extends Error {}
export async function auditRelease(bytes,active,audit,slot,before,after,clock=()=>performance.now()){
 const cursor=await slot.restore(audit,active)??0;
 // The authenticated completion record is bound to the exact release and verifier.
 if(typeof bytes==="function"){
  if(cursor&&audit.auditComplete){
   const expected=active.entries.get(audit.tip);
   if(!expected||active.ancestor(active.tip,expected.height).id!==audit.tip)return false;
   return compareAudit(audit,expected);
  }
  bytes=await bytes();
 }
 if(!(bytes instanceof Uint8Array)||bytes.length>MAX_BYTES||hex(await sha(bytes))!==RELEASE_SHA256)
  throw Error("Release unavailable");
 const snapshot=JSON.parse(new TextDecoder().decode(bytes));
 const expected=active.entries.get(snapshot.tip);
 if(!expected||active.ancestor(active.tip,expected.height).id!==snapshot.tip)return false;
 const rows=new Map(snapshot.entries.map(([id,parent],i)=>[id,{parent,frame:snapshot.frames[i]}]));
 const path=[];
 for(let id=snapshot.tip;id!==active.id;id=rows.get(id).parent)path.push(id);
 path.reverse();

 if(cursor&&(cursor>path.length||audit.tip!==path[cursor-1]))throw Error("Audit cursor");
 let savedAt=clock();
 for(let i=cursor;i<path.length;i++){
  await before();
  const frame=Uint8Array.from(atob(rows.get(path[i]).frame),c=>c.charCodeAt(0));
  const begin=performance.now();
  let entry;
  try{
   entry=await audit.accept(frame.slice(0,120),frame.slice(120),BigInt(Math.floor(Date.now()/1000)));
  }catch(error){
   if(error.message==="invalid proof")throw new AuditMismatch("RandomX");
   throw error;
  }
  if(entry.id!==path[i])throw new AuditMismatch("Block ID");
  if(i)delete audit.entries.get(entry.parent).state;
  if(i>=AUDIT_WINDOW)audit.entries.delete(path[i-AUDIT_WINDOW]);
  // A throttled phone can need many short mining sessions to reach 60 blocks.
  if(i+1<path.length&&(entry.height%60===0||clock()-savedAt>=30000)){
   if(!await slot.save(audit))throw Error("Audit storage");
   savedAt=clock();
  }
  await after(entry.height,performance.now()-begin);
 }
 compareAudit(audit,expected);
 if(!audit.auditComplete&&!await slot.save(audit,true))throw Error("Audit storage");
 return true;
}
function compareAudit(audit,expected){
 const actual=audit.entries.get(audit.tip);
 const a=actual.state,b=expected.state;
 if(actual.id!==expected.id||actual.work!==expected.work||actual.target!==expected.target||
    a.issued!==b.issued||a.pendingMiner!==b.pendingMiner||a.coins.size!==b.coins.size)
  throw new AuditMismatch("Checkpoint");
 for(const [id,coin] of a.coins){
  const other=b.coins.get(id);
  if(!other||coin.owner!==other.owner||coin.atoms!==other.atoms||coin.unlock!==other.unlock)
   throw new AuditMismatch("Ledger");
 }

 return true;
}

// Diagnostic only. Match the desktop ledger_bytes encoding for validated state.
export async function stateCommitment(chain){
 const tip=chain.entries.get(chain.tip);
 if(!tip?.state||!Number.isSafeInteger(tip.height)||tip.height<1||
    ![chain.id,chain.tip].every(id=>/^[0-9a-f]{64}$/.test(id)))throw Error("invalid ledger context");
 const {issued,pendingMiner,coins}=tip.state;
 const rows=Array.from(coins,([id,c])=>[id,c.owner,String(c.atoms),c.unlock]);
 rows.sort(([a],[b])=>a<b?-1:a>b?1:0);
 const payload=encoder.encode(JSON.stringify([tip.height,String(issued),pendingMiner,rows]));
 if(payload.length>16*1024*1024)throw Error("snapshot capacity");
 return hex(await sha(concat(encoder.encode("MAXSAVE/state-comparison/v1\0"),
  unhex(chain.id),unhex(chain.tip),payload)));
}
