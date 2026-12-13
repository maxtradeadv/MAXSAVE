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
 assert.equal(await reporter.offer(457000),true);
 assert.equal(calls,2);
 reporter.close();
 now=130000;
 assert.equal(await reporter.offer(456000),false);
});
