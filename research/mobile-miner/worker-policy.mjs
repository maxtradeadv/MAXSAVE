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

// A dormant tab may miss the election. Fence it out on its next batch.
// Leave the random generation in place so cleanup cannot erase a newer owner.
async function fencedRun(run,requireStorage,onLost){
 const key="maxsave-mobile-generation-v1";
 const id=crypto.getRandomValues(new Uint32Array(4)).join("-");
 let store;
 try{
  store=window.localStorage;
  store.setItem(key,id);
 }catch{
  if(requireStorage)throw Error("Koordinasi tab tidak tersedia");
  return run();
 }
 const check=()=>{
  if(store.getItem(key)!==id)throw Error("Mining sudah aktif di tab lain");
 };
 if(requireStorage)await new Promise(resolve=>setTimeout(resolve,200));
 check();
 const changed=event=>{
  if(event.key!==key&&event.key!==null)return;
  try{check();}catch{onLost?.();}
 };
 window.addEventListener?.("storage",changed);
 try{return await run(check);}
 finally{window.removeEventListener?.("storage",changed);}
}

// Hold the writer lock until all async cleanup from run() has finished.
export async function singleMiner(locks,run,onLost){
 if(!locks?.request){
  // Best effort only: a suspended tab may not answer in time.
  if(typeof window==="undefined")return run();
  if(typeof BroadcastChannel!=="function")return fencedRun(run,true,onLost);
  let channel;
  try{channel=new BroadcastChannel("maxsave-mobile-miner-v1");}catch{return fencedRun(run,true,onLost);}
  try{
   const id=crypto.getRandomValues(new Uint32Array(4)).join("-");
   let busy=false,running=false;
   channel.onmessage=({data})=>{
    if(data?.busy===id)busy=true;
    if(typeof data?.probe==="string"&&data.probe.length<=48){
     if(running||id<data.probe)channel.postMessage({busy:data.probe});
     else busy=true;
    }
   };
   channel.postMessage({probe:id});
   await new Promise(resolve=>setTimeout(resolve,200));
   if(busy)throw Error("Mining sudah aktif di tab lain");
   running=true;
   return await fencedRun(run,false,onLost);
  }finally{channel.close();}
 }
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

export async function powerPolicy(nav,signal,onLow,onConserve=()=>{}){
 if(typeof nav.getBattery!=="function")return;
 try{
  const battery=await nav.getBattery();
  if(signal.aborted)return;
  const update=()=>{
   if(signal.aborted||battery.charging)return;
   if(battery.level<=.2)onLow();
   else if(battery.level<=.3)onConserve();
  };
  const events=["chargingchange","levelchange"];
  for(const e of events)battery.addEventListener(e,update);
  signal.addEventListener("abort",()=>{
   for(const e of events)battery.removeEventListener(e,update);
  },{once:true});
  update();
 }catch{/* Battery API unavailable. */}
}
