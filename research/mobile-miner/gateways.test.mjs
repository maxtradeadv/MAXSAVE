import {test} from "node:test";
import assert from "node:assert/strict";
import {createGatewayClient,gatewayBases,readGatewayJSON,requestGateway} from "./gateways.mjs";

test("gateway configuration accepts the local API and explicit HTTPS peers",()=>{
 assert.deepEqual(gatewayBases(["/api/v2/","/backup/api/v2/","https://peer.example/api/v2/","/api/v2/"]),
  ["/api/v2/","/backup/api/v2/","https://peer.example/api/v2/"]);
 for(const value of ["http://peer.example/api/v2/","https://user@peer.example/api/v2/",
  "https://peer.example/api/v2/?mode=redirect","https://peer.example/api/"]){
  assert.throws(()=>gatewayBases([value]),/Invalid mobile gateway/);
 }
});

test("handshake validates the network before sending a block",async()=>{
 const original=globalThis.fetch, calls=[];
 const base="https://peer.example/api/v2/";
 let network="wrong";
 globalThis.fetch=async(url,options)=>{
  calls.push([url,options]);
  return Response.json(url.endsWith("/status")?
   {genesis:network,emission_version:4,database_ok:true}:{cached:true});
 };
 try {
  let verified=false;
  const options={genesis:"expected",body:{data:"test"},markVerified:()=>{verified=true;}};
  await assert.rejects(requestGateway(base,"blocks",options),/Wrong network/);
  assert.equal(verified,false);
  assert.equal(calls.length,1);
  network="expected";
  assert.deepEqual(await requestGateway(base,"blocks",options),{cached:true});
  assert.ok(verified);
  assert.equal(calls[2][0],base+"blocks");
  assert.equal(calls[2][1].credentials,"omit");
  assert.equal(calls[2][1].redirect,"error");
 } finally {
  globalThis.fetch=original;
 }
});

test("JSON reads enforce a byte limit for streamed gateway responses",async()=>{
 const bytes=new TextEncoder().encode('{"value":"é"}');
 assert.deepEqual(await readGatewayJSON(new Response(bytes),bytes.length),{value:"é"});
 await assert.rejects(readGatewayJSON(new Response(bytes),bytes.length-1),/too large/);
});

for (const [method,status] of [["GET",503],["POST",503],["POST",507]]) {
 test(method+" HTTP "+status+" switches journals and reads the backup from cursor zero",async()=>{
  const original=globalThis.fetch, requests=[];
  let cursor=25, resets=0;
  globalThis.fetch=async(url,options)=>{
   requests.push(options.method+" "+url);
   if(url.endsWith("/status")){
    return Response.json({genesis:"expected",emission_version:4,database_ok:true});
   }
   if(url.startsWith("/api/"))return new Response(null,{status});
   if(options.method==="POST")return Response.json({cached:true});
   return Response.json({blocks:[{seq:1}]});
  };
  try {
   const client=createGatewayClient(["/api/v2/","https://backup.example/api/v2/"],{
    genesis:()=>"expected",cursor:()=>cursor,signal:new AbortController().signal,
    check(){},sleep:async()=>{},onRetry(){},
    onSwitch(){cursor=0;resets++;},
   });
   await client.api("status");
   if(method==="POST"){
    assert.equal(await client.api("blocks",{data:"candidate"}),null);
    assert.equal(requests.length,2);
   }
   assert.deepEqual(await client.api("blocks"),{blocks:[{seq:1}]});
   assert.equal(resets,1);
   assert.deepEqual(requests,[
    "GET /api/v2/status",
    method+(method==="POST"?" /api/v2/blocks":" /api/v2/blocks?after=25"),
    "GET https://backup.example/api/v2/status",
    "GET https://backup.example/api/v2/blocks?after=0",
   ]);
   if(method==="POST"){
    assert.deepEqual(await client.api("blocks",{data:"candidate"}),{cached:true});
    assert.equal(requests.at(-1),"POST https://backup.example/api/v2/blocks");
   }
  } finally {
   globalThis.fetch=original;
  }
 });
}

test("a single full gateway reports HTTP 507 and keeps its journal cursor",async()=>{
 const original=globalThis.fetch;
 globalThis.fetch=async(url)=>url.endsWith("/status")
  ?Response.json({genesis:"expected",emission_version:4,database_ok:true})
  :new Response(null,{status:507});
 try {
  const client=createGatewayClient(["/api/v2/"],{
   genesis:()=>"expected",cursor:()=>25,signal:new AbortController().signal,
   check(){},sleep:async()=>{},onRetry(){},
   onSwitch(){assert.fail("Single gateway switched journals");},
  });
  await assert.rejects(client.api("blocks",{data:"candidate"},{retry:false}),{status:507});
 } finally {
  globalThis.fetch=original;
 }
});
