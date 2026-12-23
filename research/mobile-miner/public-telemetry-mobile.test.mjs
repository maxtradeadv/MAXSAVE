import test from "node:test";
import assert from "node:assert/strict";
import {webcrypto} from "node:crypto";
import {combineSnapshots,currentReports,publicSnapshot,readReplica,createIdentity,signReport,verifyReport,MobileReporter,TelemetryCadence,TelemetryWindow,publishReport,detectDeviceLabel} from "./public-telemetry-mobile.mjs";

test("separate nonextractable identity and signed reports",async()=>{
 const key=await createIdentity(webcrypto);
 assert.equal(key.privateKey.extractable,false);
 const envelope=await signReport(key,456000,1000,webcrypto);
 assert.equal(await verifyReport(envelope,1000,webcrypto),true);
 assert.equal(await verifyReport(envelope,1301,webcrypto),false);
 assert.equal(await verifyReport({...envelope,report:{...envelope.report,rate_milli_hs:999000}},1000,webcrypto),false);
 await assert.rejects(signReport(key,-1,1000,webcrypto));
});

test("mobile reporter opt-in delivery, throttle and independent stop",async()=>{
 const key=await createIdentity(webcrypto);
 let now=0,calls=0;
 const reporter=new MobileReporter(key,async(envelope,signal)=>{
  calls++;
  assert.equal(signal.aborted,false);
  return verifyReport(envelope,1000,webcrypto);
 },{crypto:webcrypto,clock:()=>1000000,monotonic:()=>now});
 assert.equal(await reporter.offer(456000),true);
 assert.equal(await reporter.offer(456000),false);
 now=65000;
 assert.equal(await reporter.offer(457000),false);
 now=3600000;
 assert.equal(await reporter.offer(457000),true);
 assert.equal(calls,2);
 reporter.close();
 now=130000;
 assert.equal(await reporter.offer(456000),false);
});

import {summarizePublicReports,publicMonitorText} from "./public-monitor-model.mjs";

test("public monitor reports deduplicated observations and unknown coverage",async()=>{
 const a=await createIdentity(webcrypto),b=await createIdentity(webcrypto);
 const first=await signReport(a,450000,1000,webcrypto);
 const latest=await signReport(a,456000,1060,webcrypto);
 const other=await signReport(b,300000,1060,webcrypto);
 const bad={...other,report:{...other.report,rate_milli_hs:900000}};
 const value=await summarizePublicReports([[first,other],[latest,other,bad],null],1060,webcrypto);
 assert.equal(value.observedIdentities,2);
 assert.equal(value.reportedMilliHs,756000n);
 assert.equal(value.availableRelays,2);
 assert.equal(value.configuredRelays,3);
 assert.equal(value.rejectedReports,1);
 assert.equal(value.networkCoverageKnown,false);
 assert.equal(value.ledgerAuthority,false);
 assert.equal(publicMonitorText(value).hashrate,"756 H/s");
 const missing=await summarizePublicReports([null],1060,webcrypto);
 assert.equal(publicMonitorText(missing).hashrate,"—");
 const empty=await summarizePublicReports([[]],1060,webcrypto);
 assert.equal(publicMonitorText(empty).hashrate,"0 H/s");
});

test("public monitor excludes conflicting identities and bounds inputs",async()=>{
 const a=await createIdentity(webcrypto);
 const first=await signReport(a,450000,1000,webcrypto);
 const conflict=await signReport(a,999000,1000,webcrypto);
 for(const snapshots of [[[first],[conflict]],[[conflict],[first]]]){
  const value=await summarizePublicReports(snapshots,1000,webcrypto);
  assert.equal(value.observedIdentities,0);
  assert.equal(value.conflictingIdentities,1);
 }
 const latest=await signReport(a,500123,1060,webcrypto);
 const resolved=await summarizePublicReports([[first,conflict],[latest]],1060,webcrypto);
 assert.equal(publicMonitorText(resolved).hashrate,"500,123 H/s");
 const expired=await summarizePublicReports([[first]],1000+72*3600+1,webcrypto);
 assert.equal(expired.rejectedReports,1);
 await assert.rejects(summarizePublicReports(Array(9).fill(null),1000,webcrypto));
 await assert.rejects(summarizePublicReports([Array(2049).fill(first)],1000,webcrypto));
});

