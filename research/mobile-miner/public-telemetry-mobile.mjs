// Replaced only in explicit self-hosted builds, before asset integrity stamping.
export const TELEMETRY_ROUTES = ["/telemetry/v1"];
export const MONITOR_ROUTES = ["/backup/api/v2/"];
export async function readReplica(routes,path,options,request=globalThis.fetch){
 // Never fan a wallet or device lookup out to multiple operators.
 const params=new URL(path,"https://monitor.invalid/").searchParams;
 if(params.has("wallet")||params.has("identity"))routes=routes.slice(0,1);
 let failure;
 for(const route of routes){
  if(options.signal?.aborted)break;
  try{
   const response=await request(route+path,{...options,referrerPolicy:"no-referrer",credentials:"omit",redirect:"error"});
   if(response.ok||response.status===304||response.status===404&&routes.length===1)return response;
   failure=Error("HTTP "+response.status);
   await response.body?.cancel();
  }catch(error){failure=error;}
 }
 throw failure??Error("Layanan tidak dikonfigurasi");
}
// Signed public telemetry. Schema 2 includes only the public mining address, never wallet secrets.
const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const encoder=new TextEncoder();
const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join("");
const canonical=r=>encoder.encode("MAXSAVE/public-telemetry/v1\0"+JSON.stringify(r,Object.keys(r).sort()));
export async function createIdentity(crypto=globalThis.crypto){
  if(!crypto?.subtle) throw new Error("Secure Web Crypto unavailable");
  // Private key non-extractable. public-device-local persists it in IndexedDB.
  return crypto.subtle.generateKey("Ed25519",false,["sign","verify"]);
}
const DEVICES=new Set(["iMac","MacBook","macOS","Windows","Linux","Android","iPhone","iPad","iOS","Other","Desktop"]);
export async function signReport(identity,rate,stamp=Math.floor(Date.now()/1000),crypto=globalThis.crypto,device="Other",wallet=null){
  if(!Number.isSafeInteger(rate)||rate<0||rate>1e15||!Number.isSafeInteger(stamp)||stamp<0||!DEVICES.has(device))throw new Error("Invalid report");
  const report={schema:1,genesis:GENESIS,identity:hex(await crypto.subtle.exportKey("raw",identity.publicKey)),timestamp:stamp,rate_milli_hs:rate,device,source:"miner-reported",ledger_authority:false};
  if(wallet!==null){
    if(typeof wallet!=="string"||!/^[a-f0-9]{64}$/.test(wallet))throw Error("Invalid public mining address");
    report.schema=2;report.wallet=wallet;
  }
  const signature=hex(await crypto.subtle.sign("Ed25519",identity.privateKey,canonical(report)));
  return {report,signature};
}
export async function verifyReport(envelope,now,crypto=globalThis.crypto){
  try{
    if(!envelope||Object.keys(envelope).sort().join(",")!=="report,signature")return false;
    const r=envelope.report;
    if(!r||![1,2].includes(r.schema)||Object.keys(r).sort().join(",")!==("device,genesis,identity,ledger_authority,rate_milli_hs,schema,source,timestamp"+(r.schema===2?",wallet":"")))return false;
    if(r.schema===2&&(typeof r.wallet!=="string"||!/^[a-f0-9]{64}$/.test(r.wallet)))return false;
    if(!Number.isSafeInteger(now)||r.timestamp<0||r.genesis!==GENESIS||typeof r.identity!=="string"||!/^[a-f0-9]{64}$/.test(r.identity)||typeof envelope.signature!=="string"||!/^[a-f0-9]{128}$/.test(envelope.signature)||!Number.isSafeInteger(r.timestamp)||Math.abs(now-r.timestamp)>300||!Number.isSafeInteger(r.rate_milli_hs)||r.rate_milli_hs<0||r.rate_milli_hs>1e15||!DEVICES.has(r.device)||r.source!=="miner-reported"||r.ledger_authority!==false)return false;
    const bytes=s=>Uint8Array.from(s.match(/../g),v=>parseInt(v,16));
    let key;
    try{
      key=await crypto.subtle.importKey("raw",bytes(r.identity),"Ed25519",false,["verify"]);
    }catch(error){
      if(error?.name!=="NotSupportedError"&&!(error instanceof TypeError))throw error;
      const {onlineWalletPolicy}=await import("./online-wallet-policy.mjs");
      return await onlineWalletPolicy.verifyLegacy(bytes(r.identity),bytes(envelope.signature),canonical(r));
    }
    return await crypto.subtle.verify("Ed25519",key,bytes(envelope.signature),canonical(r));
  }catch{return false;}
}

