const assert=require("node:assert/strict");
const fs=require("node:fs");
const http=require("node:http");
const os=require("node:os");
const path=require("node:path");
const {pathToFileURL}=require("node:url");
const {execFileSync}=require("node:child_process");
const {webcrypto}=require("node:crypto");
const {chromium,webkit}=require("playwright");

const GENESIS="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
const mime={".html":"text/html",".mjs":"application/javascript",".js":"application/javascript",".css":"text/css",".webmanifest":"application/manifest+json",".png":"image/png",".wasm":"application/wasm"};

async function run(){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),"maxsave-public-monitor-"));
 let server,secondaryServer,secondaryOrigin;
 try{
  fs.cpSync(path.resolve(process.argv[2]),root,{recursive:true});
  const modulePath=pathToFileURL(path.join(root,"public-telemetry-mobile.mjs")).href;
  const {createIdentity,signReport}=await import(modulePath);
  const now=Math.floor(Date.now()/1000);
  const mac=await createIdentity(webcrypto),phone=await createIdentity(webcrypto);
  const wallet="a".repeat(64),other="b".repeat(64);
  const iMac=await signReport(mac,456000,now,webcrypto,"iMac",wallet);
  const iPhone=await signReport(phone,300000,now-3*3600,webcrypto,"iPhone",other);
  const laptop=await createIdentity(webcrypto);
  const macBook=await signReport(laptop,250000,now,webcrypto,"MacBook",wallet);
  const reports=[iMac,iPhone];
  const history=[];
  for(let i=0;i<72;i++){
   const stamp=now-(71-i)*3600;
   history.push({timestamp:stamp,envelope:i===71?iMac:await signReport(mac,450000+i*1000,stamp,webcrypto,"iMac",wallet)});
  }
  const requests=[];
  let singleSample=false,etagHits=0,legacyNode=false,invalidLegacy=false,localPrimaryDown=false;
  server=http.createServer(async(req,res)=>{
   const url=new URL(req.url,"http://127.0.0.1");
   requests.push(url.pathname+url.search);
   if(url.pathname==="/backup/api/v2/status"){
    res.writeHead(200,{"Content-Type":"application/json"}).end(JSON.stringify({
     genesis:invalidLegacy?"0".repeat(64):GENESIS,emission_version:4,database_ok:true,ledger_authority:false,
     local_tip:"c".repeat(64),local_height:1168,local_issued_atoms:"503077180001"
    }));return;
   }
   if(url.pathname==="/backup/api/v2/monitor-stats"){
    if(legacyNode){res.writeHead(404).end();return;}
    const tag='"'+"a".repeat(64)+'"';
    if(req.headers["if-none-match"]===tag){etagHits++;res.writeHead(304,{ETag:tag}).end();return;}
    res.writeHead(200,{"Content-Type":"application/json",ETag:tag}).end(JSON.stringify({
     schema:1,genesis:GENESIS,tip:"f".repeat(64),height:1646,timestamp:now,
     issued_atoms:"301728856514",cumulative_work:"123456789",sample_blocks:256,
     pow_samples:singleSample?undefined:{"24h":{blocks:1,seconds:86400,hashrate_hs:null},"30d":{blocks:25,seconds:2592000,hashrate_hs:1.239},all:{blocks:1646,seconds:3000000,hashrate_hs:5}},
     sample_seconds:86400,sample_work:"123456789",hashrate_hs:1428.89,
     source:"node-reported",ledger_authority:false
    }));return;
   }
   if(url.pathname==="/backup/api/v2/monitor-history"){
    const wallet=url.searchParams.get("wallet"),period=url.searchParams.get("period");
    const blocks=wallet?2:1647,reward=wallet?"100000000":"301728856514";
    res.writeHead(200,{"Content-Type":"application/json"}).end(JSON.stringify({
     schema:1,genesis:GENESIS,tip:"f".repeat(64),wallet,period,blocks,reward_atoms:reward,
     points:[{timestamp:now-3600,blocks:0,reward_atoms:"0"},{timestamp:now,blocks,reward_atoms:reward}],
     source:"node-reported",ledger_authority:false
    }));return;
   }
   if(url.pathname==="/telemetry/v1/snapshot"||url.pathname==="/secondary/telemetry/v1/snapshot"){
    const secondary=url.pathname.startsWith("/secondary/");
    if(secondary)res.setHeader("Access-Control-Allow-Origin",origin);
    if(!secondary&&localPrimaryDown){res.writeHead(503).end();return;}
    const after=url.searchParams.get("after");
    const filter=url.searchParams.get("wallet");
    const selected=secondary?[iMac,macBook]:filter?reports.filter(x=>x.report.wallet===filter):reports;
    const page=after?[]:selected;
    res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store"}).end(JSON.stringify({
     schema:1,genesis:GENESIS,source:"miner-reported",ledger_authority:false,retention_seconds:259200,
     observed_identities:selected.length,active_identities:selected.filter(x=>now-x.report.timestamp<=4560).length,rate_milli_hs:String(selected.filter(x=>now-x.report.timestamp<=4560).reduce((a,x)=>a+x.report.rate_milli_hs,0)),observed_at:now,...(filter?{wallet:filter}:{}),
     wallet_history:true,reports:page,next_cursor:null
    }));return;
   }
   if(url.pathname==="/telemetry/v1/history"){
    const identity=url.searchParams.get("identity");
    const selected=history.filter(x=>x.envelope.report.identity===identity&&x.envelope.report.wallet===url.searchParams.get("wallet"));
    res.writeHead(200,{"Content-Type":"application/json"}).end(JSON.stringify({
     schema:1,genesis:GENESIS,identity,retention_seconds:259200,samples:selected
    }));return;
   }
   const route=url.pathname==="/"||url.pathname==="/monitor/"?url.pathname+"index.html":url.pathname;
   const filename=route.slice(1);
   if(!/^(?:monitor\/)?[a-zA-Z0-9_.-]+$/.test(filename)||!fs.existsSync(path.join(root,filename))){
    res.writeHead(404).end();return;
   }
   const headers={"Content-Type":mime[path.extname(filename)]||"application/octet-stream"};
   if(route.startsWith("/monitor/"))headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; connect-src 'self' "+secondaryOrigin+"; worker-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'";
   res.writeHead(200,headers).end(fs.readFileSync(path.join(root,filename)));
  });
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const origin="http://127.0.0.1:"+server.address().port;
  secondaryServer=http.createServer(server.listeners("request")[0]);
  await new Promise(resolve=>secondaryServer.listen(0,"127.0.0.1",resolve));
  secondaryOrigin="http://127.0.0.1:"+secondaryServer.address().port;
  const telemetryModule=path.join(root,"public-telemetry-mobile.mjs");
  fs.writeFileSync(telemetryModule,fs.readFileSync(telemetryModule,"utf8").replace(
   'TELEMETRY_ROUTES = ["/telemetry/v1"]',
   "TELEMETRY_ROUTES = "+JSON.stringify(["/telemetry/v1",secondaryOrigin+"/secondary/telemetry/v1"])));
  execFileSync("python3",[process.argv[3],root]);
  for(const engine of [chromium,webkit]){
   legacyNode=false;invalidLegacy=false;reports.splice(2);reports[1]=iPhone;
   const browser=await engine.launch();
   try{
    const page=await browser.newPage({viewport:{width:390,height:844}});
    const errors=[];page.on("pageerror",e=>errors.push(e.message));
    const initialRequests=requests.length;
    await page.goto(origin+"/monitor/");
    const results=page.locator("#wallet-results"),devices=page.locator("#worker-panel");
    assert.equal(await results.isVisible(),false);
    assert.equal(await devices.isVisible(),false);
    assert.ok(await page.locator("#wallet-filter").isVisible());
    await page.getByText("Snapshot node diperbarui",{exact:false}).waitFor();
    for(const width of [320,860,390]){
     await page.setViewportSize({width,height:844});
     assert.ok(await page.locator(".network-stats").evaluate(grid=>
      grid.children.length===3&&grid.scrollWidth<=grid.clientWidth&&
      [...grid.children].every(card=>card.offsetTop===grid.firstElementChild.offsetTop)));
    }
    assert.equal(await page.locator("#global-blocks").textContent(),"1.647");
    assert.match(await page.locator("#global-reward").textContent(),/3\.017,28856514 MSV/);
    assert.equal(await page.locator("#worker-active").textContent(),"—");
    assert.equal(await page.locator("#worker-hashrate").textContent(),"—");
    assert.equal(await page.locator("#worker-list li").count(),0);
    assert.equal(requests.slice(initialRequests).some(x=>x.startsWith("/telemetry/v1/")),false);
    assert.equal(await page.locator("#address").count(),0);
    assert.equal(await page.locator("#telemetry-read-token").count(),0);
    assert.equal(await page.locator("#wallet-form").count(),0);
    assert.equal(await page.locator("#network-progress").count(),0);
    assert.equal(await page.getByText(/Mode ringan|Mode terverifikasi|Token baca monitoring/).count(),0);
    await page.waitForFunction(()=>document.getElementById("network-chart-status").textContent.includes("2 titik"));
    assert.equal(await page.locator("#network-chart").count(),1);
    assert.equal(await page.locator("#refresh").count(),0);
    assert.deepEqual(await page.locator("[data-period]").allTextContents(),["24 jam","30 hari","ALL"]);
    await page.locator("#network-info").click();
    assert.ok(await page.locator("#network-help").isVisible());
    for(const p of ["30d","all","24h"]){
     const count=requests.length;
     await page.locator('[data-period="'+p+'"]').click();
     await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
     assert.equal(await page.locator("#global-hashrate").textContent(),{"24h":"—","30d":"1,24 H/s",all:"5,00 H/s"}[p]);
     assert.ok(!requests.slice(count).some(x=>x.includes("monitor-stats")));
     if(p==="24h")assert.equal(requests.length,count);
    }
    const beforeReload=requests.length;
    await page.reload();
    await page.waitForFunction(()=>document.getElementById("network-status").textContent.includes("Cache lokal"));
    assert.equal(requests.slice(beforeReload).some(x=>x.startsWith("/backup/api/")),false);
    await page.locator("#wallet-info").click();
    assert.ok(await page.locator("#wallet-help").isVisible());
    await page.locator("#mining-wallet").fill(wallet);
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.ok(await results.isVisible());
    assert.ok(await devices.isVisible());
    const info=page.getByRole("button",{name:"Tentang data hashrate"});
    assert.equal(await page.locator("#rate-help").isVisible(),false);
    await info.click();
    assert.equal(await info.getAttribute("aria-expanded"),"true");
    assert.equal(await page.locator("#rate-help").isVisible(),true);
    await info.press("Enter");
    assert.equal(await page.locator("#rate-help").isVisible(),false);
    assert.equal(await page.locator("#worker-list li").count(),1);
    assert.match(await page.locator("#worker-list").textContent(),/iMac/);
    assert.equal(await page.locator("#wallet-blocks").textContent(),"2");
    assert.equal(await page.locator("#wallet-reward").textContent(),"1 MSV");
    const curve=page.locator(".worker-history svg path");
    await curve.waitFor();
    assert.ok(requests.some(x=>x.startsWith("/telemetry/v1/history?identity=")&&x.endsWith("&wallet="+wallet)));
    assert.equal((await curve.getAttribute("d")).split(" C").length,72);
    assert.equal(await page.locator(".worker-info").isVisible(),false);
    await page.locator(".worker-top").click();
    assert.equal(await page.locator(".worker-info").isVisible(),true);
    assert.ok(await page.locator(".worker-row").evaluate(el=>el.scrollWidth<=el.clientWidth));
    await page.locator("#mining-wallet").fill(other);
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.equal(await page.locator("#worker-list li").count(),0);
    assert.equal(await page.locator("#rate-total").isVisible(),false);
    assert.equal(await curve.count(),0);
    assert.equal(await page.locator("#worker-active").textContent(),"0");
    assert.equal(requests.slice(initialRequests).some(x=>x.includes("/history?identity="+iPhone.report.identity)),false);
    reports[1]=await signReport(phone,300000,now,webcrypto,"iPhone",other);
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    await curve.waitFor();
    assert.equal(await page.locator("#worker-active").textContent(),"1");
    assert.equal(await curve.count(),1);
    await page.locator("#mining-wallet").fill("c".repeat(64));
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.equal(await page.locator("#worker-list li").count(),0);
    const blankRequests=requests.length;
    await page.locator("#mining-wallet").fill("");
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.equal(await page.locator("#worker-list li").count(),0);
    assert.equal(await results.isVisible(),false);
    assert.equal(await devices.isVisible(),false);
    assert.equal(await page.locator("#wallet-blocks").textContent(),"—");
    assert.equal(requests.slice(blankRequests).some(x=>x.startsWith("/telemetry/v1/snapshot")),false);
    await page.locator("#mining-wallet").fill(wallet);
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    // The search button is enabled before the separate history queue drains.
    await curve.waitFor();
    const before=etagHits;
    const hashRequests=requests.filter(x=>x.startsWith("/telemetry/v1/snapshot")).length;
    // Newly submitted device must appear on manual refresh in the same hour.
    const stale=await signReport(await createIdentity(webcrypto),900000,now-4561,webcrypto,"Windows",wallet);
    reports.push(macBook,stale);
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.ok(etagHits>before);
    assert.equal(requests.filter(x=>x.startsWith("/telemetry/v1/snapshot")).length,hashRequests+1);
    assert.equal(await page.locator("#worker-active").textContent(),"2");
    assert.equal(await page.locator("#worker-hashrate").textContent(),"706 H/s");
    assert.match(await page.locator("#worker-list").textContent(),/MacBook/);
    await page.getByText("Rata-rata 3 jam · 581,667 H/s",{exact:true}).waitFor();
    assert.equal(await page.locator("#rate-high").textContent(),"706 H/s");
    assert.equal(await page.locator("#rate-plot .rate-guide").count(),1);
    assert.equal(await page.locator("#worker-list li").count(),2);
    assert.doesNotMatch(await page.locator("#worker-list").textContent(),/Windows/);
    for(const device of ["iMac","MacBook"]){
     const header=page.locator(".worker-top").filter({hasText:device});
     assert.ok(await header.isVisible());
     assert.ok(await header.locator(".worker-history svg").isVisible());
    }
    assert.equal(requests.some(x=>x.includes("/history?identity="+stale.report.identity)),false);
    singleSample=true;
    await page.evaluate(()=>localStorage.removeItem("maxsave-public-monitor-stats-v1"));
    await page.reload();
    await page.waitForFunction(()=>document.getElementById("pow-period").textContent==="sampel node");
    assert.equal(await page.locator("#global-hashrate").textContent(),"1.428,89 H/s");
    singleSample=false;
    legacyNode=true;
    const start=requests.length;
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.match(await page.locator("#network-source").textContent(),/Node versi lama/);
    assert.equal(await page.locator("#global-blocks").textContent(),"1.169");
    assert.equal(await page.locator("#global-hashrate").textContent(),"—");
    assert.match(await page.locator("#global-reward").textContent(),/5\.030,77180001 MSV/);
    assert.ok(requests.slice(start).includes("/backup/api/v2/status"));
    invalidLegacy=true;
    await page.getByRole("button",{name:"Monitor"}).click();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.match(await page.locator("#network-status").textContent(),/belum diperbarui/);
    assert.match(await page.locator("#network-source").textContent(),/Cache lokal/);
    assert.equal(await page.locator("#global-blocks").textContent(),"1.169");
    assert.equal(await page.locator("#telemetry-read-token").count(),0);
    legacyNode=false;invalidLegacy=false;
    await page.waitForFunction(()=>[...document.querySelectorAll(".worker-history")].every(row=>row.querySelector("svg")));
    await page.evaluate(address=>sessionStorage.setItem("maxsave-monitor-open",address),other);
    await page.reload();
    await page.waitForFunction(()=>!document.getElementById("wallet-search").disabled);
    assert.equal(await page.locator("#mining-wallet").inputValue(),other);
    assert.equal(await page.evaluate(()=>sessionStorage.getItem("maxsave-monitor-open")),null);
    await curve.waitFor();
    assert.deepEqual(errors,[]);
    const local=await browser.newPage();
    try{
     const start=requests.length;
     await local.goto(origin+"/monitor/#wallet-local");
     await local.getByText("Snapshot node diperbarui",{exact:false}).waitFor();
     await local.locator("#mining-wallet").fill(wallet);
     await local.getByRole("button",{name:"Monitor"}).click();
     await local.getByText("2 · sampel 2/2 relay",{exact:true}).waitFor();
     assert.equal(await local.locator("#worker-list li").count(),2);
     localPrimaryDown=true;
     await local.getByRole("button",{name:"Monitor"}).click();
     await local.getByText("2 · sampel 1/2 relay",{exact:true}).waitFor();
     const newRequests=requests.slice(start);
     assert.ok(newRequests.includes("/telemetry/v1/snapshot?limit=20"));
     assert.ok(newRequests.includes("/secondary/telemetry/v1/snapshot?limit=20"));
     assert.ok(newRequests.every(route=>!route.includes("wallet=")&&!route.includes("identity=")));
     assert.equal(await local.evaluate(()=>localStorage.getItem("maxsave-monitor-wallet-v2")),null);
    }finally{localPrimaryDown=false;await local.close();}
   }finally{await browser.close();}
  }
  assert.ok(requests.some(x=>x.startsWith("/backup/api/v2/monitor-stats")));
  assert.ok(requests.some(x=>x.startsWith("/telemetry/v1/snapshot")));
  assert.ok(requests.some(x=>x.startsWith("/telemetry/v1/history")));
  assert.equal(requests.some(x=>x.includes("/api/v2/blocks")||x.includes("/telemetry/v1/challenge")||x.includes("/telemetry/v1/submit")),false);
  console.log("Public Mining Monitor: no wallet/token UI, lightweight node snapshot, wallet-scoped device list and 72-hour history PASS");
 }finally{
  if(server)await new Promise(resolve=>server.close(resolve));
  if(secondaryServer)await new Promise(resolve=>secondaryServer.close(resolve));
  fs.rmSync(root,{recursive:true,force:true});
 }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
