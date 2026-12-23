// Two browser tabs. Synthetic proof/ledger only in this harness.
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const root=process.argv[2]||__dirname;
async function run(){
 // On CI both tabs run on the same machine. Avoid depending on multicast
 // DNS between virtual interfaces. Only exchange addresses of this runner.
 const local=process.env.GITHUB_ACTIONS==="true";
 const browser=await chromium.launch({executablePath:process.env.MAXSAVE_CHROMIUM_PATH,
  args:local?["--allow-loopback-in-peer-connection","--disable-features=WebRtcHideLocalIpsWithMdns"]:[]});
 const addresses=new Set(Object.values(require("node:os").networkInterfaces()).flat()
  .filter(entry=>entry.family==="IPv4").map(entry=>entry.address));
 function signal(sdp){
  if(!local)return sdp;
  const lines=sdp.split("\r\n").filter(line=>!line.startsWith("a=candidate:")||
   (/ udp .* typ host/i.test(line)&&addresses.has(line.split(" ")[4])));
  if(!lines.some(line=>line.startsWith("a=candidate:")))throw Error("No runner IPv4 host candidate");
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
    const {HeaderChain,GENESIS_TIME,bytes,concat,unhex,sha,hex}=await import("./header-chain.mjs");
    window.chain=await HeaderChain.create(()=>new Uint8Array(32),()=>({}));
    window.now=GENESIS_TIME+1n;
    window.total=0;
    window.audit=manualAudit(new AbortController().signal,{charge:n=>window.total+=n});
    const {target}=await chain.context(chain.id);
    const payload=new Uint8Array(65536);
    const raw=concat(new TextEncoder().encode("MSVPOW02"),unhex(chain.id),
     await sha(payload),bytes(target,32),bytes(now,8),bytes(0n,8));
    audit.remember({raw,payload,id:hex(await sha(await sha(raw)))});
   });
  }
  const offer=signal(await a.evaluate(()=>audit.api.offer()));
  const answer=signal(await b.evaluate(sdp=>audit.api.answer(sdp),offer));
  await a.evaluate(sdp=>audit.api.finish(sdp),answer);
  try{
   await b.waitForFunction(()=>audit.api.status()==="queued",null,{timeout:15000,polling:100});
  }catch{
   const states=await Promise.all([a,b].map(p=>p.evaluate(()=>[audit.api.status(),total])));
   throw Error("Transfer timeout "+JSON.stringify(states));
  }
  await a.waitForFunction(()=>audit.api.status()==="sent",null,{timeout:5000});
  assert.deepEqual(await b.evaluate(async()=>{
   await audit.drain(chain,now);
   return [total,audit.api.status().height,chain.entries.size];
  }),[65656,1,1]);
  assert.equal(await a.evaluate(()=>total),65656);
  await a.evaluate(async()=>{
   const {bytes,concat,unhex,sha,hex}=await import("./header-chain.mjs");
   const payload=new Uint8Array(65536);
   for(let i=0;i<2;i++){
    const {target}=await chain.context(chain.tip);
    const raw=concat(new TextEncoder().encode("MSVPOW02"),unhex(chain.tip),
     await sha(payload),bytes(target,32),bytes(now+BigInt(i),8),bytes(0n,8));
    await chain.accept(raw,payload,now);
    if(i)audit.remember({raw,payload,id:hex(await sha(await sha(raw)))});
   }
  });
  const series=signal(await a.evaluate(()=>audit.api.offer(2)));
  const reply=signal(await b.evaluate(sdp=>audit.api.answer(sdp),series));
  await a.evaluate(sdp=>audit.api.finish(sdp),reply);
  await b.waitForFunction(()=>audit.api.status()==="queued",null,{timeout:15000});
  assert.deepEqual(await b.evaluate(async()=>{
   await audit.drain(chain,now);
   const {height,count}=audit.api.status();
   return [total,height,count,chain.entries.size];
  }),[3*65656,2,2,1]);
  console.log("PASS WebRTC maximum block, receipt, budget and isolated validation");
 }finally{await browser.close();}
}
run().catch(e=>{console.error("::error title=WebRTC audit::"+e.message.split("\n")[0]);process.exitCode=1;});
