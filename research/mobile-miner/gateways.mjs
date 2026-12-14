// Operators may add independently operated, CORS-enabled HTTPS API bases.
// The relative endpoint preserves the existing preview deployment.
export const GATEWAY_BASES = ["/api/v2/"];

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

export async function readGatewayJSON(response, limit = 800000) {
 if (!response.body) throw new TypeError("Empty gateway response");
 const reader = response.body.getReader(), decoder = new TextDecoder();
 let total = 0, text = "";
 try {
  for (;;) {
   const {done, value} = await reader.read();
   if (done) return JSON.parse(text + decoder.decode());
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

export async function requestGateway(base, path, {body, signal, genesis, verified, markVerified, announceBackup}) {
 const request=(route,data)=>fetch(base+route,{
  method:data?"POST":"GET",headers:data?{"Content-Type":"application/json"}:{},
  body:data?JSON.stringify(data):undefined,signal,cache:"no-store",
  credentials:"omit",redirect:"error",
 });
 async function read(route, data) {
  const response = await request(route, data);
  if (base === "/api/v2/" && response.headers.get("X-MAXSAVE-Backup-Route") === "/backup/api/v2/") {
   announceBackup?.();
  }
  if (!response.ok) {
   const retryable = [408,429,500,502,503,504].includes(response.status);
   const error = retryable ? new TypeError("HTTP " + response.status) : new Error("Relay HTTP " + response.status);
   error.status = response.status;
   throw error;
  }
  return readGatewayJSON(response);
 }
 if (!verified || path === "status") {
  const status = await read("status");
  if (!validGateway(status, genesis)) throw new Error("Wrong network");
  markVerified();
  if (path === "status") return status;
 }
 return read(path, body);
}

export function createGatewayClient(values, {genesis,cursor,signal,check,sleep,onSwitch,onRetry}) {
 const gateways=gatewayBases(values);
 let index=0, verified=false;
 const base=()=>gateways[index];
 function select(next){index=next;verified=false;return onSwitch();}
 async function tryBackup(){
  const backup=gateways.indexOf("/backup/api/v2/");
  if(base()!=="/api/v2/"||backup===-1)return false;
  await select(backup);
  return true;
 }

 async function api(path,body,{retry=true}={}){
  let delay=1000;
  const attempted=new Set();
  for(;;){
   attempted.add(index);
   check();
   const controller=new AbortController(), abort=()=>controller.abort();
   signal.addEventListener("abort",abort,{once:true});
   if(signal.aborted)abort();
   const timer=setTimeout(abort,retry?15000:4000);
   try{
    const route=path==="blocks"&&!body?path+"?after="+cursor():path;
    return await requestGateway(base(),route,{
     body,signal:controller.signal,genesis:genesis(),verified,
     markVerified:()=>{verified=true;},
     announceBackup:()=>{if(gateways.length===1)gateways.push("/backup/api/v2/");},
    });
   }catch(error){
    check();
    const retryable=error instanceof TypeError||error.name==="AbortError";
    const relayFull=path==="blocks"&&!!body&&error.status===507;
    const alternate=gateways.length>1&&(error.name==="SyntaxError"||!verified||relayFull);
    if(!retryable&&!alternate)throw error;
    const uncertainSubmission=!!body;
    // Read-only failover immediately tries the next untried journal in this round.
    // Never resend an uncertain write; reconcile the outbox first.
    const next=gateways.length>1?(index+1)%gateways.length:index;
    if(next!==index&&!attempted.has(next)){
     await select(next);
     onRetry(path,error,0);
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
 return {base,api,tryBackup};
}
