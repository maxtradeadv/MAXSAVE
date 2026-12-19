// Pure policy and pair handling shared by production loop and regression tests.
export function dualAllowed(optIn,memory,cores){return optIn===true&&Number.isFinite(memory)&&memory>=4&&Number.isInteger(cores)&&cores>=4;}
export function keepDual(singleCount,singleMs,dualCount,dualMs){return dualCount<8||(singleMs>0&&dualMs>0&&dualCount/dualMs>=1.10*singleCount/singleMs);}
export async function proofPair(primary,secondary){
 const pair=await Promise.allSettled([Promise.resolve().then(primary),Promise.resolve().then(secondary)]);
 if(pair[0].status!=="fulfilled")throw pair[0].reason;
 return {primary:pair[0].value,secondary:pair[1].status==="fulfilled"?pair[1].value:null};
}

// A proof worker has one message handler. Audit and mining must take turns.
export function serialProof(prove){
 let tail=Promise.resolve();
 return (...args)=>{
  const proof=tail.then(()=>prove(...args));
  tail=proof.then(()=>{},()=>{});
  return proof;
 };
}
