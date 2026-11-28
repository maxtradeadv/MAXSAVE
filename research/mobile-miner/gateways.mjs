// Operators may add independently operated, CORS-enabled HTTPS API bases.
// The relative endpoint preserves the existing preview deployment.
export const GATEWAY_BASES = ["/api/v2/"];

export function gatewayBases(values) {
 if (!Array.isArray(values) || values.length < 1 || values.length > 4) {
  throw new Error("Configure one to four mobile gateways");
 }
 return [...new Set(values.map(value => {
  if (value === "/api/v2/") return value;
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

export async function requestGateway(base, path, {body, signal, genesis, verified, markVerified}) {
 const request=(route,data)=>fetch(base+route,{
  method:data?"POST":"GET",headers:data?{"Content-Type":"application/json"}:{},
  body:data?JSON.stringify(data):undefined,signal,cache:"no-store",
  credentials:"omit",redirect:"error",
 });
 async function read(route, data) {
  const response = await request(route, data);
  if (!response.ok) {
   if ([408,429,500,502,503,504].includes(response.status)) {
    throw new TypeError("HTTP " + response.status);
   }
   throw new Error("Relay HTTP " + response.status);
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
