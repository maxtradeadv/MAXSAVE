import {decode,hex,sha} from "./header-chain.mjs";
// Operators may add independently operated, CORS-enabled HTTPS API bases.
// The relative endpoint preserves the existing preview deployment.
const GATEWAY_OPERATORS = [];
export const GATEWAY_BASES = ["/api/v2/"];

export function relayLabel(base, bases=GATEWAY_BASES) {
 if(base==="/api/v2/")return "Coin";
 if(base==="/backup/api/v2/")return "Cadangan";
 const index=bases.indexOf(base);
 return index<0?"Komunitas":"Komunitas "+(index+1);
}

export function gatewayBases(values) {
 if (!Array.isArray(values) || values.length < 1 || values.length > 4) {
  throw new Error("Configure one to four mobile gateways");
 }
 return [...new Set(values.map(value => {
  if (value === "/api/v2/" || value === "/backup/api/v2/") return value;
  const url = new URL(value);
  if (url.protocol !== "https:" || url.username || url.password || url.search ||
      url.hash || url.pathname !== "/api/v2/") {
   throw new Error("Invalid mobile gateway");
  }
  return url.href;
 }))];
}

export function validGateway(status, genesis) {
 return status?.genesis === genesis && status.emission_version === 4 &&
  status.database_ok === true && status.token_required !== true;
}

export async function readGatewayJSON(response, limit = 800000, budget) {
 if (!response.body) throw new TypeError("Empty gateway response");
 const reader = response.body.getReader(), decoder = new TextDecoder();
 let total = 0, text = "";
 try {
  for (;;) {
   const {done, value} = await reader.read();
   if (done) return JSON.parse(text + decoder.decode());
   try{budget?.charge(value.byteLength);}catch(error){void reader.cancel().catch(()=>{});throw error;}
   total += value.byteLength;
   if (total > limit) {
    void reader.cancel().catch(()=>{});
    throw new TypeError("Gateway response too large");
   }
   text += decoder.decode(value, {stream:true});
  }
 } finally {
  reader.releaseLock();
 }
}

export async function requestGateway(base, path, {body, signal, genesis, verified, markVerified, announceBackup, budget}) {
 const request=(route,data)=>fetch(base+route,{
  method:data?"POST":"GET",headers:data?{"Content-Type":"application/json"}:{},
  body:data?JSON.stringify(data):undefined,signal,cache:"no-store",
  credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",
 });
 async function read(route, data) {
  budget?.check();
  if(data)budget?.charge(new TextEncoder().encode(JSON.stringify(data)).length);
  const response = await request(route, data);
  if (base === "/api/v2/" && response.headers.get("X-MAXSAVE-Backup-Route") === "/backup/api/v2/") {
   announceBackup?.();
  }
  if (!response.ok) {
   const retryable = [408,429,500,502,503,504,525].includes(response.status);
   const error = retryable ? new TypeError("HTTP " + response.status) : new Error("Relay HTTP " + response.status);
   error.status = response.status;
   try{await response.body?.cancel();}catch{}
   throw error;
  }
  return readGatewayJSON(response,800000,budget);
 }
 if (!verified || path === "status") {
  const status = await read("status");
  if (!validGateway(status, genesis)) throw new Error("Wrong network");
  markVerified();
  if (path === "status") return status;
 }
 return read(path, body);
}

