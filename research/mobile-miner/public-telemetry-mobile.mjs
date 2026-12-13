// Signed public telemetry. Schema 2 includes only the public mining address, never wallet secrets.
const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const encoder=new TextEncoder();
const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,"0")).join("");
const canonical=r=>encoder.encode("MAXSAVE/public-telemetry/v1\0"+JSON.stringify(r,Object.keys(r).sort()));
export async function createIdentity(crypto=globalThis.crypto){
  if(!crypto?.subtle) throw new Error("Secure Web Crypto unavailable");
  // Private key non-extractable. public-device-local persists it in IndexedDB.
  return crypto.subtle.generateKey("Ed25519",false,["sign","verify"]);
}
const DEVICES=new Set(["iMac","MacBook","macOS","Windows","Linux","Android","iPhone","iPad","iOS","Other","Desktop"]);
export async function signReport(identity,rate,stamp=Math.floor(Date.now()/1000),crypto=globalThis.crypto,device="Other",wallet=null){
  if(!Number.isSafeInteger(rate)||rate<0||rate>1e15||!Number.isSafeInteger(stamp)||stamp<0||!DEVICES.has(device))throw new Error("Invalid report");
  const report={schema:1,genesis:GENESIS,identity:hex(await crypto.subtle.exportKey("raw",identity.publicKey)),timestamp:stamp,rate_milli_hs:rate,device,source:"miner-reported",ledger_authority:false};
  if(wallet!==null){
    if(typeof wallet!=="string"||!/^[a-f0-9]{64}$/.test(wallet))throw Error("Invalid public mining address");
    report.schema=2;report.wallet=wallet;
  }
  const signature=hex(await crypto.subtle.sign("Ed25519",identity.privateKey,canonical(report)));
  return {report,signature};
}
export async function verifyReport(envelope,now,crypto=globalThis.crypto){
  try{
    if(!envelope||Object.keys(envelope).sort().join(",")!=="report,signature")return false;
    const r=envelope.report;
    if(!r||![1,2].includes(r.schema)||Object.keys(r).sort().join(",")!==("device,genesis,identity,ledger_authority,rate_milli_hs,schema,source,timestamp"+(r.schema===2?",wallet":"")))return false;
    if(r.schema===2&&(typeof r.wallet!=="string"||!/^[a-f0-9]{64}$/.test(r.wallet)))return false;
    if(!Number.isSafeInteger(now)||r.timestamp<0||r.genesis!==GENESIS||typeof r.identity!=="string"||!/^[a-f0-9]{64}$/.test(r.identity)||typeof envelope.signature!=="string"||!/^[a-f0-9]{128}$/.test(envelope.signature)||!Number.isSafeInteger(r.timestamp)||Math.abs(now-r.timestamp)>300||!Number.isSafeInteger(r.rate_milli_hs)||r.rate_milli_hs<0||r.rate_milli_hs>1e15||!DEVICES.has(r.device)||r.source!=="miner-reported"||r.ledger_authority!==false)return false;
    const bytes=s=>Uint8Array.from(s.match(/../g),v=>parseInt(v,16));
    const key=await crypto.subtle.importKey("raw",bytes(r.identity),"Ed25519",false,["verify"]);
    return await crypto.subtle.verify("Ed25519",key,bytes(envelope.signature),canonical(r));
  }catch{return false;}
}

export function detectDeviceLabel(nav=globalThis.navigator){
  const value=String(nav?.userAgentData?.platform||nav?.platform||nav?.userAgent||"").toLowerCase();
  if(/iphone/.test(value))return "iPhone";
  if(/ipad/.test(value))return "iPad";
  if(/android/.test(value))return "Android";
  if(/mac/.test(value))return "macOS";
  if(/win/.test(value))return "Windows";
  if(/linux/.test(value))return "Linux";
  return "Other";
}
const nonceBytes=value=>{
  const out=new Uint8Array(8);let n=BigInt(value);
  for(let i=7;i>=0;i--){out[i]=Number(n&255n);n>>=8n;}
  return out;
};
const fromHex=value=>Uint8Array.from(value.match(/../g),part=>parseInt(part,16));
export async function publishReport(identity,rate,device=detectDeviceLabel(),{
  crypto=globalThis.crypto,fetchImpl=globalThis.fetch,clock=()=>Date.now(),maxAttempts=8192,wallet=null,
  relays=["/telemetry/v1","https://coin.maxsave.workers.dev/telemetry/v1"]
}={}){
  if(typeof fetchImpl!=="function"||!Number.isSafeInteger(maxAttempts)||maxAttempts<1||maxAttempts>65536||!Array.isArray(relays)||!relays.length||relays.length>4)throw new Error("Telemetry transport unavailable");
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
  try{
    const envelope=await signReport(identity,rate,Math.floor(clock()/1000),crypto,device,wallet);
    const raw=JSON.stringify(envelope);let accepted=0;
    for(const base of relays){
      if(controller.signal.aborted)break;
      try{
        const challengeResponse=await fetchImpl(base+"/challenge",{method:"POST",body:raw,
          headers:{"Content-Type":"application/json"},cache:"no-store",credentials:"omit",redirect:"error",signal:controller.signal});
        if(!challengeResponse.ok)continue;
        const challenge=await challengeResponse.json();
        if(!challenge||challenge.bits!==10||!Number.isSafeInteger(challenge.epoch)||typeof challenge.tag!=="string"||!/^[a-f0-9]{64}$/.test(challenge.tag))continue;
        const prefix=fromHex(challenge.tag),target=1n<<BigInt(256-challenge.bits);
        let nonce=null;
        for(let i=0;i<maxAttempts;i++){
          if(controller.signal.aborted)break;
          const input=new Uint8Array(40);input.set(prefix);input.set(nonceBytes(i),32);
          const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",input));
          if(BigInt("0x"+hex(digest))<target){nonce=i;break;}
        }
        if(nonce===null)continue;
        const response=await fetchImpl(base+"/submit",{method:"POST",
          headers:{"Content-Type":"application/json"},body:JSON.stringify({raw,challenge,nonce}),
          cache:"no-store",credentials:"omit",redirect:"error",signal:controller.signal});
        if(!response.ok)continue;
        const result=await response.json();
        if(result?.accepted===true)accepted++;
      }catch{
        // Each relay is independent; a failure must not block the next destination.
      }
    }
    return accepted>0;
  }finally{clearTimeout(timer);}
}

export class MobileReporter{
  // Injected test adapter. Production mining uses publishReport with bounded relay failover.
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
