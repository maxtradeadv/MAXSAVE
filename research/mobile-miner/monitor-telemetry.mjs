// Optional private monitoring group. Not a consensus or wallet service.
const TOKEN = /^[a-f0-9]{64}$/;
const WORKER = /^[a-zA-Z0-9_-]{1,32}$/;
const ADDRESS = /^[a-f0-9]{64}$/;
const TTL = 900;
const MIN_INTERVAL = 60;
const MAX_WORKERS = 32;
const MAX_BODY = 2048;
const json = (value,status=200) => Response.json(value,{status,headers:{"Cache-Control":"no-store"}});
const rate = v => v === null || (typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 1e12);
const counter = v => Number.isSafeInteger(v) && v >= 0;

function tokenMatches(a,b) {
 if(typeof a!=="string" || typeof b!=="string" || !TOKEN.test(a) || !TOKEN.test(b)) return false;
 let difference=0;
 for(let i=0;i<64;i++)difference |= a.charCodeAt(i)^b.charCodeAt(i);
 return difference===0;
}
async function readBody(request) {
 if(!request.body) return null;
 const reader=request.body.getReader(), buffer=new Uint8Array(MAX_BODY);
 let length=0;
 try {
  for(;;) {
   const {value,done}=await reader.read();
   if(done) return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(buffer.subarray(0,length)));
   if(length+value.byteLength>MAX_BODY){void reader.cancel().catch(()=>{});return null;}
   buffer.set(value,length);length+=value.byteLength;
  }
 } catch {return null;} finally {reader.releaseLock();}
}
function normalize(v,now) {
 if(!v || v.schema!==1 || v.source!=="miner-reported" || v.ledger_authority!==false ||
    typeof v.worker!=="string" || !WORKER.test(v.worker) ||
    typeof v.address!=="string" || !ADDRESS.test(v.address) ||
    !counter(v.timestamp) || Math.abs(v.timestamp-now)>300 ||
    !counter(v.total_hashes) || ![v.rate_10s,v.rate_60s,v.rate_15m,v.peak_hs].every(rate)) return null;
 return {worker:v.worker,address:v.address,timestamp:v.timestamp,received_at:now,
  rate_10s:v.rate_10s,rate_60s:v.rate_60s,rate_15m:v.rate_15m,peak_hs:v.peak_hs,total_hashes:v.total_hashes};
}
export async function telemetryRoute(request,env,backup) {
 const url=new URL(request.url);
 if(url.search) return json({error:"Query not allowed"},400);
 if(!["GET","POST"].includes(request.method))return json({error:"Method not allowed"},405);
 const read=env.MONITOR_TELEMETRY_READ_TOKEN,write=env.MONITOR_TELEMETRY_WRITE_TOKEN;
 if((!env.MONITOR_TELEMETRY && !backup) || !TOKEN.test(read||"") || !TOKEN.test(write||"") || read===write)
  return json({error:"Private telemetry disabled"},503);
 const supplied=request.headers.get("Authorization")||"";
 if(!supplied.startsWith("Bearer ") || !tokenMatches(supplied.slice(7),request.method==="POST"?write:read))
  return json({error:"Unauthorized"},401);
 let body;
 if(request.method==="POST"){
  const report=await readBody(request);
  if(!report || !normalize(report,Math.floor(Date.now()/1000)))return json({error:"Invalid report"},400);
  body=JSON.stringify(report);
 }
 // No bearer secret is passed to storage. The object is reachable only through this binding.
 try {
  const stub=env.MONITOR_TELEMETRY.get(env.MONITOR_TELEMETRY.idFromName("private-monitor-v1"));
  const response=await stub.fetch(new Request("https://telemetry.internal/",{method:request.method,body}));
  if(response.status<500)return response;
 } catch {}
 // A telemetry report is advisory and keyed by worker/address/timestamp.
 // Only availability failures may use backup; never bypass auth or rate limits.
 if(backup){
  try{
   const response=await backup(request.method,body);
   if(response.status>=200&&response.status<300 || [400,409,429].includes(response.status)){
    return new Response(response.body,{status:response.status,headers:{"Content-Type":"application/json",
     "Cache-Control":"no-store","X-MAXSAVE-Telemetry-Source":"imac"}});
   }
  }catch{}
 }
 return json({error:"Telemetry unavailable"},503);
}
export class MonitorTelemetry {
 constructor(state){this.storage=state.storage;}
 async fetch(request){
  const now=Math.floor(Date.now()/1000);
  if(!["GET","POST"].includes(request.method))return json({error:"Method not allowed"},405);
  const report=request.method==="POST"?normalize(await readBody(request),now):null;
  if(request.method==="POST"&&!report)return json({error:"Invalid report"},400);
  return this.storage.transaction(async tx=>{
   const rows=(await tx.get("workers")||[]).filter(row=>now-row.received_at<TTL);
   if(!report){
    return json({schema:1,source:"miner-reported",ledger_authority:false,ttl_seconds:TTL,workers:rows});
   }
   const index=rows.findIndex(row=>row.worker===report.worker&&row.address===report.address);
   if(index>=0){
    if(now-rows[index].received_at<MIN_INTERVAL)return json({error:"Rate limited"},429);
    if(report.timestamp<=rows[index].timestamp)return json({error:"Stale report"},409);
    rows[index]=report;
   }else{
    if(rows.length>=MAX_WORKERS)return json({error:"Worker capacity reached"},429);
    rows.push(report);
   }
   await tx.put("workers",rows);
   return json({ok:true});
  });
 }
}
