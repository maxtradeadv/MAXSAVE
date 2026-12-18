// Online ledger rules. Fail closed on unsupported transactions.
// JSON integers are parsed as BigInt to preserve every atom above 2^53.
import {CAP,reward,calendarReward} from "./emission.mjs";
import {sha,hex,unhex,concat,integer} from "./header-chain.mjs";
const enc=new TextEncoder(),dec=new TextDecoder("utf-8",{fatal:true});
const canonicalHex=(s,n)=>typeof s==="string"&&s.length===n*2&&/^[0-9a-f]+$/.test(s);
function encode(v){
 if(typeof v==="bigint")return String(v);
 if(typeof v==="string"&&/^[\x20-\x7e]*$/.test(v))return JSON.stringify(v);
 if(Array.isArray(v))return "["+v.map(encode).join(",")+"]";
 throw Error("unsupported ledger value");
}
// Grammar deliberately limited to the exact types accepted by valid ledger payloads.
function parse(data){
 const s=dec.decode(data);let p=0;
 function value(depth){
  if(depth>8)throw Error("payload depth");
  if(s[p]==="["){
   p++;const a=[];
   if(s[p]==="]"){p++;return a;}
   while(true){a.push(value(depth+1));if(s[p]==="]"){p++;return a;}if(s[p++]!==",")throw Error("invalid list");}
  }
  if(s[p]==='"'){
   const start=p++;while(p<s.length&&s[p]!=='"'){if(s[p]==="\\")p++;p++;}
   if(p>=s.length)throw Error("invalid string");
   return JSON.parse(s.slice(start,++p));
  }
  const m=/^-?(?:0|[1-9][0-9]*)/.exec(s.slice(p));
  if(!m||m[0].length>20)throw Error("invalid integer");
  p+=m[0].length;return BigInt(m[0]);
 }
 const v=value(0);if(p!==s.length||encode(v)!==s)throw Error("noncanonical ledger payload");
 return v;
}
export function payload(data){
 const v=parse(data);
 if(!Array.isArray(v)||v.length!==3||!canonicalHex(v[0],32)||v[1]!==0n||!Array.isArray(v[2]))throw Error("invalid ledger payload");
 return v;
}
async function apply(coins,tx,height,genesis,policy){
 const versioned=Array.isArray(tx)&&tx.length===2&&tx[0]===2n;
 if(versioned){
  if(!policy||genesis!==policy.genesis||height<policy.activationHeight)throw Error("version 2 inactive");
  tx=tx[1];
 }
 if(!Array.isArray(tx)||tx.length!==3)throw Error("invalid transaction");
 const [inputs,outputs,sigs]=tx;
 let ids,signatures;
 if(typeof inputs==="string"){ids=[inputs];signatures=[sigs];}
 else if(Array.isArray(inputs)&&inputs.length>=2&&inputs.length<=128&&Array.isArray(sigs)&&sigs.length===inputs.length){ids=inputs;signatures=sigs;}
 else throw Error("invalid inputs");
 if(ids.some(x=>typeof x!=="string")||new Set(ids).size!==ids.length)throw Error("duplicate or invalid input");
 const sources=ids.map(id=>{const c=coins.get(id);if(!c||height<c.unlock)throw Error("unknown, spent or immature input");return c;});
 if(!Array.isArray(outputs)||!outputs.length)throw Error("invalid outputs");
 const unsigned=enc.encode(encode([inputs,outputs]));
 const domain=versioned?"MAXSAVE-RESEARCH-TX-v2\0":"MSVLOCAL-SIGNED-SPEND-v1\0";
 const msg=concat(enc.encode(domain),unhex(genesis),unsigned);
 const txid=hex(await sha(await sha(msg))),created=new Map();let total=0n;
 for(const [i,out] of outputs.entries()){
  if(!Array.isArray(out)||out.length!==2||!(versioned?policy.validOwner(out[0]):canonicalHex(out[0],32))||typeof out[1]!=="bigint"||out[1]<=0n||out[1]>CAP)throw Error("invalid output");
  const id=txid+":"+i;if(coins.has(id))throw Error("output collision");
  created.set(id,{owner:out[0],atoms:out[1],unlock:height});total+=out[1];
 }
 if(total!==sources.reduce((a,c)=>a+c.atoms,0n))throw Error("unbalanced transaction");
 for(let i=0;i<sources.length;i++){
  if(versioned){
   if(!await policy.verify(sources[i].owner,signatures[i],unsigned))throw Error("invalid version 2 witness");
   continue;
  }
  if(!canonicalHex(signatures[i],64))throw Error("invalid signature");
  const owner=unhex(sources[i].owner),signature=unhex(signatures[i]);
  if(policy?.verifyLegacy){
   if(!await policy.verifyLegacy(owner,signature,msg))throw Error("invalid signature");
  }else{
   const key=await crypto.subtle.importKey("raw",owner,{name:"Ed25519"},false,["verify"]);
   if(!await crypto.subtle.verify({name:"Ed25519"},key,signature,msg))throw Error("invalid signature");
  }
 }
 for(const id of ids)coins.delete(id);
 for(const [id,c] of created)coins.set(id,c);
}
export async function nextLedger(chain,parent,data,id,policy){
 const [miner,,transactions]=payload(data);
 const previous=parent.state,coins=new BranchCoins(previous?.coins),height=parent.height+1;
 let issued=previous?previous.issued:0n;
 for(const tx of transactions)await apply(coins,tx,height,chain.id,policy);
 if(previous){
  const digest=await sha(concat(enc.encode("MSV-V2-REWARD\0"),unhex(id)));
  const bucket=Number(integer(digest)*100n>>256n);
  const result=parent.timestamp>=1795647480n||parent.height>=1024
   ?calendarReward(CAP,chain.elapsed(parent),bucket,issued,BigInt(parent.height))
   :reward(CAP,BigInt(parent.height),bucket,issued);
  const paid=result[2];
  if(paid){coins.set(id+":reward",{owner:previous.pendingMiner,atoms:paid,unlock:height+2});issued+=paid;}
 }
 return {issued,coins,pendingMiner:miner};
}
export function balance(entry,address,policy){
 if(!(policy?policy.validOwner(address):canonicalHex(address,32)))throw Error("invalid address");
 let total=0n,spendable=0n;
 for(const c of entry.state?.coins.values()||[]){if(c.owner===address){total+=c.atoms;if(c.unlock<=entry.height+1)spendable+=c.atoms;}}
 return {total,spendable};
}

