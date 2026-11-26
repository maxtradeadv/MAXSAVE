const {chromium,webkit}=require("playwright");
const http=require("node:http"),fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.resolve(process.argv[2]);
const mime={".html":"text/html",".js":"application/javascript",".mjs":"application/javascript",".json":"application/json",".css":"text/css",".wasm":"application/wasm"};
const server=http.createServer((req,res)=>{
 const name=req.url==="/"?"index.html":req.url.slice(1);
 if(!/^[a-zA-Z0-9_.-]+$/.test(name)){res.writeHead(404).end();return;}
 const p=path.join(root,name);
 if(!fs.existsSync(p)||!fs.statSync(p).isFile()){res.writeHead(404).end();return;}
 res.setHeader("Content-Type",mime[path.extname(p)]||"text/plain");
 fs.createReadStream(p).pipe(res);
});
(async()=>{
 await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
 try{
  for(const type of [chromium,webkit]){
   const browser=await type.launch({headless:true});
   try{
    const page=await browser.newPage({viewport:{width:390,height:844}});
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
    const proof=await page.evaluate(async()=> (await import("./proof-integration.mjs")).runProofTest());
    assert.equal(proof.height,4);assert.equal(proof.accepted,4);
    console.log(type.name(),"PASS integrated real RandomX offline proof",JSON.stringify(proof));
   }finally{await browser.close();}
  }
 }finally{server.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
