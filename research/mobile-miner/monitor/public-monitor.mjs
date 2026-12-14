import {verifyReport} from "../public-telemetry-mobile.mjs";

const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const HOURS=72,RETENTION=HOURS*3600,ONLINE=2*3600,REFRESH_MS=3600000,PAGE_SIZE=20;
const $=id=>document.getElementById(id);
const number=new Intl.NumberFormat("id-ID");
const dateTime=new Intl.DateTimeFormat("id-ID",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Jakarta"});
let statsData=null,statsAt=0,reportCursor=null,loading=false,updatedAt=0;
const seen=new Set();
let walletFilter=null,loadedWallet=null,loadedHour=-1,networkRateHour=-1;
const TELEMETRY_RELAYS=["/telemetry/v1",...(location.hostname==="127.0.0.1"||location.hostname==="localhost"?[]:["https://coin.maxsave.workers.dev/telemetry/v1"])];
async function fetchTelemetry(path,signal){
 let failure=null;
 for(const base of TELEMETRY_RELAYS){
  try{
   const response=await fetch(base+path,{cache:"no-store",credentials:"omit",redirect:"error",signal});
   if(response.ok)return response;
   failure=Error("Telemetry HTTP "+response.status);
  }catch(error){failure=error;}
  if(signal?.aborted)break;
 }
 throw failure||Error("Public telemetry unavailable");
}

// Native Canvas only; no animation, external dependencies, or proof replay.
function drawLines(canvas,series,labels=["Awal","Sekarang"]){
 const width=Math.max(240,Math.min(860,canvas.clientWidth||320)),height=canvas.classList.contains("history-line")?110:220;
 const dpr=Math.min(window.devicePixelRatio||1,2);canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr);
 const ctx=canvas.getContext("2d");if(!ctx)return;ctx.scale(dpr,dpr);
 const left=44,right=series.length>1?width-44:width-10,top=12,bottom=height-24;
 ctx.font="10px system-ui";ctx.lineWidth=1;ctx.strokeStyle="#375045";ctx.fillStyle="#b7c7bd";
 for(let i=0;i<=4;i++){const y=top+(bottom-top)*i/4;ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();}
 ctx.fillText(labels[0],left,height-7);ctx.textAlign="right";ctx.fillText(labels[1],right,height-7);
 series.forEach(({values,color},index)=>{
  const finite=values.filter(Number.isFinite);if(!finite.length)return;
  const max=Math.max(1,...finite);const axis=index?right+3:left-4;
  ctx.fillStyle=color;ctx.textAlign=index?"left":"right";
  for(let i=0;i<=4;i++)ctx.fillText(new Intl.NumberFormat("id-ID",{notation:"compact",maximumFractionDigits:1}).format(max*(1-i/4)),axis,top+(bottom-top)*i/4+3);
  ctx.strokeStyle=color;ctx.lineWidth=1.7;let previous=false;ctx.beginPath();
  values.forEach((v,i)=>{if(!Number.isFinite(v)){previous=false;return;}const x=left+(right-left)*i/Math.max(1,values.length-1),y=bottom-(bottom-top)*v/max;if(previous)ctx.lineTo(x,y);else ctx.moveTo(x,y);previous=true;});
  ctx.stroke();
  values.forEach((v,i)=>{if(!Number.isFinite(v)||Number.isFinite(values[i-1])||Number.isFinite(values[i+1]))return;ctx.beginPath();ctx.arc(left+(right-left)*i/Math.max(1,values.length-1),bottom-(bottom-top)*v/max,2,0,Math.PI*2);ctx.fill();});
 });
}
function formatAtoms(value){
 if(typeof value!=="string"||!/^\d{1,40}$/.test(value))return "—";
 const atoms=BigInt(value),whole=atoms/100000000n;
 const fraction=(atoms%100000000n).toString().padStart(8,"0").replace(/0+$/,"");
 return whole.toLocaleString("id-ID")+(fraction?","+fraction:"")+" MSV";
}
function formatRateMilli(value){
 if(typeof value!=="string"||!/^\d{1,40}$/.test(value))return "—";
 const milli=BigInt(value),whole=milli/1000n;
 const fraction=(milli%1000n).toString().padStart(3,"0").replace(/0+$/,"");
 return whole.toLocaleString("id-ID")+(fraction?","+fraction:"")+" H/s";
}
function validStats(v){
 return v?.schema===1&&v.genesis===GENESIS&&typeof v.tip==="string"&&/^[a-f0-9]{64}$/.test(v.tip)&&
  Number.isSafeInteger(v.height)&&v.height>=0&&Number.isSafeInteger(v.timestamp)&&v.timestamp>=0&&
  typeof v.issued_atoms==="string"&&/^\d{1,40}$/.test(v.issued_atoms)&&
  Number.isSafeInteger(v.sample_blocks)&&v.sample_blocks>=0&&v.sample_blocks<=256&&
  Number.isSafeInteger(v.sample_seconds)&&v.sample_seconds>=0&&
  (v.hashrate_hs===null||(typeof v.hashrate_hs==="number"&&Number.isFinite(v.hashrate_hs)&&v.hashrate_hs>=0))&&
  v.source==="node-reported"&&v.ledger_authority===false;
}
function legacyStats(v){
 if(v?.genesis!==GENESIS||v.emission_version!==4||v.database_ok!==true||v.ledger_authority!==false||
  typeof v.local_tip!=="string"||!/^[a-f0-9]{64}$/.test(v.local_tip)||
  !Number.isSafeInteger(v.local_height)||v.local_height<0||
  typeof v.local_issued_atoms!=="string"||!/^\d{1,16}$/.test(v.local_issued_atoms)||BigInt(v.local_issued_atoms)>9900000000000000n)throw Error("Invalid legacy node status");
 return {schema:1,genesis:GENESIS,tip:v.local_tip,height:v.local_height,issued_atoms:v.local_issued_atoms,
  source:"legacy-node-status",ledger_authority:false};
}
function validLegacy(v){
 try{return v?.schema===1&&v.source==="legacy-node-status"&&legacyStats({genesis:v.genesis,emission_version:4,database_ok:true,
  ledger_authority:v.ledger_authority,local_tip:v.tip,local_height:v.height,local_issued_atoms:v.issued_atoms}).tip===v.tip;}
 catch{return false;}
}
function showStats(v,cached=false){
 $("global-blocks").textContent=number.format(v.height+1);
 $("global-reward").textContent=formatAtoms(v.issued_atoms);
 if(v.source==="legacy-node-status"){
  $("global-hashrate").textContent="—";
  $("network-tip").textContent="Tinggi "+number.format(v.height)+" · tip "+v.tip.slice(0,12)+"…";
  $("network-source").textContent=(cached?"Cache lokal · ":"")+"Node versi lama: waktu dan work blok tidak tersedia. Bukan verifikasi independen oleh browser.";
  return;
 }
 if(networkRateHour!==Math.floor(Date.now()/REFRESH_MS)||$("global-hashrate").textContent==="—"){
  $("global-hashrate").textContent=v.hashrate_hs===null?"—":number.format(Math.round(v.hashrate_hs))+" H/s";networkRateHour=Math.floor(Date.now()/REFRESH_MS);
 }
 $("network-tip").textContent="Tinggi "+number.format(v.height)+" · tip "+v.tip.slice(0,12)+"… · "+dateTime.format(v.timestamp*1000)+" WIB";
 $("network-source").textContent=(cached?"Cache lokal · ":"")+"Snapshot node · "+number.format(v.sample_blocks)+" blok sampel · "+number.format(Math.round(v.sample_seconds/60))+" menit. Bukan verifikasi independen oleh browser.";
}
async function refreshStats(signal){
 // Small JSON snapshot: request a full response rather than relying on browser
 // handling of conditional 304 responses with a separately stored local cache.
 const response=await fetch("/backup/api/v2/monitor-stats",{cache:"no-store",credentials:"omit",redirect:"error",signal});
 if(response.status===404){
  const legacy=await fetch("/backup/api/v2/status",{cache:"no-store",credentials:"omit",redirect:"error",signal});
  if(!legacy.ok)throw Error("Legacy node status HTTP "+legacy.status);
  const raw=await legacy.text();if(raw.length>8192)throw Error("Legacy node status too large");
  statsData=legacyStats(JSON.parse(raw));
 }else{
  if(!response.ok)throw Error("Node statistics HTTP "+response.status);
  const raw=await response.text();if(raw.length>8192)throw Error("Node statistics too large");
  const value=JSON.parse(raw);if(!validStats(value))throw Error("Invalid node statistics");
  statsData=value;
 }
 statsAt=Date.now();showStats(statsData,false);
 try{localStorage.setItem("maxsave-public-monitor-stats-v1",JSON.stringify({data:statsData,at:statsAt}));}catch{}
}
function restoreStats(){
 try{
  const raw=localStorage.getItem("maxsave-public-monitor-stats-v1");
  if(!raw||raw.length>8192)return;
  const saved=JSON.parse(raw);
  if((validStats(saved.data)||validLegacy(saved.data))&&Number.isSafeInteger(saved.at)&&saved.at<=Date.now()&&Date.now()-saved.at<=RETENTION*1000){
   statsData=saved.data;statsAt=saved.at;showStats(statsData,true);
  }
 }catch{}
}
async function readReports(cursor,signal){
 const params=new URLSearchParams({limit:String(PAGE_SIZE)});
 if(cursor)params.set("after",cursor);
 const wallet=walletFilter;
 if(!wallet)throw Error("Wallet required");
 params.set("wallet",wallet);
 const now=Math.floor(Date.now()/1000);
 const results=await Promise.allSettled(TELEMETRY_RELAYS.map(async base=>{
  const response=await fetch(base+"/snapshot?"+params.toString(),{cache:"no-store",credentials:"omit",redirect:"error",signal});
  if(!response.ok)throw Error("Public telemetry HTTP "+response.status);
  const raw=await response.text();if(raw.length>262144)throw Error("Public telemetry page too large");
  const data=JSON.parse(raw);
  if(data?.schema!==1||data.genesis!==GENESIS||data.source!=="miner-reported"||data.ledger_authority!==false||
   data.retention_seconds!==RETENTION||(wallet&&data.wallet!==wallet)||!Number.isSafeInteger(data.observed_identities)||data.observed_identities<0||
   !Number.isSafeInteger(data.active_identities)||data.active_identities<0||data.active_identities>data.observed_identities||
   typeof data.rate_milli_hs!=="string"||!/^\d{1,40}$/.test(data.rate_milli_hs)||
   !Array.isArray(data.reports)||data.reports.length>PAGE_SIZE||
   (data.next_cursor!==null&&(typeof data.next_cursor!=="string"||!/^[a-f0-9]{64}$/.test(data.next_cursor))))throw Error("Invalid public telemetry page");
  const valid=[];
  for(const envelope of data.reports){
   const stamp=envelope?.report?.timestamp;
   if(!Number.isSafeInteger(stamp)||stamp>now+300||now-stamp>RETENTION||(wallet&&envelope?.report?.wallet!==wallet)||!await verifyReport(envelope,stamp))continue;
   valid.push(envelope);
  }
  return {data,valid};
 }));
 const sources=results.filter(x=>x.status==="fulfilled").map(x=>x.value);
 if(!sources.length)throw Error("No public telemetry relay available");
 const byIdentity=new Map(),conflicts=new Set();
 for(const source of sources)for(const envelope of source.valid){
  const r=envelope.report,old=byIdentity.get(r.identity);
  if(!old||r.timestamp>old.report.timestamp)byIdentity.set(r.identity,envelope);
  else if(r.timestamp===old.report.timestamp&&JSON.stringify(r)!==JSON.stringify(old.report))conflicts.add(r.identity);
 }
 for(const identity of conflicts)byIdentity.delete(identity);
 const sorted=[...byIdentity.values()].sort((a,b)=>a.report.identity.localeCompare(b.report.identity));
 const page=sorted.slice(0,PAGE_SIZE);
 const valid=page.filter(envelope=>!seen.has(envelope.report.identity));
 for(const envelope of page)seen.add(envelope.report.identity);
 const observed=Math.max(...sources.map(x=>x.data.observed_identities));
 const active=Math.max(...sources.map(x=>x.data.active_identities));
 const rate=sources.map(x=>BigInt(x.data.rate_milli_hs)).reduce((a,b)=>a>b?a:b,0n);
 const more=sorted.length>PAGE_SIZE||sources.some(x=>x.data.next_cursor!==null);
 return {data:{observed_identities:observed,active_identities:active,rate_milli_hs:rate.toString(),
   next_cursor:more&&page.length?page.at(-1).report.identity:null},valid};
}
function workerRow(envelope){
 const r=envelope.report,now=Math.floor(Date.now()/1000);
 const li=document.createElement("li");li.className="worker-row";
 const top=document.createElement("div");top.className="worker-top";
 const name=document.createElement("strong");name.textContent=r.device;
 const state=document.createElement("span");state.className="worker-state";
 const active=now-r.timestamp<=ONLINE;
 state.textContent=active?"Aktif · laporan ≤2 jam":"Riwayat · "+dateTime.format(r.timestamp*1000)+" WIB";
 state.dataset.active=String(active);
 top.append(name,state);
 const identity=document.createElement("p");identity.className="worker-identity";identity.textContent="Perangkat "+r.identity.slice(0,12)+"…";
 const rate=document.createElement("p");rate.className="worker-rate";rate.textContent=formatRateMilli(String(r.rate_milli_hs));
 const history=document.createElement("div");history.className="worker-history";history.textContent="Memuat riwayat…";
 li.append(top,identity,rate,history);
 enqueueHistory(r,history);
 return li;
}
// Limit automatic history requests to two devices at a time.
const historyQueue=[];
const deviceHistoryCache=new Map();
let historyActive=0;
function enqueueHistory(report,container){
 historyQueue.push({report,container});pumpHistory();
}
function pumpHistory(){
 while(historyActive<2&&historyQueue.length){
  const job=historyQueue.shift();historyActive++;
  Promise.resolve().then(()=>job.container.isConnected?loadHistory(job.report,job.container):null)
   .catch(()=>{job.container.textContent="Riwayat perangkat belum tersedia.";})
   .finally(()=>{historyActive--;pumpHistory();});
 }
}
async function fetchDeviceSamples(identity,wallet){
 const signal=AbortSignal.timeout(15000);
 const now=Math.floor(Date.now()/1000);
 const results=await Promise.allSettled(TELEMETRY_RELAYS.map(async base=>{
  const response=await fetch(base+"/history?identity="+encodeURIComponent(identity),{cache:"no-store",credentials:"omit",redirect:"error",signal});
  if(!response.ok)throw Error("History unavailable");
  const raw=await response.text();if(raw.length>262144)throw Error("History too large");
  const data=JSON.parse(raw);
  if(data?.schema!==1||data.genesis!==GENESIS||data.identity!==identity||data.retention_seconds!==RETENTION||
   !Array.isArray(data.samples)||data.samples.length>72)throw Error("Invalid history");
  return data.samples;
 }));
 const samplesFrom=results.filter(x=>x.status==="fulfilled").flatMap(x=>x.value);
 if(!results.some(x=>x.status==="fulfilled"))throw Error("History unavailable");
 const byHour=new Map(),conflicts=new Set();
 for(const item of samplesFrom){
  const stamp=item?.timestamp,envelope=item?.envelope;
  if(!Number.isSafeInteger(stamp)||!envelope?.report||envelope.report.identity!==identity||
   (wallet&&envelope.report.wallet!==wallet)||envelope.report.timestamp!==stamp||now-stamp>RETENTION||stamp>now+300||!await verifyReport(envelope,stamp))continue;
  const hour=Math.floor(stamp/3600),old=byHour.get(hour);
  if(!old)byHour.set(hour,envelope);
  else if(old.signature!==envelope.signature)conflicts.add(hour);
 }
 for(const hour of conflicts)byHour.delete(hour);
 const samples=[...byHour.values()].sort((a,b)=>a.report.timestamp-b.report.timestamp).slice(-HOURS)
  .map(envelope=>({timestamp:envelope.report.timestamp,rate:envelope.report.rate_milli_hs}));
 return {samples,complete:results.every(x=>x.status==="fulfilled")};
}
async function loadHistory(report,container){
 const {identity,wallet,timestamp}=report;
 const key=wallet+":"+identity;
 let cached=deviceHistoryCache.get(key);
 if(!cached||cached.timestamp!==timestamp||cached.until<=Date.now()){
  const entry={timestamp,until:Infinity};
  entry.result=fetchDeviceSamples(identity,wallet).then(({samples,complete})=>{
   // Reuse signed samples during repeated refreshes, including a brief partial result.
   entry.until=Date.now()+(complete&&samples.some(x=>x.timestamp===timestamp)?60000:10000);
   return samples;
  }).catch(error=>{
   if(deviceHistoryCache.get(key)===entry)deviceHistoryCache.delete(key);
   throw error;
  });
  deviceHistoryCache.delete(key);
  deviceHistoryCache.set(key,entry);
  if(deviceHistoryCache.size>64)deviceHistoryCache.delete(deviceHistoryCache.keys().next().value);
  cached=entry;
 }
 const samples=await cached.result;
 if(!container.isConnected)return;
 const end=Math.floor(Date.now()/REFRESH_MS);
 const from=end-HOURS+1;
 const recent=samples.filter(x=>Math.floor(x.timestamp/3600)>=from);
 const chart=document.createElement("canvas");chart.className="history-line";chart.setAttribute("aria-label","Hashrate per jam selama tiga hari");
 const byHourMap=new Map(recent.map(x=>[Math.floor(x.timestamp/3600),Number(x.rate)/1000]));
 const points=Array.from({length:HOURS},(_,i)=>byHourMap.get(from+i)??null);
 const caption=document.createElement("p");caption.className="details";caption.textContent=recent.length+" sampel dari 72 jam · H/s · celah = tidak ada laporan.";
 container.replaceChildren(chart,caption);
 drawLines(chart,[{values:points,color:"#73d7a1"}],["72 jam lalu","Sekarang"]);
}
function clearWorkers(message){
 historyQueue.length=0;seen.clear();reportCursor=null;$("worker-list").replaceChildren();
 $("load-more").hidden=true;
 for(const id of ["worker-count","worker-active","worker-hashrate"])$(id).textContent="—";
 $("worker-status").hidden=false;
 $("worker-status").textContent=message;
}
async function loadFirstPage(signal){
 clearWorkers(walletFilter?"Memuat perangkat…":"Masukkan nomor wallet.");
 if(!walletFilter)return;
 const {data,valid}=await readReports(null,signal);
 $("worker-count").textContent=number.format(data.observed_identities);
 $("worker-active").textContent=number.format(data.active_identities);
 $("worker-hashrate").textContent=formatRateMilli(data.rate_milli_hs);
 for(const envelope of valid)$("worker-list").append(workerRow(envelope));
 reportCursor=data.next_cursor;
 $("load-more").hidden=!reportCursor;
 $("worker-status").textContent=valid.length?"":walletFilter?"Belum ada data untuk wallet ini.":"Belum ada data perangkat.";
 $("worker-status").hidden=valid.length>0;
}
async function loadMore(){
 if(!walletFilter||!reportCursor||loading)return;
 loading=true;$("load-more").disabled=true;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 $("wallet-search").disabled=true;
 try{
  const {data,valid}=await readReports(reportCursor,controller.signal);
  for(const envelope of valid)$("worker-list").append(workerRow(envelope));
  reportCursor=data.next_cursor;$("load-more").hidden=!reportCursor;
  $("worker-status").textContent="";
  $("worker-status").hidden=true;
 }catch{$("worker-status").hidden=false;$("worker-status").textContent="Gagal memuat perangkat berikutnya.";}
 finally{clearTimeout(timer);loading=false;$("load-more").disabled=false;$("wallet-search").disabled=false;}
}
const PERIODS=new Set(["1h","3h","24h","7d","30d","all"]);
let period="all";
const walletKey="maxsave-monitor-wallet-v2";
const historyCache=new Map();
function validHistory(v,wallet,p){
 if(v?.schema!==1||v.genesis!==GENESIS||v.source!=="node-reported"||v.ledger_authority!==false||
 v.wallet!==wallet||v.period!==p||!(/^[a-f0-9]{64}$/.test(v.tip||""))||
 !Number.isSafeInteger(v.blocks)||v.blocks<0||!validAtoms(v.reward_atoms)||!Array.isArray(v.points)||v.points.length<1||v.points.length>72)return false;
 let last=-1,blocks=-1,reward=-1n;
 for(const x of v.points){
  if(!Number.isSafeInteger(x.timestamp)||x.timestamp<=last||x.timestamp>8640000000000||
   !Number.isSafeInteger(x.blocks)||x.blocks<blocks||!validAtoms(x.reward_atoms)||BigInt(x.reward_atoms)<reward)return false;
  last=x.timestamp;blocks=x.blocks;reward=BigInt(x.reward_atoms);
 }
 return blocks===v.blocks&&reward===BigInt(v.reward_atoms);
}
function validAtoms(v){return typeof v==="string"&&/^\d{1,16}$/.test(v)&&BigInt(v)<=9900000000000000n;}
function clearHistory(kind,message){
 drawLines($(kind+"-chart"),[{values:[],color:"#73d7a1"},{values:[],color:"#efd191"}]);
 $(kind+"-chart-status").textContent=message;
 if(kind==="wallet"){$("wallet-blocks").textContent="—";$("wallet-reward").textContent="—";}
}
function showHistory(v,cached=false){
 const kind=v.wallet?"wallet":"network";
 if(v.wallet){$("wallet-blocks").textContent=number.format(v.blocks);$("wallet-reward").textContent=formatAtoms(v.reward_atoms);}
 drawLines($(kind+"-chart"),[
  {values:v.points.map(x=>x.blocks),color:"#73d7a1"},
  {values:v.points.map(x=>Number(BigInt(x.reward_atoms))/1e8),color:"#efd191"}
 ],[dateTime.format(v.points[0].timestamp*1000),dateTime.format(v.points.at(-1).timestamp*1000)]);
 $(kind+"-chart-status").textContent=(cached?"Cache terakhir · ":"Snapshot node · ")+v.points.length+" titik · tip "+v.tip.slice(0,12)+"… · kumulatif.";
}
function historyKey(wallet,p){return "maxsave-monitor-history-v2:"+(wallet||"global")+":"+p;}
async function refreshHistory(wallet,p,signal){
 const kind=wallet?"wallet":"network",key=historyKey(wallet,p);
 let saved=historyCache.get(key);
 if(!saved)try{const raw=localStorage.getItem(key);if(raw&&raw.length<=16384){const v=JSON.parse(raw);if(validHistory(v,wallet,p))saved=v;}}catch{}
 if(saved)showHistory(saved,true);else clearHistory(kind,"Memuat snapshot historis…");
 try{
  const q=new URLSearchParams({period:p});if(wallet)q.set("wallet",wallet);
  const response=await fetch("/backup/api/v2/monitor-history?"+q,{cache:"no-store",credentials:"omit",redirect:"error",signal});
  if(!response.ok)throw Error("History HTTP "+response.status);
  const raw=await response.text();if(raw.length>16384)throw Error("History response too large");
  const v=JSON.parse(raw);if(!validHistory(v,wallet,p))throw Error("Invalid monitoring snapshot");
  historyCache.set(key,v);if(historyCache.size>14)historyCache.delete(historyCache.keys().next().value);
  showHistory(v);
  // Persist global and only the currently selected wallet; remove stale wallet keys.
  try{localStorage.setItem(key,JSON.stringify(v));}catch{}
 }catch{
  if(saved){showHistory(saved,true);$(kind+"-chart-status").textContent+=" · Pembaruan belum tersedia.";}
  else clearHistory(kind,"Data historis node belum tersedia. Pilih Perbarui untuk mencoba lagi.");
 }
}
async function refreshCharts(signal){
 const address=walletFilter,p=period;
 if(!address)clearHistory("wallet","Masukkan alamat wallet publik.");
 await Promise.all([refreshHistory(null,p,signal),address?refreshHistory(address,p,signal):Promise.resolve()]);
}
async function refresh(force=false){
 if(loading||document.hidden||!navigator.onLine)return;
 loading=true;$("refresh").disabled=true;$("wallet-search").disabled=true;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{
  const hour=Math.floor(Date.now()/REFRESH_MS);
  const needsHash=force||loadedHour!==hour||loadedWallet!==walletFilter;
  const results=await Promise.allSettled([refreshStats(controller.signal),needsHash?loadFirstPage(controller.signal):Promise.resolve(),refreshCharts(controller.signal)]);
  if(needsHash&&results[1].status==="fulfilled"){loadedHour=hour;loadedWallet=walletFilter;}
  if(results[0].status==="rejected"){
   if(statsData)showStats(statsData,true);
   $("network-status").textContent="Statistik blockchain belum diperbarui; "+(statsData?"menampilkan cache terakhir.":"data node belum tersedia.");
  }else $("network-status").textContent="Snapshot node diperbarui · "+dateTime.format(statsAt)+" WIB.";
  if(results[1].status==="rejected"){$("worker-status").hidden=false;$("worker-status").textContent="Data perangkat belum tersedia.";}
  updatedAt=Date.now();
 }finally{
  clearTimeout(timer);loading=false;$("refresh").disabled=false;$("wallet-search").disabled=false;
 }
}
restoreStats();
try{
 const saved=localStorage.getItem(walletKey);
 if(saved&&/^[a-f0-9]{64}$/.test(saved)){$("mining-wallet").value=saved;walletFilter=saved;}
}catch{}
for(const button of document.querySelectorAll("[data-period]")){
 button.addEventListener("click",async()=>{
  if(loading||!PERIODS.has(button.dataset.period))return;
  period=button.dataset.period;
  for(const b of document.querySelectorAll("[data-period]"))b.setAttribute("aria-pressed",String(b===button));
  loading=true;$("refresh").disabled=$("wallet-search").disabled=true;
  try{await refreshCharts(AbortSignal.timeout(15000));}
  finally{loading=false;$("refresh").disabled=$("wallet-search").disabled=false;}
 });
}
$("wallet-filter").addEventListener("submit",event=>{
 event.preventDefault();
 if(loading)return;
 const address=$("mining-wallet").value.trim();
 if(address&&!/^[a-f0-9]{64}$/.test(address))return;
 const selected=address||null;
 if(selected!==walletFilter){
  walletFilter=selected;
  deviceHistoryCache.clear();
  clearWorkers(walletFilter?"Memuat perangkat…":"Masukkan nomor wallet.");
  clearHistory("wallet",walletFilter?"Memuat data wallet…":"Masukkan alamat wallet publik.");
 }
 try{
  for(let i=localStorage.length-1;i>=0;i--){const key=localStorage.key(i);if(key?.startsWith("maxsave-monitor-history-v2:")&&!key.startsWith("maxsave-monitor-history-v2:global:")&&(!walletFilter||!key.startsWith("maxsave-monitor-history-v2:"+walletFilter+":")))localStorage.removeItem(key);}
  if(walletFilter)localStorage.setItem(walletKey,walletFilter);else localStorage.removeItem(walletKey);
 }catch{}
 void refresh(true);
});
$("refresh").addEventListener("click",()=>void refresh(true));
$("load-more").addEventListener("click",()=>void loadMore());
void refresh(true);
