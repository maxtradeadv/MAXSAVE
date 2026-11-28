const {chromium,webkit}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const http=require("node:http");
const path=require("node:path");

const root=path.resolve(process.argv[2]);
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
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 try {
  const engines=process.env.MAXSAVE_CHROMIUM_PATH?[chromium]:[chromium,webkit];
  for(const engine of engines){
   outage=false;
   const browser=await engine.launch({executablePath:process.env.MAXSAVE_CHROMIUM_PATH});
   try {
    const page=await browser.newPage();
    await page.goto("http://127.0.0.1:"+server.address().port);
    await page.waitForFunction(()=>navigator.serviceWorker.controller!==null, null, {timeout:15000});
    const apiStatus=()=>page.evaluate(async()=> (await fetch("/api/v2/status")).status);
    assert.equal(await apiStatus(),200);
    outage=true;
    await page.reload();
    assert.equal(await page.locator("#online-start").isEnabled(),true);
    const cached=await page.evaluate(async()=>{
     const gateway=await import("./gateways.mjs");
     const wasm=await fetch("./mobile-probe.wasm");
     return {base:gateway.GATEWAY_BASES[0],wasmBytes:(await wasm.arrayBuffer()).byteLength};
    });
    assert.equal(cached.base,"/api/v2/");
    assert.equal(cached.wasmBytes,fs.statSync(path.join(root,"mobile-probe.wasm")).size);
    assert.equal(await apiStatus(),503);
    console.log(engine.name(),"PASS cached dashboard, gateway module and WASM during origin outage; API uncached");
   } finally {await browser.close();}
  }
 } finally {server.close();}
}
run().catch(error=>{console.error(error);process.exitCode=1;});
