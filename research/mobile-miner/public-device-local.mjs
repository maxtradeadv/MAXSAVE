// Research-only local attribution. No networking, wallet secrets or RandomX.
import {createIdentity} from "./public-telemetry-mobile.mjs";
const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const HEX=/^[a-f0-9]{64}$/;
const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join("");
const NAME="maxsave-device-history-v1:"+GENESIS;
const MAX_CLAIMS=100000;

async function open(){
 if(!globalThis.indexedDB)throw Error("Device history storage unavailable");
 return new Promise((resolve,reject)=>{
  const req=indexedDB.open(NAME,1);
  req.onupgradeneeded=()=>{
   req.result.createObjectStore("identity");
   req.result.createObjectStore("claims",{keyPath:"report.block_id"});
  };
  req.onsuccess=()=>resolve(req.result);
  req.onerror=()=>reject(req.error);
  req.onblocked=()=>reject(Error("Device history storage blocked"));
 });
}
function transaction(db,name,mode,op){
 return new Promise((resolve,reject)=>{
  const tx=db.transaction(name,mode);
  let result;
  op(tx.objectStore(name),v=>{result=v;});
  tx.oncomplete=()=>resolve(result);
  tx.onabort=()=>reject(tx.error||Error("Device history transaction aborted"));
  tx.onerror=()=>reject(tx.error||Error("Device history transaction failed"));
 });
}
const read=(db,name,id)=>transaction(db,name,"readonly",(s,done)=>{const r=s.get(id);r.onsuccess=()=>done(r.result);});
async function identity(db){
 const existing=await read(db,"identity","key");
 if(existing)return existing;
 const key=await createIdentity();
 try{await transaction(db,"identity","readwrite",s=>s.add(key,"key"));return key;}
 catch(error){const winner=await read(db,"identity","key");if(winner)return winner;throw error;}
}
export async function recordLocalBlock(blockId,address){
 if(!HEX.test(blockId)||!HEX.test(address))return false;
 const db=await open();
 try{
  if(await read(db,"claims",blockId))return true;
  const key=await identity(db);
  const report={schema:1,genesis:GENESIS,identity:hex(await crypto.subtle.exportKey("raw",key.publicKey)),block_id:blockId,address};
  const payload=new TextEncoder().encode("MAXSAVE/device-block-claim/v1\0"+JSON.stringify(report,Object.keys(report).sort()));
  const envelope={report,signature:hex(await crypto.subtle.sign("Ed25519",key.privateKey,payload))};
  return await transaction(db,"claims","readwrite",(s,done)=>{
   const prior=s.get(blockId);
   prior.onsuccess=()=>{
    if(prior.result){done(true);return;}
    const count=s.count();
    count.onsuccess=()=>{
     if(count.result>=MAX_CLAIMS){done(false);return;}
     const add=s.add(envelope);add.onsuccess=()=>done(true);
    };
   };
  });
 }finally{db.close();}
}
export async function localBlockClaim(blockId){
 if(!HEX.test(blockId))throw Error("Invalid block id");
 const db=await open();
 try{return await read(db,"claims",blockId)??null;}finally{db.close();}
}