import {summarizeDeviceClaims} from "./public-monitor-model.mjs";
test("device attribution is separate from verified delayed rewards and reorgs",async()=>{
 const key=await createIdentity(webcrypto),other=await createIdentity(webcrypto);
 const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join("");
 const address="a".repeat(64), genesis="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
 const id1="b".repeat(64),id2="c".repeat(64),orphan="d".repeat(64);
 async function claim(k,block_id){
   const report={schema:1,genesis,identity:hex(await webcrypto.subtle.exportKey("raw",k.publicKey)),block_id,address};
   const payload=new TextEncoder().encode("MAXSAVE/device-block-claim/v1\0"+JSON.stringify(report,Object.keys(report).sort()));
   return {report,signature:hex(await webcrypto.subtle.sign("Ed25519",k.privateKey,payload))};
 }
 const entries=new Map([
  [genesis,{id:genesis,parent:null,height:0,state:{issued:0n}}],
  [id1,{id:id1,parent:genesis,height:1,timestamp:1000n,state:{issued:0n,pendingMiner:address}}],
  [id2,{id:id2,parent:id1,height:2,timestamp:1060n,state:{issued:34950000n,pendingMiner:address}}],
  [orphan,{id:orphan,parent:id1,height:2,timestamp:1070n,state:{issued:0n,pendingMiner:address}}]
 ]);
 const claims=[await claim(key,id1),await claim(key,id2),await claim(other,orphan)];
 const chain={entries,tip:id2};
 let rows=await summarizeDeviceClaims(chain,address,[],webcrypto);
 assert.equal(rows.length,2);
 assert.equal(rows[1].attribution,"unknown");
 assert.equal(rows[1].rewardAtoms,34950000n);
 rows=await summarizeDeviceClaims(chain,address,claims,webcrypto);
 assert.deepEqual(rows.map(r=>[r.blockId,r.rewardAtoms]),[[id2,null],[id1,34950000n]]);
 assert.equal(rows[1].deviceVerified,false);
 assert.equal(rows[1].ledgerVerified,true);
 rows=await summarizeDeviceClaims(chain,address,[...claims,await claim(other,id1)],webcrypto);
 assert.equal(rows[1].claimedIdentity,null);
 assert.equal(rows[1].rewardAtoms,34950000n);
 chain.tip=orphan;
 rows=await summarizeDeviceClaims(chain,address,claims,webcrypto);
 assert.deepEqual(rows.map(r=>[r.blockId,r.rewardAtoms]),[[orphan,null],[id1,0n]]);
});

import {hourlyRateSeries} from "./public-monitor-model.mjs";
test("three-day hourly rate series preserves gaps and rejects expired or conflicting samples",async()=>{
 const key=await createIdentity(webcrypto);
 const now=3600*1000;
 const recent=await signReport(key,456000,now,webcrypto);
 const previous=await signReport(key,300000,now-7200,webcrypto);
 const expired=await signReport(key,999000,now-72*3600,webcrypto);
 const rows=await hourlyRateSeries([recent,previous,expired,recent],recent.report.identity,now,webcrypto);
 assert.equal(rows.length,72);
 assert.equal(rows.at(-1).rateHs,456);
 assert.equal(rows.at(-2).rateHs,null);
 assert.equal(rows.at(-3).rateHs,300);
 assert.equal(rows[0].timestamp,now-71*3600);
 const conflict=await signReport(key,999000,now,webcrypto);
 assert.equal((await hourlyRateSeries([recent,conflict],recent.report.identity,now,webcrypto)).at(-1).rateHs,null);
});

