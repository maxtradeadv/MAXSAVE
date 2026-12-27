const {chromium,webkit,firefox}=require("playwright");
const http=require("node:http"),fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.resolve(process.argv[2]);
const mime={".html":"text/html",".js":"application/javascript",".mjs":"application/javascript",".json":"application/json",".css":"text/css",".wasm":"application/wasm"};
const server=http.createServer((req,res)=>{
 if(req.url==="/checkpoint.html"){res.writeHead(200,{"Content-Type":"text/html"}).end("<!doctype html><title>Checkpoint</title>");return;}
 const name=req.url==="/"?"index.html":req.url.slice(1);
 if(!/^[a-zA-Z0-9_.-]+$/.test(name)){res.writeHead(404).end();return;}
 const p=path.join(root,name);
 if(!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404).end();return;}
 res.setHeader("Content-Type",mime[path.extname(p)]||"text/plain");
 fs.createReadStream(p).pipe(res);
});

async function checkTabHandover(page, origin, mode) {
 const peer = await page.context().newPage();
 try {
  await Promise.all([page.goto(origin+"/checkpoint.html"), peer.goto(origin+"/checkpoint.html")]);
  await page.evaluate(async mode => {
   const {singleMiner} = await import("./worker-policy.mjs");
   if (mode === "locks" && !navigator.locks?.request) throw Error("Web Locks unavailable");
   const hold = new Promise(resolve => {window.releaseTrialOwner = resolve;});
   await new Promise((resolve, reject) => {
    window.trialOwner = singleMiner(mode === "locks" ? navigator.locks : null, async () => {
     resolve();
     await hold;
    });
    window.trialOwner.catch(reject);
   });
  }, mode);
  const tryPeer = () => peer.evaluate(async mode => {
   const {singleMiner} = await import("./worker-policy.mjs");
   try {
    return await singleMiner(mode === "locks" ? navigator.locks : null, () => "acquired");
   } catch (error) {
    if (error.message.includes("tab lain")) return "busy";
    throw error;
   }
  }, mode);
  assert.equal(await tryPeer(), "busy");
  await page.evaluate(async () => {
   window.releaseTrialOwner();
   await window.trialOwner;
  });
  assert.equal(await tryPeer(), "acquired");
 } finally {
  await peer.close();
 }
}