// A health hint can only select a configured route or the fixed same-origin bridge.
// Never load arbitrary peer URLs from browser storage.
export function createGatewayClient(values, {genesis,cursor,signal,check,sleep,onSwitch,onRetry,onFailover,health,prepareResume,budget,operators=GATEWAY_OPERATORS}) {
 const gateways=gatewayBases(values);
 let index=0, verified=false, catchupUntil=0;
 const base=()=>gateways[index];
 let failedPrimaryAt=0;
 const hintKey=()=>"maxsave-relay-v1:"+genesis();
 // Standalone packages pin their entire directory. Storage carries only
 // timestamps and outcomes, never endpoints, sequence numbers or trust.
 const mesh=gateways.length>1&&gateways.every(u=>u.startsWith("https://"));
 const hosts=mesh?gateways.map(u=>new URL(u).hostname):[];
 // Labels are pinned by the package operator, never learned from storage.
 if(operators.length&&(!mesh||operators.length!==gateways.length||
    operators.some(v=>typeof v!=="string"||!/^[a-z0-9_-]{1,40}$/.test(v))))
  throw Error("Invalid gateway operator directory");
 const groups=operators.length?[...operators]:hosts;
 const recordKey=i=>"maxsave-mesh-v1:"+genesis()+":"+gateways[i];
 function recent(i){
  try{
   const raw=health?.getItem(recordKey(i));
   if(typeof raw!=="string"||raw.length>128)return;
   const value=JSON.parse(raw);
   const age=Date.now()-value?.at;
   if(Number.isSafeInteger(value?.at)&&age>=0&&age<900000&&typeof value.ok==="boolean")return value;
  }catch{}
 }
 function remember(ok){
  if(!health)return;
  const prior=recent(index);
  if(prior?.ok===ok&&Date.now()-prior.at<60000)return;
  try{health.setItem(recordKey(index),JSON.stringify({at:Date.now(),ok}));}catch{}
 }
 function choose(excluded){
  const candidates=gateways.map((_,i)=>i).filter(i=>!excluded.has(i));
  const rank=i=>{
   const entry=recent(i);
   return [entry?.ok===false?1:0,groups[i]===groups[index]?1:0,hosts[i]===hosts[index]?1:0,
    entry?.ok?-entry.at:0,i];
  };
  return candidates.map(i=>({i,score:rank(i)})).sort((a,b)=>{
   for(let k=0;k<a.score.length;k++){
    if(a.score[k]!==b.score[k])return a.score[k]-b.score[k];
   }
   return 0;
  })[0]?.i??index;
 }
 async function resumeRelay(){
  if(mesh){
   if(recent(0)?.ok===false){
    const next=choose(new Set([0]));
    if(recent(next)?.ok!==false)await select(next);
   }
   return;
  }
  if(!health)return;
  let hint;
  try{hint=JSON.parse(health.getItem(hintKey()));}catch{return;}
  const age=Date.now()-hint?.at;
  if(!Number.isSafeInteger(hint?.at)||age<0||age>=900000)return;
  if(base()==="/api/v2/"&&hint.base==="/backup/api/v2/"&&gateways.length===1)gateways.push(hint.base);
  const next=gateways.indexOf(hint.base);
  if(next>0)await select(next);
 }
 function synced(){
  if(mesh){if(verified)remember(true);return;}
  if(!health)return;
  try{
   if(index===0)health.removeItem(hintKey());
   else if(failedPrimaryAt)health.setItem(hintKey(),JSON.stringify({base:base(),at:failedPrimaryAt}));
   failedPrimaryAt=0;
  }catch{}
 }
 function select(next){index=next;alternateBase=null;comparison=0;verified=false;catchupUntil=0;return onSwitch();}
 async function tryBackup(){
  const backup=gateways.indexOf("/backup/api/v2/");
  if(base()!=="/api/v2/"||backup===-1)return false;
  await select(backup);
  return true;
 }

 function checkPage(page,after,limit){
  if(mesh&&(!Array.isArray(page?.blocks)||page.blocks.length>limit||
     page.blocks.some((row,i)=>!Number.isSafeInteger(row?.seq)||row.seq!==after+i+1))){
   // Discard the entire page before any frame advances the journal cursor.
   throw new SyntaxError("Invalid mesh journal page");
  }
  return page;
 }
 async function api(path,body,{retry=true}={}){
  let delay=1000;
  const attempted=new Set();
  for(;;){
   attempted.add(index);
   check();budget?.check();
   const controller=new AbortController(), abort=()=>controller.abort();
   signal.addEventListener("abort",abort,{once:true});
   if(signal.aborted)abort();
   const timeout=retry?15000:base()==="/backup/api/v2/"?10000:4000;
   let timer=setTimeout(abort,timeout),bulk=false;
   try{
    if(!verified&&prepareResume&&path==="blocks"&&!body){
     const status=await requestGateway(base(),"status",{
      signal:controller.signal,genesis:genesis(),verified:false,markVerified:()=>{verified=true;},
      budget,announceBackup:()=>{if(gateways.length===1)gateways.push("/backup/api/v2/");}
     });
     clearTimeout(timer);
     const count=status.journal_sequence??status.cached_blocks;
     catchupUntil=status.block_page_limit===60&&Number.isSafeInteger(count)?count:0;
     const tail=await prepareResume(base(),status);
     check();
     // Only the boundary was checked. Pass its suffix to normal frame validation.
     if(tail?.base===base()&&tail.after===cursor()&&Array.isArray(tail.blocks)&&
        tail.blocks.length>0&&tail.blocks.length<8)return checkPage({blocks:tail.blocks},tail.after,7);
     timer=setTimeout(abort,timeout);
    }
    const reading=path==="blocks"&&!body;
    const after=reading?cursor():0;
    bulk=reading&&catchupUntil-after>8;
    const route=reading?path+"?after="+after+(bulk?"&limit=60":""):path;
    const result=await requestGateway(base(),route,{
     body,signal:controller.signal,genesis:genesis(),verified,
     markVerified:()=>{verified=true;},
     budget,announceBackup:()=>{if(gateways.length===1)gateways.push("/backup/api/v2/");},
    });
    if(reading)checkPage(result,after,bulk?60:8);
    if(reading&&result?.blocks?.length>(bulk?60:8))throw Error("Invalid relay page");
    return result;
   }catch(error){
    check();
    if(bulk&&error.status===400){catchupUntil=0;continue;}
    const retryable=error instanceof TypeError||error.name==="AbortError";
    const relayFull=path==="blocks"&&!!body&&error.status===507;
    const alternate=gateways.length>1&&(error.name==="SyntaxError"||!verified||relayFull||
      (mesh&&path==="blocks"&&!body&&[401,403,404,410].includes(error.status)));
    if(!retryable&&!alternate)throw error;
    const uncertainSubmission=!!body;
    // Read-only failover immediately tries the next untried journal in this round.
    // Never resend an uncertain write; reconcile the outbox first.
    if(mesh&&path==="blocks"&&!body)remember(false);
    const next=mesh?choose(attempted):gateways.length>1?(index+1)%gateways.length:index;
    if(next!==index&&!attempted.has(next)){
     if(!mesh&&index===0)failedPrimaryAt=Date.now();
     else if(!mesh&&health){try{health.removeItem(hintKey());}catch{}}
     const from=base();
     await select(next);
     onFailover?.(from,base(),error);
     if(uncertainSubmission)onRetry(path,error,0);
     if(uncertainSubmission)return null;
     continue;
    }
    onRetry(path,error,uncertainSubmission||!retry?0:delay);
    if(uncertainSubmission||!retry)return null;
    attempted.clear();
   }finally{
    clearTimeout(timer);
    signal.removeEventListener("abort",abort);
   }
   await sleep(delay);
   delay=Math.min(delay*2,30000);
  }
 }
 // Only use the explicitly advertised same-origin bridge. Never POST here.
 let comparison=0, alternateBase=null;
 function rotate(){
  const choices=gateways.filter(u=>u!==base());
  if(operators.length)choices.sort((a,b)=>
   Number(groups[gateways.indexOf(a)]===groups[index])-Number(groups[gateways.indexOf(b)]===groups[index]));
  if(!choices.length)return null;
  alternateBase=choices[comparison++%choices.length];
  return alternateBase;
 }
 async function probe(route){
  const other=gateways[0]!=="/api/v2/"?(alternateBase??rotate()):base()==="/api/v2/"?"/backup/api/v2/":"/api/v2/";
  if(!gateways.includes(other))throw Error("No alternate relay");
  const ctl=new AbortController(),abort=()=>ctl.abort();
  check();
  signal.addEventListener("abort",abort,{once:true});
  const timer=setTimeout(abort,4000);
  try{
   return await requestGateway(other,route,{signal:ctl.signal,genesis:genesis(),budget,verified:other.startsWith("/"),markVerified(){}});
  }finally{clearTimeout(timer);signal.removeEventListener("abort",abort);}
 }
 async function tryPrimary(){
  if(base()!=="/backup/api/v2/"||gateways[0]!=="/api/v2/")return false;
  await probe("status");
  await select(0);
  return true;
 }
 return {base,api,rotate,tryBackup,resumeRelay,synced,probe,tryPrimary,
  hasBridge:()=>gateways.includes("/backup/api/v2/")&&gateways[0]==="/api/v2/"};
}

