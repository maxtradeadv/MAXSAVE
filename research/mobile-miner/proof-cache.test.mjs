import assert from "node:assert/strict";
import {test} from "node:test";
import {cachedProofVerifier} from "./proof-cache.mjs";
import {bytes,concat,sha} from "./header-chain.mjs";

test("proof cache authenticates the exact digest, header, key, genesis and revision",async()=>{
 const secret=await crypto.subtle.generateKey({name:"HMAC",hash:"SHA-256"},false,["sign","verify"]);
 const rows=new Map(),storage={proof:async id=>rows.get(id),rememberProof:async row=>rows.set(row.id,row)};
 const encoder=new TextEncoder(),zero=new Uint8Array(32),key=new Uint8Array(32);
 const raw=concat(encoder.encode("MSVPOW02"),zero,await sha(new Uint8Array()),
  bytes((1n<<255n)-1n,32),bytes(1n,8),bytes(0n,8));
 let calls=0;
 const compute=async()=>{calls++;return new Uint8Array(32);};
 const verify=cachedProofVerifier(storage,secret,"genesis","revision-1");
 await verify(key,raw,compute);
 await verify(key,raw,compute);
 assert.equal(calls,1);
 const row=[...rows.values()][0];
 row.digest[31]=7;
 await verify(key,raw,compute);
 assert.equal(calls,2);
 const changedKey=key.slice();changedKey[0]=1;
 await verify(changedKey,raw,compute);
 const changedHeader=raw.slice();changedHeader[119]=1;
 await verify(key,changedHeader,compute);
 await cachedProofVerifier(storage,secret,"genesis","revision-2")(key,raw,compute);
 await cachedProofVerifier(storage,secret,"other","revision-1")(key,raw,compute);
 assert.equal(calls,6);
});
