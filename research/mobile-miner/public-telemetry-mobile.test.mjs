import test from "node:test";
import assert from "node:assert/strict";
import {webcrypto} from "node:crypto";
import {createIdentity,signReport,verifyReport,MobileReporter} from "./public-telemetry-mobile.mjs";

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
 const expired=await summarizePublicReports([[first]],1400,webcrypto);
 assert.equal(expired.rejectedReports,1);
 await assert.rejects(summarizePublicReports(Array(9).fill(null),1000,webcrypto));
 await assert.rejects(summarizePublicReports([Array(2049).fill(first)],1000,webcrypto));
});
