import {telemetryRoute} from "./monitor-telemetry.mjs";
import {publicTelemetryRoute} from "./public-telemetry-edge.mjs";
export {MonitorTelemetry} from "./monitor-telemetry.mjs";
export {PublicTelemetry} from "./public-telemetry-edge.mjs";
const coinOrigin = "https://coin.maxsave.workers.dev";
const backupPrefix = "/backup";
const backupHeader = "X-MAXSAVE-Backup-Route";
const apiRoute = /^\/api\/v2\/(status|blocks|mempool|branch|block|monitor-stats|monitor-history|peers)$/;
const branchQuery = /^\?id=[0-9a-f]{64}(?:&id=[0-9a-f]{64}){0,11}$/;
const blockQuery = /^\?id=[0-9a-f]{64}$/;

function backupRelay(env) {
 const token = env.IMAC_RELAY_TOKEN;
 if (!/^[0-9a-f]{64}$/.test(token || "") || !env.IMAC_RELAY_URL) return null;
 try {
  const endpoint = new URL(env.IMAC_RELAY_URL);
  if (endpoint.protocol !== "https:" || endpoint.pathname !== "/" || endpoint.username ||
      endpoint.password || endpoint.search || endpoint.hash ||
      !endpoint.hostname.endsWith(".ts.net") || endpoint.port !== "8443") return null;
  return {origin:endpoint.origin,token};
 } catch {
  return null;
 }
}

async function limitedBody(request, limit) {
 if (!request.body) return new Uint8Array();
 const reader = request.body.getReader();
 const buffer = new Uint8Array(limit);
 let length = 0;
 try {
  for (;;) {
   const {value,done} = await reader.read();
   if (done) return buffer.subarray(0,length);
   if (length + value.byteLength > limit) {
    void reader.cancel().catch(()=>{});
    return null;
   }
   buffer.set(value,length);
   length += value.byteLength;
  }
 } finally {
  reader.releaseLock();
 }
}

// The monitor allows 14.5–15 seconds. Retry only an upstream timeout before
// headers, once on the same origin. Never repeat a submission or an HTTP error.
async function monitorRead(request, upstream, init) {
 const first=AbortSignal.timeout(8000);
 try {
  return await fetch(upstream,{...init,signal:first});
 } catch(error) {
  if (request.signal?.aborted || (!first.aborted && error?.name!=="TimeoutError")) throw error;
  return fetch(upstream,{...init,signal:AbortSignal.timeout(5000)});
 }
}

async function forward(request, env, url, path, backup) {
 const route = apiRoute.exec(path)?.[1];
 const nativeLookup = route === "branch" || route === "block" || route === "monitor-stats" || route === "monitor-history" || route === "peers";
 const write = request.method === "POST" && (route === "blocks" || backup && (route === "mempool" || route === "peers"));
 if (!route || (nativeLookup && !backup) || !(request.method === "GET" || write)) {
  return new Response("Not allowed",{status:405});
 }
 const validQuery = route === "branch" ? branchQuery.test(url.search)
  : route === "block" ? blockQuery.test(url.search)
  : route === "monitor-history" ? /^\?period=(?:1h|3h|24h|7d|30d|all)(?:&wallet=[0-9a-f]{64})?$/.test(url.search)
  : route === "blocks" && !write ? !url.search || /^\?after=[0-9]{1,15}(&limit=60)?$/.test(url.search)
  : !url.search || (!write && route !== "status" && route !== "monitor-stats" && route !== "peers" && /^\?after=[0-9]{1,15}$/.test(url.search));
 if (backup && !validQuery) {
  return new Response("Invalid cursor",{status:400});
 }
 const headers = {"Accept":"application/json"};
 let body;
 if (request.method === "POST") {
  body = await limitedBody(request,route === "peers" ? 1024 : backup ? 90000 : 100000);
  if (body === null) return new Response("Too large",{status:413});
  headers["Content-Type"] = "application/json";
 }
 if (backup) headers.Authorization = "Bearer " + backup.token;
 const upstream = new URL(path + url.search,backup?.origin ?? coinOrigin);
 const started = Date.now();
 const monitor = backup && request.method==="GET" && (route==="monitor-stats" || route==="monitor-history");
 const signal = backup && !monitor ? AbortSignal.timeout(8000) : undefined;
 try {
  const init = {method:request.method,headers,body,redirect:"manual"};
  const response = monitor ? await monitorRead(request,upstream,{...init,cache:"no-store"}) : backup
   ? await fetch(upstream,{...init,signal})
   : await env.COIN.fetch(new Request(upstream,init));
  if (response.status >= 300 && response.status < 400) {
   return Response.json({error:"Unexpected relay redirect"},{status:502});
  }
  return response;
 } catch (error) {
  if (backup) {
   // Fixed categories only: never log raw exceptions, upstream URLs, headers or tokens.
   const reason = signal?.aborted || error?.name === "TimeoutError" ? "timeout"
    : error?.name === "TypeError" ? "fetch-error" : "other-error";
   console.warn("MAXSAVE backup fetch failed", {route,method:request.method,reason,
    elapsed_ms:Math.max(0,Date.now()-started)});
   return Response.json({error:"Backup relay unavailable",reason},{status:502});
  }
  return Response.json({error:"Coin service binding failed",detail:String(error).slice(0,240)},{status:502});
 }
}