export function detectDeviceLabel(nav=globalThis.navigator){
  const value=String(nav?.userAgentData?.platform||nav?.platform||nav?.userAgent||"").toLowerCase();
  if(/iphone/.test(value))return "iPhone";
  if(/ipad/.test(value))return "iPad";
  if(/android/.test(value))return "Android";
  if(/mac/.test(value))return "macOS";
  if(/win/.test(value))return "Windows";
  if(/linux/.test(value))return "Linux";
  return "Other";
}
const nonceBytes=value=>{
  const out=new Uint8Array(8);let n=BigInt(value);
  for(let i=7;i>=0;i--){out[i]=Number(n&255n);n>>=8n;}
  return out;
};
const fromHex=value=>Uint8Array.from(value.match(/../g),part=>parseInt(part,16));
export async function publishReport(identity,rate,device=detectDeviceLabel(),{
  crypto=globalThis.crypto,fetchImpl=globalThis.fetch,clock=()=>Date.now(),maxAttempts=8192,wallet=null,
  relays=TELEMETRY_ROUTES,isCurrent=()=>true
}={}){
  if(typeof fetchImpl!=="function"||!Number.isSafeInteger(maxAttempts)||maxAttempts<1||maxAttempts>65536||!Array.isArray(relays)||!relays.length||relays.length>4)throw new Error("Telemetry transport unavailable");
  const deadline=Date.now()+15000;
  {
    const envelope=await signReport(identity,rate,Math.floor(clock()/1000),crypto,device,wallet);
    const raw=JSON.stringify(envelope);let accepted=0;
    for(const [index,base] of relays.entries()){
      const remaining=deadline-Date.now();
      if(remaining<=0||!isCurrent())break;
      // Reserve time for every remaining opt-in relay, including body reads.
      const controller=new AbortController();
      const timer=setTimeout(()=>controller.abort(),Math.ceil(remaining/(relays.length-index)));
      try{
        const challengeResponse=await fetchImpl(base+"/challenge",{method:"POST",body:raw,
          headers:{"Content-Type":"application/json"},cache:"no-store",credentials:"omit",referrerPolicy:"no-referrer",redirect:"error",signal:controller.signal});
        if(!challengeResponse.ok)continue;
        const challenge=await challengeResponse.json();
        if(!challenge||challenge.bits!==10||!Number.isSafeInteger(challenge.epoch)||typeof challenge.tag!=="string"||!/^[a-f0-9]{64}$/.test(challenge.tag))continue;
        const prefix=fromHex(challenge.tag),target=1n<<BigInt(256-challenge.bits);
        let nonce=null;
        for(let i=0;i<maxAttempts;i++){
          if(controller.signal.aborted||!isCurrent())break;
          const input=new Uint8Array(40);input.set(prefix);input.set(nonceBytes(i),32);
          const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",input));
          if(BigInt("0x"+hex(digest))<target){nonce=i;break;}
        }
        if(nonce===null||controller.signal.aborted||!isCurrent())continue;
        const response=await fetchImpl(base+"/submit",{method:"POST",
          headers:{"Content-Type":"application/json"},body:JSON.stringify({raw,challenge,nonce}),
          cache:"no-store",credentials:"omit",referrerPolicy:"no-referrer",redirect:"error",signal:controller.signal});
        if(!response.ok)continue;
        const result=await response.json();
        if(result?.accepted===true)accepted++;
      }catch{
        // Each relay is independent; a failure must not block the next destination.
      }finally{clearTimeout(timer);}
    }
    return accepted>0;
  }
}

