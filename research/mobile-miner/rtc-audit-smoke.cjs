// Two browser tabs. Synthetic proof/ledger only in this harness.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const root=process.argv[2]||__dirname;
async function run(){
 // On CI both tabs run on the same machine. Avoid depending on multicast
 // DNS between virtual interfaces. Only exchange loopback candidates.
 const local=process.env.GITHUB_ACTIONS==="true";
 const browser=await chromium.launch({executablePath:process.env.MAXSAVE_CHROMIUM_PATH,
  args:local?["--allow-loopback-in-peer-connection","--disable-features=WebRtcHideLocalIpsWithMdns"]:[]});
 function signal(sdp){
  if(!local)return sdp;
  const lines=sdp.split("\r\n").filter(line=>!line.startsWith("a=candidate:")||
   / udp \d+ (127\.0\.0\.1|::1) /i.test(line));
  if(!lines.some(line=>line.startsWith("a=candidate:")))throw Error("No loopback candidate");
  return lines.join("\r\n");
 }
 try{
  const context=await browser.newContext();
  const [a,b]=await Promise.all([context.newPage(),context.newPage()]);
  for(const page of [a,b]){
   await page.route("**/*",route=>{
    const url=new URL(route.request().url());
    if(url.origin!=="http://localhost")return route.abort();
    if(url.pathname==="/")return route.fulfill({contentType:"text/html",body:"<!doctype html>"});
    if(!["/rtc-audit.mjs","/header-chain.mjs"].includes(url.pathname))return route.abort();
    return route.fulfill({contentType:"text/javascript",body:fs.readFileSync(path.join(root,url.pathname))});
   });
   await page.goto("http://localhost/");
   await page.evaluate(async()=>{
    const {manualAudit}=await import("./rtc-audit.mjs");
    const {HeaderChain,GENESIS_TIME,bytes,concat,unhex,sha}=await import("./header-chain.mjs");
    window.chain=await HeaderChain.create(()=>new Uint8Array(32),()=>({}));
    window.now=GENESIS_TIME+1n;
    window.total=0;
    window.audit=manualAudit(new AbortController().signal,{charge:n=>window.total+=n});
    const {target}=await chain.context(chain.id);
    const payload=new Uint8Array(65536);
    const raw=concat(new TextEncoder().encode("MSVPOW02"),unhex(chain.id),
     await sha(payload),bytes(target,32),bytes(now,8),bytes(0n,8));
    audit.remember({raw,payload});
   });
  }
  const offer=signal(await a.evaluate(()=>audit.api.offer()));
  const answer=signal(await b.evaluate(sdp=>audit.api.answer(sdp),offer));
  await a.evaluate(sdp=>audit.api.finish(sdp),answer);
  await b.waitForFunction(()=>audit.api.status()==="queued",null,{timeout:15000});
  await a.waitForFunction(()=>audit.api.status()==="sent",null,{timeout:5000});
  assert.deepEqual(await b.evaluate(async()=>{
   await audit.drain(chain,now);
   return [total,audit.api.status().height,chain.entries.size];
  }),[65656,1,1]);
  assert.equal(await a.evaluate(()=>total),65656);
  console.log("PASS WebRTC maximum block, receipt, budget and isolated validation");
 }finally{await browser.close();}
}
run().catch(e=>{console.error("::error title=WebRTC audit::"+e.message.split("\n")[0]);process.exitCode=1;});
