import walletUpgrade from "../maxsave/online-wallet-upgrade.mjs";
import {publicTelemetryRoute} from "../research/mobile-miner/public-telemetry-edge.mjs";
export {PublicTelemetry} from "../research/mobile-miner/public-telemetry-edge.mjs";

// Public bounded Discovery testnet relay. No ledger authority or wallet API.
const MAX_CLIENTS = 8;
const MAX_CACHE = 1024;
const MAX_ONLINE_CACHE = 4096;
const hex = a => Array.from(new Uint8Array(a), x => x.toString(16).padStart(2,"0")).join("");
const digest = async a => new Uint8Array(await crypto.subtle.digest("SHA-256",await crypto.subtle.digest("SHA-256",a)));
const json = (data,status=200) => Response.json(data,{status,headers:{"Cache-Control":"no-store"}});
async function discoveryGenesis() {
  const payload = new TextEncoder().encode("MAXSAVE discovery testnet v1");
  const h = new Uint8Array(112);
  h.set(new TextEncoder().encode("MSVLOCAL"));
  h.set(await digest(payload),40);
  h.fill(255,72,104);
  return hex(await digest(h));
}
export async function inspectBlock(encoded) {
  const raw = Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  if(raw.length<112 || raw.length>65648 || new TextDecoder().decode(raw.slice(0,8))!=="MSVLOCAL") throw Error("invalid header");
  const target=hex(raw.slice(72,104));
  if(target!=="0"+"f".repeat(63)) throw Error("unexpected target");
  const id=hex(await digest(raw.slice(0,112)));
  if(id>target || hex(await digest(raw.slice(112)))!==hex(raw.slice(40,72))) throw Error("invalid proof or payload");
  return {id,parent:hex(raw.slice(8,40))};
}
const MAX_MESSAGE = 90000;
export function validMessage(raw) {
  if (typeof raw !== "string" || raw.length > MAX_MESSAGE) return false;
  try {
    const m = JSON.parse(raw);
    if (!m || typeof m !== "object" || !/^[a-f0-9]{64}$/.test(m.genesis)) return false;
    if (m.type === "want") return Array.isArray(m.locator) && m.locator.length > 0 &&
      m.locator.length <= 64 && m.locator.every(x => typeof x === "string" && /^[a-f0-9]{64}$/.test(x));
    return m.type === "block" && typeof m.data === "string" &&
      m.data.length <= 87600 && /^[A-Za-z0-9+/]+={0,2}$/.test(m.data);
  } catch { return false; }
}

function acceptsVersionedPackages(genesis){
 return walletUpgrade.genesis===genesis&&Number.isSafeInteger(walletUpgrade.activation_height)&&walletUpgrade.activation_height>0;
}

async function onlineGenesis(){return hex(await crypto.subtle.digest("SHA-256",new TextEncoder().encode("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s")));}
export async function inspectOnline(encoded){
 const raw=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
 if(raw.length<120||raw.length>65656||new TextDecoder().decode(raw.slice(0,8))!=="MSVPOW02")throw Error("invalid header");
 if(hex(await crypto.subtle.digest("SHA-256",raw.slice(120)))!==hex(raw.slice(40,72)))throw Error("invalid payload");
 return {id:hex(await digest(raw.slice(0,120))),parent:hex(raw.slice(8,40))};
}
// Relay admission policy only; consensus validation remains on independent nodes.
export function validPackageShape(pack,{allowVersion2=false}={}){
 const input=x=>typeof x==="string"&&/^[a-f0-9]{64}:(reward|0|[1-9][0-9]{0,5})$/.test(x);
 const sig=x=>typeof x==="string"&&/^[a-f0-9]{128}$/.test(x);
 const owner=x=>typeof x==="string"&&/^[a-f0-9]{64}$/.test(x);
 const hashedOwner=x=>typeof x==="string"&&/^msv1[pz][qpzry9x8gf2tvdw0s3jn54khce6mua7l]{58}$/.test(x);
 return Array.isArray(pack)&&pack.length>=1&&pack.length<=256&&pack.every(t=>{
  const versioned=Array.isArray(t)&&t.length===2&&t[0]===2;
  if(versioned){
   if(!allowVersion2)return false;
   t=t[1];
  }
  if(!Array.isArray(t)||t.length!==3)return false;
  const [ins,outs,sigs]=t;
  const ids=typeof ins==="string"?[ins]:ins;
  const validWitness=versioned?value=>sig(value)||validHashedWitness(value):sig;
  if(!Array.isArray(ids)||!ids.length||ids.length>128||!ids.every(input)||new Set(ids).size!==ids.length)return false;
  if(typeof ins==="string"?!validWitness(sigs):ids.length<2||!Array.isArray(sigs)||sigs.length!==ids.length||!sigs.every(validWitness))return false;
  return Array.isArray(outs)&&outs.length>0&&outs.length<=512&&outs.every(o=>Array.isArray(o)&&o.length===2&&
    (owner(o[0])||(versioned&&hashedOwner(o[0])))&&Number.isSafeInteger(o[1])&&o[1]>0&&o[1]<=9900000000000000);
 });
}