// A locator is a bandwidth hint, never a journal cursor or a work claim.
export async function compareBranch(chain,read,now,check,anchor=chain.tip){
 if(!chain.entries.has(anchor))anchor=chain.tip;
 const height=chain.entries.get(anchor).height;
 const heights=new Set();
 for(let h=height;h>0&&heights.size<11;h-=2**(heights.size-1))heights.add(h);
 if(height>=60)heights.add(height-height%60);
 const ids=[...heights].sort((a,b)=>b-a).slice(0,11).map(h=>chain.ancestor(anchor,h).id);
 ids.push(chain.id);
 const page=await read("branch?"+ids.map(id=>"id="+id).join("&"));
 check();
 if(page?.genesis!==chain.id||!ids.includes(page.common)||!Array.isArray(page.blocks)||
    page.blocks.length>8||typeof page.tip!=="string"||!/^[a-f0-9]{64}$/.test(page.tip))throw Error("Invalid branch page");
 let parent=page.common;
 for(const row of page.blocks){
  if(typeof row?.data!=="string"||row.data.length>87600)throw Error("Invalid branch frame");
  const bytes=Uint8Array.from(atob(row.data),x=>x.charCodeAt(0));
  const raw=bytes.slice(0,120);
  if(decode(raw).parent!==parent||hex(await sha(await sha(raw)))!==row.id)throw Error("Invalid branch linkage");
  check();
  // Same proof, payload, ledger and cumulative work checks as primary sync.
  await chain.accept(raw,bytes.slice(120),now());
  check();
  parent=row.id;
 }
 if(parent!==page.tip&&!page.blocks.length)throw Error("Incomplete branch page");
 if(parent===page.tip&&"checkpoint" in page){
  const h=chain.entries.get(parent).height;
  const expected=h-h%60;
  if(!expected||page.checkpoint?.height!==expected||
     page.checkpoint.id!==chain.ancestor(parent,expected).id)
   throw Error("Peer checkpoint mismatch");
 }
 return {anchor:parent,more:parent!==page.tip};
}
