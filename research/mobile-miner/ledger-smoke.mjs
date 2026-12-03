import fs from "node:fs";
import assert from "node:assert/strict";
import {HeaderChain,unhex,decode,hex} from "./header-chain.mjs";
import {nextLedger,balance,payload} from "./ledger.mjs";
const rows=JSON.parse(fs.readFileSync(process.argv[2],"utf8")).rows;
let expected;
const chain=await HeaderChain.create(async(key)=>{assert.equal(hex(key),expected);return new Uint8Array(32);},nextLedger);
for(const row of rows){
 expected=row.key;
 const raw=unhex(row.raw),e=await chain.accept(raw,unhex(row.payload),decode(raw).timestamp);
 assert.equal(e.state.issued.toString(),row.issued);
 assert.equal(e.state.pendingMiner,row.pending);
 assert.equal(e.state.coins.size,row.coins);
 const bal=balance(e,"11".repeat(32));
 assert.equal(bal.total.toString(),row.balance);
 assert.equal(bal.spendable.toString(),row.spendable);
}
const enc=new TextEncoder();
assert.throws(()=>payload(enc.encode(JSON.stringify(["11".repeat(32),1,[]]))));
assert.throws(()=>payload(enc.encode('["'+"11".repeat(32)+'", 0,[]]')));
console.log("PASS: "+rows.length+" desktop ledger states, reward settlement and spendable balances (mock proof, empty transactions)");