function validHashedWitness(witness){
 if(!Array.isArray(witness)||witness.length!==2)return false;
 const [key,signature]=witness;
 return (validBase64Field(key,32)&&validBase64Field(signature,64))||
        (validBase64Field(key,1952)&&validBase64Field(signature,3309));
}

function validBase64Field(value,bytes){
 if(typeof value!=="string"||value.length!==4*Math.ceil(bytes/3)||!/^[A-Za-z0-9+/]+={0,2}$/.test(value))return false;
 try{
  const raw=atob(value);
  return raw.length===bytes&&btoa(raw)===value;
 }catch{return false;}
}

async function publicTelemetryCors(request,env){
  if(request.method==="OPTIONS")return new Response(null,{status:204,headers:{
    "Access-Control-Allow-Origin":"*","Access-Control-Allow-Methods":"GET,POST,OPTIONS",
    "Access-Control-Allow-Headers":"Content-Type","Access-Control-Max-Age":"86400","Vary":"Origin"
  }});
  const response=await publicTelemetryRoute(request,env);
  const headers=new Headers(response.headers);
  headers.set("Access-Control-Allow-Origin","*");
  headers.set("Access-Control-Allow-Methods","GET,POST,OPTIONS");
  headers.set("Access-Control-Allow-Headers","Content-Type");
  headers.set("Vary","Origin");
  return new Response(response.body,{status:response.status,statusText:response.statusText,headers});
}
export default {
  async fetch(request, env) {
    const path=new URL(request.url).pathname;
    if(path.startsWith("/telemetry/v1/"))return publicTelemetryCors(request,env);
    if(path==="/api/v2/status"||path==="/api/v2/blocks"||path==="/api/v2/mempool"){
      if(request.method!=="GET"&&!((path==="/api/v2/blocks"||path==="/api/v2/mempool")&&request.method==="POST"))return new Response("Method not allowed",{status:405});
      return env.RELAY.get(env.RELAY.idFromName("randomx-v2-preview")).fetch(request);
    }
    if(path==="/api/status" && request.method==="GET") {
      return env.RELAY.get(env.RELAY.idFromName("discovery-pilot-v1")).fetch(request);
    }
    if(path==="/v1/discovery" || path==="/api/blocks") {
      if(path==="/v1/discovery" && request.headers.get("Upgrade")?.toLowerCase()!=="websocket") return new Response("WebSocket required",{status:426});
      if(path==="/api/blocks" && request.method!=="GET") return new Response("Method not allowed",{status:405});
      return env.RELAY.get(env.RELAY.idFromName("discovery-pilot-v1")).fetch(request);
    }
    if(path.startsWith("/api/") || path.startsWith("/v1/")) return new Response("Not found",{status:404});
    return env.ASSETS.fetch(request);
  }
};
// Only the randomx-v2-preview object is append-only. Its INTEGER PRIMARY KEY
// starts at 1 and the sole writer omits seq. Without AUTOINCREMENT, ignored
// duplicates do not consume rowids. Revisit before pruning or importing rows.
// The separate discovery-pilot-v1 cache prunes rows and must keep COUNT(*).
function onlineFrameCount(sql) {
  return sql.exec("SELECT seq FROM cache ORDER BY seq DESC LIMIT 1").toArray()[0]?.seq ?? 0;
}