test("browser public telemetry sends pseudonymous signed reports without wallet data",async()=>{
 const key=await createIdentity(webcrypto),calls=[];
 let tag=null;
 const prefix=bytes=>Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
 const nonceBytes=value=>{const out=new Uint8Array(8);let n=BigInt(value);for(let i=7;i>=0;i--){out[i]=Number(n&255n);n>>=8n;}return out;};
 for(let i=0;i<100000;i++){
  const candidate=i.toString(16).padStart(64,"0");
  const input=new Uint8Array(40);input.set(Uint8Array.from(candidate.match(/../g),v=>parseInt(v,16)));input.set(nonceBytes(0),32);
  const digest=new Uint8Array(await webcrypto.subtle.digest("SHA-256",input));
  if(BigInt("0x"+prefix(digest))<(1n<<246n)){tag=candidate;break;}
 }
 assert.ok(tag);
 const fetchImpl=async(url,init)=>{
  calls.push({url,init});
  if(url.endsWith("/challenge"))return Response.json({epoch:100,bits:10,tag});
  if(url.endsWith("/submit")){
   const body=JSON.parse(init.body),envelope=JSON.parse(body.raw);
   assert.equal(await verifyReport(envelope,100000,webcrypto),true);
   assert.equal(Object.hasOwn(envelope.report,"address"),false);
   return Response.json({accepted:true});
  }
  throw Error("Unexpected route");
 };
 assert.equal(await publishReport(key,456000,"iMac",{crypto:webcrypto,fetchImpl,clock:()=>100000000,maxAttempts:1,relays:["/telemetry/v1"]}),true);
 assert.deepEqual(calls.map(x=>x.url),["/telemetry/v1/challenge","/telemetry/v1/submit"]);
 assert.equal(detectDeviceLabel({platform:"iPhone"}),"iPhone");
});


test("browser telemetry fails over between public relays without blocking mining",async()=>{
 const key=await createIdentity(webcrypto),calls=[];
 const tag="0".repeat(60)+"051e";
 const fetchImpl=async(url,init)=>{
  calls.push(url);
  if(url.startsWith("https://mobile.maxsave.workers.dev/"))return new Response("offline",{status:503});
  if(url.endsWith("/challenge"))return Response.json({epoch:100,bits:10,tag});
  if(url.endsWith("/submit"))return Response.json({accepted:true});
  throw Error("Unexpected route");
 };
 assert.equal(await publishReport(key,123000,"Android",{crypto:webcrypto,fetchImpl,clock:()=>100000000,maxAttempts:8192,
  relays:["https://mobile.maxsave.workers.dev/telemetry/v1","https://coin.maxsave.workers.dev/telemetry/v1"]}),true);
 assert.equal(calls.length,3);
 assert.ok(calls[0].startsWith("https://mobile."));
 assert.ok(calls[1].startsWith("https://coin."));
});

test("mobile success cadence retries failed deliveries with capped backoff",async()=>{
 const key=await createIdentity(webcrypto);
 let now=0,calls=0;
 const reporter=new MobileReporter(key,async(envelope)=>{
  calls++;
  assert.equal(envelope.report.timestamp,Math.floor((1000000+now)/1000));
  return calls>=4;
 },{crypto:webcrypto,clock:()=>1000000+now,monotonic:()=>now});
 assert.equal(await reporter.offer(1000),false);
 now=59999;assert.equal(await reporter.offer(2000),false);
 assert.equal(calls,1);
 now=60000;assert.equal(await reporter.offer(3000),false);
 now+=299999;assert.equal(await reporter.offer(4000),false);
 assert.equal(calls,2);
 now++;assert.equal(await reporter.offer(5000),false);
 now+=899999;assert.equal(await reporter.offer(6000),false);
 assert.equal(calls,3);
 now++;assert.equal(await reporter.offer(7000),true);
 now+=3599999;assert.equal(await reporter.offer(8000),false);
 assert.equal(calls,4);
 now++;assert.equal(await reporter.offer(9000),true);
 reporter.close();
});
test("production mobile telemetry discards pre-sleep and crossing-sleep measurements",()=>{
 let wall=1000000,mono=0;
 const clocks={clock:()=>wall,monotonic:()=>mono};
 const window=new TelemetryWindow(clocks),cadence=new TelemetryCadence(clocks);
 function batch(){
  const w=wall,m=mono;wall+=10000;mono+=10000;
  window.record(20,10000,w,m);
 }
 for(let i=0;i<6;i++)batch();
 assert.equal(window.rate(),2000);
 assert.equal(cadence.begin(),true);cadence.finish(true);
 const w=wall,m=mono;
 wall+=3600000;mono+=1000;
 window.observe();
 window.record(20,1000,w,m);
 assert.equal(window.rate(),null);
 for(let i=0;i<5;i++)batch();
 assert.equal(window.rate(),null);
 batch();assert.equal(window.rate(),2000);
 assert.equal(cadence.begin(),true);
 assert.equal(cadence.begin(),false);
 cadence.finish(false);
 assert.equal(cadence.begin(),false);
});

