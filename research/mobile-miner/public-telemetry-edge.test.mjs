import test from "node:test";
import assert from "node:assert/strict";
import {webcrypto} from "node:crypto";
import {PublicTelemetry} from "./public-telemetry-edge.mjs";

const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const encoder=new TextEncoder();
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const unhex=s=>Uint8Array.from(s.match(/../g),v=>parseInt(v,16));
const sorted=v=>JSON.stringify(Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])));
const DOMAIN="MAXSAVE/public-telemetry/v1\0";
const nonceBytes=n=>{const out=new Uint8Array(8);let v=BigInt(n);for(let i=7;i>=0;i--){out[i]=Number(v&255n);v>>=8n;}return out;};

class MemoryStorage{
 constructor(){this.data=new Map();this.alarm=null;}
 async get(k){return this.data.get(k);}
 async put(k,v){this.data.set(k,structuredClone(v));}
 async delete(keys){for(const k of Array.isArray(keys)?keys:[keys])this.data.delete(k);}
 async getAlarm(){return this.alarm;}
 async setAlarm(v){this.alarm=v;}
 async list({prefix="",startAfter,limit=1000}={}){
  const rows=[...this.data.entries()].filter(([k])=>k.startsWith(prefix)&&(!startAfter||k>startAfter)).sort(([a],[b])=>a.localeCompare(b)).slice(0,limit);
  return new Map(rows.map(([k,v])=>[k,structuredClone(v)]));
 }
 async transaction(fn){
  const copy=new Map(this.data);
  const tx={
   get:async k=>copy.get(k),
   put:async(k,v)=>copy.set(k,structuredClone(v)),
   delete:async keys=>{for(const k of Array.isArray(keys)?keys:[keys])copy.delete(k);}
  };
  const result=await fn(tx);this.data=copy;return result;
 }
}
async function signed(key,rate,timestamp,device="iMac"){
 const report={schema:1,genesis:GENESIS,identity:hex(await webcrypto.subtle.exportKey("raw",key.publicKey)),
  timestamp,rate_milli_hs:rate,device,source:"miner-reported",ledger_authority:false};
 const signature=hex(await webcrypto.subtle.sign("Ed25519",key.privateKey,encoder.encode(DOMAIN+sorted(report))));
 return {report,signature};
}
async function solve(challenge){
 const prefix=unhex(challenge.tag),target=1n<<BigInt(256-challenge.bits);
 for(let nonce=0;nonce<65536;nonce++){
  const input=new Uint8Array(40);input.set(prefix);input.set(nonceBytes(nonce),32);
  const digest=await webcrypto.subtle.digest("SHA-256",input);
  if(BigInt("0x"+hex(digest))<target)return nonce;
 }
 throw Error("nonce budget");
}
async function submit(relay,envelope,origin="https://mobile.example"){
 const raw=JSON.stringify(envelope);
 const challengeResponse=await relay.fetch(new Request(origin+"/telemetry/v1/challenge",{method:"POST",body:raw}));
 const challenge=await challengeResponse.json();
 if(!challengeResponse.ok)throw Error("challenge "+challengeResponse.status);
 const nonce=await solve(challenge);
 return relay.fetch(new Request(origin+"/telemetry/v1/submit",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({raw,challenge,nonce})}));
}

