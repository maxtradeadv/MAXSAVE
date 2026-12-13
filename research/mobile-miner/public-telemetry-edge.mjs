// Public mining telemetry. Optional public mining address; no account or bearer token.
const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const DOMAIN="MAXSAVE/public-telemetry/v1\0";
const DISCOVERY_DOMAIN="MAXSAVE/telemetry-relay/v1\0";
const encoder=new TextEncoder();
const HEX=/^[a-f0-9]{64}$/;
const SIGNATURE=/^[a-f0-9]{128}$/;
const DEVICES=new Set(["iMac","MacBook","macOS","Windows","Linux","Android","iPhone","iPad","iOS","Other","Desktop"]);
const TTL=7*24*3600, ONLINE=2*3600, MIN_INTERVAL=3300, MAX_WORKERS=20000, MAX_BODY=4096, PAGE_MAX=100, BITS=10;
const json=(value,status=200)=>Response.json(value,{status,headers:{"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}});
const hex=value=>Array.from(new Uint8Array(value),b=>b.toString(16).padStart(2,"0")).join("");
const unhex=value=>Uint8Array.from(value.match(/../g)||[],b=>parseInt(b,16));
const b64=value=>btoa(Array.from(new Uint8Array(value),b=>String.fromCharCode(b)).join(""));
const un64=value=>Uint8Array.from(atob(value),c=>c.charCodeAt(0));
const sorted=value=>JSON.stringify(Object.fromEntries(Object.keys(value).sort().map(key=>[key,value[key]])));
const canonical=report=>encoder.encode(DOMAIN+sorted(report));
const readLimited=async(request,limit)=>{
 const reader=request.body?.getReader();
 if(!reader)return new Uint8Array();
 const parts=[];let size=0;
 try{
  for(;;){
   const {value,done}=await reader.read();
   if(done)break;
   size+=value.byteLength;
   if(size>limit){void reader.cancel().catch(()=>{});throw Error("body too large");}
   parts.push(value);
  }
 }finally{reader.releaseLock();}
 const out=new Uint8Array(size);let offset=0;
 for(const part of parts){out.set(part,offset);offset+=part.length;}
 return out;
};
function validShape(envelope,now){
 if(!envelope||typeof envelope!=="object"||Array.isArray(envelope)||Object.keys(envelope).sort().join(",")!=="report,signature")return false;
 const r=envelope.report;
 if(!r||typeof r!=="object"||Array.isArray(r)||![1,2].includes(r.schema)||Object.keys(r).sort().join(",")!==("device,genesis,identity,ledger_authority,rate_milli_hs,schema,source,timestamp"+(r.schema===2?",wallet":"")))return false;
 return (r.schema===1||typeof r.wallet==="string"&&HEX.test(r.wallet))&&r.genesis===GENESIS&&typeof r.identity==="string"&&HEX.test(r.identity)&&
  Number.isSafeInteger(r.timestamp)&&r.timestamp>=0&&Math.abs(now-r.timestamp)<=300&&
  Number.isSafeInteger(r.rate_milli_hs)&&r.rate_milli_hs>=0&&r.rate_milli_hs<=1e15&&
  DEVICES.has(r.device)&&r.source==="miner-reported"&&r.ledger_authority===false&&
  typeof envelope.signature==="string"&&SIGNATURE.test(envelope.signature);
}
async function verifyEnvelope(envelope,now){
 if(!validShape(envelope,now))return false;
 try{
  const key=await crypto.subtle.importKey("raw",unhex(envelope.report.identity),"Ed25519",false,["verify"]);
  return await crypto.subtle.verify("Ed25519",key,unhex(envelope.signature),canonical(envelope.report));
 }catch{return false;}
}
function bytes64(value){
 const out=new Uint8Array(8);let n=BigInt(value);
 for(let i=7;i>=0;i--){out[i]=Number(n&255n);n>>=8n;}
 return out;
}
export class PublicTelemetry{
 constructor(state){
  this.state=state;this.storage=state.storage;this.ready=this.initialize();
 }
 async initialize(){
  let config=await this.storage.get("config");
  if(!config){
   const secret=crypto.getRandomValues(new Uint8Array(32));
   const pair=await crypto.subtle.generateKey({name:"Ed25519"},true,["sign","verify"]);
   config={secret:b64(secret),privateKey:b64(await crypto.subtle.exportKey("pkcs8",pair.privateKey)),
    publicKey:hex(await crypto.subtle.exportKey("raw",pair.publicKey))};
   await this.storage.put("config",config);
  }
  this.config=config;
  if(await this.storage.getAlarm()===null)await this.storage.setAlarm(Date.now()+3600000);
 }
 async alarm(){
  await this.ready;
  const cutoff=Math.floor(Date.now()/1000)-TTL;
  let cursor;
  for(;;){
   const page=await this.storage.list({prefix:"idx:",startAfter:cursor,limit:1000});
   if(!page.size)break;
   for(const [key,value] of page){
    if(!value||!Number.isSafeInteger(value.last_seen)||value.last_seen<cutoff){
     const identity=key.slice(4);
     await this.storage.transaction(async tx=>{
      const current=await tx.get(key);
      if(!current||current.last_seen>=cutoff)return;
      await tx.delete([key,"report:"+identity,"history:"+identity,...(current.wallet?["wallet:"+current.wallet+":"+identity]:[])]);
      const count=await tx.get("count")||0;
      await tx.put("count",Math.max(0,count-1));
     });
    }
   }
   cursor=[...page.keys()].at(-1);
   if(page.size<1000)break;
  }
  await this.storage.setAlarm(Date.now()+3600000);
 }
 async gateChallenge(raw,now){
  const epoch=Math.floor(now/60),digest=hex(await crypto.subtle.digest("SHA-256",raw));
  const message=encoder.encode("MAXSAVE/telemetry-admission/v1:"+epoch+":"+BITS+":"+digest);
  const key=await crypto.subtle.importKey("raw",un64(this.config.secret),{name:"HMAC",hash:"SHA-256"},false,["sign"]);
  return {epoch,bits:BITS,tag:hex(await crypto.subtle.sign("HMAC",key,message))};
 }
 async gateAccepts(raw,challenge,nonce,now){
  if(!challenge||Object.keys(challenge).sort().join(",")!=="bits,epoch,tag"||
   !Number.isSafeInteger(challenge.epoch)||![Math.floor(now/60),Math.floor(now/60)-1].includes(challenge.epoch)||
   challenge.bits!==BITS||typeof challenge.tag!=="string"||!HEX.test(challenge.tag)||
   !Number.isSafeInteger(nonce)||nonce<0)return false;
  const expected=await this.gateChallenge(raw,challenge.epoch*60);
  if(expected.tag!==challenge.tag)return false;
  const digest=await crypto.subtle.digest("SHA-256",new Uint8Array([...unhex(challenge.tag),...bytes64(nonce)]));
  return BigInt("0x"+hex(digest))<(1n<<BigInt(256-BITS));
 }
 async descriptor(origin,now){
  const value={schema:1,genesis:GENESIS,origin,relay_key:this.config.publicKey,shard:0,shard_count:1,issued:now,expires:now+300};
  const key=await crypto.subtle.importKey("pkcs8",un64(this.config.privateKey),{name:"Ed25519"},false,["sign"]);
  const signature=await crypto.subtle.sign("Ed25519",key,encoder.encode(DISCOVERY_DOMAIN+sorted(value)));
  return {descriptor:value,signature:hex(signature)};
 }
 async summary(now,prefix="idx:"){
  let cursor,observed=0,active=0,rate=0n;
  for(;;){
   const page=await this.storage.list({prefix,startAfter:cursor,limit:1000});
   if(!page.size)break;
   for(const value of page.values()){
    if(!value||now-value.last_seen>TTL)continue;
    observed++;
    if(now-value.last_seen<=ONLINE){active++;rate+=BigInt(value.rate_milli_hs);}
   }
   cursor=[...page.keys()].at(-1);
   if(page.size<1000)break;
  }
  return {observed_identities:observed,active_identities:active,rate_milli_hs:rate.toString()};
 }
 async fetch(request){
  await this.ready;
  const url=new URL(request.url),now=Math.floor(Date.now()/1000);
  if(url.searchParams.has("token")||url.searchParams.has("address"))return json({error:"Unsupported query"},400);
  if(url.pathname==="/telemetry/v1/descriptor"&&request.method==="GET"&&!url.search)
   return json(await this.descriptor(url.origin,now));
  if(url.pathname==="/telemetry/v1/challenge"&&request.method==="POST"&&!url.search){
   try{
    const raw=await readLimited(request,2048),envelope=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
    if(!validShape(envelope,now))return json({error:"Invalid report"},400);
    return json(await this.gateChallenge(raw,now));
   }catch{return json({error:"Invalid challenge request"},400);}
  }
  if(url.pathname==="/telemetry/v1/submit"&&request.method==="POST"&&!url.search){
   try{
    const body=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(await readLimited(request,MAX_BODY)));
    if(!body||Object.keys(body).sort().join(",")!=="challenge,nonce,raw"||
      typeof body.raw!=="string"||body.raw.length>2048||!/^[\x20-\x7e]+$/.test(body.raw))return json({error:"Invalid submission"},400);
    const raw=encoder.encode(body.raw);
    if(!await this.gateAccepts(raw,body.challenge,body.nonce,now))return json({error:"Admission rejected"},400);
    const envelope=JSON.parse(body.raw);
    if(!await verifyEnvelope(envelope,now))return json({error:"Invalid signature"},400);
    const report=envelope.report,identity=report.identity,hour=Math.floor(now/3600);
    const result=await this.storage.transaction(async tx=>{
     const key="idx:"+identity,historyKey="history:"+identity;
     const old=await tx.get(key);
     if(old&&now-old.last_seen<=TTL&&(now-old.last_seen<MIN_INTERVAL||hour<=old.last_hour))
      return {status:429,error:"Report interval not reached"};
     let count=await tx.get("count")||0;
     if(!old){
      if(count>=MAX_WORKERS)return {status:429,error:"Public telemetry capacity reached"};
      count++;
     }
     const history=(await tx.get(historyKey)||[]).filter(item=>item.timestamp>=now-TTL);
     if(!history.some(item=>Math.floor(item.timestamp/3600)===hour))history.push({timestamp:report.timestamp,rate_milli_hs:report.rate_milli_hs,device:report.device,signature:envelope.signature,...(report.schema===2?{wallet:report.wallet}:{})});
     history.sort((a,b)=>a.timestamp-b.timestamp);
     while(history.length>168)history.shift();
     const metadata={identity,device:report.device,last_seen:now,last_hour:hour,rate_milli_hs:report.rate_milli_hs,...(report.schema===2?{wallet:report.wallet}:{})};
     if(old?.wallet&&old.wallet!==metadata.wallet)await tx.delete("wallet:"+old.wallet+":"+identity);
     await tx.put(key,metadata);
     if(metadata.wallet)await tx.put("wallet:"+metadata.wallet+":"+identity,metadata);
     await tx.put("report:"+identity,envelope);
     await tx.put(historyKey,history);
     await tx.put("count",count);
     return {status:200,ok:true};
    });
    return json(result.status===200?{accepted:true}:{error:result.error},result.status);
   }catch{return json({error:"Invalid submission"},400);}
  }
  if(url.pathname==="/telemetry/v1/reports"&&request.method==="GET"){
   try{
    const allowed=new Set(["after","limit","wallet"]);
    for(const key of url.searchParams.keys())if(!allowed.has(key))return json({error:"Invalid query"},400);
    const after=url.searchParams.get("after")||"";
    const limitRaw=url.searchParams.get("limit")||"100";
    if((after&&!HEX.test(after))||!/^(?:[1-9][0-9]{0,2})$/.test(limitRaw))return json({error:"Invalid cursor"},400);
    const limit=Number(limitRaw);if(limit>PAGE_MAX)return json({error:"Invalid limit"},400);
    const wallet=url.searchParams.get("wallet");
    if(wallet!==null&&!HEX.test(wallet))return json({error:"Invalid wallet"},400);
    const prefix=wallet?"wallet:"+wallet+":":"idx:";
    const summary=await this.summary(now,prefix);
    const all=[];let cursor=after?prefix+after:undefined;
    while(all.length<=limit){
     const page=await this.storage.list({prefix,startAfter:cursor,limit:1000});
     if(!page.size)break;
     for(const [,value] of page){if(value&&now-value.last_seen<=TTL)all.push(value);if(all.length>limit)break;}
     cursor=[...page.keys()].at(-1);
     if(page.size<1000)break;
    }
    const selected=all.slice(0,limit);
    const reports=await Promise.all(selected.map(value=>this.storage.get("report:"+value.identity)));
    const next_cursor=all.length>limit?selected.at(-1)?.identity??null:null;
    return json({schema:1,genesis:GENESIS,source:"miner-reported",ledger_authority:false,retention_seconds:TTL,
      ...summary,...(wallet?{wallet}:{}),observed_at:now,reports,next_cursor});
   }catch{return json({error:"Telemetry unavailable"},503);}
  }
  if(url.pathname==="/telemetry/v1/history"&&request.method==="GET"){
   const identity=url.searchParams.get("identity")||"";
   if(url.searchParams.size!==1||!HEX.test(identity))return json({error:"Invalid identity"},400);
   const history=await this.storage.get("history:"+identity)||[];
   const samples=history.filter(item=>item.timestamp>=now-TTL).map(item=>({
    timestamp:item.timestamp,
    envelope:{report:{schema:item.wallet?2:1,genesis:GENESIS,identity,timestamp:item.timestamp,rate_milli_hs:item.rate_milli_hs,...(item.wallet?{wallet:item.wallet}:{}),
      device:item.device,source:"miner-reported",ledger_authority:false},signature:item.signature}
   }));
   return json({schema:1,genesis:GENESIS,identity,retention_seconds:TTL,samples});
  }
  return json({error:"Not found"},404);
 }
}
export async function publicTelemetryRoute(request,env){
 if(!env.PUBLIC_TELEMETRY)return json({error:"Public telemetry unavailable"},503);
 try{
  const id=env.PUBLIC_TELEMETRY.idFromName("maxsave-public-mining-telemetry-v1");
  return await env.PUBLIC_TELEMETRY.get(id).fetch(request);
 }catch{return json({error:"Public telemetry unavailable"},503);}
}
