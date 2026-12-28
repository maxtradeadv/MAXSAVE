import {currentReports,localWalletReports,publicSnapshot,verifyReport,readReplica,TELEMETRY_ROUTES,MONITOR_ROUTES} from "../public-telemetry-mobile.mjs";

const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const HOURS=72,RETENTION=HOURS*3600,ONLINE=76*60,PAGE_SIZE=20;
const $=id=>document.getElementById(id);
const number=new Intl.NumberFormat("id-ID");
const dateTime=new Intl.DateTimeFormat("id-ID",{dateStyle:"medium",timeStyle:"short",timeZone:"Asia/Jakarta"});
let statsEtag=null,statsData=null,statsAt=0,reportCursor=null,loading=false;
const seen=new Set();
let walletFilter=null;
const localWalletMode=location.hash==="#wallet-local";
let snapshotCoverage="";

// Native Canvas only; no animation, external dependencies, or proof replay.
function drawLines(canvas,series,labels=["Awal","Sekarang"]){
 const width=Math.max(240,Math.min(860,canvas.clientWidth||320)),height=220;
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
function showPow(v,cached){
 $("pow-period").textContent={"24h":"24 jam","30d":"30 hari",all:"ALL"}[period];
 // Older nodes expose one bounded sample, independent of chart selection.
 const fallback=v?.source==="node-reported"&&v.pow_samples===undefined;
 if(fallback)$("pow-period").textContent="sampel node";
 const sample=fallback?{blocks:v.sample_blocks,seconds:v.sample_seconds,hashrate_hs:v.hashrate_hs}:v?.pow_samples?.[period];
 const valid=Number.isSafeInteger(sample?.blocks)&&sample.blocks>=0&&sample.blocks<=v.height&&
  Number.isSafeInteger(sample.seconds)&&sample.seconds>=0;
 const rate=valid&&sample.blocks>=2&&sample.seconds>0?sample.hashrate_hs:null;
 $("global-hashrate").textContent=Number.isFinite(rate)&&rate>=0?
  rate.toLocaleString("id-ID",{minimumFractionDigits:2,maximumFractionDigits:2})+" H/s":"—";
 if(!v||v.source==="legacy-node-status")return;
 $("network-source").textContent=(cached?"Cache lokal · ":"")+(valid?
  "Snapshot node · "+number.format(sample.blocks)+" blok · "+number.format(Math.round(sample.seconds/60))+" menit.":"Data PoW per periode belum tersedia di node.")+(fallback?" Node ini belum menyediakan PoW per periode.":"")+" Bukan verifikasi independen oleh browser.";
}
let cachedStats=false;
function showStats(v,cached=false){
 cachedStats=cached;
 showPow(v,cached);
 $("global-blocks").textContent=number.format(v.height+1);
 $("global-reward").textContent=formatAtoms(v.issued_atoms);
 if(v.source==="legacy-node-status"){
  $("global-hashrate").textContent="—";
  $("network-tip").textContent="Tinggi "+number.format(v.height)+" · tip "+v.tip.slice(0,12)+"…";
  $("network-source").textContent=(cached?"Cache lokal · ":"")+"Node versi lama: waktu dan work blok tidak tersedia. Bukan verifikasi independen oleh browser.";
  return;
 }
 $("network-tip").textContent="Tinggi "+number.format(v.height)+" · tip "+v.tip.slice(0,12)+"… · "+dateTime.format(v.timestamp*1000)+" WIB";
}
async function readStats(route,signal){
 const headers=MONITOR_ROUTES.length===1&&statsEtag?{"If-None-Match":statsEtag}:{};
 const response=await readReplica([route],"monitor-stats",{headers,cache:"no-store",credentials:"omit",redirect:"error",signal});
 if(response.status===404){
  const legacy=await readReplica([route],"status",{cache:"no-store",credentials:"omit",redirect:"error",signal});
  if(!legacy.ok)throw Error("Legacy node status HTTP "+legacy.status);
  const raw=await legacy.text();if(raw.length>8192)throw Error("Legacy node status too large");
  return {value:legacyStats(JSON.parse(raw)),etag:null};
 }else if(response.status===304){
  if(!headers["If-None-Match"]||!statsData||!statsEtag||response.headers.get("ETag")!==statsEtag)throw Error("Conditional snapshot mismatch");
  return {value:statsData,etag:statsEtag};
 }else{
  if(!response.ok)throw Error("Node statistics HTTP "+response.status);
  const raw=await response.text();if(raw.length>8192)throw Error("Node statistics too large");
  const value=JSON.parse(raw);if(!validStats(value))throw Error("Invalid node statistics");
  return {value,etag:response.headers.get("ETag")};
 }
}
async function refreshStats(signal){
 const {value,etag}=await publicSnapshot(MONITOR_ROUTES,signal,readStats);
 statsData=value;statsEtag=etag;
 statsAt=Date.now();showStats(statsData,false);
 try{localStorage.setItem("maxsave-public-monitor-stats-v1",JSON.stringify({data:statsData,etag:statsEtag,at:statsAt}));}catch{}
}
function restoreStats(){
 try{
  const raw=localStorage.getItem("maxsave-public-monitor-stats-v1");
  if(!raw||raw.length>8192)return;
  const saved=JSON.parse(raw);
  if((validStats(saved.data)||validLegacy(saved.data))&&Number.isSafeInteger(saved.at)&&saved.at<=Date.now()&&Date.now()-saved.at<=RETENTION*1000){
   statsData=saved.data;statsEtag=typeof saved.etag==="string"?saved.etag:null;statsAt=saved.at;showStats(statsData,true);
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
  const response=await readReplica(TELEMETRY_ROUTES,"/snapshot?"+params.toString(),{cache:"no-store",credentials:"omit",redirect:"error",signal});
  if(!response.ok)throw Error("Public telemetry HTTP "+response.status);
  const raw=await response.text();if(raw.length>262144)throw Error("Public telemetry page too large");
  const data=JSON.parse(raw);
  if(data?.schema!==1||data.genesis!==GENESIS||data.source!=="miner-reported"||data.ledger_authority!==false||
   data.retention_seconds!==RETENTION||(wallet&&data.wallet!==wallet)||!Number.isSafeInteger(data.observed_identities)||data.observed_identities<0||
   !Number.isSafeInteger(data.active_identities)||data.active_identities<0||data.active_identities>data.observed_identities||
   typeof data.rate_milli_hs!=="string"||!/^\d{1,40}$/.test(data.rate_milli_hs)||
   !Array.isArray(data.reports)||data.reports.length>PAGE_SIZE||
   (data.next_cursor!==null&&(typeof data.next_cursor!=="string"||!/^[a-f0-9]{64}$/.test(data.next_cursor))))throw Error("Invalid public telemetry page");
  const valid=await currentReports(data.reports,wallet,now,ONLINE);
  if(data.next_cursor!==null&&data.next_cursor<=(cursor||""))throw Error("Invalid cursor");
  return {data,valid:valid.filter(({report:r})=>{
   if(seen.has(r.identity))return false;
   seen.add(r.identity);
   return true;
  })};
}
function workerRow(envelope,scoped){
 const r=envelope.report;
 const li=document.createElement("li");li.className="worker-row";
 li.dataset.expires=String((r.timestamp+ONLINE+1)*1000);
 li.dataset.rate=String(r.rate_milli_hs);
 const details=document.createElement("details"),top=document.createElement("summary");top.className="worker-top";
 const name=document.createElement("strong");name.textContent=r.device;
 const state=document.createElement("span");state.className="worker-state";state.textContent="Aktif";
 const rate=document.createElement("span");rate.className="worker-rate";rate.textContent=formatRateMilli(String(r.rate_milli_hs));
 const history=document.createElement("span");history.className="worker-history";
 history.textContent=localWalletMode?"Snapshot":"Memuat…";
 top.append(name,state,rate,history);
 const info=document.createElement("p");info.className="worker-info";
 info.textContent=r.identity.slice(0,12)+"… · "+dateTime.format(r.timestamp*1000)+" WIB";
 details.append(top,info);li.append(details);
 if(!localWalletMode)enqueueHistory(envelope,history,scoped);
 return li;
}

// One static path. Bound each tangent by both adjacent slopes so peaks stay
// within the samples and missing hours never dip below the zero baseline.
function sparkline(points){
 const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
 svg.setAttribute("class","history-line");
 svg.setAttribute("viewBox","0 0 710 64");
 svg.setAttribute("preserveAspectRatio","none");
 svg.setAttribute("role","img");
 svg.setAttribute("aria-label","Hashrate 72 jam · jam tanpa laporan ditampilkan nol");
 const peak=Math.max(0.001,...points);
 const y=points.map(v=>60-55*v/peak);
 const slopes=y.map((v,i)=>{
  const a=v-y[i-1],b=y[i+1]-v;
  return a*b>0?2*a*b/(a+b):0;
 });
 let d="M0 "+y[0].toFixed(2);
 for(let i=1;i<y.length;i++){
  const x=i*10;
  d+=" C"+(x-7)+" "+(y[i-1]+slopes[i-1]*0.3).toFixed(2)+" "+(x-3)+" "+(y[i]-slopes[i]*0.3).toFixed(2)+" "+x+" "+y[i].toFixed(2);
 }
 const line=document.createElementNS(svg.namespaceURI,"path");
 line.setAttribute("d",d);line.setAttribute("vector-effect","non-scaling-stroke");
 svg.append(line);
 return svg;
}
// One shared hour window per wallet refresh, even across pagination.
let endHour,totalCount;
const totals=new Float64Array(HOURS);
function addHistory(points){
 for(let i=0;i<HOURS;i++)totals[i]+=points[i];
 totalCount++;
 renderTotal();
}
function renderTotal(){
 if(!totalCount)return;
 const peak=Math.max(0.001,...totals);
 const average=(totals[69]+totals[70]+totals[71])/3;
 const rate=v=>formatRateMilli(String(Math.round(v*1000)));
 const partial=reportCursor||totalCount<$("worker-list").childElementCount;
 $("rate-label").textContent=partial?"Total parsial":"Total per jam";
 $("rate-average").textContent="Rata-rata 3 jam · "+rate(average);
 $("rate-high").textContent=rate(peak);
 $("rate-mid").textContent=rate(peak/2);
 const svg=sparkline(Array.from(totals));
 const guide=document.createElementNS(svg.namespaceURI,"path");
 guide.setAttribute("d","M0 "+(60-55*average/peak).toFixed(2)+" h710");
 guide.setAttribute("class","rate-guide");
 guide.setAttribute("vector-effect","non-scaling-stroke");
 svg.append(guide);
 $("rate-plot").replaceChildren(svg);
 $("rate-total").hidden=false;
}
// Limit automatic history requests to two devices at a time.
const historyQueue=[];
let historyActive=0;
function enqueueHistory(latest,container,scoped){
 historyQueue.push({latest,container,scoped});pumpHistory();
}
function pumpHistory(){
 while(historyActive<2&&historyQueue.length){
  const job=historyQueue.shift();historyActive++;
  Promise.resolve().then(()=>job.container.isConnected?loadHistory(job.latest,job.container,job.scoped):null)
   .catch(()=>{job.container.textContent="Riwayat perangkat belum tersedia.";})
   .finally(()=>{historyActive--;pumpHistory();});
 }
}
async function loadHistory(latest,container,scoped){
 const {identity,wallet,timestamp}=latest.report;
 const signal=AbortSignal.timeout(15000);
 const now=Math.floor(Date.now()/1000);
  const response=await readReplica(TELEMETRY_ROUTES,"/history?identity="+encodeURIComponent(identity)+(scoped?"&wallet="+encodeURIComponent(wallet):""),{cache:"no-store",credentials:"omit",redirect:"error",signal});
  if(!response.ok)throw Error("History unavailable");
  const raw=await response.text();if(raw.length>262144)throw Error("History too large");
  const data=JSON.parse(raw);
  if(data?.schema!==1||data.genesis!==GENESIS||data.identity!==identity||data.retention_seconds!==RETENTION||
   !Array.isArray(data.samples)||data.samples.length>72)throw Error("Invalid history");
 const samplesFrom=data.samples;
 const byHour=new Map(),conflicts=new Set();
 for(const item of samplesFrom){
  const stamp=item?.timestamp,envelope=item?.envelope;
  if(!Number.isSafeInteger(stamp)||!envelope?.report||envelope.report.identity!==identity||
   (wallet&&envelope.report.wallet!==wallet)||envelope.report.timestamp!==stamp||now-stamp>RETENTION||stamp>now+300||!await verifyReport(envelope,stamp))continue;
  const hour=Math.floor(stamp/3600),old=byHour.get(hour);
  if(!old)byHour.set(hour,envelope);
  else if(old.signature!==envelope.signature)conflicts.add(hour);
 }
 // The verified device report can arrive before the hourly archive.
 const latestHour=Math.floor(timestamp/3600);
 if(!byHour.has(latestHour))byHour.set(latestHour,latest);
 for(const hour of conflicts)byHour.delete(hour);
 if(!container.isConnected)return;
 const points=Array.from({length:HOURS},(_,i)=>(byHour.get(endHour-HOURS+1+i)?.report.rate_milli_hs??0)/1000);
 container.replaceChildren(sparkline(points));
 container.closest("li").historyPoints=points;
 addHistory(points);
}
function clearWorkers(message){
 clearTimeout(expiryTimer);
 endHour=Math.floor(Date.now()/3600000);
 totals.fill(0);totalCount=0;
 $("rate-total").hidden=true;$("rate-plot").replaceChildren();
 historyQueue.length=0;seen.clear();reportCursor=null;snapshotCoverage="";$("worker-list").replaceChildren();
 $("load-more").hidden=true;
 for(const id of ["worker-active","worker-hashrate"])$(id).textContent="—";
 $("worker-status").hidden=false;
 $("worker-status").textContent=message;
}
async function loadFirstPage(signal){
 clearWorkers(walletFilter?"Memuat perangkat…":"Masukkan nomor wallet.");
 if(!walletFilter)return;
 if(localWalletMode){
  const result=await localWalletReports(TELEMETRY_ROUTES,signal,walletFilter,Math.floor(Date.now()/1000),ONLINE);
  snapshotCoverage=" · sampel "+result.available+"/"+result.configured+" relay";
  appendPage({next_cursor:null},result.reports);
  return;
 }
 const {data,valid}=await readReports(null,signal);
 appendPage(data,valid);
}
function appendPage(data,valid){
 for(const envelope of valid)$("worker-list").append(workerRow(envelope,data.wallet_history===true));
 reportCursor=data.next_cursor;
 $("load-more").hidden=!reportCursor;
 const rows=[...$("worker-list").children];
 const partial=localWalletMode?snapshotCoverage:reportCursor?" (parsial)":"";
 $("worker-active").textContent=number.format(rows.length)+partial;
 $("worker-hashrate").textContent=formatRateMilli(String(rows.reduce((sum,row)=>sum+BigInt(row.dataset.rate),0n)))+partial;
 $("worker-status").hidden=rows.length>0;
 $("worker-status").textContent=rows.length?"":localWalletMode?"Perangkat aktif belum teramati pada sampel relay.":
  reportCursor?"Lihat halaman berikutnya.":"Belum ada perangkat aktif terverifikasi.";
 renderTotal();
 scheduleExpiry();
}
let expiryTimer;
function scheduleExpiry(){
 clearTimeout(expiryTimer);
 const expiry=[...$("worker-list").children].reduce((min,row)=>Math.min(min,Number(row.dataset.expires)),Infinity);
 if(!Number.isFinite(expiry))return;
 expiryTimer=setTimeout(()=>{
  if(loading){expiryTimer=setTimeout(scheduleExpiry,250);return;}
  totals.fill(0);totalCount=0;$("rate-total").hidden=true;
  for(const row of [...$("worker-list").children]){
   if(Number(row.dataset.expires)<=Date.now())row.remove();
   else if(row.historyPoints)addHistory(row.historyPoints);
  }
  appendPage({next_cursor:reportCursor},[]);
 },Math.max(0,expiry-Date.now()));
}
async function loadMore(){
 if(!walletFilter||!reportCursor||loading)return;
 loading=true;$("load-more").disabled=true;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 $("wallet-search").disabled=true;
 try{
  const {data,valid}=await readReports(reportCursor,controller.signal);
  appendPage(data,valid);
 }catch{$("worker-status").hidden=false;$("worker-status").textContent="Gagal memuat perangkat berikutnya.";}
 finally{clearTimeout(timer);loading=false;$("load-more").disabled=false;$("wallet-search").disabled=false;}
}
const PERIODS=new Set(["24h","30d","all"]);
let period="24h";
const CACHE_MS=3600000;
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
async function refreshHistory(wallet,p,signal,force){
 const kind=wallet?"wallet":"network",key=historyKey(wallet,p);
 let saved=historyCache.get(key);
 if(!saved)try{const raw=localStorage.getItem(key);if(raw&&raw.length<=16384){const v=JSON.parse(raw);if(validHistory(v,wallet,p))saved=v;}}catch{}
 const error=$(kind+"-chart-error");
 error.hidden=true;
 if(saved){
  showHistory(saved,true);
  if(!force&&Number.isSafeInteger(saved.cachedAt)&&saved.cachedAt<=Date.now()&&Date.now()-saved.cachedAt<CACHE_MS)return;
 }else clearHistory(kind,"Memuat snapshot historis…");
 try{
  const q=new URLSearchParams({period:p});if(wallet)q.set("wallet",wallet);
  const v=await publicSnapshot(wallet?MONITOR_ROUTES.slice(0,1):MONITOR_ROUTES,signal,async(route,attempt)=>{
   const response=await readReplica([route],"monitor-history?"+q,{cache:"no-store",credentials:"omit",redirect:"error",signal:attempt});
   if(!response.ok)throw Error("History HTTP "+response.status);
   const raw=await response.text();if(raw.length>16384)throw Error("History response too large");
   const value=JSON.parse(raw);if(!validHistory(value,wallet,p))throw Error("Invalid monitoring snapshot");
   return value;
  });
  v.cachedAt=Date.now();historyCache.set(key,v);if(historyCache.size>14)historyCache.delete(historyCache.keys().next().value);
  showHistory(v);
  // Persist global and only the currently selected wallet; remove stale wallet keys.
  try{localStorage.setItem(key,JSON.stringify(v));}catch{}
 }catch{
  error.hidden=false;error.textContent=saved?"Grafik dari cache.":"Grafik belum tersedia.";
  if(saved){showHistory(saved,true);$(kind+"-chart-status").textContent+=" · Pembaruan belum tersedia.";}
  else clearHistory(kind,"Data historis node belum tersedia.");
 }
}
async function refreshCharts(signal,force){
 const address=walletFilter,p=period;
 if(localWalletMode&&address){
  $("wallet-chart-error").hidden=true;
  clearHistory("wallet","Mode lokal menampilkan perangkat dari snapshot publik. Riwayat wallet tidak diminta.");
 }
 if(!address){$("wallet-chart-error").hidden=true;clearHistory("wallet","Masukkan alamat wallet publik.");}
 await Promise.all([refreshHistory(null,p,signal,force),address&&!localWalletMode?refreshHistory(address,p,signal,force):Promise.resolve()]);
}
async function refresh(force=false){
 $("wallet-results").hidden=!walletFilter;
 $("worker-panel").hidden=!walletFilter;
 if(loading)return;
 loading=true;$("wallet-search").disabled=true;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{
  const cached=!force&&statsData&&Date.now()-statsAt<CACHE_MS;
  const results=await Promise.allSettled([cached?Promise.resolve():refreshStats(controller.signal),loadFirstPage(controller.signal),refreshCharts(controller.signal,force)]);
  if(results[0].status==="rejected"){
   if(statsData)showStats(statsData,true);
   $("network-status").textContent="Statistik blockchain belum diperbarui; "+(statsData?"menampilkan cache terakhir.":"data node belum tersedia.");
  }else $("network-status").textContent=(cached?"Cache lokal · ":"Snapshot node diperbarui · ")+dateTime.format(statsAt)+" WIB.";
  if(results[1].status==="rejected"){$("worker-status").hidden=false;$("worker-status").textContent="Data perangkat belum tersedia.";}

 }finally{
  clearTimeout(timer);loading=false;$("wallet-search").disabled=false;
 }
}
for(const button of document.querySelectorAll("button[aria-controls]")){
 button.addEventListener("click",()=>{
  const help=$(button.getAttribute("aria-controls"));
  help.hidden=!help.hidden;
  button.setAttribute("aria-expanded",String(!help.hidden));
 });
}
restoreStats();
let incoming=null;
try{
 incoming=sessionStorage.getItem("maxsave-monitor-open");
 sessionStorage.removeItem("maxsave-monitor-open");
}catch{}
function saveWallet(){
 if(localWalletMode)return;
 try{
  for(let i=localStorage.length-1;i>=0;i--){const key=localStorage.key(i);if(key?.startsWith("maxsave-monitor-history-v2:")&&!key.startsWith("maxsave-monitor-history-v2:global:")&&(!walletFilter||!key.startsWith("maxsave-monitor-history-v2:"+walletFilter+":")))localStorage.removeItem(key);}
  if(walletFilter)localStorage.setItem(walletKey,walletFilter);else localStorage.removeItem(walletKey);
 }catch{}
}
try{
 const saved=incoming||(!localWalletMode&&localStorage.getItem(walletKey));
 if(saved&&/^[a-f0-9]{64}$/.test(saved)){$("mining-wallet").value=saved;walletFilter=saved;}
 if(incoming)saveWallet();
}catch{}
for(const button of document.querySelectorAll("[data-period]")){
 button.addEventListener("click",async()=>{
  if(loading||!PERIODS.has(button.dataset.period))return;
  period=button.dataset.period;
  showPow(statsData,cachedStats);
  for(const b of document.querySelectorAll("[data-period]"))b.setAttribute("aria-pressed",String(b===button));
  loading=true;$("wallet-search").disabled=true;
  try{await refreshCharts(AbortSignal.timeout(15000));}
  finally{loading=false;$("wallet-search").disabled=false;}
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
  historyCache.clear();
 }
 saveWallet();
 void refresh(true);
});
$("load-more").addEventListener("click",()=>void loadMore());
void refresh(Boolean(incoming));
