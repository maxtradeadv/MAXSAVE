// Real browser and WASM, isolated HTTPS fixtures. No real wallet or public relay.
const {chromium,webkit}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path"),os=require("node:os");
const https=require("node:https"),{execFileSync}=require("node:child_process");
const {once}=require("node:events");
const genesis=require("node:crypto").createHash("sha256")
 .update("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest("hex");
const types={".html":"text/html",".mjs":"text/javascript",".js":"text/javascript",".wasm":"application/wasm",
 ".css":"text/css",".webmanifest":"application/manifest+json",".png":"image/png"};
async function readAudit(key){
 const {openCache}=await import("./block-cache.mjs");
 const db=await openCache(key);
 try{
  const record=await db.checkpoint("chainstate:audit");
  return record?JSON.parse(new TextDecoder().decode(record.data)).height:0;
 }finally{db.close();}
}
async function run(){
 const tmp=fs.mkdtempSync(path.join(os.tmpdir(),"msv-standalone-")),root=path.join(tmp,"site");
 const servers=[],requests=[],blocked=[];
 let blockResponseBytes=0;
 let mode="empty",journal=[],echo=null;
 let browser,site,failed=0,wasm=false;
 try{
  execFileSync("openssl",["req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
   "-keyout","key","-out","cert"],{cwd:tmp,stdio:"ignore"});
  const tls={key:fs.readFileSync(path.join(tmp,"key")),cert:fs.readFileSync(path.join(tmp,"cert"))};
  async function listen(handler){
   const server=https.createServer(tls,handler);
   servers.push(server);
   server.listen(0,"127.0.0.1");
   await once(server,"listening");
   return "https://127.0.0.1:"+server.address().port;
  }
  const gateways=[];
  for(const i of [0,1])gateways.push(await listen(async(req,res)=>{
   res.setHeader("Access-Control-Allow-Origin",site);
   res.setHeader("Access-Control-Allow-Headers","content-type");
   res.setHeader("Access-Control-Allow-Methods","GET,POST,OPTIONS");
   if(req.method==="OPTIONS")return res.writeHead(204).end();
   const url=new URL(req.url,site);
   requests.push([i,req.method,req.url]);
   const json=(obj,status=200)=>res.writeHead(status,{"Content-Type":"application/json"}).end(JSON.stringify(obj));
   if(mode==="history"&&req.method==="POST")return json({},409); // Read-only history fixture.
   if((mode==="delivery"||mode==="retry")&&req.method==="POST"&&url.pathname==="/api/v2/blocks"){
    const parts=[];
    for await(const part of req)parts.push(part);
    const message=JSON.parse(Buffer.concat(parts));
    if(message.data!==journal[0].data)return json({},409);
    if(mode==="retry"&&i===1&&!echo){
     echo=journal[0];
     return json({id:echo.id,cached:true,validated_ledger:false});
    }
    if(mode==="delivery"&&i===0)echo=journal[0];
    // Same uncertain response whether A stored the block or dropped it.
    return json({},503);
   }
   if(req.method!=="GET")return json({},503);
   if(url.pathname==="/api/v2/status")return json({genesis,emission_version:4,database_ok:true,
    journal_sequence:mode==="history"?journal.length:0});
   if(url.pathname==="/api/v2/blocks"){
    if(i===failed)return json({},410);
    const after=Number(url.searchParams.get("after"));
    const rows=mode==="history"?journal:echo?[echo]:[];
    const blocks=rows.slice(after,after+8);
    blockResponseBytes+=Buffer.byteLength(JSON.stringify({blocks}));
    return json({blocks});
   }
   if(url.pathname==="/api/v2/mempool")return json({genesis,packages:[]});
   json({},404);
  }));
  execFileSync("python3",[process.argv[2],"--compiled",process.argv[3],"--output",root,
   "--gateway",gateways[0],"--gateway",gateways[1],"--operator","a","--operator","b","--rtc-audit"]);
  const csp=fs.readFileSync(path.join(root,"_headers"),"utf8").split("\n")[1].split(": ")[1];
  site=await listen((req,res)=>{
   const route=new URL(req.url,site).pathname;
   const name=route==="/"?"/index.html":route;
   const file=path.resolve(root,"."+name);
   if(!file.startsWith(root+path.sep)||!fs.statSync(file,{throwIfNoEntry:false})?.isFile())return res.writeHead(404).end();
   if(name==="/mobile-probe.wasm")wasm=true;
   if(name==="/index.html")res.setHeader("Content-Security-Policy",csp);
   res.writeHead(200,{"Content-Type":types[path.extname(name)]||"application/octet-stream"}).end(fs.readFileSync(file));
  });
  browser=await chromium.launch({args:["--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]});
  const ctx=await browser.newContext({ignoreHTTPSErrors:true,serviceWorkers:"block"});
  await ctx.route("**/*",route=>{
   const url=new URL(route.request().url());
   if([site,...gateways].includes(url.origin))return route.continue();
   blocked.push(url.origin);
   return route.abort();
  });
  const page=await ctx.newPage();
  page.on("dialog",dialog=>dialog.accept());
  page.on("pageerror",e=>console.error(e.message));
  for(failed of [0,1]){
   requests.length=0;
   await page.goto(site);
   await page.fill("#online-address","a".repeat(64));
   const started=Date.now();
   await page.click("#online-start");
   try{
    await page.waitForFunction(()=>Number(document.querySelector("#hashes").textContent)>0&&
     document.querySelector("#online-status").textContent.includes("Mining online"),null,{timeout:90000});
   }catch(e){console.error(await page.textContent("#online-status"),requests.slice(-10),blocked);throw e;}
   const elapsed=Date.now()-started;
   await page.click("#online-stop");
   const reads=requests.filter(([,method,url])=>method==="GET"&&url.startsWith("/api/v2/blocks?"));
   assert.equal(reads[0]?.[0],failed,JSON.stringify(requests));
   assert.ok(reads.some(([i,,url])=>i!==failed&&new URL(url,site).searchParams.get("after")==="0"));
   assert.ok(wasm);
   assert.deepEqual(blocked,[]);
   if(process.env.GITHUB_ACTIONS==="true")console.log("::notice::Standalone session "+(failed+1)+" first observed online hash "+elapsed+" ms");
   console.log(JSON.stringify({failed,firstObservedHashMs:elapsed,externalRequests:blocked.length}));
  }
  await page.close();
  const release=JSON.parse(fs.readFileSync(path.join(root,"mining-checkpoint-v1.json")));
  const row=(index,n)=>({seq:n+1,id:release.entries[index][0],data:release.frames[index]});
  const cacheKey=genesis+"@"+gateways[0]+"/api/v2/";
  for(mode of ["history","delivery","retry"]){
   requests.length=0;
   failed=-1;echo=null;
   journal=mode==="history"?release.backupOrder.map(row):[row(0,0)];
   const trial=await ctx.newPage();
   trial.on("dialog",d=>d.accept());
   await trial.goto(site);
   await trial.evaluate(async({cacheKey,pending})=>{
    localStorage.clear();
    await new Promise((resolve,reject)=>{
     const req=indexedDB.deleteDatabase("maxsave-mobile-v4-"+cacheKey);
     req.onsuccess=resolve;req.onerror=req.onblocked=()=>reject(Error("Database busy"));
    });
    if(pending){
     const {openCache}=await import("./block-cache.mjs");
     const db=await openCache(cacheKey);
     try{await db.queue(pending);}finally{db.close();}
    }
   },{cacheKey,pending:mode!=="history"?{...journal[0],height:1}:null});
   await trial.fill("#online-address","a".repeat(64));
   const start=Date.now();
   await trial.click("#online-start");
   const notice=text=>console.log("::notice::"+text);
   try{
    if(mode==="history"){
     await trial.waitForFunction(()=>Number(document.querySelector("#hashes").textContent)>0&&
      Number(document.querySelector("#online-height").textContent)>=3240&&
      document.querySelector("#online-status").textContent.includes("Mining online"),null,{timeout:90000});
     notice("Height 3240 first observed online hash "+(Date.now()-start)+" ms");
     const cursor="/api/v2/blocks?after="+journal.length;
     assert.ok(requests.some(([i,,url])=>i===0&&url===cursor));
     failed=0;
     await trial.waitForResponse(r=>r.url()===gateways[1]+cursor&&r.ok(),{timeout:45000});
     const before=await trial.evaluate(readAudit,cacheKey);
     const hashes=Number(await trial.textContent("#hashes"));
     const deadline=Date.now()+90000;
     let after=before;
     while(after<=before&&Date.now()<deadline){
      await new Promise(resolve=>setTimeout(resolve,1000));
      after=await trial.evaluate(readAudit,cacheKey);
     }
     assert.ok(after>before,"No new historical audit checkpoint");
     assert.ok(Number(await trial.textContent("#hashes"))>hashes);
     assert.ok(Number(await trial.textContent("#online-height"))>=3240);
     notice("Historical audit checkpoint advanced "+before+" to "+after+" after failover");
    }else{
     await trial.waitForFunction(()=>Number(document.querySelector("#hashes").textContent)>0&&
      document.querySelector("#online-height").textContent==="1"&&
      document.querySelector("#online-status").textContent.includes("Mining online"),null,{timeout:90000});
     assert.equal(echo?.id,journal[0].id);
     const posts=requests.filter(([,method])=>method==="POST");
     const expected=mode==="retry"?[0,1]:[0];
     assert.deepEqual(posts,expected.map(i=>[i,"POST","/api/v2/blocks"]));
     const reads=requests.slice(requests.indexOf(posts[0])+1,posts[1]?requests.indexOf(posts[1]):undefined);
     assert.ok(reads.some(([i,,url])=>i===1&&url==="/api/v2/blocks?after=0"));
     if(mode==="retry"){
      // Mining online changes before the next periodic counter render.
      await trial.waitForFunction(()=>document.querySelector("#online-found").textContent==="1",null,{timeout:10000});
      assert.equal(requests.filter(([,method])=>method==="POST").length,2);
      notice("Missing block resubmitted once to B after reading its journal and acknowledged");
     }else notice("Pending block echoed by B after lost acknowledgement on A, exactly one POST");
    }
    assert.deepEqual(blocked,[]);
    await trial.click("#online-stop");
   }catch(e){
    const status=await trial.textContent("#online-status");
    console.error("::error::"+mode+" "+status+" "+e.message.split("\n")[0]+" "+JSON.stringify(requests.slice(-5)));
    throw e;
   }finally{await trial.close();}
  }
  await browser.close();
  browser=await webkit.launch();
  const safari=await browser.newContext({ignoreHTTPSErrors:true,serviceWorkers:"block",
   viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  await safari.route("**/*",route=>{
   if([site,...gateways].includes(new URL(route.request().url()).origin))return route.continue();
   blocked.push("outside trial");
   return route.abort();
  });
  mode="history";
  journal=release.backupOrder.map(row);
  const boundary="/api/v2/blocks?after="+(journal.length-1);
  for(const [stage,active] of [["initial",0],["failover",1],["reopen",1]]){
   failed=stage==="initial"?-1:0;
   requests.length=0;
   blockResponseBytes=0;
   const trial=await safari.newPage();
   trial.on("dialog",d=>d.accept());
   try{
    await trial.goto(site);
    await trial.fill("#online-address","a".repeat(64));
    await trial.click("#online-start");
    await trial.waitForFunction(expected=>Number(document.querySelector("#hashes").textContent)>0&&
     Number(document.querySelector("#online-height").textContent)>=3240&&
     document.querySelector("#online-status").textContent.includes(expected),
     "Mining online · Komunitas "+(active+1),{timeout:90000});
    await trial.click("#online-stop");
    const reads=requests.filter(([,method,url])=>method==="GET"&&url.startsWith("/api/v2/blocks?"));
    assert.ok(reads.some(([i,,url])=>i===active&&url===boundary));
    if(stage==="failover")assert.equal(reads[0]?.[0],0);
    if(stage==="reopen"){
     assert.equal(reads[0]?.[0],1);
     assert.ok(reads.every(([i])=>i===1),"Reopen tried the unavailable primary journal");
     assert.match(await trial.textContent("#summary-text"),/Replay: .* · 0 frame/);
     assert.ok(blockResponseBytes<65536,"Resume downloaded more than the checkpoint boundary");
     console.log("::notice::WebKit reopened on gateway B at height 3240, zero replay, "+
       blockResponseBytes+" bytes of successful block responses");
    }
   }catch(error){
    console.error("::error::WebKit "+stage+" "+await trial.textContent("#online-status")+" "+JSON.stringify(requests.slice(-5)));
    throw error;
   }finally{await trial.close();}
  }
  assert.deepEqual(blocked,[]);
 }finally{
  await browser?.close();
  for(const server of servers)server.close();
  fs.rmSync(tmp,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
