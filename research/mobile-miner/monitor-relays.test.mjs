import test from "node:test";
import assert from "node:assert/strict";
import {collect} from "../../scripts/monitor_relays.mjs";
import {createIdentity,signReport} from "./public-telemetry-mobile.mjs";
const urls=["a","b","c","d"].map(host=>"https://"+host+".example/telemetry/v1");
const key=await createIdentity();
const first=await signReport(key,2000,900);
const page={schema:1,genesis:first.report.genesis,source:"miner-reported",ledger_authority:false,
 retention_seconds:259200,observed_at:1000,next_cursor:null,reports:[first]};
test("aggregate public pages, deduplicate and isolate failures",async()=>{
 const items=[page,page,{...page,wallet:"a".repeat(64)},{...page,observed_at:100}];
 const result=await collect(urls,async(url,opts)=>{
  assert.ok(url.endsWith("/snapshot?limit=20"));
  assert.equal(opts.redirect,"error");
  assert.equal(opts.credentials,"omit");
  return Response.json(items.shift());
 },1000);
 assert.equal(result.availableRelays,2);
 assert.equal(result.observedIdentities,1);
 assert.equal(result.reportedMilliHs,"2000");
 assert.equal(result.networkCoverageKnown,false);
});
test("same timestamp different wallet excludes identity",async()=>{
 const second=await signReport(key,2000,900,globalThis.crypto,"Other","b".repeat(64));
 const result=await collect(urls.slice(0,2),async url=>Response.json(
   url.startsWith("https://a.")?page:{...page,reports:[second]}),1000);
 assert.equal(result.conflictingIdentities,1);
 assert.equal(result.observedIdentities,0);
});
test("reject private queries, oversized pages and unavailable sources",async()=>{
 await assert.rejects(collect([urls[0]+"?wallet=a"]));
 await assert.rejects(collect([urls[0],urls[0]]));
 const result=await collect(urls,async()=>new Response(" ".repeat(262145)),1000);
 assert.equal(result.availableRelays,0);
 assert.equal(result.reportedMilliHs,null);
});
test("active totals expire after 76 minutes and exclude duplicates across operators",async()=>{
 const old=await signReport(key,2000,900);
 const recent=await signReport(await createIdentity(),1500,5460);
 const read=now=>collect(urls,async()=>Response.json({...page,observed_at:now,reports:[old,recent]}),now);
 assert.equal((await read(5460)).activeIdentities,2);
 const result=await read(5461);
 assert.equal(result.activeIdentities,1);
 assert.equal(result.activeMilliHs,"1500");
 assert.equal(result.reportedMilliHs,"3500");
});
