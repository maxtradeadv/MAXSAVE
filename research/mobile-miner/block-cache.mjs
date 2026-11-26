// Untrusted persisted relay frames. Replay full proof + ledger validation before using.
export async function openCache(genesis){
 if(!globalThis.indexedDB)return null;
 const db=await new Promise((resolve,reject)=>{
  const req=indexedDB.open("maxsave-mobile-v4-"+genesis,1);
  req.onupgradeneeded=()=>req.result.createObjectStore("frames",{keyPath:"seq"});
  req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);req.onblocked=()=>reject(Error("cache blocked"));
 });
 function transaction(mode,op){
  return new Promise((resolve,reject)=>{
   const tx=db.transaction("frames",mode),req=op(tx.objectStore("frames"));
   tx.oncomplete=()=>resolve(req.result);tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error||Error("cache aborted"));
  });
 }
 return {read:()=>transaction("readonly",s=>s.getAll()),put:row=>transaction("readwrite",s=>s.put(row)),clear:()=>transaction("readwrite",s=>s.clear()),close:()=>db.close()};
}
