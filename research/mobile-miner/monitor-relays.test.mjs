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
test("unsigned changes cannot replace valid samples or count as operator agreement",async()=>{
 const stamp=await signReport(key,2800,901);
 const tampered={...stamp,report:{...stamp.report,rate_milli_hs:1}};
 const peers=[[first],[tampered],[first]];
 const result=await collect(urls.slice(0,3),async url=>{
  const index=urls.findIndex(base=>url.startsWith(base+"/"));
  return Response.json({...page,reports:peers[index]});
 },1000,{operators:["a","b","c"],minOperators:2,maxMilliHs:2500});
 assert.equal(result.rejectedReports,1);
 assert.equal(result.activeMilliHs,"2000");
 assert.equal(result.screening.milliHs,"2000");
 assert.equal(result.conflictingIdentities,0);
 const thin=await collect(urls.slice(0,2),async url=>Response.json(
  {...page,reports:url.startsWith(urls[0]+"/")?[first]:[tampered]}),1000,
  {operators:["a","b"],minOperators:2});
 assert.equal(thin.screening.identities,0);
 assert.equal(thin.screening.insufficientOperators,1);
});
test("wallet filter stays local and cannot hide a conflicting or newer report",async()=>{
 const wallet="a".repeat(64),other="b".repeat(64);
 const signed=(pub,stamp)=>signReport(key,2000,stamp,globalThis.crypto,"Other",pub);
 const mine=await signed(wallet,900);
 const conflict=await signed(other,900);
 const newer=await signed(other,901);
 const requests=[];
 const read=async reports=>collect(urls.slice(0,reports.length),async (url,options)=>{
  requests.push({url,options});
  return Response.json({...page,reports:[reports.shift()]});
 },1000,{localWallet:wallet});
 const one=await read([mine,mine]);
 assert.equal(one.scope,"sampled-wallet");
 assert.equal(one.activeIdentities,1);
 assert.equal(one.activeMilliHs,"2000");
 assert.equal((await read([mine,conflict])).conflictingIdentities,1);
 assert.equal((await read([mine,conflict])).activeIdentities,0);
 assert.equal((await read([mine,newer])).activeIdentities,0);
 assert.ok(requests.every(({url,options})=>url.endsWith("/snapshot?limit=20")&&
   !url.includes(wallet)&&!options.body&&!options.headers));
 assert.ok(!JSON.stringify(one).includes(wallet));
 await assert.rejects(collect(urls,assert.fail,1000,{localWallet:"invalid"}),/policy/);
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

test("screening counts operators for the latest matching report and preserves raw totals",async()=>{
 const policy={operators:["a","a","b","c"],minOperators:2,maxMilliHs:3000};
 const high=await signReport(await createIdentity(),3001,900);
 const newer=await signReport(key,2100,901);
 const read=async rows=>collect(urls,async()=>Response.json({...page,reports:rows.shift()}),1000,policy);
 const mirrored=await read([[first,high],[first],[high],[]]);
 assert.deepEqual(mirrored.screening,{minOperators:2,maxMilliHs:3000,aboveLimit:1,
  insufficientOperators:1,identities:0,milliHs:"0"});
 assert.equal(mirrored.activeMilliHs,"5001");
 assert.equal((await read([[first],[first],[first],[newer]])).screening.identities,0);
 assert.equal((await read([[first],[],[first],[]])).screening.milliHs,"2000");
 assert.equal((await collect(urls,async()=>{throw Error();},1000,policy)).screening.milliHs,null);
 let calls=0;
 await assert.rejects(collect(urls,()=>calls++,1000,{...policy,minOperators:4}),/policy/);
 assert.equal(calls,0);
});

test("opt-in hourly cache preserves signed expiry and rejects old hours or future clocks",async()=>{
 const stamp=await signReport(key,2000,1000);
 const read=observed_at=>collect([urls[0]],async()=>Response.json({...page,reports:[stamp],observed_at}),6000,{hourlyCache:true});
 const ok=await read(3600);
 assert.equal(ok.cachedOverFiveMinutes,1);
 assert.equal(ok.observedIdentities,1);
 assert.equal(ok.activeIdentities,0);
 assert.equal((await read(3599)).availableRelays,0);
 assert.equal((await read(6301)).availableRelays,0);
});
