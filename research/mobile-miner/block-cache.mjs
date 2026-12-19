// Untrusted persisted relay frames. Replay full proof + ledger validation before using.
export const OUTBOX_LIMIT = 32;

export async function openCache(genesis){
 if(!globalThis.indexedDB)return null;
 const db=await new Promise((resolve,reject)=>{
  const req=indexedDB.open("maxsave-mobile-v4-"+genesis,3);
  req.onupgradeneeded=()=>{
   if(!req.result.objectStoreNames.contains("frames"))req.result.createObjectStore("frames",{keyPath:"seq"});
   if(!req.result.objectStoreNames.contains("outbox"))req.result.createObjectStore("outbox",{keyPath:"id"});
   req.result.createObjectStore("proofs",{keyPath:"id"});
   req.result.createObjectStore("proof-meta");
  };
  req.onsuccess=()=>resolve(req?.result);req.onerror=()=>reject(req.error);req.onblocked=()=>reject(Error("cache blocked"));
 });
 function transaction(mode,op,store="frames"){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(store,mode),req=op(tx.objectStore(store),tx);
   tx.oncomplete=()=>resolve(req?.result);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error||Error("cache aborted"));
  });
 }
 function queue(row){
  return transaction("readwrite",(store,tx)=>{
   const count=store.count();
   count.onsuccess=()=>{
    if(count.result>=OUTBOX_LIMIT){tx.abort();return;}
    store.add(row);
   };
  },"outbox");
 }
 function remember(row,delivered){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(["frames","outbox"],"readwrite");
   tx.objectStore("frames").put(row);
   if(delivered)tx.objectStore("outbox").delete(row.id);
   tx.oncomplete=()=>resolve();
   tx.onabort=()=>reject(tx.error||Error("cache aborted"));
  });
 }
 async function proofSecret(){
  const current=()=>transaction("readonly",s=>s.get("hmac"),"proof-meta");
  const existing=await current();
  if(existing)return existing;
  const key=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
  try{await transaction("readwrite",s=>s.add(key,"hmac"),"proof-meta");return key;}
  catch(error){const winner=await current();if(winner)return winner;throw error;}
 }
 function rememberProof(row){
  return transaction("readwrite",store=>{
   const count=store.count();
   count.onsuccess=()=>{
    if(count.result<10000){store.put(row);return;}
    const first=store.openCursor();
    first.onsuccess=()=>{first.result.delete();store.put(row);};
   };
  },"proofs");
 }
 function clear(){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(["frames","proof-meta"],"readwrite");
   tx.objectStore("frames").clear();
   tx.objectStore("proof-meta").delete("chainstate");
   tx.oncomplete=()=>resolve();
   tx.onabort=()=>reject(tx.error||Error("cache aborted"));
  });
 }
 return {clearFrames:()=>transaction("readwrite",s=>s.clear()),checkpoint:(slot="chainstate")=>transaction("readonly",s=>s.get(slot),"proof-meta"),
  saveCheckpoint:(row,slot="chainstate",receipt)=>transaction("readwrite",(s,tx)=>{
   // Commit the audit record and its compact recovery receipt together.
   try{
    if(receipt)s.put(receipt.row,receipt.slot);
    return s.put(row,slot);
   }catch(error){tx.abort();throw error;}
  },"proof-meta"),
  proofSecret,rememberProof,proof:id=>transaction("readonly",s=>s.get(id),"proofs"),queue,remember,pending:()=>transaction("readonly",s=>s.getAll(),"outbox"),
  frame:seq=>transaction("readonly",s=>s.get(seq)),
  countAfter:after=>transaction("readonly",s=>s.count(IDBKeyRange.lowerBound(after,true))),
  read:(after=0,limit=128)=>transaction("readonly",s=>s.getAll(IDBKeyRange.lowerBound(after,true),limit)),
  put:row=>transaction("readwrite",s=>s.put(row)),clear,close:()=>db.close()};
}
