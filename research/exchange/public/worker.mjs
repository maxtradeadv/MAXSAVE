// Standalone contract sandbox. No wallet, signing key, chain or outgoing RPC.
const ttl = 30 * 60 * 1000;
const recipient = "sandbox-recipient";
const docs = "https://github.com/maxtradeadv/MAXSAVE/blob/main/research/exchange/SDK.md";
const routes = {"/session":["POST"], "/deposit":["GET"], "/balance":["GET"], "/withdraw":["GET","POST"]};

function reply(status, data) {
  return Response.json({mode:"sandbox", mainnet:false, ...data}, {
    status, headers:{"Cache-Control":"no-store", "X-Content-Type-Options":"nosniff"}
  });
}
const error = (status, message) => reply(status, {error:message});

async function dispatch(request, env) {
  const url = new URL(request.url);
  if (url.protocol !== "https:" || url.search) return error(400, "https_without_query_required");
  const path = url.pathname;
  if (path === "/" && request.method === "GET")
    return reply(200, {service:"MAXSAVE Exchange Sandbox", docs, routes, session_seconds:ttl/1000,
      warning:"Simulated atoms only. No real deposits, signatures or broadcasts."});
  if (!Object.hasOwn(routes, path)) return error(404, "unknown_route");
  if (!routes[path].includes(request.method)) return error(405, "method_not_allowed");
  const key = request.headers.get("CF-Connecting-IP") || "local";
  if (!(await env.LIMIT.limit({key})).success) return error(429, "rate_limited");
  const create = path === "/session";
  let token;
  if (create) {
    if ((request.body && request.headers.get("Content-Length") !== "0") || request.headers.has("Authorization")) return error(400, "empty_request_required");
    if (!(await env.CREATE.limit({key})).success) return error(429, "rate_limited");
    token = Array.from(crypto.getRandomValues(new Uint8Array(32)),
      b => b.toString(16).padStart(2,"0")).join("");
  } else {
    const match = /^Bearer ([a-f0-9]{64})$/.exec(request.headers.get("Authorization") || "");
    if (!match) return error(401, "unauthorized");
    token = match[1];
  }
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token));
  const id = env.SESSIONS.idFromName(Array.from(new Uint8Array(hash)).join("-"));
  let body;
  if (path === "/withdraw" && request.method === "POST") {
    if (!/^application\/json(?:;|$)/i.test(request.headers.get("Content-Type") || ""))
      return error(415, "expected_json");
    const length = request.headers.get("Content-Length");
    if (!length || !/^\d{1,4}$/.test(length) || Number(length)>4096)
      return error(413, "bounded_body_required");
    let obj;
    try { obj = await request.json(); } catch { return error(400, "invalid_json"); }
    if (!obj || Object.keys(obj).sort().join(",") !== "atoms,destination,request_id" ||
        typeof obj.request_id !== "string" || !/^[a-zA-Z0-9_-]{1,96}$/.test(obj.request_id) ||
        !Number.isSafeInteger(obj.atoms) || obj.atoms < 1 || obj.destination !== recipient)
      return error(400, "invalid_withdrawal");
    body = JSON.stringify(obj);
  }
  const result = await env.SESSIONS.get(id).fetch(new Request("https://internal"+path,
    {method:request.method, body}));
  if (create && result.status === 201) return reply(201, {...await result.json(), token});
  return result;
}

export default {
  async fetch(request, env) {
    try { return await dispatch(request, env); }
    catch { return error(503, "sandbox_unavailable"); }
  }
};

export class SandboxSession {
  constructor(ctx) { this.ctx = ctx; }
  async alarm() { await this.ctx.storage.deleteAll(); }
  async fetch(request) {
    const path = new URL(request.url).pathname;
    const input = path === "/withdraw" && request.method === "POST" ? await request.json() : null;
    return this.ctx.blockConcurrencyWhile(async () => {
      const store = this.ctx.storage;
      const state = await store.get("book");
      if (path === "/session") {
        if (state) return error(409, "session_exists");
        const expires_at = Date.now() + ttl;
        await store.setAlarm(expires_at);
        await store.put("book", {expires_at, available_atoms:70, withdrawals:[]});
        return reply(201, {expires_at, destination:recipient, available_atoms:70});
      }
      if (!state || Date.now() >= state.expires_at) return error(401, "invalid_or_expired_session");
      const base = {genesis:null, tip:null, hold:null, expires_at:state.expires_at};
      if (path === "/deposit") return reply(200, {...base, addresses:["sandbox-deposit"],
        deposits:[{key:"sandbox-credit-1", atoms:70, height:null, credited:true}]});
      if (path === "/balance") return reply(200, {...base, available_atoms:state.available_atoms});
      if (!input) return reply(200, {...base, withdrawals:state.withdrawals});
      const {request_id, atoms} = input;
      const previous = state.withdrawals.find(row => row.request_id === request_id);
      if (previous) return previous.atoms === atoms ? reply(200, {request_id, created:false})
        : error(409, "request_conflict");
      if (atoms > state.available_atoms) return error(409, "insufficient_available_funds");
      state.available_atoms -= atoms;
      state.withdrawals.push({request_id, atoms, txid:null, stage:"reserved"});
      await store.put("book", state);
      return reply(201, {request_id, created:true});
    });
  }
}