// One in-flight delivery, hourly success cadence, and capped retry frequency.
// The wall clock allows time spent asleep to count toward the interval.
export class TelemetryCadence{
 constructor({clock=()=>Date.now(),monotonic=()=>performance.now()}={}){
  this.clock=clock;this.monotonic=monotonic;this.busy=false;this.failures=0;
  this.dueWall=this.dueMono=-Infinity;
 }
 begin(){
  if(this.busy||(this.clock()<this.dueWall&&this.monotonic()<this.dueMono))return false;
  this.busy=true;return true;
 }
 finish(accepted){
  if(!this.busy)return;
  this.failures=accepted?0:Math.min(3,this.failures+1);
  const delay=accepted?3600000:[60000,300000,900000][this.failures-1];
  this.dueWall=this.clock()+delay;this.dueMono=this.monotonic()+delay;this.busy=false;
 }
}

// Independent telemetry measurement: do not change mining/session statistics.
// Discard a hash batch crossing an observed suspension, and require fresh work.
export class TelemetryWindow{
 constructor({clock=()=>Date.now(),monotonic=()=>performance.now()}={}){
  this.clock=clock;this.monotonic=monotonic;
  this.lastWall=clock();this.lastMono=monotonic();this.reset();
 }
 reset(){
  this.generation=(this.generation??0)+1;
  this.hashes=0;this.ms=0;this.lastHash=-Infinity;
  this.resetWall=this.clock();this.resetMono=this.monotonic();
 }
 observe(){
  const wall=this.clock(),mono=this.monotonic();
  if(Math.max(wall-this.lastWall,mono-this.lastMono)>15000||
     Math.abs((wall-this.lastWall)-(mono-this.lastMono))>5000||
     (this.hashes>0&&wall-this.lastHash>60000))this.reset();
  this.lastWall=wall;this.lastMono=mono;
 }
 record(count,ms,startWall,startMono){
  this.observe();
  if(!Number.isSafeInteger(count)||count<=0||!Number.isFinite(ms)||ms<=0||
     startWall<this.resetWall||startMono<this.resetMono||
     Math.abs((this.clock()-startWall)-(this.monotonic()-startMono))>5000)return;
  this.hashes+=count;this.ms+=ms;this.lastHash=this.clock();
 }
 rate(){
  this.observe();
  if(this.ms<60000||this.hashes<=0||this.clock()-this.lastHash>15000)return null;
  const value=Math.round(this.hashes*1000000/this.ms);
  return Number.isSafeInteger(value)&&value>=0&&value<=1e15?value:null;
 }
}

export class MobileReporter{
  // Injected adapter shares the production success/retry cadence.
  constructor(identity,deliver,{crypto=globalThis.crypto,clock=()=>Date.now(),monotonic=()=>performance.now()}={}){
    this.identity=identity;this.deliver=deliver;this.crypto=crypto;this.clock=clock;this.cadence=new TelemetryCadence({clock,monotonic});this.closed=false;this.controller=null;
  }
  async offer(rate){
    if(this.closed||!Number.isSafeInteger(rate)||rate<0||rate>1e15||!this.cadence.begin())return false;
    const controller=new AbortController();this.controller=controller;
    const timeout=setTimeout(()=>controller.abort(),10000);
    let accepted=false;
    try{
      const envelope=await signReport(this.identity,rate,Math.floor(this.clock()/1000),this.crypto);
      if(this.closed||controller.signal.aborted)return false;
      accepted=await this.deliver(envelope,controller.signal)===true;
      return accepted=!this.closed&&!controller.signal.aborted&&accepted;
    }catch{return false;}
    finally{clearTimeout(timeout);this.controller=null;this.cadence.finish(accepted);}
  }
  close(){this.closed=true;this.controller?.abort();}
}

// Select one signed observation per device, independent of page ordering.
// Discard contradictory observations at the newest signed timestamp.
export async function currentReports(reports,wallet,now,online,crypto=globalThis.crypto,localFilter=false){
 const latest=new Map();
 for(const envelope of reports){
  const r=envelope?.report;
  if(!r||(!localFilter&&r.wallet!==wallet)||!Number.isSafeInteger(r.timestamp)||
     r.timestamp>now+300||now-r.timestamp>online||!await verifyReport(envelope,r.timestamp,crypto))continue;
  const prior=latest.get(r.identity);
  if(!prior||r.timestamp>prior.report.timestamp)latest.set(r.identity,{report:r,envelope});
  else if(r.timestamp===prior.report.timestamp&&
          (r.wallet!==prior.report.wallet||r.rate_milli_hs!==prior.report.rate_milli_hs||r.device!==prior.report.device))prior.conflict=true;
 }
 return [...latest.values()].filter(item=>!item.conflict&&item.report.wallet===wallet).map(item=>item.envelope);
}

