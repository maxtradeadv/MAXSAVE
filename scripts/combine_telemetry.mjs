// Node 22+. No remote lookups or input data in error messages.
import {open} from "node:fs/promises";
import {combineSnapshots} from "../research/mobile-miner/public-telemetry-mobile.mjs";

async function readPage(path){
 const file=await open(path,"r");
 try{
  const stat=await file.stat();
  if(!stat.isFile()||stat.size>262144)throw Error();
  const bytes=Buffer.alloc(stat.size);
  let offset=0;
  while(offset<bytes.length){
   const {bytesRead}=await file.read(bytes,offset,bytes.length-offset,offset);
   if(!bytesRead)throw Error();
   offset+=bytesRead;
  }
  return new TextDecoder("utf-8",{fatal:true}).decode(bytes);
 }finally{await file.close();}
}
try{
 const files=process.argv.slice(2);
 if(!files.length||files.length>4)throw Error();
 const pages=await Promise.all(files.map(readPage));
 console.log(JSON.stringify(await combineSnapshots(pages)));
}catch{
 console.error("Expected 1–4 local JSON snapshot pages for the same wallet (up to 256 KiB each).");
 process.exitCode=1;
}
