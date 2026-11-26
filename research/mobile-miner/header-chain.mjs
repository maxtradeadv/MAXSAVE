// Research-only header verifier. Does NOT validate ledger transactions or authorize mining.
const enc=new TextEncoder();
export const GENESIS_TIME=1795564800n, INITIAL_TARGET=(1n<<242n)-1n, POW_LIMIT=(1n<<248n)-1n;
const YEAR=31556952n,HORIZON=99n*YEAR,ACTIVATION=1795647480n;
const min=(...v)=>v.reduce((a,b)=>a<b?a:b),max=(...v)=>v.reduce((a,b)=>a>b?a:b);
export const hex=b=>Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");
export function unhex(s){if(typeof s!=="string"||! /^(?:[0-9a-f]{2})+$/.test(s))throw Error("invalid hex");return Uint8Array.from(s.match(/../g),x=>parseInt(x,16));}
export const integer=b=>BigInt("0x"+hex(b));
export function bytes(n,size){if(typeof n!=="bigint"||n<0n||n>=1n<<BigInt(size*8))throw Error("integer overflow");return unhex(n.toString(16).padStart(size*2,"0"));}
export function concat(...parts){const out=new Uint8Array(parts.reduce((n,p)=>n+p.length,0));let i=0;for(const p of parts){out.set(p,i);i+=p.length;}return out;}
export async function sha(b){return new Uint8Array(await crypto.subtle.digest("SHA-256",b));}
export async function genesis(){return hex(await sha(enc.encode("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s")));}
export function decode(raw){
 if(!(raw instanceof Uint8Array)||raw.length!==120||hex(raw.slice(0,8))!==hex(enc.encode("MSVPOW02")))throw Error("header format");
 const target=integer(raw.slice(72,104));if(target<1n)throw Error("target");
 return {parent:hex(raw.slice(8,40)),payloadHash:hex(raw.slice(40,72)),target,timestamp:integer(raw.slice(104,112)),nonce:integer(raw.slice(112,120))};
}
export function normalTarget(times,old,limit=POW_LIMIT){
 if(times.length!==61||times.some((t,i)=>i&&t<=times[i-1]))throw Error("history");
 const elapsed=min(14400n,max(900n,times[60]-times[0]));
 return min(limit,max(1n,(old+1n)*elapsed/3600n-1n));
}
export function adaptiveTarget(times,old,limit=POW_LIMIT,desired=60n){
 if(times.length!==11||times.some((t,i)=>i&&t<=times[i-1])||desired<60n||desired>240n)throw Error("history");
 const gaps=times.slice(1).map((t,i)=>min(180n,t-times[i])).sort((a,b)=>a<b?-1:a>b?1:0);
 const elapsed=gaps[1]+gaps.slice(1,-1).reduce((a,b)=>a+b,0n)+gaps[8],base=old+1n;
 return min(limit,max(1n,max((base+1n)/2n,min(base*10n/9n,base*elapsed/(10n*desired)))-1n));
}
export class HeaderChain{
 static async create(hash,nextState=null){if(typeof hash!=="function")throw Error("RandomX required");return new HeaderChain(await genesis(),hash,nextState);}
 constructor(id,hash,nextState=null){this.id=id;this.hash=hash;this.nextState=nextState;this.entries=new Map([[id,{id,parent:null,height:0,timestamp:GENESIS_TIME,target:INITIAL_TARGET,work:0n}]]);this.tip=id;}
 ancestor(id,h){let e=this.entries.get(id);if(!e||!Number.isSafeInteger(h)||h<0||h>e.height)throw Error("ancestor");while(e.height>h)e=this.entries.get(e.parent);return e;}
 elapsed(e){const t=[];for(let i=0;i<11;i++){t.push(e.timestamp);if(!e.height)break;e=this.entries.get(e.parent);}t.sort((a,b)=>a<b?-1:a>b?1:0);return max(0n,t[Math.floor((t.length-1)/2)]-GENESIS_TIME);}
 async context(id){
  const e=this.entries.get(id);if(!e)throw Error("parent");
  const h=e.height,elapsed=this.elapsed(e);let target=e.target;
  const times=n=>Array.from({length:n+1},(_,i)=>this.ancestor(id,h-n+i).timestamp);
  let desired=60n,legacyDesired=60n;
  if(elapsed<HORIZON){const end=(elapsed/YEAR+1n)*YEAR,slots=max(1n,end/60n-BigInt(h));desired=max(60n,min(240n,(end-elapsed)/slots));legacyDesired=max(60n,min(240n,(end-elapsed+slots-1n)/slots));}
  if(h>=80){if(h%10===0)target=adaptiveTarget(times(10),target,POW_LIMIT,desired);}
  else if(h&&h%60===0){target=normalTarget(times(60),target);if((e.timestamp>=ACTIVATION||h>=1024)&&elapsed<HORIZON)target=max(1n,(target+1n)*60n/legacyDesired-1n,max(1n,(e.target+1n)/4n-1n));}
  const anchor=Math.max(0,Math.floor(h/2048)*2048-64);
  const key=await sha(concat(enc.encode("MSV-RANDOMX-KEY-v2\0"),unhex(this.id),bytes(BigInt(anchor),8),unhex(this.ancestor(id,anchor).id)));
  return {target,key};
 }
 async accept(raw,payload,now){
  const h=decode(raw);
  if(!(payload instanceof Uint8Array)||payload.length>65536||hex(await sha(payload))!==h.payloadHash)throw Error("payload commitment");
  if(typeof now!=="bigint"||now<0n||h.timestamp>now+60n)throw Error("future timestamp");
  const p=this.entries.get(h.parent);if(!p||h.timestamp<=p.timestamp)throw Error("parent or timestamp");
  const id=hex(await sha(await sha(raw)));
  if(this.entries.has(id)){if(id===this.id)throw Error("anchor collision");return this.entries.get(id);}
  if(this.entries.size>=10000)throw Error("entry limit");
  const c=await this.context(h.parent);if(c.target!==h.target)throw Error("unexpected target");
  const digest=await this.hash(c.key,raw);
  if(!(digest instanceof Uint8Array)||digest.length!==32||integer(digest)>h.target)throw Error("invalid proof");
  const e={...h,id,height:p.height+1,work:p.work+(1n<<256n)/(h.target+1n)};
  if(this.nextState)e.state=await this.nextState(this,p,payload,id);
  this.entries.set(id,e);if(e.work>this.entries.get(this.tip).work)this.tip=id;return e;
 }
}