export async function localWalletReports(routes,signal,wallet,now,online,request=globalThis.fetch){
 const observations=await Promise.allSettled(routes.slice(0,4).map(route=>
  publicSnapshot([route],signal,async(base,attempt)=>{
   const response=await readReplica([base],"/snapshot?limit=20",{signal:attempt,cache:"no-store"},request);
   if(!response.ok||!response.body)throw Error("Public snapshot unavailable");
   const reader=response.body.getReader(),decoder=new TextDecoder();
   let size=0,raw="";
   try{
    for(;;){
     const {done,value}=await reader.read();
     if(done)break;
     size+=value.byteLength;
     if(size>262144){void reader.cancel().catch(()=>{});throw Error("Oversized snapshot");}
     raw+=decoder.decode(value,{stream:true});
    }
   }finally{reader.releaseLock();}
   const page=JSON.parse(raw+decoder.decode());
   if(page?.schema!==1||page.genesis!==GENESIS||page.source!=="miner-reported"||
      page.ledger_authority!==false||page.retention_seconds!==259200||"wallet" in page||
      !Number.isSafeInteger(page.observed_at)||page.observed_at>now+300||
      (now-page.observed_at>300&&Math.floor(now/3600)!==Math.floor(page.observed_at/3600))||
      !Array.isArray(page.reports)||page.reports.length>20)
    throw Error("Invalid public snapshot");
   return page.reports;
  })));
 const available=observations.filter(item=>item.status==="fulfilled");
 if(!available.length)throw Error("Public snapshots unavailable");
 const reports=available.flatMap(item=>item.value);
 return {reports:await currentReports(reports,wallet,now,online,globalThis.crypto,true),
  available:available.length,configured:observations.length};
}

// Validate a complete public snapshot before accepting the route. Each attempt
// includes reading the response body, with time reserved for later gateways.
export async function publicSnapshot(routes,signal,load){
 let failure;
 for(const route of routes){
  if(signal.aborted)throw signal.reason;
  const controller=new AbortController();
  const cancel=()=>controller.abort();
  signal.addEventListener("abort",cancel,{once:true});
  const timer=setTimeout(cancel,Math.floor(14500/routes.length));
  try{
   const result=await load(route,controller.signal);
   if(!controller.signal.aborted)return result;
  }catch(error){failure=error;}
  finally{clearTimeout(timer);signal.removeEventListener("abort",cancel);}
 }
 throw failure??Error("Public snapshot unavailable");
}

// Local operator import only. Do not forward a wallet query across relays.
export async function combineSnapshots(pages,now=Math.floor(Date.now()/1000),crypto=globalThis.crypto){
 if(!Number.isSafeInteger(now)||now<0||!Array.isArray(pages)||pages.length<1||pages.length>4)
  throw Error("Expected one to four local snapshots");
 let wallet,partial=false;
 const reports=[];
 for(const raw of pages){
  if(typeof raw!=="string"||raw.length>262144||encoder.encode(raw).length>262144)
   throw Error("Invalid snapshot size");
  const page=JSON.parse(raw);
  if(page?.schema!==1||page.genesis!==GENESIS||page.source!=="miner-reported"||
     page.ledger_authority!==false||page.retention_seconds!==259200||
     typeof page.wallet!=="string"||!/^[a-f0-9]{64}$/.test(page.wallet)||
     (wallet&&page.wallet!==wallet)||!Array.isArray(page.reports)||page.reports.length>20||
     !(page.next_cursor===null||typeof page.next_cursor==="string"&&/^[a-f0-9]{64}$/.test(page.next_cursor)))
   throw Error("Invalid or mismatched wallet snapshot");
  wallet=page.wallet;
  partial ||= page.next_cursor!==null;
  reports.push(...page.reports);
 }
 const valid=await currentReports(reports,wallet,now,76*60,crypto);
 return {source:"miner-reported",ledger_authority:false,pages:pages.length,
  more_pages_advertised:partial,valid_identities:valid.length,
  rate_milli_hs:valid.reduce((sum,item)=>sum+BigInt(item.report.rate_milli_hs),0n).toString()};
}