export class DiscoveryRelay {
  constructor(ctx, env) {
    this.ctx=ctx; this.env=env;
    if(ctx.storage?.sql) ctx.storage.sql.exec("CREATE TABLE IF NOT EXISTS cache (seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, parent TEXT NOT NULL, data TEXT NOT NULL)");
  }
  async fetch(request) {
    const url=new URL(request.url);
    if(url.pathname==="/api/v2/status"){
      const count=onlineFrameCount(this.ctx.storage.sql);
      return json({service:"MAXSAVE Online",genesis:await onlineGenesis(),database_ok:true,token_required:false,cached_blocks:count,ledger_authority:false,pow:"RandomX v2",emission_version:4,target_seconds:60,cache_limit:MAX_ONLINE_CACHE,block_page_limit:60,wallet_activation_height:walletUpgrade.activation_height});
    }
    if(url.pathname==="/api/v2/mempool"){
      const sql=this.ctx.storage.sql;
      sql.exec("CREATE TABLE IF NOT EXISTS mempool (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, data TEXT NOT NULL, expires INTEGER NOT NULL)");
      const now=Date.now();
      sql.exec("DELETE FROM mempool WHERE expires<=?",now);
      if(request.method==="GET"){
        const after=url.searchParams.get("after")||"0";
        if(!/^\d{1,15}$/.test(after))return json({error:"invalid cursor"},400);
        return json({genesis:await onlineGenesis(),validated_ledger:false,packages:sql.exec("SELECT seq,id,data FROM mempool WHERE seq>? ORDER BY seq LIMIT 8",Number(after)).toArray()});
      }
      if(request.method!=="POST")return json({error:"method"},405);
      const size=Number(request.headers.get("Content-Length"));
      if(!Number.isInteger(size)||size<1||size>90000)return json({error:"invalid length"},413);
      try{
        const body=await request.text();
        if(body.length>90000)return json({error:"too large"},413);
        const m=JSON.parse(body);
        if(m.genesis!==await onlineGenesis()||m.emission_version!==4||typeof m.data!=="string"||m.data.length>87384||!/^[A-Za-z0-9+/]+={0,2}$/.test(m.data))return json({error:"invalid frame"},400);
        const raw=Uint8Array.from(atob(m.data),c=>c.charCodeAt(0));
        if(raw.length>65536||btoa(String.fromCharCode(...raw))!==m.data)return json({error:"invalid package"},400);
        const pack=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
        // This relay checks transport shape. Peers enforce the height and signatures.
        if(!validPackageShape(pack,{allowVersion2:acceptsVersionedPackages(m.genesis)}))return json({error:"invalid package"},400);
        const id=hex(await crypto.subtle.digest("SHA-256",raw));
        // Advisory relay only: clients independently validate against verified UTXOs.
        if(sql.exec("SELECT 1 FROM mempool WHERE id=?",id).toArray().length)return json({id,cached:true,validated_ledger:false});
        // Fixed global admission window bounds new writes even when clients rotate IPs.
        sql.exec("CREATE TABLE IF NOT EXISTS mempool_admission (id INTEGER PRIMARY KEY CHECK(id=1), window INTEGER NOT NULL, count INTEGER NOT NULL)");
        const window=Math.floor(now/60000);
        sql.exec("INSERT OR IGNORE INTO mempool_admission VALUES (1,?,0)",window);
        sql.exec("UPDATE mempool_admission SET window=?,count=0 WHERE id=1 AND window<>?",window,window);
        if(sql.exec("SELECT count FROM mempool_admission WHERE id=1").one().count>=16)return json({error:"mempool admission rate exceeded"},429);
        if(sql.exec("SELECT COUNT(*) AS n FROM mempool").one().n>=64)return json({error:"capacity reached"},507);
        sql.exec("INSERT OR IGNORE INTO mempool(id,data,expires) VALUES (?,?,?)",id,m.data,now+3600000);
        sql.exec("UPDATE mempool_admission SET count=count+1 WHERE id=1");
        return json({id,cached:true,validated_ledger:false});
      }catch{return json({error:"invalid package"},400);}
    }
    if(url.pathname==="/api/v2/blocks"){
      const sql=this.ctx.storage.sql;
      if(request.method==="POST"){
        const size=Number(request.headers.get("Content-Length"));
        if(!Number.isInteger(size)||size<1||size>MAX_MESSAGE)return json({error:"invalid length"},413);
        try{
          const body=await request.text();
          if(body.length>MAX_MESSAGE)return json({error:"too large"},413);
          const m=JSON.parse(body);
          if(m.emission_version!==4)return json({error:"Update MAXSAVE client"},409);
          if(m.genesis!==await onlineGenesis()||!validMessage(JSON.stringify({...m,type:"block"})))return json({error:"invalid frame"},400);
          const {id,parent}=await inspectOnline(m.data);
          if(parent!==await onlineGenesis()&&!sql.exec("SELECT 1 FROM cache WHERE id=?",parent).toArray().length)return json({error:"unknown parent"},409);
          if(onlineFrameCount(sql)>=MAX_ONLINE_CACHE&&!sql.exec("SELECT 1 FROM cache WHERE id=?",id).toArray().length)return json({error:"capacity reached"},507);
          sql.exec("INSERT OR IGNORE INTO cache(id,parent,data) VALUES (?,?,?)",id,parent,m.data);
          return json({id,cached:true,validated_ledger:false});
        }catch{return json({error:"invalid block"},400);}
      }
      const after=url.searchParams.get("after")||"0";
      if(!/^\d{1,15}$/.test(after))return json({error:"invalid cursor"},400);
      const limit=url.searchParams.get("limit")==="60"?60:8;
      const blocks=[];
      let size=0;
      for(const row of sql.exec("SELECT seq,id,parent,data FROM cache WHERE seq>? ORDER BY seq LIMIT ?",Number(after),limit)){
        size+=JSON.stringify(row).length+1;
        if(size>790000)break;
        blocks.push(row);
      }
      return json({validated_ledger:false,blocks});
    }
    if(url.pathname==="/api/status") {
      try {
        const count=this.ctx.storage.sql.exec("SELECT COUNT(*) AS n FROM cache").one().n;
        return json({service:"MAXSAVE",network:"discovery-testnet",database:"sqlite-durable-object",database_ok:true,cached_blocks:count,connected_nodes:this.ctx.getWebSockets?.().length ?? 0,ledger_authority:false,cache_limit:MAX_CACHE,relay_enabled:true,access:"public",token_required:false,genesis:await discoveryGenesis()});
      } catch { return json({database_ok:false},503); }
    }
    if(url.pathname==="/api/blocks") {
      const after=url.searchParams.get("after")||"0";
      if(!/^\d{1,15}$/.test(after)) return json({error:"invalid cursor"},400);
      const rows=this.ctx.storage.sql.exec("SELECT seq,id,parent,data FROM cache WHERE seq>? ORDER BY seq LIMIT 8",Number(after)).toArray();
      return json({validated_ledger:false,blocks:rows});
    }
    if(url.pathname!=="/v1/discovery" || request.headers.get("Upgrade")?.toLowerCase()!=="websocket") return new Response("WebSocket required",{status:426});
    if (this.ctx.getWebSockets().length >= MAX_CLIENTS) return new Response("Room full", {status:503});
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    server.serializeAttachment({window: Date.now(), count:0});
    return new Response(null, {status:101, webSocket:client});
  }
  async webSocketMessage(ws, message) {
    const now = Date.now();
    let limit = ws.deserializeAttachment() || {window:now,count:0};
    if (now - limit.window >= 60000) limit = {window:now,count:0};
    limit.count++;
    ws.serializeAttachment(limit);
    if (limit.count > 240) { ws.close(1008,"Rate limit"); return; }
    if (!validMessage(message)) { ws.close(1008,"Invalid frame"); return; }
    const m=JSON.parse(message);
    if(m.genesis!==await discoveryGenesis()) {ws.close(1008,"Wrong genesis");return;}
    if(m.type==="block") {
      try {
        const {id,parent}=await inspectBlock(m.data);
        const sql=this.ctx.storage.sql;
        sql.exec("INSERT OR IGNORE INTO cache(id,parent,data) VALUES (?,?,?)",id,parent,m.data);
        sql.exec("DELETE FROM cache WHERE seq IN (SELECT seq FROM cache ORDER BY seq DESC LIMIT -1 OFFSET ?)",MAX_CACHE);
      } catch { ws.close(1008,"Invalid block or unavailable storage");return; }
    }
    if(m.type==="want") {
      // Cache is advisory only. Send a bounded contiguous parent path.
      const sql=this.ctx.storage.sql;
      let parent=m.locator.find(id=>sql.exec("SELECT 1 FROM cache WHERE parent=? LIMIT 1",id).toArray().length);
      for(let i=0;parent && i<8;i++) {
        const row=sql.exec("SELECT id,data FROM cache WHERE parent=? ORDER BY seq LIMIT 1",parent).toArray()[0];
        if(!row) break;
        try {ws.send(JSON.stringify({type:"block",genesis:m.genesis,data:row.data}));} catch {break;}
        parent=row.id;
      }
    }
    for (const peer of this.ctx.getWebSockets()) {
      if (peer !== ws) { try { peer.send(message); } catch { /* disconnected */ } }
    }
  }
  webSocketClose(ws, code, reason) { try { ws.close(code, reason); } catch {} }
  webSocketError(ws) { try { ws.close(1011,"Socket error"); } catch {} }
}