// Advisory packages only. Reuse the exact existing ledger validator; commit whole packages.
export async function selectPackages(parent,candidates,genesis,miner,policy){
 let coins=new Map(parent.state?.coins||[]),selected=[];
 for(const raw of candidates.slice(0,64)){
  try{
   if(!(raw instanceof Uint8Array)||raw.length>65536)continue;
   const pack=parse(raw);if(!Array.isArray(pack)||!pack.length||pack.length>256)continue;
   const trial=new Map(coins);
   for(const tx of pack)await apply(trial,tx,parent.height+1,genesis,policy);
   if(enc.encode(encode([miner,0n,selected.concat(pack)])).length>65536)continue;
   coins=trial;selected=selected.concat(pack);
  }catch{ /* invalid or conflicting package: never mutate the verified parent */ }
 }
 return enc.encode(encode([miner,0n,selected]));
}

// Persistent AVL index. Each block owns its root and changed keys. Updates
// rebuild only the search path, so a fork never mutates its parent's coins.
const depth=n=>n?.depth??0;
function node(key,value,left,right){
 return {key,value,left,right,depth:1+Math.max(depth(left),depth(right))};
}
function rotateLeft(n){
 const r=n.right;
 return node(r.key,r.value,node(n.key,n.value,n.left,r.left),r.right);
}
function rotateRight(n){
 const l=n.left;
 return node(l.key,l.value,l.left,node(n.key,n.value,l.right,n.right));
}
function update(n,key,value){
 if(!n)return value===undefined?null:node(key,value,null,null);
 let {left,right}=n;
 if(key<n.key)left=update(left,key,value);
 else if(key>n.key)right=update(right,key,value);
 else{
  if(value!==undefined)return node(key,value,left,right);
  if(!left)return right;
  if(!right)return left;
  n=right;
  while(n.left)n=n.left;
  right=update(right,n.key,undefined);
 }
 if(depth(left)>depth(right)+1){
  if(depth(left.right)>depth(left.left))left=rotateLeft(left);
  return rotateRight(node(n.key,n.value,left,right));
 }
 if(depth(right)>depth(left)+1){
  if(depth(right.left)>depth(right.right))right=rotateRight(right);
  return rotateLeft(node(n.key,n.value,left,right));
 }
 return node(n.key,n.value,left,right);
}
function* ordered(n){
 if(!n)return;
 yield* ordered(n.left);
 yield [n.key,n.value];
 yield* ordered(n.right);
}
export class BranchCoins{
 constructor(previous){
  this.root=null;
  this.size=previous?.size??0;
  if(previous instanceof BranchCoins)this.root=previous.root;
  else if(previous)for(const [key,value] of previous)this.root=update(this.root,key,value);
  this.changed=new Set();
 }
 get(key){
  let n=this.root;
  while(n){
   if(n.key===key)return n.value;
   n=key<n.key?n.left:n.right;
  }
 }
 has(key){return this.get(key)!==undefined;}
 set(key,value){
  if(!this.has(key))this.size++;
  this.root=update(this.root,key,value);
  this.changed.add(key);
  return this;
 }
 delete(key){
  if(!this.has(key))return false;
  this.root=update(this.root,key,undefined);
  this.changed.add(key);
  this.size--;
  return true;
 }
 [Symbol.iterator](){return ordered(this.root);}
 *keys(){for(const [key] of this)yield key;}
 *values(){for(const [,value] of this)yield value;}
}
