import {recordLocalBlock,localDeviceIdentity} from "./public-device-local.mjs";
import {TELEMETRY_ROUTES,publishReport,TelemetryCadence,TelemetryWindow} from "./public-telemetry-mobile.mjs";
// Explicit foreground opt-in. All accepted blocks use actual consensus and proof.
import {HeaderChain,decode,hex,unhex,sha,concat,bytes,integer} from "./header-chain.mjs";
import {nextLedger,balance,selectPackages} from "./ledger.mjs";
import {onlineWalletPolicy} from "./online-wallet-policy.mjs";
import {openCache,OUTBOX_LIMIT} from "./block-cache.mjs";
import {singleMiner,sessionBudget,powerPolicy,serialProof,dualAllowed,keepDual,proofPair} from "./worker-policy.mjs";
import {replayPair} from "./parallel-replay.mjs";
import {GATEWAY_BASES,compareBranch,createGatewayClient,readGatewayJSON,relayLabel,requestGateway} from "./gateways.mjs";
import {auditCache,auditRelease,AuditMismatch,RELEASE_SHA256,chainstateCache,reuseVerifiedHistory,matchesBoundary,restoreRelease,RELEASE_COIN,RELEASE_BACKUP} from "./chainstate-cache.mjs";
import {cachedProofVerifier} from "./proof-cache.mjs";
import {createProofWorker} from "./proof-worker-client.mjs";
const verifyLedger = (chain,parent,payload,id) => nextLedger(chain,parent,payload,id,onlineWalletPolicy);
const enc=new TextEncoder(),now=()=>BigInt(Math.floor(Date.now()/1000));
const b64=b=>btoa(Array.from(b,x=>String.fromCharCode(x)).join(""));
const from64=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const SYNC_INTERVAL_MS=10000, MAX_SYNC_RETRY_MS=60000;
const SESSION_BYTES = 0;
const createAudit = null;
let active=null,warm=null;
const rememberKey=address=>"maxsave-mobile-balance-v4-"+address;
function restoreBalance(address){try{const b=JSON.parse(localStorage.getItem(rememberKey(address)));if(b&&/^\d+\.\d{8}$/.test(b.amount)&&Number.isSafeInteger(b.height)&&b.height>=0){el("online-balance").textContent=b.amount+" MSV · cache";el("online-height").textContent=b.height+" · cache";}}catch{}}
const el=id=>document.getElementById(id);
function display(text){el("online-status").textContent=text;}
const fmt=n=>String(n/100000000n)+"."+String(n%100000000n).padStart(8,"0");
const duration=ms=>[Math.floor(ms/3600000),Math.floor(ms/60000)%60,Math.floor(ms/1000)%60].map(x=>String(x).padStart(2,"0")).join(":");
function maybePublishTelemetry(state){
 if(!TELEMETRY_ROUTES.length||state.cancelled||document.hidden)return;
 const rate=state.telemetryWindow.rate();
 if(rate===null||navigator.onLine===false||!state.telemetryCadence.begin())return;
 const generation=state.telemetryWindow.generation;
 const isCurrent=()=>{state.telemetryWindow.observe();return !state.cancelled&&!document.hidden&&state.telemetryWindow.generation===generation;};
 void (async()=>{
  let accepted=false;
  try{
   const identity=await localDeviceIdentity();
   if(isCurrent())accepted=await publishReport(identity,rate,undefined,{wallet:state.address,isCurrent});
  }catch{
   // Telemetry never interrupts mining.
  }finally{
   state.telemetryCadence.finish(accepted);
   if(accepted)state.telemetryWindow.reset();
  }
 })();
}
function render(s){
 const m=s.metrics, elapsed=performance.now()-m.started;
 maybePublishTelemetry(s);
 el("duration").textContent=duration(elapsed);el("hashes").textContent=String(m.hashes);
 el("online-rate").textContent=m.hashMs?(m.hashes*1000/m.hashMs).toFixed(2)+" H/s":"—";
 el("peak").textContent=m.peak?m.peak.toFixed(2)+" H/s":"—";
 el("discovered").textContent=String(m.discovered);el("online-found").textContent=String(m.accepted);
 el("rejected").textContent=m.stale+" / "+m.rejected;el("retries").textContent=m.reconnects+" / "+m.recoveries;
 const c=el("rate-chart"),ctx=c.getContext("2d");
 const w=c.clientWidth,h=c.clientHeight;
 if(!ctx||!w||!h)return;
 const ratio=window.devicePixelRatio||1;
 const pixelWidth=Math.round(w*ratio),pixelHeight=Math.round(h*ratio);
 if(c.width!==pixelWidth)c.width=pixelWidth;
 if(c.height!==pixelHeight)c.height=pixelHeight;
 ctx.setTransform(ratio,0,0,ratio,0,0);
 ctx.clearRect(0,0,w,h);
 const max=Math.max(1,Math.ceil(Math.max(0,...m.samples)));
 const top=15,bottom=h-15,right=w-6;
 ctx.font="11px system-ui, sans-serif";
 ctx.fillStyle="#bbb";
 ctx.textBaseline="middle";
 ctx.textAlign="left";
 ctx.strokeStyle="#444";
 ctx.lineWidth=1;
 const ticks=[max,max/2,0];
 const labels=ticks.map(value=>value+" H/s");
 const left=14+Math.max(...labels.map(label=>ctx.measureText(label).width));
 const yFor=value=>bottom-value*(bottom-top)/max;
 ticks.forEach((value,i)=>{
  const y=yFor(value);
  ctx.fillText(labels[i],6,y);
  ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();
 });
 if(m.samples.length){
  ctx.strokeStyle="#59cd88";ctx.lineWidth=2;ctx.beginPath();
  m.samples.forEach((value,i)=>{
   const x=left+i*(right-left)/Math.max(1,m.samples.length-1),y=yFor(value);
   if(i)ctx.lineTo(x,y);else ctx.moveTo(x,y);
  });
  ctx.stroke();
 }
}
const timing=ms=>Number.isFinite(ms)?Math.round(ms)+" ms":"—";
function stop(reason="Dihentikan"){
 if(typeof reason!=="string")reason="Dihentikan";
 if(!active)return;
 const s=active,m=s.metrics;s.cancelled=true;s.abort.abort();s.reject?.(Error("Stopped"));s.worker?.close();s.extraClose?.();clearInterval(s.clock);s.cache?.close();render(s);
 el("summary-text").textContent=["MAXSAVE Mobile · Mining Session Summary","Status: "+reason,"Durasi: "+el("duration").textContent,"Inisialisasi/sinkronisasi awal: "+(m.readyMs==null?"belum selesai":duration(m.readyMs)),"API ready: "+timing(m.apiMs),"Cache ready (overlap): "+timing(m.cacheReadyMs),"Checkpoint lokal: "+(m.checkpointStatus||"belum diperiksa"),"Replay: "+timing(m.replayMs)+" · "+(m.replayed||0)+" frame","Incremental sync: "+timing(m.syncMs),"RandomX request startup: "+timing(m.startupHashMs)+" · "+(m.startupHashes||0)+" hash","Hashrate rata-rata aktif: "+el("online-rate").textContent,"Hashrate maksimum: "+el("peak").textContent,"Worker mode: "+(m.workerMode||"1")+(m.cachedWorker?" (cache offline)":""),"Total hash: "+m.hashes,"Blok ditemukan: "+m.discovered,"Diterima relay: "+m.accepted,"Stale / ditolak: "+m.stale+" / "+m.rejected,"Retry koneksi / RandomX: "+m.reconnects+" / "+m.recoveries,"Relay terakhir tersinkron: "+(m.relay||"—")+" · perpindahan "+m.switches+(m.switchReason?" ("+m.switchReason+")":""),"Height terverifikasi: "+el("online-height").textContent,"Reward sesi pada chain aktif lokal: "+el("session-reward").textContent,"Saldo terakhir: "+el("online-balance").textContent,"Error terakhir: "+(m.lastError||"—")].join("\n");
 el("summary").hidden=false;active=null;el("online-start").disabled=!secureMining||document.hidden;el("online-stop").disabled=true;el("online-address").disabled=false;if(el("dual-worker"))el("dual-worker").disabled=!secureMining||!dualSupported;display(reason);
}
if(el("copy-summary"))el("copy-summary").onclick=async()=>{try{await navigator.clipboard.writeText(el("summary-text").textContent);el("copy-status").textContent="Disalin";}catch{el("copy-status").textContent="Pilih dan salin teks summary secara manual.";}};
async function run(state,address,checkOwner){
 const budget=sessionBudget(SESSION_BYTES);
 const audit=createAudit?.(state.abort.signal,budget);
 if(audit){
  globalThis.maxsaveAudit=audit.api;
  state.abort.signal.addEventListener("abort",()=>{
   if(globalThis.maxsaveAudit===audit.api)delete globalThis.maxsaveAudit;
  },{once:true});
 }
 const check=()=>{checkOwner?.();budget.check();if(state.cancelled||document.hidden)throw Error("Stopped");};
 let seq=0,worker=null,chain,cursor=0,cache=null,nextSync=0,retryDelay=SYNC_INTERVAL_MS;
 const m=state.metrics,ownBlocks=new Set();
 let nextComparison=0,branchAnchor=null;
 const alternateAnchors=new Map();
 let lastId=null,checkBoundary=false;
 let checkpointFor=null,pendingPayload=null,storage=null,online=false;
 const outbox=new Map(),deferred=new Map(),echoed=new Set(),acknowledged=new Set();
 const pendingCount=()=>outbox.size+deferred.size;
 let releaseData=null;
 async function releaseBytes(signal){
    if(releaseData)return releaseData;
    const response=await fetch("./mining-checkpoint-v1.json",{signal,redirect:"error",credentials:"omit"});
    if(!response.ok||!response.body)return null;
    const reader=response.body.getReader(),bytes=new Uint8Array(4*1024*1024);
    let size=0;
    for(;;){
     const {value,done}=await reader.read();
     if(done)break;
     if(size+value.length>bytes.length){await reader.cancel();return null;}
     budget.charge(value.byteLength);bytes.set(value,size);size+=value.length;
    }
    check();
    releaseData=bytes.subarray(0,size);
    return releaseData;
 }
 async function loadRelease(positionHint,row,signal){
    display("Memeriksa checkpoint rilis MAXSAVE");
    return restoreRelease(chain,await releaseBytes(signal),positionHint,row);
 }
 const gateway=createGatewayClient(GATEWAY_BASES,{budget,
  health:{getItem:key=>localStorage.getItem(key),setItem:(key,value)=>localStorage.setItem(key,value),removeItem:key=>localStorage.removeItem(key)},
  onFailover(from,to,error){m.switches++;m.switchReason=error.message;},
  genesis:()=>chain.id, cursor:()=>checkBoundary?cursor-1:cursor, signal:state.abort.signal, check, sleep,
  async prepareResume(base,status){
   const backup=base==="/backup/api/v2/"||base.startsWith("https://")&&Number.isSafeInteger(status.journal_sequence);
   const positionHint=backup?RELEASE_BACKUP:RELEASE_COIN;
   const count=backup?status.journal_sequence:status.cached_blocks;
   if(cursor>=positionHint||!Number.isSafeInteger(count)||count<positionHint)return;
   try{
    const signal=AbortSignal.timeout(15000);
    const page=await requestGateway(base,"blocks?after="+(positionHint-1),{
     genesis:chain.id,verified:true,signal,budget
    });
    check();
    if(!Array.isArray(page?.blocks)||page.blocks.length>8||page.blocks[0]?.seq!==positionHint)return;
    const position=await loadRelease(positionHint,page.blocks[0],signal);
    if(position===null)return;
    check();cursor=position;lastId=page.blocks[0].id;checkBoundary=false;
    m.checkpointStatus="Checkpoint rilis MAXSAVE · cursor "+position;
    report();
    await persistVerifiedProgress(true);
    return {base,after:position,blocks:page.blocks.slice(1)};
   }catch(error){check();console.warn("Checkpoint rilis tidak tersedia",error.name);}
  },
  async onSwitch(){
   // Sequence numbers and cached frames belong to one gateway's journal.
   if(gateway.base()==="/backup/api/v2/")nextComparison=performance.now()+30000;
   cursor=0;savedCursor=0;lastId=null;checkBoundary=false;warm=null;pendingPayload=null;
   // Raw frames and outbox acknowledgements remain primary-only.
   cache=gateway.base()===GATEWAY_BASES[0]?storage:null;
   checkpoint=checkpointFor?.(gateway.base());
   if(!checkpoint)return;
   try{
    const restored=await checkpoint.resume(chain);
    if(restored===null){m.checkpointStatus="Checkpoint relay belum ada atau tidak cocok";return;}
    cursor=savedCursor=restored;lastId=checkpoint.boundary();checkBoundary=true;
    m.checkpointStatus="Dipulihkan · blok "+chain.entries.get(chain.tip).height+" · cursor "+cursor;
    report();
   }catch(error){m.checkpointStatus="Pemulihan gagal · "+(error.name||"Error");}
  },
  onRetry(path,error,delay){
   m.lastError=error.message;m.reconnects++;
   if(delay)display("API "+path+" · "+error.message+" · retry "+delay/1000+"s");
  },
 });
 const api=gateway.api;
 async function openWorker(){
  const offline=navigator.onLine===false||(m.readyMs!==null&&!online);
  const handle=await createProofWorker(offline);
  try{check();}catch(error){handle.close();throw error;}
  return handle;
 }
 async function hashOnce(key,raw){
  check();
  if(!worker){
   try{
    worker=await openWorker();state.worker=worker;
    m.cachedWorker=worker.cached;
   }catch(error){throw Error("RandomX · membuka worker · "+error.message);}
  }
  return new Promise((resolve,reject)=>{
   const id=++seq;
   let phase=worker.cached?"membuka worker dari cache":"membuka worker";
   const workerError=detail=>Error("RandomX · "+phase+" · "+(detail||"worker berhenti"));
   const timer=setTimeout(()=>fail(workerError("waktu habis")),120000);
   function fail(e){clearTimeout(timer);state.reject=null;worker?.close();worker=null;state.worker=null;reject(e);}
   state.reject=fail;
   worker.worker.onmessage=e=>{if(e.data.id===id&&e.data.phase){phase=e.data.phase;return;}if(e.data.id!==id||e.data.error){fail(workerError(e.data.error||"Unexpected proof response"));return;}try{const d=e.data.digest instanceof Uint8Array?e.data.digest:unhex(e.data.digest);if(d.length!==32)throw Error("Digest size");clearTimeout(timer);state.reject=null;resolve(d);}catch(err){fail(err);}};
   worker.worker.onerror=e=>fail(workerError(e.message));
   worker.worker.onmessageerror=()=>fail(workerError("respons worker tidak dapat dibaca"));
   try{worker.post({id,key,raw,diagnostics:true});}catch(e){fail(workerError(e.message));}
  });
 }
 const hash=serialProof(async function(key,raw){
  for(let attempt=0;;attempt++){
   try{const begin=performance.now(),digest=await hashOnce(key,raw);if(m.readyMs===null){m.startupHashMs=(m.startupHashMs||0)+performance.now()-begin;m.startupHashes=(m.startupHashes||0)+1;}return digest;}
   catch(e){check();m.lastError=e.message;if(attempt>=2)throw e;m.recoveries++;display("RandomX recovery "+(attempt+1)+"/2");await sleep(2000);}
  }
 });
 let extra=null,extraReject=null,extraId=0;
 function closeExtra(){extra?.close();extra=null;const reject=extraReject;extraReject=null;reject?.(Error("Extra worker stopped"));}
 state.extraClose=closeExtra;
 async function extraHash(key,raw){
  check();
  if(!extra){
   extra=await openWorker();
   if(state.cancelled||document.hidden){closeExtra();check();}
  }
  return new Promise((resolve,reject)=>{
   const id=++extraId;
   const timer=setTimeout(()=>fail(Error("Extra worker timeout")),30000);
   function fail(e){clearTimeout(timer);extraReject=null;closeExtra();reject(e);}
   extraReject=fail;
   extra.worker.onmessage=e=>{if(e.data.id!==id||e.data.error||!(e.data.digest instanceof Uint8Array)||e.data.digest.length!==32){fail(Error(e.data.error||"Extra worker invalid response"));return;}clearTimeout(timer);extraReject=null;resolve(e.data.digest);};
   extra.worker.onerror=e=>fail(Error(e.message||"Extra worker failed"));
   try{extra.post({id,key,raw});}catch(e){fail(e);}
  });
 }
 const quarantine="maxsave-audit-failed:"+RELEASE_SHA256;
 let auditSlot=null;
 try{if(localStorage.getItem(quarantine))throw new AuditMismatch("Checkpoint dikarantina");}
 catch(error){if(error instanceof AuditMismatch)throw error;}
 let lookupProof=null,checkpoint=null,savedCursor=0;
 const verifyProof=(key,raw)=>lookupProof?lookupProof(key,raw,hash):hash(key,raw);
 const verifyExtra=(key,raw)=>lookupProof?lookupProof(key,raw,extraHash):extraHash(key,raw);
 function allowExtra(){
  if(dual&&(state.conserve||navigator.connection?.saveData)){
   dual=false;closeExtra();m.workerMode="1 (power/data)";
  }
  return dual;
 }
 let dual=dualAllowed(state.dual&&!state.conserve&&!navigator.connection?.saveData,navigator.deviceMemory,navigator.hardwareConcurrency);
 const fresh=await HeaderChain.create(verifyProof,verifyLedger);
 chain=fresh;
 if(warm&&warm.chain.id===fresh.id&&warm.gateway===gateway.base()){chain=warm.chain;cursor=warm.cursor;lastId=warm.lastId;chain.hash=verifyProof;}
 warm=null;
 const cacheOpening=openCache(GATEWAY_BASES[0]==="/api/v2/"?chain.id:chain.id+"@"+GATEWAY_BASES[0]).catch(()=>null);
 function report(){
  const tip=chain.entries.get(chain.tip),b=balance(tip,address);

  const local=online?"":" · lokal";
  el("online-height").textContent=String(tip.height)+local;
  el("online-balance").textContent=fmt(b.spendable)+" MSV"+(pendingCount()?" · sementara":local);
  if(online&&!pendingCount()){try{localStorage.setItem(rememberKey(address),JSON.stringify({amount:fmt(b.spendable),height:tip.height}));}catch{}}
  let paid=0n;for(let entry=tip;entry.height>0;entry=chain.entries.get(entry.parent)){if(ownBlocks.has(entry.parent)){const coin=entry.state?.coins.get(entry.id+":reward");if(coin?.owner===address)paid+=coin.atoms;}}
  el("session-reward").textContent=fmt(paid)+" MSV";
 }
 async function prepareRow(row){
    check();
    if(!Number.isSafeInteger(row.seq)||row.seq<=cursor||typeof row.data!=="string"||row.data.length>100000)throw Error("Invalid relay row");
    const data=from64(row.data),raw=data.slice(0,120),payload=data.slice(120);
    if(hex(await sha(await sha(raw)))!==row.id)throw Error("Relay ID mismatch");
    return {seq:row.seq,id:row.id,raw,payload};
 }
 async function acceptPrepared(frame){
    check();if(frame.seq<=cursor)throw Error("Invalid relay sequence");
    await chain.accept(frame.raw,frame.payload,now());check();cursor=frame.seq;lastId=frame.id;
 }
 async function acceptFrames(frames,onAccepted){
  for(let i=0;i<frames.length;){
   check();
   // Known headers still pass through chain.accept for payload and header checks.
   if(allowExtra()&&i+1<frames.length&&!chain.entries.has(frames[i].id)&&!chain.entries.has(frames[i+1].id)){
    const pair=frames.slice(i,i+2);
    if(pair[0].seq<=cursor||pair[1].seq<=pair[0].seq)throw Error("Invalid relay sequence");
    await replayPair(chain,pair,verifyProof,verifyExtra,now,check,()=>{dual=false;closeExtra();m.workerMode="1 (replay worker fallback)";});
    for(const frame of pair){cursor=frame.seq;lastId=frame.id;await onAccepted(frame);}
    i+=2;
   }else{const frame=frames[i++];await acceptPrepared(frame);await onAccepted(frame);}
  }
 }
 let savedHeight=0;
 async function persistVerifiedProgress(force=false){
  if(!checkpoint||pendingCount()||cursor<=savedCursor)return;
  const height=chain.entries.get(chain.tip).height;
  if(!force&&savedCursor>0&&Math.floor(height/60)===Math.floor(savedHeight/60)&&cursor-savedCursor<60)return;
  try{
   if(await checkpoint.save(chain,cursor,lastId)){
    savedCursor=cursor;savedHeight=height;
    m.checkpointStatus="Tersimpan · blok "+chain.entries.get(chain.tip).height;
   }else m.checkpointStatus="Belum tersimpan · checkpoint kosong atau melebihi batas";
  }catch(error){m.checkpointStatus="Penyimpanan gagal · "+(error.name||"Error");}
 }
 function finishSync(available){
  online=available;
  if(online){
   gateway.synced();
   m.relay=relayLabel(gateway.base());
   retryDelay=state.conserve||navigator.connection?.saveData?30000:SYNC_INTERVAL_MS;
  }
  nextSync=performance.now()+retryDelay;
  if(!online)retryDelay=Math.min(retryDelay*2,MAX_SYNC_RETRY_MS);
  // Cache replay can advance the verified tip even when the relay fails.
  // Keep a previously saved balance until the session has a verified tip.
  if(online||chain.tip!==chain.id)report();
 }
 async function compareRelays(){
  const external=GATEWAY_BASES.length>1&&GATEWAY_BASES.every(u=>u.startsWith("https://"));
  if((!external&&!gateway.hasBridge())||performance.now()<nextComparison)return;
  nextComparison=performance.now()+(state.conserve||navigator.connection?.saveData?60000:30000);
  const other=external?gateway.rotate():null;
  if(external){branchAnchor=alternateAnchors.get(other)??null;}else if(gateway.base()!=="/api/v2/")return;
  const before=chain.entries.size;
  try{
   // Bound catch-up per round, continuing from the last locally accepted ID.
   for(let i=0;i<16;i++){
    const page=await compareBranch(chain,gateway.probe,now,check,branchAnchor??chain.tip);
    branchAnchor=page.anchor;
    if(!page.more)break;
    if(i===15)nextComparison=0;
   }
  }catch(error){
   check();
   branchAnchor=null;
   console.warn("Secondary relay comparison unavailable",error.name);
  }
  if(external)alternateAnchors.set(other,branchAnchor);
  if(chain.entries.size!==before){
   pendingPayload=null;
   // Include verified alternate entries even if Coin's cursor did not advance.
   if(cursor>0)savedCursor=0;
  }
 }
 async function sync(){
  if(gateway.hasBridge()&&gateway.base()==="/backup/api/v2/"&&performance.now()>=nextComparison){
   try{await gateway.tryPrimary();}catch{check();nextComparison=performance.now()+30000;}
  }
  for(;;){
   check();
   const result=await api("blocks",undefined,{retry:false});
   if(result===null){finishSync(false);return false;}
   if(!Array.isArray(result.blocks)||result.blocks.length>60)throw Error("Invalid relay page");
   if(checkBoundary){
    const matches=await matchesBoundary(chain,cursor,lastId,result.blocks[0]);
    check();checkBoundary=false;
    if(!matches){
     // Keep verified branches and the outbox, discard only the relay position.
     cursor=savedCursor=0;lastId=null;
     m.checkpointStatus="Urutan relay berubah · periksa ulang dari awal";
     if(cache)try{await cache.clearFrames();}catch{cache=null;}
     continue;
    }
    lastId=result.blocks[0].id;
    m.checkpointStatus="Batas relay terverifikasi · cursor "+cursor;
    result.blocks.shift();
    if(!result.blocks.length)continue;
   }
   if(!result.blocks.length)break;
   if(result.blocks.some((row,i)=>row.seq!==cursor+i+1))throw Error("Relay sequence gap");
   const frames=await Promise.all(result.blocks.map(prepareRow));
   const bySeq=new Map(result.blocks.map(row=>[row.seq,row]));
   await acceptFrames(frames,async frame=>{
    audit?.remember(frame);
    const row=bySeq.get(frame.seq);
    const pending=outbox.has(row.id)||deferred.has(row.id);
    let persisted=false;
    if(cache){try{await cache.remember(row,pending);persisted=true;}catch{cache=null;}}
    if(pending){
     echoed.add(row.id);
     // Keep durable ancestry if this gateway's frames cannot be stored.
     if(!storage||persisted){
      outbox.delete(row.id);deferred.delete(row.id);echoed.delete(row.id);
     }
    }
    if(m.readyMs===null)el("online-height").textContent=chain.entries.get(chain.tip).height+" · lokal";
    display("Sinkronisasi · height "+chain.entries.get(chain.tip).height+" · cursor "+cursor);
   });
   await persistVerifiedProgress();
  }
  await compareRelays();
  check();finishSync(true);
  await persistVerifiedProgress(true);
  const retained=new HeaderChain(chain.id,verifyProof,verifyLedger);retained.entries=new Map(chain.entries);retained.tip=chain.tip;warm={chain:retained,cursor,lastId,gateway:gateway.base()};
  return true;
 }
 storage=await cacheOpening;
 if(state.cancelled||document.hidden){storage?.close();check();}
 state.cache=storage;
 cache=storage;
 m.checkpointStatus=!storage?"IndexedDB tidak tersedia":"Memeriksa checkpoint";
 if(storage){
  try{
   const {PROOF_REVISION}=await import("./proof-revision.mjs");
   const key=await storage.proofSecret();
   lookupProof=cachedProofVerifier(storage,key,chain.id,PROOF_REVISION);
   checkpointFor=base=>chainstateCache(storage,key,chain.id,PROOF_REVISION,base);
   checkpoint=checkpointFor(gateway.base());
   auditSlot=auditCache(storage,key,chain.id,PROOF_REVISION);
   if(cursor===0){
    const restored=await checkpoint.restore(chain);
    if(restored!==null){
     cursor=restored;savedCursor=restored;lastId=checkpoint.boundary();
     m.checkpointStatus="Dipulihkan · blok "+chain.entries.get(chain.tip).height;
     report();
    }else m.checkpointStatus="Checkpoint belum ada atau tidak cocok";
   }else m.checkpointStatus="Dipulihkan dari sesi ini";
  }catch(error){m.checkpointStatus="Pemulihan gagal · "+(error.name||"Error");}
 }
 if(checkpointFor){
  const added=await reuseVerifiedHistory(chain,checkpointFor,gateway.base(),[...GATEWAY_BASES,"/backup/api/v2/"]);
  check();
  if(added){
   m.checkpointStatus="Riwayat lokal terverifikasi · blok "+chain.entries.get(chain.tip).height+" · cursor relay "+cursor;
   report();
  }
 }
 m.cacheReadyMs=performance.now()-m.started;const replayStart=performance.now();
 check();
 if(cache){
  try{
   // Older installations may have raw frames but no compatible local HMAC.
   // Bind the position to the pinned release, then recheck it online.
   let boundary=cursor<RELEASE_COIN&&await cache.frame(RELEASE_COIN);
   // A partial journal may predate the pinned row. Try the relay before
   // spending minutes proving a prefix already covered by the release.
   // Never use the cache length as a cursor or skip offline recovery.
   if(cursor<RELEASE_COIN&&!boundary&&await cache.countAfter(cursor)>0){
    try{
     display("Memeriksa batas checkpoint rilis MAXSAVE");
     const page=await requestGateway(gateway.base(),"blocks?after="+(RELEASE_COIN-1),{
      genesis:chain.id,verified:false,markVerified(){},signal:AbortSignal.timeout(15000),budget
     });
     check();
     if(Array.isArray(page?.blocks)&&page.blocks.length<=8)boundary=page.blocks[0];
    }catch(error){check();console.warn("Batas checkpoint tidak tersedia",error.name);}
   }
   if(boundary){
    try{
     const restored=await loadRelease(RELEASE_COIN,boundary,AbortSignal.timeout(15000));
     if(restored!==null){
      cursor=restored;lastId=boundary.id;
      m.checkpointStatus="Checkpoint rilis MAXSAVE · cursor "+cursor;
     }
    }catch(error){check();console.warn("Checkpoint rilis tidak tersedia",error.name);}
   }
   const relayCursor=cursor,relayId=lastId;
   const total=await cache.countAfter(cursor);
   let count=0,lastPaint=-Infinity;
   while(count<total){
    check();
    const limit=Math.min(128,total-count);
    const rows=await cache.read(cursor,limit);
    if(!Array.isArray(rows)||rows.length>limit)throw Error("cache read failure");
    if(!rows.length)break;
    for(let i=0;i<rows.length;i+=4){
     const frames=await Promise.all(rows.slice(i,i+4).map(prepareRow));
     await acceptFrames(frames,async()=>{
      count++;m.replayed=count;
      const stamp=performance.now();
      if(count===total||stamp-lastPaint>=250){
       el("online-height").textContent=chain.entries.get(chain.tip).height+" · lokal";
       display("Verifikasi cache lokal · "+count+"/"+total);lastPaint=stamp;
      }
     });
    }
   }
   // Unsigned frames can restore validated blocks offline, never a remote offset.
   cursor=relayCursor;lastId=relayId;
  }catch(e){
   check();m.checkpointStatus="Replay cache gagal · "+(e.name||"Error");try{await cache.clearFrames();}catch{cache=null;}
   chain=await HeaderChain.create(verifyProof,verifyLedger);cursor=0;savedCursor=0;lastId=null;
   // Corrupt raw frames must not discard the independently authenticated checkpoint.
   if(checkpoint){
    try{cursor=savedCursor=(await checkpoint.restore(chain))??0;lastId=checkpoint.boundary();}catch{/* Request fresh frames. */}
   }
   if(checkpointFor)await reuseVerifiedHistory(chain,checkpointFor,gateway.base(),[...GATEWAY_BASES,"/backup/api/v2/"]);
   check();
   if(chain.tip!==chain.id)report();
   else{el("online-height").textContent="—";el("online-balance").textContent="—";restoreBalance(address);}
  }
 }
 checkBoundary=cursor>0;
 await gateway.resumeRelay();
 check();
 async function restorePending(){
  for(const [id,{row,raw,payload,parent}] of deferred){
   check();
   if(!chain.entries.has(parent))continue;
   const entry=await chain.accept(raw,payload,now());check();
   if(entry.id!==id||entry.height!==row.height)throw Error("Invalid local outbox");
   deferred.delete(id);outbox.set(id,row);ownBlocks.add(id);
  }
 }
 if(storage){
  const rows=await storage.pending();
  if(rows.length>OUTBOX_LIMIT)throw Error("Outbox limit");
  rows.sort((a,b)=>a.height-b.height);
  for(const row of rows){
   check();
   if(typeof row.data!=="string"||row.data.length>87600||!Number.isSafeInteger(row.height))throw Error("Invalid local outbox");
   const data=from64(row.data),raw=data.slice(0,120),payload=data.slice(120);
   if(hex(await sha(await sha(raw)))!==row.id)throw Error("Invalid local outbox");
   deferred.set(row.id,{row,raw,payload,parent:decode(raw).parent});
  }
  await restorePending();
 }
 async function reconcile(){
  if(!await sync())return false;
  await restorePending();
  // A previous backup session can leave a candidate whose parent is absent from Coin.
  if(deferred.size&&await gateway.tryBackup()){finishSync(false);return false;}
  for(const row of outbox.values()){
   if(echoed.has(row.id))continue;
   let ack;
   try{
    ack=await api("blocks",{type:"block",genesis:chain.id,emission_version:4,data:row.data},{retry:false});
   }catch(error){
    // A gateway missing the parent cannot relay this block yet. Keep it locally.
    if(error.status===409&&await gateway.tryBackup()){finishSync(false);return false;}
    if(error.message!=="Relay HTTP 409"&&error.message!=="Relay HTTP 507")throw error;
    break;
   }
   if(ack===null){finishSync(false);break;}
   if(ack.cached!==true||ack.id!==row.id)throw Error("Relay did not acknowledge block");
   if(!acknowledged.has(row.id)){acknowledged.add(row.id);m.accepted++;}
  }
  if(outbox.size&&online)await sync();
  return online;
 }
 m.replayMs=performance.now()-replayStart;const syncStart=performance.now();
 display("Sinkronisasi blok tambahan · cursor "+cursor);
 while(!await reconcile()&&(!storage||chain.tip===chain.id)){check();await sleep(Math.max(0,nextSync-performance.now()));}
 m.apiMs=performance.now()-m.started;m.syncMs=performance.now()-syncStart;m.readyMs=performance.now()-m.started;
 async function backgroundAudit(){
  const battery=await navigator.getBattery?.();
  const guard=()=>{
   check();
   if(battery&&!battery.charging&&battery.level<0.3)throw Error("Low battery");
  };
  guard();
  const audit=await HeaderChain.create(hash,verifyLedger);
  if(await auditRelease(()=>releaseBytes(state.abort.signal),chain,audit,auditSlot,guard,async(height,ms)=>{
   if(height%60===0)console.info("MAXSAVE audit",height);
   await sleep(9*ms);
  }))console.info("MAXSAVE audit OK",audit.tip);
 }
 if(auditSlot)void backgroundAudit().catch(error=>{
  if(active!==state)return;
  if(error instanceof AuditMismatch){
   try{localStorage.setItem(quarantine,"1");}catch{}
   warm=null;
   stop("Audit gagal · "+error.message);
  }else console.warn("MAXSAVE audit tertunda",error.message);
 }).finally(()=>{releaseData=null;});
 async function paymentPayload(parent){
  if(pendingPayload?.parent===parent.id&&performance.now()-pendingPayload.at<10000)return pendingPayload.payload;
  const packages=[];let after=0;
  if(!online)return selectPackages(parent,packages,chain.id,address,onlineWalletPolicy);const deadline=performance.now()+3000;
  try{
   for(let page=0;page<8;page++){
    check();
    const ctl=new AbortController(),abort=()=>ctl.abort();
    if(performance.now()>=deadline)break;
    state.abort.signal.addEventListener("abort",abort,{once:true});const timer=setTimeout(abort,Math.max(1,deadline-performance.now()));
    let value;
    try{
     const res=await fetch(gateway.base()+"mempool?after="+after,{cache:"no-store",signal:ctl.signal,credentials:"omit",redirect:"error"});
     if(!res.ok)break;
     value=await readGatewayJSON(res,750000,budget);
    }finally{clearTimeout(timer);state.abort.signal.removeEventListener("abort",abort);}
    if(value.genesis!==chain.id||!Array.isArray(value.packages)||value.packages.length>8)break;
    if(!value.packages.length)break;
    for(const row of value.packages){
     if(!Number.isSafeInteger(row.seq)||row.seq<=after)throw Error("Invalid mempool cursor");
     after=row.seq;
     try{if(typeof row.data!=="string"||row.data.length>87384)continue;const raw=from64(row.data);if(raw.length<=65536&&hex(await sha(raw))===row.id)packages.push(raw);}catch{}
    }
   }
  }catch{check();}
  check();const payload=await selectPackages(parent,packages,chain.id,address,onlineWalletPolicy);check();pendingPayload={parent:parent.id,at:performance.now(),payload};return payload;
 }
 m.workerMode=dual?"2 (experimental)":"1";
 if(state.dual&&!dual)m.workerMode="1 (memory/CPU gate)";
 let singleMs=0,singleCount=0,dualMs=0,dualCount=0;

 while(true){
  if(audit){check();await audit.drain(chain,now());}
  check();if(performance.now()>=nextSync)await reconcile();
  if((!online&&!storage)||pendingCount()>=OUTBOX_LIMIT){await sleep(1000);continue;}
  const parent=chain.entries.get(chain.tip),t=now();
  if(t<=parent.timestamp){await sleep(1000);continue;}
  const {target,key}=await chain.context(parent.id);
  const payload=await paymentPayload(parent),payloadHash=await sha(payload);check();
  const prefix=concat(enc.encode("MSVPOW02"),unhex(parent.id),payloadHash,bytes(target,32),bytes(t,8));
  // Random nonce start avoids overlap with other devices using the same address.
  const seed=crypto.getRandomValues(new Uint8Array(8));let nonce=integer(seed);
  const onlineStatus=m.relay?.startsWith("Komunitas")?"Mining online · "+m.relay:"Mining online";
  display((online?onlineStatus:"Mining lokal · reward sementara")+" · blok "+(parent.height+1));
  for(let n=0;n<32;){
   check();if(now()-t>=60n||performance.now()>=nextSync)break;
   const raw=concat(prefix,bytes(nonce,8)),begin=performance.now(),wallBegin=Date.now();
   let results;
   const useDual=allowExtra()&&singleCount>=4&&n<31;
   if(useDual){
    const second=concat(prefix,bytes((nonce+1n)%(1n<<64n),8));
    const pair=await proofPair(()=>hash(key,raw),()=>extraHash(key,second));
    check();
    results=[{raw,digest:pair.primary}];
    if(pair.secondary!==null){results.push({raw:second,digest:pair.secondary});dualCount+=2;dualMs+=performance.now()-begin;
     if(!keepDual(singleCount,singleMs,dualCount,dualMs)){dual=false;closeExtra();m.workerMode="1 (performance fallback)";}
    }else{dual=false;closeExtra();m.workerMode="1 (worker fallback)";}
   }else{results=[{raw,digest:await hash(key,raw)}];if(singleCount<4){singleCount++;singleMs+=performance.now()-begin;}}
   check();const ms=Math.max(1,performance.now()-begin);m.hashes+=results.length;m.hashMs+=ms;state.telemetryWindow.record(results.length,ms,wallBegin,begin);const rate=results.length*1000/ms;m.peak=Math.max(m.peak,rate);m.samples.push(rate);if(m.samples.length>60)m.samples.shift();render(state);
   const winner=results.find(x=>integer(x.digest)<=target);
   if(winner){
    const raw=winner.raw;
    m.discovered++;if(online)await sync();check();
    if(chain.tip!==parent.id){m.stale++;break;}
    if(!online&&!storage)break;
    const trial=new HeaderChain(chain.id,verifyProof,verifyLedger);trial.entries=new Map(chain.entries);trial.tip=chain.tip;
    const entry=await trial.accept(raw,payload,now());check();
    const row={id:entry.id,height:entry.height,data:b64(concat(raw,payload))};
    if(storage)await storage.queue(row);
    check();chain=trial;outbox.set(row.id,row);ownBlocks.add(row.id);report();
    // Local metadata only, after successful proof and ledger validation.
    void recordLocalBlock(row.id,address).catch(()=>{});
    if(online)await reconcile();
    render(state);break;
   }
   n+=results.length;nonce=(nonce+BigInt(results.length))%(1n<<64n);
  }
 }
}
const secureMining=globalThis.isSecureContext && typeof globalThis.crypto?.subtle?.digest==="function";
const secureMiningMessage="Mining perlu koneksi HTTPS yang terpercaya. Buka https://mobile.maxsave.workers.dev.";
const dualOption=el("dual-worker");
const dualSupported=dualAllowed(true,navigator.deviceMemory,navigator.hardwareConcurrency);
if(dualOption){
 dualOption.disabled=!secureMining||!dualSupported;
 if(!dualSupported&&el("dual-worker-hint"))el("dual-worker-hint").textContent="Perangkat ini memakai satu worker karena browser tidak melaporkan RAM ≥ 4 GB dan ≥ 4 CPU logis.";
}
if(!secureMining&&el("online-start")){
 el("online-start").disabled=true;
 display(secureMiningMessage);
}
if(el("online-start"))el("online-start").onclick=()=>{
 if(!secureMining){display(secureMiningMessage);return;}
 if(active||document.hidden)return;
 const address=el("online-address").value.trim();
 if(!/^[a-f0-9]{64}$/.test(address)){display("Alamat wallet harus 64 karakter hex lowercase");return;}
 if(!confirm("Mulai mining CPU di perangkat ini? Dapat menguras baterai dan memanaskan perangkat. Hentikan kapan saja."))return;
 const state={address,telemetryCadence:new TelemetryCadence(),telemetryWindow:new TelemetryWindow(),dual:!!el("dual-worker")?.checked,cancelled:false,abort:new AbortController(),worker:null,reject:null,metrics:{started:performance.now(),readyMs:null,hashes:0,hashMs:0,peak:0,samples:[],discovered:0,accepted:0,stale:0,rejected:0,switches:0,reconnects:0,recoveries:0,lastError:""}};active=state;
 el("online-start").disabled=true;el("online-stop").disabled=false;el("online-address").disabled=true;if(el("dual-worker"))el("dual-worker").disabled=true;el("summary").hidden=true;
 el("online-height").textContent="—";el("online-balance").textContent="Belum disinkronkan";restoreBalance(address);el("session-reward").textContent="—";
 state.clock=setInterval(()=>{if(active===state)render(state);},1000);render(state);display("Menghubungkan ke jaringan MAXSAVE…");
 void powerPolicy(navigator,state.abort.signal,()=>{if(active===state)stop("Baterai rendah");},()=>{state.conserve=true;});
 singleMiner(navigator.locks,checkOwner=>{if(active===state)return run(state,address,checkOwner);},()=>{if(active===state)stop("Mining sudah aktif di tab lain");}).catch(e=>{if(active===state){state.metrics.lastError=e.message;stop("Berhenti: "+e.message);}});
};
if(el("online-stop"))el("online-stop").onclick=stop;
document.addEventListener("visibilitychange",()=>{if(document.hidden)stop("Dihentikan karena halaman tersembunyi");else if(secureMining&&!active&&el("online-start"))el("online-start").disabled=false;});
window.addEventListener("pagehide",()=>stop("Halaman ditutup"));

// Pass only the public address to the monitor in this tab.
document.querySelector('a[href="monitor/"]')?.addEventListener("click",()=>{
 const address=el("online-address").value.trim();
 try{
  if(/^[a-f0-9]{64}$/.test(address))sessionStorage.setItem("maxsave-monitor-open",address);
 }catch{}
});
