import {test} from "node:test";
import assert from "node:assert/strict";
import {validMessage, authorized, DiscoveryRelay} from "./worker.mjs";
const genesis = "a".repeat(64);
test("bounded frames and fail closed authentication", () => {
  assert.equal(validMessage(JSON.stringify({type:"want",genesis,locator:[genesis]})),true);
  assert.equal(validMessage(JSON.stringify({type:"want",genesis,locator:[]})),false);
  assert.equal(validMessage(JSON.stringify({type:"block",genesis,data:"A".repeat(90001)})),false);
  assert.equal(authorized(new Request("https://example.com"),{}),false);
  const token = "a".repeat(32);
  assert.equal(authorized(new Request("https://example.com",{headers:{Authorization:"Bearer "+token}}),{PILOT_TOKEN:token}),true);
});
test("relay excludes sender and rejects malformed messages", () => {
  const sent = [];
  const sender = {deserializeAttachment:()=>null,serializeAttachment(){},close(){sent.push("closed")}};
  const receiver = {send(x){sent.push(x)}};
  const relay = new DiscoveryRelay({getWebSockets:()=>[sender,receiver]},{});
  const raw = JSON.stringify({type:"want",genesis,locator:[genesis]});
  relay.webSocketMessage(sender,raw);
  relay.webSocketMessage(sender,"bad");
  assert.deepEqual(sent,[raw,"closed"]);
});