test("slow relay cannot consume the entire delivery deadline",async t=>{
 const key=await createIdentity(webcrypto),calls=[];
 const timer=globalThis.setTimeout;
 t.mock.method(globalThis,"setTimeout",(callback,ms)=>timer(callback,ms<=7500?5:ms));
 const fetchImpl=async(url,{signal})=>{
  calls.push(url);
  if(calls.length===1)return new Promise((_,reject)=>signal.addEventListener("abort",()=>reject(signal.reason)));
  return new Response(null,{status:503});
 };
 const accepted=await publishReport(key,1000,"Other",{crypto:webcrypto,fetchImpl,relays:["/a","/b"]});
 assert.equal(accepted,false);
 assert.deepEqual(calls,["/a/challenge","/b/challenge"]);
});

test("newest signed wallet report wins and conflicting rates are excluded",async()=>{
 const identity=await createIdentity(webcrypto),wallet="1".repeat(64);
 const sign=(rate,time)=>signReport(identity,rate,time,webcrypto,"Other",wallet);
 const older=await sign(42,900),latest=await sign(44,1000),conflict=await sign(45,1000);
 const forged={...latest,report:{...latest.report,rate_milli_hs:9999,timestamp:1001}};
 const read=reports=>currentReports(reports,wallet,1001,7200,webcrypto);
 assert.deepEqual(await read([older,latest,latest,forged]),[latest]);
 assert.deepEqual(await read([conflict,latest,older,latest]),[]);
 assert.deepEqual(await currentReports([latest],"2".repeat(64),1001,7200,webcrypto),[]);
});

test("wallet and identity lookups do not leak to fallback replicas",async()=>{
 for(const path of ["monitor-history?period=24h&wallet=test","/history?identity=test","/snapshot?wallet=test"]){
  const calls=[];
  await assert.rejects(readReplica(["https://a.example/","https://b.example/"],path,{},async(url,options)=>{
   calls.push([url,options.credentials,options.referrerPolicy]);
   return new Response(null,{status:503});
  }),/503/);
  assert.deepEqual(calls,[["https://a.example/"+path,"omit","no-referrer"]]);
 }
});

test("public snapshot falls back after validation error and respects cancellation",async()=>{
 const ctl=new AbortController(),calls=[];
 const result=await publicSnapshot(["first","second"],ctl.signal,async route=>{
  calls.push(route);
  if(route==="first")throw Error("wrong network");
  return 12;
 });
 assert.equal(result,12);
 assert.deepEqual(calls,["first","second"]);
 ctl.abort();
 await assert.rejects(publicSnapshot(["first"],ctl.signal,assert.fail),{name:"AbortError"});
});

test("local telemetry union deduplicates across relays and ignores unsigned totals",async()=>{
 const a=await createIdentity(webcrypto),b=await createIdentity(webcrypto),wallet="a".repeat(64);
 const sign=(key,rate)=>signReport(key,rate,10000,webcrypto,"Other",wallet);
 const first=await sign(a,10),second=await sign(b,20);
 const page=(reports,extra={})=>JSON.stringify({schema:1,genesis:first.report.genesis,
  source:"miner-reported",ledger_authority:false,retention_seconds:259200,wallet,reports,
  next_cursor:null,rate_milli_hs:"987654321",...extra});
 const read=pages=>combineSnapshots(pages,10000,webcrypto);
 assert.equal((await combineSnapshots([page([first])],14560,webcrypto)).valid_identities,1);
 assert.equal((await combineSnapshots([page([first])],14561,webcrypto)).valid_identities,0);
 const restarted=await signReport(a,15,14621,webcrypto,"Other",wallet);
 assert.equal((await combineSnapshots([page([first,restarted])],14621,webcrypto)).rate_milli_hs,"15");
 const union=await read([page([first]),page([first,second],{next_cursor:wallet})]);
 assert.equal(union.valid_identities,2);
 assert.equal(union.rate_milli_hs,"30");
 assert.equal(union.more_pages_advertised,true);
 const dispute=await read([page([first,second]),page([await sign(a,99)])]);
 assert.equal(dispute.rate_milli_hs,"20");
 await assert.rejects(read([page([first]),page([],{wallet:"b".repeat(64)})]));
 await assert.rejects(read(Array(5).fill(page([]))));
});
