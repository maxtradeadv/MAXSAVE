// Private, bounded Discovery pilot relay. No ledger authority or wallet API.
const MAX_CLIENTS = 8;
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
export function authorized(request, env) {
  return typeof env.PILOT_TOKEN === "string" && env.PILOT_TOKEN.length >= 32 &&
    request.headers.get("Authorization") === "Bearer " + env.PILOT_TOKEN;
}
export default {
  async fetch(request, env) {
    if (new URL(request.url).pathname !== "/v1/discovery") return new Response("Not found", {status:404});
    if (!authorized(request, env)) return new Response("Unauthorized", {status:401});
    if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") return new Response("WebSocket required", {status:426});
    return env.RELAY.get(env.RELAY.idFromName("discovery-pilot-v1")).fetch(request);
  }
};
export class DiscoveryRelay {
  constructor(ctx, env) { this.ctx = ctx; this.env = env; }
  async fetch(request) {
    if (!authorized(request, this.env)) return new Response("Unauthorized", {status:401});
    if (this.ctx.getWebSockets().length >= MAX_CLIENTS) return new Response("Room full", {status:503});
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    server.serializeAttachment({window: Date.now(), count:0});
    return new Response(null, {status:101, webSocket:client});
  }
  webSocketMessage(ws, message) {
    const now = Date.now();
    let limit = ws.deserializeAttachment() || {window:now,count:0};
    if (now - limit.window >= 60000) limit = {window:now,count:0};
    limit.count++;
    ws.serializeAttachment(limit);
    if (limit.count > 240) { ws.close(1008,"Rate limit"); return; }
    if (!validMessage(message)) { ws.close(1008,"Invalid frame"); return; }
    for (const peer of this.ctx.getWebSockets()) {
      if (peer !== ws) { try { peer.send(message); } catch { /* disconnected */ } }
    }
  }
  webSocketClose(ws, code, reason) { try { ws.close(code, reason); } catch {} }
  webSocketError(ws) { try { ws.close(1011,"Socket error"); } catch {} }
}
