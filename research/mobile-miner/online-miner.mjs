// Explicit foreground opt-in. All accepted blocks use actual consensus and proof.
import {HeaderChain,hex,unhex,sha,concat,bytes,integer} from "./header-chain.mjs";
import {nextLedger,balance,selectPackages} from "./ledger.mjs";
import {openCache} from "./block-cache.mjs";
import {makeKey,sealCheckpoint,restoreCheckpoint} from "./verified-checkpoint.mjs";
import {dualAllowed,keepDual,proofPair} from "./worker-policy.mjs";
import {replayPair} from "./parallel-replay.mjs";
const enc=new TextEncoder(),now=()=>BigInt(Math.floor(Date.now()/1000));
const b64=b=>btoa(Array.from(b,x=>String.fromCharCode(x)).join(""));
const from64=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let active=null,warm=null;
const rememberKey=address=>"maxsave-mobile-balance-v4-"+address;
function restoreBalance(address){try{const b=JSON.parse(localStorage.getItem(rememberKey(address)));if(b&&/^\d+\.\d{8}$/.test(b.amount)&&Number.isSafeInteger(b.height)&&b.height>=0){el("online-balance").textContent=b.amount+" MSV · cache";el("online-height").textContent=b.height+" · cache";}}catch{}}
const el=id=>document.getElementById(id);
function display(text){el("online-status").textContent=text;}
const fmt=n=>String(n/100000000n)+"."+String(n%100000000n).padStart(8,"0");
const duration=ms=>[Math.floor(ms/3600000),Math.floor(ms/60000)%60,Math.floor(ms/1000)%60].map(x=>String(x).padStart(2,"0")).join(":");
function render(s){
 const m=s.metrics, elapsed=performance.now()-m.started;
 el("duration").textContent=duration(elapsed);el("hashes").textContent=String(m.hashes);
 el("online-rate").textContent=m.hashMs?(m.hashes*1000/m.hashMs).toFixed(2)+" H/s":"—";
 el("peak").textContent=m.peak?m.peak.toFixed(2)+" H/s":"—";
 el("discovered").textContent=String(m.discovered);el("online-found").textContent=String(m.accepted);
 el("rejected").textContent=m.stale+" / "+m.rejected;el("retries").textContent=m.reconnects+" / "+m.recoveries;
 const c=el("rate-chart"),ctx=c.getContext("2d"),w=c.width,h=c.height;
 ctx.clearRect(0,0,w,h);ctx.strokeStyle="#444";
 for(const y of [15,55,95]){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
 if(m.samples.length){const max=Math.max(1,...m.samples);ctx.strokeStyle="#59cd88";ctx.lineWidth=2;ctx.beginPath();
 m.samples.forEach((v,i)=>{const x=5+i*(w-10)/Math.max(1,m.samples.length-1),y=h-10-v*(h-20)/max;i?ctx.lineTo(x,y):ctx.moveTo(x,y);});ctx.stroke();}
}
const timing=ms=>Number.isFinite(ms)?Math.round(ms)+" ms":"—";
function stop(reason="Dihentikan"){
 if(typeof reason!=="string")reason="Dihentikan";
 if(!active)return;
 const s=active,m=s.metrics;s.cancelled=true;s.abort.abort();s.worker?.terminate();s.reject?.(Error("Stopped"));s.extraClose?.();clearInterval(s.clock);s.cache?.close();render(s);
 el("summary-text").textContent=["MAXSAVE Mobile · Mining Session Summary","Status: "+reason,"Durasi: "+el("duration").textContent,"Inisialisasi/sinkronisasi awal: "+(m.readyMs==null?"belum selesai":duration(m.readyMs)),"API ready: "+timing(m.apiMs),"Cache ready (overlap): "+timing(m.cacheReadyMs),"Resume checkpoint height: "+(m.resumedHeight||0),"Checkpoint error: "+(m.checkpointError||"—"),"Replay: "+timing(m.replayMs)+" · "+(m.replayed||0)+" frame","Incremental sync: "+timing(m.syncMs),"RandomX request startup: "+timing(m.startupHashMs)+" · "+(m.startupHashes||0)+" hash","Hashrate rata-rata aktif: "+el("online-rate").textContent,"Hashrate maksimum: "+el("peak").textContent,"Worker mode: "+(m.workerMode||"1"),"Total hash: "+m.hashes,"Blok ditemukan: "+m.discovered,"Diterima relay: "+m.accepted,"Stale / ditolak: "+m.stale+" / "+m.rejected,"Retry koneksi / RandomX: "+m.reconnects+" / "+m.recoveries,"Height terverifikasi: "+el("online-height").textContent,"Reward sesi pada chain aktif lokal: "+el("session-reward").textContent,"Saldo terakhir: "+el("online-balance").textContent,"Error terakhir: "+(m.lastError||"—")].join("\n");
 el("summary").hidden=false;active=null;el("online-start").disabled=document.hidden;el("online-stop").disabled=true;el("online-address").disabled=false;if(el("dual-worker"))el("dual-worker").disabled=false;display(reason);
}
if(el("copy-summary"))el("copy-summary").onclick=async()=>{try{await navigator.clipboard.writeText(el("summary-text").textContent);el("copy-status").textContent="Disalin";}catch{el("copy-status").textContent="Pilih dan salin teks summary secara manual.";}};
async function run(state,address){
 const check=()=>{if(state.cancelled||document.hidden)throw Error("Stopped");};
 let seq=0,worker=null,chain,cursor=0,cache=null,lastSync=0,resumeKey=null,savedCursor=0;const m=state.metrics;const ownBlocks=new Set();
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
   }catch(e){check();m.lastError=e.message;if(!(e instanceof TypeError)&&e.name!=="AbortError")throw e;m.reconnects++;display("API "+path.split("?")[0]+" · "+e.message+" · retry "+delay/1000+"s");}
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
   worker.onmessage=e=>{if(e.data.id!==id||e.data.error){fail(Error(e.data.error||"Unexpected proof response"));return;}try{const d=e.data.digest instanceof Uint8Array?e.data.digest:unhex(e.data.digest);if(d.length!==32)throw Error("Digest size");clearTimeout(timer);state.reject=null;resolve(d);}catch(err){fail(err);}};
   worker.onerror=e=>fail(Error(e.message||"Worker failed"));
   try{worker.postMessage({id,key,raw});}catch(e){fail(e);}
  });
 }
 async function hash(key,raw){
  for(let attempt=0;;attempt++){
   try{const begin=performance.now(),digest=await hashOnce(key,raw);if(m.readyMs===null){m.startupHashMs=(m.startupHashMs||0)+performance.now()-begin;m.startupHashes=(m.startupHashes||0)+1;}return digest;}
   catch(e){check();m.lastError=e.message;if(attempt>=2)throw e;m.recoveries++;display("RandomX recovery "+(attempt+1)+"/2");await sleep(2000);}
  }
 }
 let extra=null,extraReject=null,extraId=0;
 function closeExtra(){extra?.terminate();extra=null;const reject=extraReject;extraReject=null;reject?.(Error("Extra worker stopped"));}
 state.extraClose=closeExtra;
 function extraHash(key,raw){
  check();
  if(!extra)extra=new Worker("./proof-worker.js");
  return new Promise((resolve,reject)=>{
   const id=++extraId;
   const timer=setTimeout(()=>fail(Error("Extra worker timeout")),30000);
   function fail(e){clearTimeout(timer);extraReject=null;closeExtra();reject(e);}
   extraReject=fail;
   extra.onmessage=e=>{if(e.data.id!==id||e.data.error||!(e.data.digest instanceof Uint8Array)||e.data.digest.length!==32){fail(Error(e.data.error||"Extra worker invalid response"));return;}clearTimeout(timer);extraReject=null;resolve(e.data.digest);};
   extra.onerror=e=>fail(Error(e.message||"Extra worker failed"));
   try{extra.postMessage({id,key,raw});}catch(e){fail(e);}
  });
 }
 let dual=dualAllowed(state.dual,navigator.deviceMemory,navigator.hardwareConcurrency);
 const fresh=await HeaderChain.create(hash,nextLedger);
 chain=fresh;
 if(warm&&warm.chain.id===fresh.id){chain=warm.chain;cursor=warm.cursor;chain.hash=hash;}
 warm=null;
 // Open persistent cache concurrently with the network handshake; never trust cached state.
 const cacheOpening=openCache(chain.id).then(async db=>{
  if(!db)return {db:null,rows:null};
  if(state.cancelled||document.hidden){db.close();return {db:null,rows:null};}
  state.cache=db;
  if(cursor!==0)return {db,rows:null};
  try{
   const {key,record,floor}=await db.readBundle();
   const restored=record?.cursor===floor?await restoreCheckpoint(fresh,record,key):null;
   if(restored)return {db,restored,key};
  }catch{/* Invalid, incompatible or unavailable local checkpoint: full verification. */}
  try{return {db,rows:await db.read()};}catch{return {db,rows:null};}
 },()=>({db:null,rows:null}));
 const status=await api("status");m.apiMs=performance.now()-m.started;
 check();
 if(status.genesis!==chain.id||status.emission_version!==4||status.database_ok!==true||status.token_required!==false)throw Error("Wrong network");
 async function persist(force=false){
  if(!cache||cursor===0||cursor===savedCursor||(!force&&cursor-savedCursor<16))return;
  check();
  try{
   if(!resumeKey){
    resumeKey=await cache.readKey();
    if(!resumeKey){const key=await makeKey();try{await cache.addKey(key);}catch{}resumeKey=await cache.readKey();}
   }
   if(!resumeKey)return;
   const at=cursor,record=await sealCheckpoint(chain,at,resumeKey);check();
   if(await cache.writeResume(record))savedCursor=at;else m.checkpointError="Stale checkpoint writer rejected";
  }catch(e){check();m.checkpointError=e.message;}
 }
 function report(){
  const tip=chain.entries.get(chain.tip),b=balance(tip,address);

  el("online-height").textContent=String(tip.height);
  el("online-balance").textContent=fmt(b.spendable)+" MSV";
  try{localStorage.setItem(rememberKey(address),JSON.stringify({amount:fmt(b.spendable),height:tip.height}));}catch{}
  let paid=0n;for(let entry=tip;entry.height>0;entry=chain.entries.get(entry.parent)){if(ownBlocks.has(entry.parent)){const coin=entry.state?.coins.get(entry.id+":reward");if(coin?.owner===address)paid+=coin.atoms;}}
  el("session-reward").textContent=fmt(paid)+" MSV";
 }
 async function prepareRow(row){
    check();
    if(!Number.isSafeInteger(row.seq)||row.seq<=cursor||typeof row.data!=="string"||row.data.length>100000)throw Error("Invalid relay row");
    const data=from64(row.data),raw=data.slice(0,120),payload=data.slice(120);
    if(hex(await sha(await sha(raw)))!==row.id)throw Error("Relay ID mismatch");
    return {seq:row.seq,raw,payload};
 }
 async function acceptPrepared(frame){
    check();if(frame.seq<=cursor)throw Error("Invalid relay sequence");
    await chain.accept(frame.raw,frame.payload,now());check();cursor=frame.seq;
 }
 async function acceptFrames(frames,onAccepted){
  for(let i=0;i<frames.length;){
   check();
   if(dual&&i+1<frames.length){
    const pair=frames.slice(i,i+2);
    if(pair[0].seq<=cursor||pair[1].seq<=pair[0].seq)throw Error("Invalid relay sequence");
    await replayPair(chain,pair,hash,extraHash,now,check,()=>{dual=false;closeExtra();m.workerMode="1 (replay worker fallback)";});
    for(const frame of pair){cursor=frame.seq;await onAccepted(frame);}
    i+=2;
   }else{const frame=frames[i++];await acceptPrepared(frame);await onAccepted(frame);}
  }
 }
 async function sync(){
  for(;;){
   check();
   const result=await api("blocks?after="+cursor);
   if(!Array.isArray(result.blocks)||result.blocks.length>8)throw Error("Invalid relay page");
   if(!result.blocks.length)break;
   const frames=await Promise.all(result.blocks.map(prepareRow));
   const bySeq=new Map(result.blocks.map(row=>[row.seq,row]));
   await acceptFrames(frames,async frame=>{
    if(cache){try{await cache.put(bySeq.get(frame.seq));}catch{cache.close();cache=null;state.cache=null;}}
    display("Sinkronisasi · height "+chain.entries.get(chain.tip).height+" · cursor "+cursor);
   });
   await persist();
  }
  await persist(true);check();report();lastSync=performance.now();
  const retained=new HeaderChain(chain.id,hash,nextLedger);retained.entries=new Map(chain.entries);retained.tip=chain.tip;warm={chain:retained,cursor};
 }
 const opened=await cacheOpening;cache=opened.db;m.cacheReadyMs=performance.now()-m.started;const replayStart=performance.now();
 check();
 if(opened.restored&&cursor===0){chain=opened.restored.chain;cursor=opened.restored.cursor;savedCursor=cursor;resumeKey=opened.key;m.resumedHeight=chain.entries.get(chain.tip).height;}
 if(cache&&cursor===0){
  try{
   const rows=opened.rows;
   if(!Array.isArray(rows)||rows.length>10000)throw Error("cache limit or read failure");
   let count=0,lastPaint=-Infinity;
   for(let i=0;i<rows.length;i+=4){
    const frames=await Promise.all(rows.slice(i,i+4).map(prepareRow));
    await acceptFrames(frames,async()=>{count++;m.replayed=count;const stamp=performance.now();if(count===rows.length||stamp-lastPaint>=250){display("Verifikasi cache lokal · "+count+"/"+rows.length);lastPaint=stamp;}});
    await persist();
   }
  }catch(e){
   check();try{await cache.clear();}catch{cache.close();cache=null;state.cache=null;}
   chain=await HeaderChain.create(hash,nextLedger);cursor=0;savedCursor=0;
  }
 }
 m.replayMs=performance.now()-replayStart;const syncStart=performance.now();
 display("Sinkronisasi blok tambahan · cursor "+cursor);await sync();m.syncMs=performance.now()-syncStart;m.readyMs=performance.now()-m.started;
 let pendingPayload=null;
 async function paymentPayload(parent){
  if(pendingPayload?.parent===parent.id&&performance.now()-pendingPayload.at<10000)return pendingPayload.payload;
  const packages=[];let after=0;const deadline=performance.now()+3000;
  try{
   for(let page=0;page<8;page++){
    check();
    const ctl=new AbortController(),abort=()=>ctl.abort();
    if(performance.now()>=deadline)break;
    state.abort.signal.addEventListener("abort",abort,{once:true});const timer=setTimeout(abort,Math.max(1,deadline-performance.now()));
    let res,text;try{res=await fetch("/api/v2/mempool?after="+after,{cache:"no-store",signal:ctl.signal});if(!res.ok)break;text=await res.text();}finally{clearTimeout(timer);state.abort.signal.removeEventListener("abort",abort);}
    if(text.length>750000)break;
    const value=JSON.parse(text);
    if(value.genesis!==chain.id||!Array.isArray(value.packages)||value.packages.length>8)break;
    if(!value.packages.length)break;
    for(const row of value.packages){
     if(!Number.isSafeInteger(row.seq)||row.seq<=after)throw Error("Invalid mempool cursor");
     after=row.seq;
     try{if(typeof row.data!=="string"||row.data.length>87384)continue;const raw=from64(row.data);if(raw.length<=65536&&hex(await sha(raw))===row.id)packages.push(raw);}catch{}
    }
   }
  }catch{check();}
  check();const payload=await selectPackages(parent,packages,chain.id,address);check();pendingPayload={parent:parent.id,at:performance.now(),payload};return payload;
 }
 m.workerMode=dual?"2 (experimental)":"1";
 if(state.dual&&!dual)m.workerMode="1 (memory/CPU gate)";
 let singleMs=0,singleCount=0,dualMs=0,dualCount=0;

 while(true){
  check();if(performance.now()-lastSync>=10000)await sync();
  const parent=chain.entries.get(chain.tip),t=now();
  if(t<=parent.timestamp){await sleep(1000);continue;}
  const {target,key}=await chain.context(parent.id);
  const payload=await paymentPayload(parent),payloadHash=await sha(payload);check();
  const prefix=concat(enc.encode("MSVPOW02"),unhex(parent.id),payloadHash,bytes(target,32),bytes(t,8));
  // Random nonce start avoids overlap with other devices using the same address.
  const seed=crypto.getRandomValues(new Uint8Array(8));let nonce=integer(seed);
  display("Mining online · blok "+(parent.height+1));
  for(let n=0;n<32;){
   check();if(now()-t>=60n||performance.now()-lastSync>=10000)break;
   const raw=concat(prefix,bytes(nonce,8)),begin=performance.now();
   let results;
   const useDual=dual&&singleCount>=4&&n<31;
   if(useDual){
    const second=concat(prefix,bytes((nonce+1n)%(1n<<64n),8));
    const pair=await proofPair(()=>hash(key,raw),()=>extraHash(key,second));
    check();
    results=[{raw,digest:pair.primary}];
    if(pair.secondary!==null){results.push({raw:second,digest:pair.secondary});dualCount+=2;dualMs+=performance.now()-begin;
     if(!keepDual(singleCount,singleMs,dualCount,dualMs)){dual=false;closeExtra();m.workerMode="1 (performance fallback)";}
    }else{dual=false;closeExtra();m.workerMode="1 (worker fallback)";}
   }else{results=[{raw,digest:await hash(key,raw)}];if(singleCount<4){singleCount++;singleMs+=performance.now()-begin;}}
   check();const ms=Math.max(1,performance.now()-begin);m.hashes+=results.length;m.hashMs+=ms;const rate=results.length*1000/ms;m.peak=Math.max(m.peak,rate);m.samples.push(rate);if(m.samples.length>60)m.samples.shift();render(state);
   const winner=results.find(x=>integer(x.digest)<=target);
   if(winner){
    const raw=winner.raw;
    m.discovered++;await sync();check();if(chain.tip!==parent.id){m.stale++;break;}
    // Verify a candidate on a separate chain view; never retain an unacknowledged tip.
    const trial=new HeaderChain(chain.id,hash,nextLedger);trial.entries=new Map(chain.entries);trial.tip=chain.tip;
    const entry=await trial.accept(raw,payload,now());check();
    let ack;try{ack=await api("blocks",{type:"block",genesis:chain.id,emission_version:4,data:b64(concat(raw,payload))});}catch(e){check();m.lastError=e.message;throw e;}
    if(ack.cached!==true||ack.id!==entry.id){m.rejected++;throw Error("Relay did not acknowledge block");}
    m.accepted++;ownBlocks.add(entry.id);await sync();render(state);break;
   }
   n+=results.length;nonce=(nonce+BigInt(results.length))%(1n<<64n);
  }
 }
}
if(el("online-start"))el("online-start").onclick=()=>{
 if(active||document.hidden)return;
 const address=el("online-address").value.trim();
 if(!/^[a-f0-9]{64}$/.test(address)){display("Alamat wallet harus 64 karakter hex lowercase");return;}
 if(!confirm("Mulai mining CPU di perangkat ini? Dapat menguras baterai dan memanaskan perangkat. Hentikan kapan saja."))return;
 const state={dual:!!el("dual-worker")?.checked,cancelled:false,abort:new AbortController(),worker:null,reject:null,metrics:{started:performance.now(),readyMs:null,hashes:0,hashMs:0,peak:0,samples:[],discovered:0,accepted:0,stale:0,rejected:0,reconnects:0,recoveries:0,lastError:""}};active=state;
 el("online-start").disabled=true;el("online-stop").disabled=false;el("online-address").disabled=true;if(el("dual-worker"))el("dual-worker").disabled=true;el("summary").hidden=true;
 el("online-height").textContent="—";el("online-balance").textContent="Belum disinkronkan";restoreBalance(address);el("session-reward").textContent="—";
 state.clock=setInterval(()=>{if(active===state)render(state);},1000);render(state);display("Menghubungkan ke jaringan MAXSAVE…");
 run(state,address).catch(e=>{if(active===state){state.metrics.lastError=e.message;stop("Berhenti: "+e.message);}});
};
if(el("online-stop"))el("online-stop").onclick=stop;
document.addEventListener("visibilitychange",()=>{if(document.hidden)stop("Dihentikan karena halaman tersembunyi");else if(!active&&el("online-start"))el("online-start").disabled=false;});
window.addEventListener("pagehide",()=>stop("Halaman ditutup"));
