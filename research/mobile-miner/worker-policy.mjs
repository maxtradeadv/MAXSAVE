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

// Hold the writer lock until all async cleanup from run() has finished.
export async function singleMiner(locks,run){
 if(!locks?.request)return run();
 return locks.request("maxsave-mobile-miner-v1",{mode:"exclusive",ifAvailable:true},lock=>{
  if(!lock)throw Error("Mining sudah aktif di tab lain");
  return run();
 });
}

export function sessionBudget(bytes){
 if(!Number.isSafeInteger(bytes)||bytes<0)throw Error("Invalid data limit");
 let used=0;
 const check=()=>{if(bytes&&used>=bytes)throw Error("Batas data sesi tercapai");};
 return {
  check,
  charge(size){
   if(!Number.isSafeInteger(size)||size<0)throw Error("Invalid payload size");
   used+=size;
   if(bytes&&used>bytes)check();
  },
  used:()=>used
 };
}

export async function powerPolicy(nav,signal,onLow){
 if(typeof nav.getBattery!=="function")return;
 try{
  const battery=await nav.getBattery();
  if(signal.aborted)return;
  const update=()=>{if(!signal.aborted&&!battery.charging&&battery.level<=.2)onLow();};
  const events=["chargingchange","levelchange"];
  for(const e of events)battery.addEventListener(e,update);
  signal.addEventListener("abort",()=>{
   for(const e of events)battery.removeEventListener(e,update);
  },{once:true});
  update();
 }catch{/* Battery API unavailable. */}
}
