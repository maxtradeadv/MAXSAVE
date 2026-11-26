// Same-origin forwarding only; no independent ledger or credentials.
export default {async fetch(request,env){
 const url=new URL(request.url);
 if(!url.pathname.startsWith("/api/"))return env.ASSETS.fetch(request);
 const status=url.pathname==="/api/v2/status",blocks=url.pathname==="/api/v2/blocks";
 const mempool=url.pathname==="/api/v2/mempool";
 if(!(status||blocks||mempool)||!(request.method==="GET"||blocks&&request.method==="POST"))return new Response("Not allowed",{status:405});
 const upstream=new URL(url.pathname+url.search,"https://coin.maxsave.workers.dev");
 const headers={"Accept":"application/json"};
 let body;
 if(request.method==="POST"){
  body=await request.text();if(body.length>100000)return new Response("Too large",{status:413});
  headers["Content-Type"]="application/json";
 }
 try {
  const response=await env.COIN.fetch(new Request(upstream,{method:request.method,headers,body,redirect:"manual"}));
  if(response.status>=300&&response.status<400)return Response.json({error:"Unexpected coin redirect"},{status:502});
  return response;
 } catch(e) {
  return Response.json({error:"Coin service binding failed",detail:String(e).slice(0,240)},{status:502,headers:{"Cache-Control":"no-store"}});
 }
}};
