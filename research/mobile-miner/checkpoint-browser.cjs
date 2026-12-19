// Isolated IndexedDB round trip. Synthetic ledger state only tests persistence.
module.exports=async function checkResume(page,url){
 const assert=require("node:assert/strict");
 const exerciseAudit=async save=>{
  const {openCache}=await import("./block-cache.mjs");
  const {auditCache}=await import("./chainstate-cache.mjs");
  const db=await openCache("test-audit-repair");
  try{
   const id="0".repeat(64),entries=new Map([[id,{id,height:0}]]);
   let tip=id;
   for(let height=1;height<=60;height++){
    const parent=tip;
    tip=height.toString(16).padStart(64,"0");
    entries.set(tip,{id:tip,parent,height,timestamp:BigInt(height),target:1n,work:BigInt(height),
     state:{issued:BigInt(height),coins:new Map(),pendingMiner:"miner"}});
   }
   const active={id,tip,entries,ancestor:(key,h)=>entries.get(key)};
   const slot=auditCache(db,await db.proofSecret(),id,"revision");
   if(save){
    if(!await slot.save(active))throw Error("audit save");
    const record=await db.checkpoint("chainstate:audit");
    record.data[0]^=1;
    await db.saveCheckpoint(record,"chainstate:audit");
    return;
   }
   const fresh={id,tip:id,entries:new Map([[id,entries.get(id)]])};
   if(await slot.restore(fresh)!==null)throw Error("damaged audit accepted");
   entries.get(tip).state.issued++;
   if(await slot.restore(fresh,active)!==null||fresh.tip!==id)throw Error("modified state accepted");
   entries.get(tip).state.issued--;
   if(await slot.restore(fresh,active)!==60||fresh.tip!==tip)throw Error("receipt recovery failed");
  }finally{db.close();}
 };
 await page.goto(url+"/checkpoint.html");
 await page.evaluate(async()=>{
  const {openCache}=await import("./block-cache.mjs");
  const {chainstateCache}=await import("./chainstate-cache.mjs");
  const db=await openCache("test-resume"),secret=await db.proofSecret();
  try{
   await Promise.all(Array.from({length:259},(_,i)=>db.put({seq:9990+i,id:String(i)})));
   const chain={tip:"b",entries:new Map([["g",{height:0,work:0n}],["b",{
    parent:"g",payloadHash:"hash",timestamp:1n,target:1n,nonce:1n,work:1n,
    state:{issued:0n,coins:new Map(),pendingMiner:"miner"}}]])};
   for(const [base,cursor] of [["/api/v2/",11],["/backup/api/v2/",2285],["https://community.example/api/v2/",42]]){
    if(!await chainstateCache(db,secret,"g","revision",base).save(chain,cursor))throw Error("checkpoint save failed");
   }
  }finally{db.close();}
 });
 await page.evaluate(exerciseAudit,true);
 await page.reload();
 await page.evaluate(exerciseAudit,false);
 const cursors=await page.evaluate(async()=>{
  const {openCache}=await import("./block-cache.mjs");
  const {chainstateCache}=await import("./chainstate-cache.mjs");
  const db=await openCache("test-resume"),secret=await db.proofSecret(),result=[];
  try{
   if((await db.frame(10000)).id!=="10"||await db.countAfter(9989)!==259)throw Error("frame boundary");
   let after=9989;
   for(const size of [128,128,3]){
    const batch=await db.read(after);
    if(batch.length!==size||batch.some((r,i)=>r.seq!==after+i+1))throw Error("frame page");
    after=batch.at(-1).seq;
   }
   for(const base of ["/api/v2/","/backup/api/v2/","https://community.example/api/v2/","https://other.example/api/v2/"]){
    const chain={tip:"g",entries:new Map([["g",{height:0,work:0n}]])};
    result.push([await chainstateCache(db,secret,"g","revision",base).resume(chain),chain.tip]);
   }
   return result;
  }finally{db.close();}
 });
 assert.deepEqual(cursors,[[11,"b"],[2285,"b"],[42,"b"],[null,"g"]]);
};
