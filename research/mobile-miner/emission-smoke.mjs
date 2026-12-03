import assert from "node:assert/strict";
import fs from "node:fs";
import {CAP,schedule,reward,calendarReward,calendarBudget} from "./emission.mjs";
const rows=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
for(const [kind,args,expected] of rows){
 const a=args.map((x,i)=>x===null?null:i===2&&kind!=="budget"?Number(x):BigInt(x));
 const actual=kind==="legacy"?reward(...a):kind==="calendar"?calendarReward(...a):[calendarBudget(...a)];
 assert.deepEqual(actual.map(x=>typeof x==="bigint"?String(x):x),expected,[kind,...args].join(" "));
 if(kind!=="budget"){assert.ok(actual[2]>=0n&&actual[2]<=a[0]-a[3]);assert.ok(actual[2]<=actual[1]);}
}
assert.equal(schedule(CAP).reduce((a,b)=>a+b.budget,0n),CAP);
assert.throws(()=>reward(CAP,1n,100,0n));
assert.throws(()=>calendarReward(CAP,1n,99,CAP+1n));
console.log("PASS: "+rows.length+" exact desktop emission vectors across 99 years");
