import test from "node:test";
import assert from "node:assert/strict";
import {serialProof} from "./worker-policy.mjs";

test("audit shares mining worker without overwriting responses, including after failure",async()=>{
 const calls=[];
 const hash=serialProof(async id=>{
  calls.push(id);
  await Promise.resolve();
  calls.push(-id);
  if(id===2)throw Error("audit unavailable");
  return id;
 });
 const results=await Promise.allSettled([hash(1),hash(2),hash(3)]);
 assert.deepEqual(calls,[1,-1,2,-2,3,-3]);
 assert.equal(results[0].value,1);
 assert.equal(results[1].status,"rejected");
 assert.equal(results[2].value,3);
});