(async()=>{
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 try{
  for(const type of [chromium,webkit,firefox]){
   console.log(type.name(),"starting browser smoke test");
   const browser=await type.launch({headless:true});
   let releaseBlock;
   try{
    const context=await browser.newContext({viewport:{width:390,height:844}});
    const page=await context.newPage();
    await require("./checkpoint-browser.cjs")(page,"http://127.0.0.1:"+server.address().port);
    console.log(type.name(),"PASS per-relay checkpoint after reload");
    const origin = "http://127.0.0.1:"+server.address().port;
    if(type===chromium || await page.evaluate(()=>Boolean(navigator.locks?.request))){
     await checkTabHandover(page, origin, "locks");
     console.log(type.name(), "PASS Web Locks tab handover");
    }
    await checkTabHandover(page, origin, "broadcast");
    console.log(type.name(), "PASS BroadcastChannel tab handover");
    if(type===firefox)continue;
    await page.goto("http://127.0.0.1:"+server.address().port);
    assert.equal(await page.locator("#status").textContent(),"Siap");
    await page.click("#start");
    await page.waitForFunction(()=>/^(Selesai|Gagal)/.test(document.querySelector("#status").textContent),null,{timeout:120000});
    assert.equal(await page.locator("#status").textContent(),"Selesai");
    assert.match(await page.locator("#reference").textContent(),/^PASS/);
    assert.equal(await page.locator("#count").textContent(),"8/8");
    console.log(type.name(),"PASS",await page.locator("#rate").textContent());
    await page.click("#start");
    await page.click("#stop");
    assert.equal(await page.locator("#status").textContent(),"Dihentikan");
    assert.equal(await page.locator("#start").isEnabled(),true);
    const policy=await page.evaluate(async()=>{const {dualAllowed,keepDual,proofPair}=await import("./worker-policy.mjs");return {gates:[dualAllowed(false,8,8),dualAllowed(true,undefined,8),dualAllowed(true,2,8),dualAllowed(true,8,2),dualAllowed(true,4,4)],slow:keepDual(4,400,8,900),fast:keepDual(4,400,8,400),fallback:await proofPair(()=>7,()=>{throw Error("worker failed");}),primaryFails:await proofPair(()=>{throw Error("primary failed");},()=>8).then(()=>false,()=>true)};});
    assert.deepEqual(policy.gates,[false,false,false,false,true]);assert.equal(policy.slow,false);assert.equal(policy.fast,true);assert.deepEqual(policy.fallback,{primary:7,secondary:null});assert.equal(policy.primaryFails,true);
    console.log(type.name(),"PASS dual memory gate and fallback policy");
    const proof=await page.evaluate(async()=> (await import("./proof-integration.mjs")).runProofTest());
    assert.equal(proof.height,4);assert.equal(proof.accepted,4);assert.equal(proof.benchmarkHashes,4);assert.ok(proof.singleMs>0&&proof.dualMs>0);
    console.log(type.name(),"PASS integrated real RandomX offline proof",JSON.stringify(proof));
    const dashboard=fs.readFileSync(path.join(root,"../research/mobile-miner/dashboard.html"),"utf8");
    await page.route("**/startup-dashboard.html",route=>route.fulfill({contentType:"text/html",body:dashboard}));
    const genesis=await page.evaluate(async()=> (await import("./header-chain.mjs")).genesis());
    let mode="wrong",blockCalls=0;
    const held=new Promise(resolve=>{releaseBlock=resolve;});
    await page.route("**/api/v2/status",route=>route.fulfill({json:{genesis:mode==="wrong"?"wrong":genesis,emission_version:4,database_ok:true,token_required:false}}));
    await page.route("**/api/v2/blocks?*",async route=>{blockCalls++;await held;await route.abort().catch(()=>{});});
    page.on("dialog",dialog=>dialog.accept());
    await page.addInitScript(()=>Object.defineProperty(navigator,"deviceMemory",{value:undefined}));
    await page.goto("http://127.0.0.1:"+server.address().port+"/startup-dashboard.html");
    await page.waitForFunction(()=>document.querySelector("#dual-worker").disabled);
    assert.equal(await page.locator("#dual-worker").evaluate(control=>getComputedStyle(control).opacity),"0.45");
    await page.locator("#online-address").fill("a".repeat(64));
    await page.click("#online-start");
    await page.waitForFunction(()=>document.querySelector("#online-status").textContent.includes("Wrong network"));
    assert.equal(blockCalls,0);
    assert.equal(await page.locator("#online-start").isEnabled(),true);
    await page.evaluate(async genesis=>{
      const {openCache}=await import("./block-cache.mjs");
      const db=await openCache(genesis);await db.put({seq:1,id:"bad",data:"!"});db.close();
    },genesis);
    mode="valid";
    await page.click("#online-start");
    await page.waitForFunction(()=>document.querySelector("#online-status").textContent.includes("cursor 0"));
    await page.click("#online-stop");
    assert.equal(await page.locator("#online-start").isEnabled(),true);
    assert.equal(await page.locator("#hashes").textContent(),"0");
    releaseBlock();
    const rows=await page.evaluate(async genesis=>{
      const {openCache}=await import("./block-cache.mjs");const db=await openCache(genesis);
      try{return await db.read();}finally{db.close();}
    },genesis);
    assert.equal(rows.length,0);
    console.log(type.name(),"PASS startup wrong-network rejection, corrupt cache fallback, stop during startup");

   }finally{releaseBlock?.();await browser.close();}
  }
 }finally{server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
