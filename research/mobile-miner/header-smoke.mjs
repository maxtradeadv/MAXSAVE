import assert from "node:assert/strict";
import fs from "node:fs";
import {HeaderChain,hex,unhex,decode} from "./header-chain.mjs";
const v=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
let expectedKey;
const c=await HeaderChain.create(async(key,raw)=>{assert.equal(hex(key),expectedKey);return new Uint8Array(32);});
assert.equal(c.id,v.genesis);
for(const row of v.rows){
 expectedKey=row.key;
 const raw=unhex(row.raw),payload=unhex(row.payload);
 const e=await c.accept(raw,payload,decode(raw).timestamp);
 assert.equal(e.id,row.id);assert.equal(e.work.toString(),row.work);assert.equal(e.height,row.height);assert.equal(c.tip,row.id);
}
const last=v.rows.at(-1),raw=unhex(last.raw),payload=unhex(last.payload);
await assert.rejects(c.accept(raw,new Uint8Array([1]),decode(raw).timestamp),/commitment/);
await assert.rejects(c.accept(raw,payload,0n),/future/);
const bad=raw.slice();bad[0]=0;
await assert.rejects(c.accept(bad,payload,decode(raw).timestamp),/format/);
assert.equal((await c.accept(raw,payload,decode(raw).timestamp)).id,last.id);
const rejected=await HeaderChain.create(async()=>new Uint8Array(32).fill(255));
const first=v.rows[0],firstRaw=unhex(first.raw);
await assert.rejects(rejected.accept(firstRaw,unhex(first.payload),decode(firstRaw).timestamp),/proof/);
assert.equal(rejected.entries.size,1);
console.log("PASS: "+v.rows.length+" desktop header vectors, epoch keys, cumulative work and rejection checks (mock proof)");
