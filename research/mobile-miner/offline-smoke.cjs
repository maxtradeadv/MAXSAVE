const {chromium,webkit}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const http=require("node:http");
const https=require("node:https");
const os=require("node:os");
const {execFileSync}=require("node:child_process");
const path=require("node:path");

const source=path.resolve(process.argv[2]);
const packager=process.argv[3]||path.join(__dirname,"package-offline.py");
const proof=process.argv[4]?JSON.parse(fs.readFileSync(process.argv[4],"utf8")):null;
let root;
const mime={".html":"text/html",".js":"application/javascript",".mjs":"application/javascript",
 ".css":"text/css",".wasm":"application/wasm",".png":"image/png",".webmanifest":"application/manifest+json"};
let outage=false;
const server=http.createServer((request,response)=>{
 if(request.url==="/api/v2/status"){
  response.writeHead(outage?503:200,{"Content-Type":"application/json"}).end("{}");
  return;
 }
 if(outage){response.writeHead(503).end();return;}
 const filename=request.url==="/"?"/index.html":request.url;
 if(!/^\/[a-zA-Z0-9_.-]+$/.test(filename)){response.writeHead(404).end();return;}
 const asset=path.join(root,filename.slice(1));
 if(!fs.existsSync(asset)){response.writeHead(404).end();return;}
 response.writeHead(200,{"Content-Type":mime[path.extname(asset)]||"application/octet-stream"});
 fs.createReadStream(asset).pipe(response);
});

async function run(){
 const trial=fs.mkdtempSync(path.join(os.tmpdir(),"maxsave-mobile-outage-"));
 let gateway;
 try {
  root=path.join(trial,"assets");
  fs.cpSync(source,root,{recursive:true});
  const key=path.join(trial,"key.pem"), certificate=path.join(trial,"cert.pem");
  execFileSync("openssl",["req","-x509","-newkey","rsa:2048","-nodes","-days","1",
   "-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1",
   "-keyout",key,"-out",certificate],{stdio:"ignore"});
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const origin="http://127.0.0.1:"+server.address().port;
  const {genesis}=await import(path.join(root,"header-chain.mjs"));
  const network=await genesis();
  const gatewayRequests=[];
  gateway=https.createServer({key:fs.readFileSync(key),cert:fs.readFileSync(certificate)},(request,response)=>{
   gatewayRequests.push(request.url);
   const body=request.url==="/api/v2/status"
    ?{genesis:network,emission_version:4,database_ok:true}
    :request.url==="/api/v2/blocks?after=0"?{blocks:[]}:{genesis:network,packages:[]};
   response.writeHead(200,{"Content-Type":"application/json","Access-Control-Allow-Origin":origin});
   response.end(JSON.stringify(body));
  });
  await new Promise(resolve=>gateway.listen(0,"127.0.0.1",resolve));
  const bases=["/api/v2/","https://127.0.0.1:"+gateway.address().port+"/api/v2/"];
  const config=path.join(root,"gateways.mjs");
  fs.writeFileSync(config,fs.readFileSync(config,"utf8")
   .replace(/^export const GATEWAY_BASES = .*;$/m,"export const GATEWAY_BASES = "+JSON.stringify(bases)+";"));
  execFileSync("python3",[packager,root]);
  const engines=process.env.MAXSAVE_CHROMIUM_PATH?[chromium]:[chromium,webkit];
  for(const engine of engines){
   outage=false;
   gatewayRequests.length=0;
   const browser=await engine.launch({executablePath:process.env.MAXSAVE_CHROMIUM_PATH});
   try {
    // The ephemeral fixture certificate is trusted only in this test context.
    const page=await browser.newPage({ignoreHTTPSErrors:true});
    await page.goto(origin);
    await page.waitForFunction(()=>navigator.serviceWorker.controller!==null, null, {timeout:15000});
    const apiStatus=()=>page.evaluate(async()=> (await fetch("/api/v2/status")).status);
    assert.equal(await apiStatus(),200);
    outage=true;
    await page.reload();
    assert.equal(await page.locator("#online-start").isEnabled(),true);
    const cached=await page.evaluate(async()=>{
     const gateway=await import("./gateways.mjs");
     const wasm=await fetch("./mobile-probe.wasm");
     return {bases:gateway.GATEWAY_BASES,wasmBytes:(await wasm.arrayBuffer()).byteLength};
    });
    assert.deepEqual(cached.bases,bases);
    assert.equal(cached.wasmBytes,fs.statSync(path.join(root,"mobile-probe.wasm")).size);
    assert.equal(await apiStatus(),503);
    if(proof){
     const computed=await page.evaluate(({key,raw})=>new Promise((resolve,reject)=>{
      const worker=new Worker("./proof-worker.js");
      const finish=(callback,value)=>{clearTimeout(timer);worker.terminate();callback(value);};
      const timer=setTimeout(()=>finish(reject,Error("Cached RandomX proof timed out")),60000);
      worker.onmessage=({data})=>data.error?finish(reject,Error(data.error)):finish(resolve,data.digest);
      worker.onerror=error=>finish(reject,Error(error.message));
      worker.postMessage({id:1,key,raw});
     }),{key:proof.key,raw:proof.rows[0].raw});
     assert.equal(computed,proof.rows[0].digest);
    }
    page.on("dialog",dialog=>dialog.accept());
    await page.locator("#online-address").fill("a".repeat(64));
    await page.locator("#online-start").click();
    await page.waitForFunction(()=>document.querySelector("#online-height").textContent==="0");
    await page.locator("#online-stop").click();
    assert.deepEqual(gatewayRequests.slice(0,2),["/api/v2/status","/api/v2/blocks?after=0"]);
    console.log(engine.name(),"PASS cached dashboard and independent HTTPS gateway during origin outage",
     proof?"with verified RandomX hash":"with WASM asset fixture");
   } finally {await browser.close();}
  }
 } finally {
  gateway?.close();
  server.close();
  fs.rmSync(trial,{recursive:true,force:true});
 }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
