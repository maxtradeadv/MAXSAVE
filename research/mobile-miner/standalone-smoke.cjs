// Real browser and WASM, isolated HTTPS fixtures. No real wallet or public relay.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path"),os=require("node:os");
const https=require("node:https"),{execFileSync}=require("node:child_process");
const {once}=require("node:events");
const genesis=require("node:crypto").createHash("sha256")
 .update("MAXSAVE-v2-public-preview:randomx-v2:annual-2pct:60s").digest("hex");
const types={".html":"text/html",".mjs":"text/javascript",".js":"text/javascript",".wasm":"application/wasm",
 ".css":"text/css",".webmanifest":"application/manifest+json",".png":"image/png"};
async function run(){
 const tmp=fs.mkdtempSync(path.join(os.tmpdir(),"msv-standalone-")),root=path.join(tmp,"site");
 const servers=[],requests=[],blocked=[];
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
  for(const i of [0,1])gateways.push(await listen((req,res)=>{
   res.setHeader("Access-Control-Allow-Origin",site);
   res.setHeader("Access-Control-Allow-Headers","content-type");
   res.setHeader("Access-Control-Allow-Methods","GET,POST,OPTIONS");
   if(req.method==="OPTIONS")return res.writeHead(204).end();
   const url=new URL(req.url,site);
   requests.push([i,req.method,req.url]);
   const json=(obj,status=200)=>res.writeHead(status,{"Content-Type":"application/json"}).end(JSON.stringify(obj));
   if(req.method!=="GET")return json({},503);
   if(url.pathname==="/api/v2/status")return json({genesis,emission_version:4,database_ok:true});
   if(url.pathname==="/api/v2/blocks"){
    if(i===failed)return json({},410);
    return json({blocks:[]});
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
 }finally{
  await browser?.close();
  for(const server of servers)server.close();
  fs.rmSync(tmp,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
