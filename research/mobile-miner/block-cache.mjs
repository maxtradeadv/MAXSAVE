// Untrusted persisted relay frames. Replay full proof + ledger validation before using.
export async function openCache(genesis){
 if(!globalThis.indexedDB)return null;
 const db=await new Promise((resolve,reject)=>{
  const req=indexedDB.open("maxsave-mobile-v4-"+genesis,2);
  req.onupgradeneeded=()=>{if(!req.result.objectStoreNames.contains("frames"))req.result.createObjectStore("frames",{keyPath:"seq"});if(!req.result.objectStoreNames.contains("resume"))req.result.createObjectStore("resume");};
  req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);req.onblocked=()=>reject(Error("cache blocked"));
 });
 function transaction(mode,op,store="frames"){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(store,mode),req=op(tx.objectStore(store));
   tx.oncomplete=()=>resolve(req.result);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error||Error("cache aborted"));
  });
 }
 // IndexedDB serializes competing readwrite transactions on this store. The cursor floor
 // survives checkpoint deletion; a stale tab cannot replace a newer checkpoint.
 function writeResume(record,{abortBeforeCommit=false}={}){return new Promise((resolve,reject)=>{
  const tx=db.transaction("resume","readwrite"),store=tx.objectStore("resume"),req=store.get("floor");let accepted=false;
  req.onsuccess=()=>{
   const floor=req.result||0;
   if(!Number.isSafeInteger(record.cursor)||record.cursor<1||record.cursor<floor)return;
   const previous=store.get("checkpoint");
   previous.onsuccess=()=>{
    // Equal cursor: only an identical authenticated record is idempotent.
    const old=previous.result;
    if(record.cursor===floor&&old){
     const same=(a,b)=>a instanceof Uint8Array&&b instanceof Uint8Array&&a.length===b.length&&a.every((x,i)=>x===b[i]);
     if(!same(old.data,record.data)||!same(old.mac,record.mac))return;
    }
    store.put(record,"checkpoint");store.put(record.cursor,"floor");accepted=true;
    if(abortBeforeCommit)tx.abort();
   };
  };
  tx.oncomplete=()=>resolve(accepted);tx.onabort=()=>reject(tx.error||Error("checkpoint transaction aborted"));tx.onerror=()=>reject(tx.error);
 });}
 function readBundle(){return new Promise((resolve,reject)=>{const tx=db.transaction("resume","readonly"),s=tx.objectStore("resume"),k=s.get("key"),r=s.get("checkpoint"),f=s.get("floor");tx.oncomplete=()=>resolve({key:k.result,record:r.result,floor:f.result||0});tx.onabort=()=>reject(tx.error);tx.onerror=()=>reject(tx.error);});}
 return {readBundle,readResume:()=>transaction("readonly",s=>s.get("checkpoint"),"resume"),readKey:()=>transaction("readonly",s=>s.get("key"),"resume"),addKey:key=>transaction("readwrite",s=>s.add(key,"key"),"resume"),writeResume,clearResume:()=>transaction("readwrite",s=>s.delete("checkpoint"),"resume"),read:()=>transaction("readonly",s=>s.getAll()),put:row=>transaction("readwrite",s=>s.put(row)),clear:()=>transaction("readwrite",s=>s.clear()),close:()=>db.close()};
}
