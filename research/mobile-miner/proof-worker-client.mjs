import {hex,sha} from "./header-chain.mjs";

const workerAssets=["proof-worker.js","mobile-probe.js","mobile-probe.wasm"];

async function readCachedAssets(){
 if(!globalThis.caches)return null;
 const names=(await caches.keys()).filter(name=>name.startsWith("maxsave-mobile-shell-"));
 let invalidAsset;
 for(const name of names.reverse()){
  const cache=await caches.open(name);
  const responses=await Promise.all(workerAssets.map(asset=>cache.match(new URL(asset,import.meta.url))));
  if(responses.some(response=>!response?.ok))continue;
  const {PROOF_WORKER_DIGESTS}=await import("./proof-revision.mjs");
  const assets=await Promise.all(responses.map(response=>response.arrayBuffer()));
  const digests=await Promise.all(assets.map(async bytes=>hex(await sha(bytes))));
  const invalidIndex=digests.findIndex((digest,index)=>digest!==PROOF_WORKER_DIGESTS[workerAssets[index]]);
  if(invalidIndex===-1)return assets;
  invalidAsset=workerAssets[invalidIndex];
 }
 if(invalidAsset)throw Error("Integritas aset RandomX gagal: "+invalidAsset);
 return null;
}

export async function createProofWorker(offline){
 const assets=offline?await readCachedAssets():null;
 let objectURL,wasmBinary;
 if(assets){
  const [script,loader,wasm]=assets;
  // Supply the loader and WASM without worker-side requests on a cold offline start.
  objectURL=URL.createObjectURL(new Blob([script,"\n",loader],{type:"text/javascript"}));
  wasmBinary=wasm;
 }
 let worker;
 try{
  worker=new Worker(objectURL??new URL("./proof-worker.js",import.meta.url));
 }catch(error){
  if(objectURL)URL.revokeObjectURL(objectURL);
  throw error;
 }
 return {
  worker,
  cached:!!assets,
  post(message){
   if(wasmBinary){
    worker.postMessage({...message,wasmBinary},[wasmBinary]);
    wasmBinary=undefined;
   }else worker.postMessage(message);
  },
  close(){
   worker.terminate();
   if(objectURL)URL.revokeObjectURL(objectURL);
  },
 };
}