test("public relay is tokenless, signed, hourly, bounded and retains three days",async()=>{
 const storage=new MemoryStorage(),relay=new PublicTelemetry({storage}),origin="https://mobile.example";
 await relay.ready;
 const key=await webcrypto.subtle.generateKey({name:"Ed25519"},false,["sign","verify"]);
 const original=Date.now,now=Math.floor(original()/1000);
 try{
  const descriptor=await (await relay.fetch(new Request(origin+"/telemetry/v1/descriptor"))).json();
  assert.equal(descriptor.descriptor.origin,origin);
  assert.equal(descriptor.descriptor.genesis,GENESIS);
  const relayPublic=await webcrypto.subtle.importKey("raw",unhex(relay.config.publicKey),"Ed25519",false,["verify"]);
  assert.equal(await webcrypto.subtle.verify("Ed25519",relayPublic,unhex(descriptor.signature),
   encoder.encode("MAXSAVE/telemetry-relay/v1\0"+sorted(descriptor.descriptor))),true);
  const first=await signed(key,456000,now,"iMac");
  const accepted=await submit(relay,first);
  assert.equal(accepted.status,200);
  assert.deepEqual(await accepted.json(),{accepted:true});
  const duplicate=await submit(relay,first);
  assert.equal(duplicate.status,429);
  const page=await (await relay.fetch(new Request(origin+"/telemetry/v1/reports?limit=100"))).json();
  assert.equal(page.observed_identities,1);
  assert.equal(page.active_identities,1);
  assert.equal(page.rate_milli_hs,"456000");
  assert.equal(page.reports.length,1);
  const history=await (await relay.fetch(new Request(origin+"/telemetry/v1/history?identity="+first.report.identity))).json();
  assert.equal(history.samples.length,1);
  assert.equal(history.samples[0].envelope.signature,first.signature);
  Date.now=()=>original()+3600*1000;
  const second=await signed(key,500000,now+3600,"iMac");
  const secondResponse=await submit(relay,second);
  assert.equal(secondResponse.status,200);
  const secondHistory=await (await relay.fetch(new Request(origin+"/telemetry/v1/history?identity="+first.report.identity))).json();
  assert.equal(secondHistory.samples.length,2);
  assert.equal(secondHistory.samples[1].envelope.report.rate_milli_hs,500000);
  assert.equal((await relay.fetch(new Request(origin+"/telemetry/v1/reports?token=secret"))).status,400);
  assert.equal((await relay.fetch(new Request(origin+"/telemetry/v1/reports?address="+ "a".repeat(64)))).status,400);
  assert.equal((await relay.fetch(new Request(origin+"/telemetry/v1/unknown"))).status,404);
 }finally{Date.now=original;}
});

test("public relay rejects invalid signatures and malformed reports before storage",async()=>{
 const storage=new MemoryStorage(),relay=new PublicTelemetry({storage}),origin="https://mobile.example";
 await relay.ready;
 const key=await webcrypto.subtle.generateKey({name:"Ed25519"},false,["sign","verify"]);
 const now=Math.floor(Date.now()/1000),valid=await signed(key,456000,now);
 const forged={...valid,report:{...valid.report,rate_milli_hs:999999}};
 const response=await submit(relay,forged);
 assert.equal(response.status,400);
 const page=await (await relay.fetch(new Request(origin+"/telemetry/v1/reports"))).json();
 assert.equal(page.observed_identities,0);
});


