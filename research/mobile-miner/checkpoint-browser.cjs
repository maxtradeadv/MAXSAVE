// Isolated IndexedDB round trip. Synthetic ledger state only tests persistence.
module.exports=async function checkResume(page,url){
 const assert=require("node:assert/strict");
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
 await page.reload();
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
