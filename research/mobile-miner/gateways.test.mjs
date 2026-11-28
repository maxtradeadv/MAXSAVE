import {test} from "node:test";
import assert from "node:assert/strict";
import {gatewayBases,readGatewayJSON,requestGateway} from "./gateways.mjs";

test("gateway configuration accepts the local API and explicit HTTPS peers",()=>{
 assert.deepEqual(gatewayBases(["/api/v2/","https://peer.example/api/v2/","/api/v2/"]),
  ["/api/v2/","https://peer.example/api/v2/"]);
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
