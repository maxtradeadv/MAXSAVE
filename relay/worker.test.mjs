import {test} from "node:test";
import assert from "node:assert/strict";
import worker,{validMessage,inspectBlock,DiscoveryRelay} from "./worker.mjs";
import {createHash} from "node:crypto";
const d=b=>createHash("sha256").update(createHash("sha256").update(b).digest()).digest();
const payload=Buffer.from("MAXSAVE discovery testnet v1");
const anchor=Buffer.alloc(112);anchor.write("MSVLOCAL");d(payload).copy(anchor,40);anchor.fill(255,72,104);
const genesis=d(anchor).toString("hex");
test("native discovery header commitment",async()=>{
 const b=Buffer.alloc(112);b.write("MSVLOCAL");d(anchor).copy(b,8);d(Buffer.from("lab")).copy(b,40);b.fill(255,72,104);b[72]=15;
 for(let i=0;i<10000;i++){b.writeBigUInt64BE(BigInt(i),104);if(d(b)[0]<16)break;}
 const raw=Buffer.concat([b,Buffer.from("lab")]);
 assert.equal((await inspectBlock(raw.toString("base64"))).parent,genesis);
 raw[112]^=1;await assert.rejects(inspectBlock(raw.toString("base64")));
});
test("public routes do not require founder token",async()=>{
 const env={ASSETS:{fetch:()=>new Response("PWA")},RELAY:{idFromName:()=>1,get:()=>({fetch:()=>new Response("public")})}};
 assert.equal(await (await worker.fetch(new Request("https://coin.example/"),env)).text(),"PWA");
 assert.equal((await worker.fetch(new Request("https://coin.example/api/blocks"),env)).status,200);
 assert.equal((await worker.fetch(new Request("https://coin.example/v1/discovery"),env)).status,426);
 assert.equal((await worker.fetch(new Request("https://coin.example/v1/discovery",{headers:{Upgrade:"websocket"}}),env)).status,200);
 assert.equal((await worker.fetch(new Request("https://coin.example/api/blocks",{method:"POST"}),env)).status,405);
});
test("database status queries SQL",async()=>{
 let queries=0;
 const sql={exec(){queries++;return {one:()=>({n:0})}}};
 const relay=new DiscoveryRelay({storage:{sql}},{});
 const res=await relay.fetch(new Request("https://coin.example/api/status"));
 const value=await res.json();
 assert.equal(value.database_ok,true);assert.equal(value.genesis,genesis);assert.equal(value.ledger_authority,false);assert.equal(queries,2);assert.equal(value.token_required,false);
});
