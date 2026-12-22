import test from "node:test";
import assert from "node:assert/strict";
import worker, {SandboxSession} from "./worker.mjs";

function setup() {
  const sessions = new Map();
  const allow = {limit:async () => ({success:true})};
  const env = {CREATE:allow, LIMIT:allow, SESSIONS:{
    idFromName: name => name,
    get(id) {
      if (!sessions.has(id)) {
        let value, tail = Promise.resolve();
        const storage = {
          get:async () => structuredClone(value),
          put:async (_, v) => {value = structuredClone(v);},
          setAlarm:async time => {storage.time = time;},
          deleteAll:async () => {value = undefined;}
        };
        sessions.set(id, new SandboxSession({storage,
          blockConcurrencyWhile(fn) { tail = tail.then(fn); return tail; }
        }));
      }
      return sessions.get(id);
    }
  }};
  async function call(path, token, data) {
    const headers = {};
    if (token) headers.Authorization = "Bearer "+token;
    const body = data && JSON.stringify(data);
    if (body) {
      headers["Content-Type"] = "application/json";
      headers["Content-Length"] = String(Buffer.byteLength(body));
    }
    const req = new Request("https://local"+path, {headers, body,
      method:body || path === "/session" ? "POST" : "GET"});
    const res = await worker.fetch(req, env);
    const result = await res.json();
    assert.equal(result.mainnet, false);
    assert.equal(res.headers.get("cache-control"), "no-store");
    return {status:res.status, ...result};
  }
  return {call, sessions, env};
}

const order = {request_id:"one", destination:"sandbox-recipient", atoms:40};

test("independent sessions, retry, conflict and overspend", async () => {
  const {call} = setup();
  const a = (await call("/session")).token;
  const b = (await call("/session")).token;
  assert.notEqual(a,b);
  assert.equal((await call("/deposit", a)).deposits[0].atoms,70);
  const attempts = await Promise.all([call("/withdraw",a,order), call("/withdraw",a,order)]);
  assert.deepEqual(attempts.map(x=>x.status).sort(), [200,201]);
  assert.equal((await call("/withdraw",a,{...order,atoms:1})).status,409);
  assert.equal((await call("/withdraw",a,{...order,request_id:"two"})).status,409);
  assert.equal((await call("/withdraw",a)).withdrawals.length,1);
  assert.equal((await call("/balance",a)).available_atoms,30);
  assert.equal((await call("/balance",b)).available_atoms,70);
});

test("no arbitrary credit, external destination, or expired access", async () => {
  const {call,sessions,env} = setup();
  const {token,expires_at} = await call("/session");
  const [session] = sessions.values();
  assert.equal(session.ctx.storage.time, expires_at);
  assert.equal((await call("/balance")).status,401);
  assert.equal((await call("/deposit",token,order)).status,405);
  for (const patch of [{atoms:0},{atoms:1.2},{customer:"a"},{destination:"external"}])
    assert.equal((await call("/withdraw",token,{...order,...patch})).status,400);
  await session.ctx.storage.put("book",{expires_at:1});
  assert.equal((await call("/balance",token)).status,401);
  await session.alarm();
  assert.equal((await call("/balance",token)).status,401);
  env.CREATE = {limit:async()=>({success:false})};
  assert.equal((await call("/session")).status,429);
});
