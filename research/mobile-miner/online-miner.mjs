// Explicit foreground opt-in. All accepted blocks use actual consensus and proof.
import {HeaderChain,hex,unhex,sha,concat,bytes,integer} from "./header-chain.mjs";
import {nextLedger,balance} from "./ledger.mjs";
const enc=new TextEncoder(),now=()=>BigInt(Math.floor(Date.now()/1000));
const b64=b=>btoa(Array.from(b,x=>String.fromCharCode(x)).join(""));
const from64=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let active=null;
const el=id=>document.getElementById(id);
function display(text){el("online-status").textContent=text;}
function stop(){if(active){active.cancelled=true;active.abort.abort();active.worker?.terminate();active.reject?.(Error("Stopped"));active=null;}el("online-start").disabled=document.hidden;el("online-stop").disabled=true;display("Dihentikan");}
async function run(state,address){
 const check=()=>{if(state.cancelled||document.hidden)throw Error("Stopped");};
 let seq=0,worker=null,chain,cursor=0;
 async function api(path,body){
  let delay=1000;
  for(;;){
   check();
   const ctl=new AbortController(),abort=()=>ctl.abort();
   state.abort.signal.addEventListener("abort",abort,{once:true});
   const timer=setTimeout(abort,15000);
   try{
    const res=await fetch("/api/v2/"+path,{method:body?"POST":"GET",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined,signal:ctl.signal,cache:"no-store"});
    if(!res.ok){const detail=(await res.text()).slice(0,180);if([408,429,500,502,503,504].includes(res.status))throw new TypeError("HTTP "+res.status+" "+detail);throw Error("Relay HTTP "+res.status+" "+detail);}
    return await res.json();
   }catch(e){check();if(!(e instanceof TypeError)&&e.name!=="AbortError")throw e;display("API "+path.split("?")[0]+" · "+e.message+" · retry "+delay/1000+"s");}
   finally{clearTimeout(timer);state.abort.signal.removeEventListener("abort",abort);}
   await sleep(delay);delay=Math.min(delay*2,30000);
  }
 }
 function hashOnce(key,raw){
  check();
  if(!worker){worker=new Worker("./proof-worker.js");state.worker=worker;}
  return new Promise((resolve,reject)=>{
   const id=++seq;
   const timer=setTimeout(()=>fail(Error("RandomX timeout")),120000);
   function fail(e){clearTimeout(timer);state.reject=null;worker?.terminate();worker=null;state.worker=null;reject(e);}
   state.reject=fail;
   worker.onmessage=e=>{if(e.data.id!==id||e.data.error){fail(Error(e.data.error||"Unexpected proof response"));return;}try{const d=unhex(e.data.digest);if(d.length!==32)throw Error("Digest size");clearTimeout(timer);state.reject=null;resolve(d);}catch(err){fail(err);}};
   worker.onerror=e=>fail(Error(e.message||"Worker failed"));
   worker.postMessage({id,key:hex(key),raw:hex(raw)});
  });
 }
 async function hash(key,raw){
  for(let attempt=0;;attempt++){
   try{return await hashOnce(key,raw);}
   catch(e){check();if(attempt>=2)throw e;display("RandomX recovery "+(attempt+1)+"/2");await sleep(2000);}
  }
 }
 chain=await HeaderChain.create(hash,nextLedger);
 const status=await api("status");
 if(status.genesis!==chain.id||status.emission_version!==4||status.database_ok!==true||status.token_required!==false)throw Error("Wrong network");
 function report(){
  const tip=chain.entries.get(chain.tip),b=balance(tip,address);
  const fmt=n=>String(n/100000000n)+"."+String(n%100000000n).padStart(8,"0");
  el("online-height").textContent=String(tip.height);
  el("online-balance").textContent=fmt(b.spendable)+" MSV";
 }
 async function sync(){
  for(;;){
   check();
   const result=await api("blocks?after="+cursor);
   if(!Array.isArray(result.blocks)||result.blocks.length>8)throw Error("Invalid relay page");
   if(!result.blocks.length)break;
   for(const row of result.blocks){
    check();
    if(!Number.isSafeInteger(row.seq)||row.seq<=cursor||typeof row.data!=="string"||row.data.length>100000)throw Error("Invalid relay row");
    const data=from64(row.data),raw=data.slice(0,120),payload=data.slice(120);
    if(hex(await sha(await sha(raw)))!==row.id)throw Error("Relay ID mismatch");
    // Fail closed; never advance past a block that cannot be verified.
    await chain.accept(raw,payload,now());cursor=row.seq;report();
   }
  }
 }
 display("Sinkronisasi blockchain dari genesis…");await sync();
 const payload=enc.encode(JSON.stringify([address,0,[]])),payloadHash=await sha(payload);
 let count=0,found=0,started=performance.now();
 while(true){
  check();await sync();
  const parent=chain.entries.get(chain.tip),t=now();
  if(t<=parent.timestamp){await sleep(1000);continue;}
  const {target,key}=await chain.context(parent.id);
  const prefix=concat(enc.encode("MSVPOW02"),unhex(parent.id),payloadHash,bytes(target,32),bytes(t,8));
  // Random nonce start avoids overlap with other devices using the same address.
  const seed=crypto.getRandomValues(new Uint8Array(8));let nonce=integer(seed);
  display("Mining online · blok "+(parent.height+1));
  for(let n=0;n<8;n++){
   check();if(now()-t>=60n)break;
   const raw=concat(prefix,bytes(nonce,8)),digest=await hash(key,raw);
   check();count++;
   el("online-rate").textContent=(count/Math.max(0.001,(performance.now()-started)/1000)).toFixed(2)+" H/s";
   if(integer(digest)<=target){
    await sync();check();if(chain.tip!==parent.id)break;
    const entry=await chain.accept(raw,payload,now());check();
    const ack=await api("blocks",{type:"block",genesis:chain.id,emission_version:4,data:b64(concat(raw,payload))});
    if(ack.cached!==true||ack.id!==entry.id)throw Error("Relay did not acknowledge block");
    found++;el("online-found").textContent=String(found);report();break;
   }
   nonce=(nonce+1n)%(1n<<64n);
  }
 }
}
el("online-start").onclick=()=>{
 if(active||document.hidden)return;
 const address=el("online-address").value.trim();
 if(!/^[a-f0-9]{64}$/.test(address)){display("Alamat wallet harus 64 karakter hex lowercase");return;}
 if(!confirm("Mulai mining CPU di perangkat ini? Dapat menguras baterai dan memanaskan perangkat. Hentikan kapan saja."))return;
 const state={cancelled:false,abort:new AbortController(),worker:null,reject:null};active=state;
 el("online-start").disabled=true;el("online-stop").disabled=false;el("start").disabled=true;
 run(state,address).catch(e=>{if(active===state){stop();display("Berhenti: "+e.message);}}).finally(()=>{if(!active)el("start").disabled=document.hidden;});
};
el("online-stop").onclick=stop;
document.addEventListener("visibilitychange",()=>{if(document.hidden)stop();else if(!active)el("online-start").disabled=false;});
window.addEventListener("pagehide",stop);
