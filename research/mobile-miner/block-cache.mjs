// Untrusted persisted relay frames. Replay full proof + ledger validation before using.
export const OUTBOX_LIMIT = 32;

export async function openCache(genesis){
 if(!globalThis.indexedDB)return null;
 const db=await new Promise((resolve,reject)=>{
  const req=indexedDB.open("maxsave-mobile-v4-"+genesis,2);
  req.onupgradeneeded=()=>{
   if(!req.result.objectStoreNames.contains("frames"))req.result.createObjectStore("frames",{keyPath:"seq"});
   req.result.createObjectStore("outbox",{keyPath:"id"});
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
 return {queue,remember,pending:()=>transaction("readonly",s=>s.getAll(),"outbox"),
  read:()=>transaction("readonly",s=>s.getAll()),put:row=>transaction("readwrite",s=>s.put(row)),clear:()=>transaction("readwrite",s=>s.clear()),close:()=>db.close()};
}
