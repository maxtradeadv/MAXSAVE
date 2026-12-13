// Signed, pseudonymous public telemetry. It never reads or transmits wallet addresses.
const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const encoder=new TextEncoder();
const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join("");
const canonical=r=>encoder.encode("MAXSAVE/public-telemetry/v1\0"+JSON.stringify(r,Object.keys(r).sort()));
export async function createIdentity(crypto=globalThis.crypto){
  if(!crypto?.subtle) throw new Error("Secure Web Crypto unavailable");
  // Private key non-extractable. Persistence requires a separate IndexedDB adapter.
  return crypto.subtle.generateKey("Ed25519",false,["sign","verify"]);
}
const DEVICES=new Set(["iMac","MacBook","macOS","Windows","Linux","Android","iPhone","iPad","iOS","Other"]);
export async function signReport(identity,rate,stamp=Math.floor(Date.now()/1000),crypto=globalThis.crypto,device="Other"){
  if(!Number.isSafeInteger(rate)||rate<0||rate>1e15||!Number.isSafeInteger(stamp)||stamp<0||!DEVICES.has(device))throw new Error("Invalid report");
  const report={schema:1,genesis:GENESIS,identity:hex(await crypto.subtle.exportKey("raw",identity.publicKey)),timestamp:stamp,rate_milli_hs:rate,device,source:"miner-reported",ledger_authority:false};
  const signature=hex(await crypto.subtle.sign("Ed25519",identity.privateKey,canonical(report)));
  return {report,signature};
}
export async function verifyReport(envelope,now,crypto=globalThis.crypto){
  try{
    if(!envelope||Object.keys(envelope).sort().join(",")!=="report,signature")return false;
    const r=envelope.report;
    if(!r||Object.keys(r).sort().join(",")!=="device,genesis,identity,ledger_authority,rate_milli_hs,schema,source,timestamp")return false;
    if(r.schema!==1||r.genesis!==GENESIS||typeof r.identity!=="string"||!/^[a-f0-9]{64}$/.test(r.identity)||typeof envelope.signature!=="string"||!/^[a-f0-9]{128}$/.test(envelope.signature)||!Number.isSafeInteger(r.timestamp)||Math.abs(now-r.timestamp)>300||!Number.isSafeInteger(r.rate_milli_hs)||r.rate_milli_hs<0||r.rate_milli_hs>1e15||!DEVICES.has(r.device)||r.source!=="miner-reported"||r.ledger_authority!==false)return false;
    const bytes=s=>Uint8Array.from(s.match(/../g),v=>parseInt(v,16));
    const key=await crypto.subtle.importKey("raw",bytes(r.identity),"Ed25519",false,["verify"]);
    return await crypto.subtle.verify("Ed25519",key,bytes(envelope.signature),canonical(r));
  }catch{return false;}
}
export class MobileReporter{
  // Injected delivery adapter, deliberately no public network requests.
  constructor(identity,deliver,{crypto=globalThis.crypto,clock=()=>Date.now(),monotonic=()=>performance.now()}={}){
    this.identity=identity;this.deliver=deliver;this.crypto=crypto;this.clock=clock;this.monotonic=monotonic;this.last=-Infinity;this.busy=false;this.closed=false;this.controller=null;
  }
  async offer(rate){
    if(this.closed||this.busy||!Number.isSafeInteger(rate)||rate<0||rate>1e15||this.monotonic()-this.last<3600000)return false;
    this.last=this.monotonic();this.busy=true;
    const controller=new AbortController();this.controller=controller;
    const timeout=setTimeout(()=>controller.abort(),10000);
    try{
      const envelope=await signReport(this.identity,rate,Math.floor(this.clock()/1000),this.crypto);
      if(this.closed||controller.signal.aborted)return false;
      const accepted=await this.deliver(envelope,controller.signal);
      return !this.closed&&!controller.signal.aborted&&accepted===true;
    }catch{return false;}
    finally{clearTimeout(timeout);this.controller=null;this.busy=false;}
  }
  close(){this.closed=true;this.controller?.abort();}
}
