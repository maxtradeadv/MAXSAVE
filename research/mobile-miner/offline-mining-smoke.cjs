const assert=require("node:assert/strict");
const {createHash}=require("node:crypto");
const fs=require("node:fs");
const http=require("node:http");
const os=require("node:os");
const path=require("node:path");
const {execFileSync}=require("node:child_process");
const {chromium,webkit}=require("playwright");

const source=path.resolve(process.argv[2]);
const packager=process.argv[3]||path.join(__dirname,"package-offline.py");
const sha=bytes=>createHash("sha256").update(bytes).digest();
const genesis=sha("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").toString("hex");
const mime={".html":"text/html",".js":"text/javascript",".mjs":"text/javascript",
 ".css":"text/css",".png":"image/png",".wasm":"application/wasm",".webmanifest":"application/manifest+json"};

async function waitFor(predicate, timeout=30000){
 const deadline=Date.now()+timeout;
 while(Date.now()<deadline){
  if(await predicate())return;
  await new Promise(resolve=>setTimeout(resolve,250));
 }
 throw Error("Timed out waiting for offline mining state");
}

async function run(){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),"maxsave-mobile-mining-"));
 let server;
 try {
  fs.cpSync(source,root,{recursive:true});
  // Replace the expensive verifier only in this staging fixture. Keep real chain, ledger and IndexedDB code.
  fs.writeFileSync(path.join(root,"proof-worker.js"),
   "self.onmessage=({data})=>self.postMessage({id:data.id,digest:new Uint8Array(32)});");
  execFileSync("python3",[packager,root]);
  let online=true,rows=[],allowServiceWorker=true,originUnavailable=false;
  server=http.createServer(async(req,res)=>{
   const url=new URL(req.url,"http://localhost");
   function json(data,status=200){res.writeHead(status,{"Content-Type":"application/json"}).end(JSON.stringify(data));}
   if(url.pathname.startsWith("/api/")){
    if(!online)return json({},503);
    if(url.pathname==="/api/v2/status")return json({genesis,emission_version:4,database_ok:true});
    if(url.pathname==="/api/v2/mempool")return json({genesis,packages:[]});
    if(url.pathname==="/api/v2/blocks"){
     if(req.method==="GET")return json({blocks:rows.filter(row=>row.seq>Number(url.searchParams.get("after"))).slice(0,8)});
     const parts=[];for await(const part of req)parts.push(part);
     const message=JSON.parse(Buffer.concat(parts).toString());
     const raw=Buffer.from(message.data,"base64").subarray(0,120);
     const id=sha(sha(raw)).toString("hex"),parent=raw.subarray(8,40).toString("hex");
     if(parent!==genesis&&!rows.some(row=>row.id===parent))return json({error:"unknown parent"},409);
     if(!rows.some(row=>row.id===id))rows.push({seq:rows.length+1,id,data:message.data});
     return json({id,cached:true,validated_ledger:false});
    }
    return json({},404);
   }
   if(originUnavailable){res.writeHead(503).end();return;}
   if(url.pathname==="/offline-sw.js"&&!allowServiceWorker){res.writeHead(404).end();return;}
   const filename=url.pathname==="/"||url.pathname==="/monitor/"?url.pathname+"index.html":url.pathname;
   if(!/^\/(?:monitor\/)?[a-zA-Z0-9_.-]+$/.test(filename)){res.writeHead(404).end();return;}
   const asset=path.join(root,filename.slice(1));
   if(!fs.existsSync(asset)){res.writeHead(404).end();return;}
   res.writeHead(200,{"Content-Type":mime[path.extname(asset)]||"application/octet-stream"});
   fs.createReadStream(asset).pipe(res);
  });
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const engines=process.env.MAXSAVE_CHROMIUM_PATH?[chromium]:[chromium,webkit];
  for(const engine of engines){
   console.log(engine.name(),"starting offline mining and reconnect test");
   online=true;rows=[];allowServiceWorker=true;originUnavailable=false;
   const browser=await engine.launch({executablePath:process.env.MAXSAVE_CHROMIUM_PATH});
   try{
    const page=await browser.newPage();
    page.on("dialog",dialog=>dialog.accept());
    await page.goto("http://127.0.0.1:"+server.address().port);
    await page.waitForFunction(()=>navigator.serviceWorker.controller!==null,null,{timeout:15000});
    const start=async()=>{
     await page.locator("#online-address").fill("a".repeat(64));
     await page.locator("#online-start").click();
    };
    await start();
    await page.waitForFunction(()=>Number(document.querySelector("#online-found").textContent)>=1,null,{timeout:20000});
    online=false;
    const pending=async genesis=>{
     const {openCache}=await import("./block-cache.mjs");
     const db=await openCache(genesis);
     try{return (await db.pending()).map(row=>row.id);}finally{db.close();}
    };
    await page.waitForFunction(()=>document.querySelector("#online-status").textContent.includes("Mining lokal"),null,{timeout:30000});
    await waitFor(async()=> (await page.evaluate(pending,genesis)).some(id=>!rows.some(row=>row.id===id)));
    await page.locator("#online-stop").click();
    const offlineIds=await page.evaluate(pending,genesis);
    const offlineId=offlineIds.find(id=>!rows.some(row=>row.id===id));
    assert.ok(offlineId,"expected a locally queued block absent from relay");
    // Playwright WebKit can fail navigation in emulated offline mode before
    // the service worker responds. Deny all origin assets for its cache test.
    originUnavailable=true;
    const browserOffline=engine.name()==="chromium";
    if(browserOffline)await page.context().setOffline(true);
    await page.reload();
    // The zero-digest test worker can accept a block before Playwright's
    // next animation-frame poll. Observe the invariant before starting.
    await page.evaluate(() => {
     const status=document.querySelector("#online-status");
     const height=document.querySelector("#online-height");
     window.__offlineJobMatched=false;
     const observer=new MutationObserver(()=>{
      const job=status.textContent.match(/Mining lokal.*blok (\d+)$/);
      const parent=height.textContent.match(/^(\d+) · lokal$/);
      if(job&&parent&&Number(job[1])===Number(parent[1])+1){
       window.__offlineJobMatched=true;
       observer.disconnect();
      }
     });
     for(const node of [status,height])observer.observe(node,{childList:true,characterData:true,subtree:true});
    });
    await start();
    await page.waitForFunction(()=>document.querySelector("#online-status").textContent.includes("Mining lokal"),null,{timeout:20000});
    assert.ok((await page.evaluate(pending,genesis)).includes(offlineId));
    try {
     await page.waitForFunction(()=>window.__offlineJobMatched===true,null,{timeout:10000});
    } catch(error) {
     console.error("Offline job invariant",await page.evaluate(()=>({
      status:document.querySelector("#online-status").textContent,
      height:document.querySelector("#online-height").textContent,
      hashes:document.querySelector("#hashes").textContent
     })));
     throw error;
    }
    await page.waitForFunction(()=>Number(document.querySelector("#hashes").textContent)>0);
    online=true;originUnavailable=false;
    if(browserOffline)await page.context().setOffline(false);
    await waitFor(async()=> rows.some(row=>row.id===offlineId)&&!(await page.evaluate(pending,genesis)).includes(offlineId));
    assert.ok(rows.some(row=>row.id===offlineId));
    await page.locator("#online-stop").click();
    assert.match(await page.locator("#summary-text").textContent(),/Worker mode: 1 \(cache offline\)/);
    await page.reload();
    // The fixture solves every job. Stop at readiness before another synthetic
    // winner can race the checkpoint write during the next reload.
    async function checkResume(){
     await page.evaluate(()=>{
      const status=document.querySelector("#online-status");
      const observer=new MutationObserver(()=>{
       if(!status.textContent.includes("Mining online"))return;
       observer.disconnect();
       document.querySelector("#online-stop").click();
       window.resumeChecked=true;
      });
      observer.observe(status,{childList:true,subtree:true});
     });
     await start();
     await page.waitForFunction(()=>window.resumeChecked,null,{timeout:15000});
    }
    await checkResume();
    const summary=await page.locator("#summary-text").textContent();
    assert.match(summary,/RandomX request startup: — · 0 hash/);
    assert.match(summary,/Replay: [^\n]+ · 0 frame/);
    allowServiceWorker=false;
    await page.evaluate(async()=>{
     for(const registration of await navigator.serviceWorker.getRegistrations())await registration.unregister();
    });
    await page.reload();
    assert.equal(await page.evaluate(()=>navigator.serviceWorker.controller===null),true);
    await checkResume();
    const uncontrolledSummary=await page.locator("#summary-text").textContent();
    assert.match(uncontrolledSummary,/Replay: [^\n]+ · 0 frame/);
    assert.match(uncontrolledSummary,/RandomX request startup: — · 0 hash/);
    // Reproduce a pre-upgrade browser with a short raw journal and no HMAC.
    const release=JSON.parse(fs.readFileSync(path.join(root,"mining-checkpoint-v1.json"),"utf8"));
    const parents=new Map(release.entries.map(([id,parent])=>[id,parent]));
    let height=0;
    for(let tip=release.tip;tip!==genesis;tip=parents.get(tip)){
     assert.ok(parents.has(tip)&&height<parents.size);
     height++;
    }
    rows=release.frames.slice(0,release.cursor).map((data,i)=>({seq:i+1,id:release.entries[i][0],data}));
    const partial=await browser.newPage();
    partial.on("dialog",dialog=>dialog.accept());
    await partial.goto("http://127.0.0.1:"+server.address().port);
    await partial.evaluate(async genesis=>{
     const {openCache}=await import("./block-cache.mjs");
     const cache=await openCache(genesis);
     const release=await (await fetch("/mining-checkpoint-v1.json")).json();
     try{
      for(let i=0;i<2445;i+=100){
       await Promise.all(release.frames.slice(i,Math.min(i+100,2445)).map((data,j)=>
        cache.put({seq:i+j+1,id:release.entries[i+j][0],data})));
      }
      if(await cache.countAfter(0)!==2445)throw Error("Invalid partial fixture");
     }finally{cache.close();}
     const status=document.querySelector("#online-status");
     const observer=new MutationObserver(()=>{
      if(status.textContent.includes("Verifikasi cache lokal")||status.textContent.includes("Mining online")){
       window.startupResult=status.textContent;
       observer.disconnect();
       document.querySelector("#online-stop").click();
      }
     });
     observer.observe(status,{childList:true,subtree:true});
    },genesis);
    await partial.locator("#online-address").fill("a".repeat(64));
    await partial.locator("#online-start").click();
    await partial.waitForFunction(()=>window.startupResult,null,{timeout:30000});
    assert.match(await partial.evaluate(()=>window.startupResult),new RegExp("Mining online.*"+(height+1)+"$"));
    assert.match(await partial.locator("#summary-text").textContent(),/Replay: [^\n]+ · 0 frame/);
    await partial.close();
    console.log(engine.name(),"PASS short journal 2445 resumes at release",release.cursor,"with zero replay");
    console.log(engine.name(),"PASS durable offline outbox and zero RandomX recomputations on verified reload");
   }finally{await browser.close();}
  }
 }finally{server?.close();fs.rmSync(root,{recursive:true,force:true});}
}
run().catch(error=>{console.error(error);process.exitCode=1;});
