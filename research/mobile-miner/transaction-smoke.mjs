import assert from "node:assert/strict";
import fs from "node:fs";
import {nextLedger,selectPackages,payload} from "./ledger.mjs";
import {unhex} from "./header-chain.mjs";
const v=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
const serialize=coins=>[...coins].map(([id,c])=>[id,c.owner,String(c.atoms),c.unlock]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);
for(const test of v.cases){
 const coins=new Map(v.initial.map(([id,owner,atoms,unlock])=>[id,{owner,atoms:BigInt(atoms),unlock}]));
 const parent={height:test.height-1,timestamp:1795647480n,state:{coins,issued:BigInt(v.issued),pendingMiner:v.owner}};
 // At the emission horizon reward is zero; isolate exact transaction behavior.
 const chain={id:v.genesis,elapsed:()=>99n*31556952n};
 const run=()=>nextLedger(chain,parent,unhex(test.payload),"ff".repeat(32));
 if(test.expected===null)await assert.rejects(run,undefined,test.name);
 else {const result=await run();assert.deepEqual(serialize(result.coins),test.expected,test.name);assert.equal(result.issued,BigInt(v.issued));}
 const original=new TextDecoder().decode(unhex(test.payload));
 const first=original.indexOf(",0,");const pack=new TextEncoder().encode(original.slice(first+3,-1));
 const chosen=await selectPackages(parent,[pack,pack],v.genesis,v.owner);
 const [, , txs]=payload(chosen);
 if(test.expected===null)assert.equal(txs.length,0,test.name);
 else {const selected=await nextLedger(chain,parent,chosen,"ff".repeat(32));assert.deepEqual(serialize(selected.coins),test.expected,test.name);}
 assert.deepEqual(serialize(parent.state.coins),v.initial,"parent must remain immutable");
}
console.log("PASS: "+v.cases.length+" signed transaction and rejection vectors");