// Public clients never receive the relay bearer. Use one backend for the
// complete descriptor/challenge/submit flow, not per-request failover.
async function localTelemetry(request,env,url) {
 const relay=backupRelay(env);
 if (!relay) return publicTelemetryRoute(request,env);
 const op=/^\/telemetry\/v1\/(descriptor|challenge|submit|snapshot|reports|history)$/.exec(url.pathname)?.[1];
 if (!op) return Response.json({error:"Not found"},{status:404});
 const write=op==="challenge"||op==="submit";
 if (request.method!==(write?"POST":"GET")) return Response.json({error:"Method not allowed"},{status:405});
 if (url.search.length>512||((write||op==="descriptor")&&url.search)) return Response.json({error:"Invalid query"},{status:400});
 let stage="request-body";
 let signal;
 const started=Date.now();
 try {
  const body=write?await limitedBody(request,op==="challenge"?2048:4096):undefined;
  if (body===null||write&&!body.length) return Response.json({error:"Invalid body size"},{status:413});
  const headers={"Authorization":"Bearer "+relay.token,"Accept":"application/json"};
  if (write) headers["Content-Type"]="application/json";
  stage="fetch";
  const upstream=new URL(url.pathname+url.search,relay.origin);
  const init={method:request.method,headers,body,redirect:"manual",cache:"no-store"};
  const monitor=request.method==="GET" && ["snapshot","history","reports"].includes(op);
  if (!monitor) signal=AbortSignal.timeout(8000);
  const response=monitor ? await monitorRead(request,upstream,init) : await fetch(upstream,{...init,signal});
  const replyHeaders={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"};
  if (response.status>=300&&response.status<400) {
   return Response.json({error:"Local public telemetry unavailable",reason:"upstream-redirect"},{status:503,headers:replyHeaders});
  }
  stage="response-body";
  const result=await limitedBody(response,262144);
  if (!result||!result.length) {
   return Response.json({error:"Local public telemetry unavailable",reason:"invalid-response-size"},{status:503,headers:replyHeaders});
  }
  stage="response-json";
  // Validate JSON but transmit the original bytes; never copy upstream headers.
  JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(result));
  stage="response";
  return new Response(result,{status:response.status,headers:{...replyHeaders,"Content-Type":"application/json"}});
 } catch(error) {
  const reason=signal?.aborted||error?.name==="TimeoutError"?"timeout":stage==="fetch"?"fetch-error":stage;
  console.warn("MAXSAVE public telemetry forwarding failed",{op,method:request.method,reason,elapsed_ms:Math.max(0,Date.now()-started)});
  return Response.json({error:"Local public telemetry unavailable",reason},{status:503,headers:{"Cache-Control":"no-store"}});
 }
}

// Only a successfully configured edge can advertise the same-origin backup.
export default {async fetch(request,env){
 const url = new URL(request.url);
 if (url.pathname.startsWith("/telemetry/v1/")) return localTelemetry(request,env,url);
 if (url.pathname === "/api/v2/monitor-telemetry") {
  const relay=backupRelay(env);
  return telemetryRoute(request,env,relay ? (method,body)=>fetch(new URL("/api/v2/monitor-telemetry",relay.origin),{
   method,body,headers:{"Authorization":"Bearer "+relay.token,"Content-Type":"application/json"},
   redirect:"error",signal:AbortSignal.timeout(5000)
  }) : null);
 }
 const backup = url.pathname.startsWith(backupPrefix + "/api/");
 if (!backup && !url.pathname.startsWith("/api/")) return env.ASSETS.fetch(request);
 const relay = backupRelay(env);
 if (backup && !relay) return Response.json({error:"Backup relay unavailable"},{status:503});
 const path = backup ? url.pathname.slice(backupPrefix.length) : url.pathname;
 const response = await forward(request,env,url,path,backup ? relay : null);
 const headers = new Headers(response.headers);
 headers.delete(backupHeader);
 if (backup && path === "/api/v2/status" && request.method === "GET") {
  headers.set("Access-Control-Allow-Origin","https://coin.maxsave.workers.dev");
 }
 headers.set("Cache-Control","no-store");
 if (!backup && relay) headers.set(backupHeader,backupPrefix + "/api/v2/");
 if (backup && path === "/api/v2/monitor-stats" && response.status === 200) {
  try {
   const body = await limitedBody(response,8192);
   if (!body || !body.length) throw Error("Invalid statistics response size");
   const value = JSON.parse(new TextDecoder().decode(body));
   if (value?.source !== "node-reported" || value.ledger_authority !== false) throw Error("Invalid statistics source");
   const digest = new Uint8Array(await crypto.subtle.digest("SHA-256",body));
   const etag = '"' + Array.from(digest,x=>x.toString(16).padStart(2,"0")).join("") + '"';
   // Never return a cached success when the upstream is unavailable.
   // Only the small public statistics response is conditionally transferable.
   headers.set("ETag",etag);
   headers.set("Content-Type","application/json");
   headers.delete("Content-Length");
   headers.delete("Content-Encoding");
   if ((request.headers.get("If-None-Match") || "").split(",").some(tag=>[etag,"W/"+etag,"*"].includes(tag.trim()))) {
    return new Response(null,{status:304,headers});
   }
   return new Response(body,{status:200,headers});
  } catch {
   return Response.json({error:"Invalid monitor statistics response"},{status:502,headers:{"Cache-Control":"no-store"}});
  }
 }
 return new Response(response.body,{status:response.status,headers});
}};