test("wallet filter isolates signed reports, updates index on wallet switch and preserves signed history",async()=>{
 const {signReport,verifyReport}=await import("./public-telemetry-mobile.mjs");
 const storage=new MemoryStorage(),relay=new PublicTelemetry({storage}),origin="https://mobile.example";
 await relay.ready;
 const key=await webcrypto.subtle.generateKey({name:"Ed25519"},false,["sign","verify"]);
 const original=Date.now,now=Math.floor(original()/3600000)*3600+100,a="a".repeat(64),b="b".repeat(64);
 const page=async wallet=>(await (await relay.fetch(new Request(origin+"/telemetry/v1/reports?wallet="+wallet))).json());
 try{
  Date.now=()=>now*1000;
  const first=await signReport(key,456000,now,webcrypto,"iMac",a);
  assert.equal((await submit(relay,first)).status,200);
  assert.equal((await page(a)).observed_identities,1);
  assert.equal((await page(b)).observed_identities,0);
  assert.equal((await page(a)).reports[0].report.wallet,a);
  Date.now=()=>(now+60)*1000;
  const second=await signReport(key,500000,now+60,webcrypto,"iMac",b);
  assert.equal((await submit(relay,second)).status,200);
  assert.equal((await page(a)).observed_identities,0);
  assert.equal((await page(b)).observed_identities,1);
  const history=await (await relay.fetch(new Request(origin+"/telemetry/v1/history?identity="+first.report.identity))).json();
  assert.equal(history.samples.length,2);
  for(const sample of history.samples)assert.equal(await verifyReport(sample.envelope,sample.timestamp,webcrypto),true);
  assert.deepEqual(history.samples.map(x=>x.envelope.report.wallet),[a,b]);
  for(const wallet of [a,b,"c".repeat(64)]){
   const duplicate=await signReport(key,500000,now+61,webcrypto,"iMac",wallet);
   assert.equal((await submit(relay,duplicate)).status,429);
   const url=origin+"/telemetry/v1/history?identity="+first.report.identity+"&wallet="+wallet;
   const scoped=await (await relay.fetch(new Request(url))).json();
   assert.deepEqual(scoped.samples.map(x=>x.envelope.report.wallet),wallet===a||wallet===b?[wallet]:[]);
  }
  const tampered={...second,report:{...second.report,wallet:a}};
  assert.equal((await submit(relay,tampered)).status,400);
  Date.now=()=>original()+4*86400000;
  await relay.alarm();
  assert.equal((await page(b)).observed_identities,0);
  assert.equal(storage.data.has("wallet:"+b+":"+first.report.identity),false);
 }finally{Date.now=original;}
});


test("hourly snapshots share one scan across visitors and wallet filters; 73rd observation rolls over",async()=>{
 const {signReport}=await import("./public-telemetry-mobile.mjs");
 const storage=new MemoryStorage(),relay=new PublicTelemetry({storage}),origin="https://mobile.example";
 await relay.ready;
 const key=await webcrypto.subtle.generateKey({name:"Ed25519"},false,["sign","verify"]);
 const original=Date.now,start=Math.floor(original()/3600000)*3600,wallet="a".repeat(64);
 let scans=0;const list=storage.list.bind(storage);
 storage.list=async options=>{if(options.prefix==="idx:")scans++;return list(options);};
 const snapshot=async suffix=>(await (await relay.fetch(new Request(origin+"/telemetry/v1/snapshot"+suffix))).json());
 try{
  Date.now=()=>start*1000;
  const empty=await snapshot("");assert.equal(empty.observed_identities,0);
  const first=await signReport(key,456000,start,webcrypto,"iMac",wallet);
  assert.equal((await submit(relay,first)).status,200);
  assert.equal((await snapshot("?wallet="+wallet)).active_identities,1);
  // Legacy clients must not bypass the shared snapshot and rescan the index.
  for(let i=0;i<20;i++){
   const response=await relay.fetch(new Request(origin+"/telemetry/v1/reports?wallet="+wallet));
   assert.equal(response.status,200);
   assert.equal((await response.json()).observed_identities,1);
  }
  assert.equal((await relay.fetch(new Request(origin+"/telemetry/v1/reports?limit=1&limit=2"))).status,400);
  assert.equal(scans,1);
  for(let i=1;i<=72;i++){
   const stamp=start+i*3600;Date.now=()=>stamp*1000;
   assert.equal((await submit(relay,await signReport(key,456000+i,stamp,webcrypto,"iMac",wallet))).status,200);
  }
  const page=await snapshot("?wallet="+wallet);
  assert.equal(page.observed_identities,1);
  assert.equal(page.rate_milli_hs,"456072");
  assert.equal((await snapshot("")).observed_identities,1);
  assert.equal(scans,2);
  const history=await (await relay.fetch(new Request(origin+"/telemetry/v1/history?identity="+first.report.identity))).json();
  assert.equal(history.samples.length,72);
  assert.equal(history.samples[0].timestamp,start+3600);
  assert.equal(storage.data.get("history:"+first.report.identity).length,72);
  Date.now=()=>(start+144*3600)*1000;
  await relay.alarm();
  assert.equal((await snapshot("")).observed_identities,0);
  assert.equal(storage.data.has("history:"+first.report.identity),false);
 }finally{Date.now=original;}
});
