// This cache authenticates a locally computed proof digest. Consensus and ledger
// validation still run on every replayed frame.
import {concat,decode,hex,integer,sha} from "./header-chain.mjs";

export function cachedProofVerifier(storage,secret,genesis,revision){
 const domain=new TextEncoder().encode("maxsave-mobile-proof-v1\0"+genesis+"\0"+revision+"\0");
 return async function verify(key,raw,compute){
  const input=concat(domain,key,raw);
  const id=hex(await sha(input));
  try{
   const row=await storage.proof(id);
   if(row?.digest instanceof Uint8Array&&row.digest.length===32&&
      row.tag instanceof ArrayBuffer&&row.tag.byteLength===32&&
      await crypto.subtle.verify("HMAC",secret,row.tag,concat(input,row.digest))){
    return row.digest;
   }
  }catch{
   // A read or authentication failure cannot bypass local RandomX validation.
  }
  const digest=await compute(key,raw);
  if(digest instanceof Uint8Array&&digest.length===32&&integer(digest)<=decode(raw).target){
   try{
    const tag=await crypto.subtle.sign("HMAC",secret,concat(input,digest));
    await storage.rememberProof({id,digest,tag});
   }catch{
    // Proof caching is optional, including on quota or browser storage errors.
   }
  }
  return digest;
 };
}
