// Operator-side public observations only. Never request a wallet or follow a cursor.
import {pathToFileURL} from "node:url";
import {summarizePublicReports} from "../research/mobile-miner/public-monitor-model.mjs";
const genesis="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";

async function observe(url,request,now){
 const signal=AbortSignal.timeout(14500);
 const response=await request(url,{signal,credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",cache:"no-store"});
 if(!response.ok){await response.body?.cancel();throw Error("Snapshot unavailable");}
 const chunks=[];
 let size=0;
 for await(const chunk of response.body){
  size+=chunk.length;
  if(size>262144)throw Error("Oversized public page");
  chunks.push(chunk);
 }
 const page=JSON.parse(Buffer.concat(chunks).toString("utf8"));
 if(page?.schema!==1||page.genesis!==genesis||page.source!=="miner-reported"||
    page.ledger_authority!==false||page.retention_seconds!==259200||"wallet" in page||
    !Number.isSafeInteger(page.observed_at)||Math.abs(now-page.observed_at)>300||
    !Array.isArray(page.reports)||page.reports.length>20||
    !(page.next_cursor===null||typeof page.next_cursor==="string"&&/^[a-f0-9]{64}$/.test(page.next_cursor)))
  throw Error("Invalid snapshot");
 return page;
}

export async function collect(routes,request=fetch,now=Math.floor(Date.now()/1000)){
 if(routes.length<1||routes.length>4)throw Error("Expected 1–4 HTTPS telemetry bases");
 const urls=routes.map(route=>{
  const url=new URL(route);
  if(url.protocol!=="https:"||url.username||url.password||url.search||url.hash||
     !url.pathname.endsWith("/telemetry/v1"))throw Error("Expected HTTPS base ending in /telemetry/v1");
  return url.origin+url.pathname+"/snapshot?limit=20";
 });
 if(new Set(urls).size!==urls.length)throw Error("Duplicate telemetry route");
 const pages=await Promise.all(urls.map(url=>observe(url,request,now).catch(()=>null)));
 const result=await summarizePublicReports(pages.map(page=>page?.reports??null),now);
 return {...result,reportedMilliHs:result.reportedMilliHs?.toString()??null,
  morePagesAdvertised:pages.some(page=>page?.next_cursor!=null)};
}

if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 const result=await collect(process.argv.slice(2));
 console.log(JSON.stringify(result));
 if(!result.availableRelays)process.exitCode=1;
}
