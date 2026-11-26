// Same-origin forwarding only; no independent ledger or credentials.
export default {async fetch(request,env){
 const url=new URL(request.url);
 if(!url.pathname.startsWith("/api/"))return env.ASSETS.fetch(request);
 const status=url.pathname==="/api/v2/status",blocks=url.pathname==="/api/v2/blocks";
 if(!(status||blocks)||!(request.method==="GET"||blocks&&request.method==="POST"))return new Response("Not allowed",{status:405});
 const upstream=new URL(url.pathname+url.search,"https://coin.maxsave.workers.dev");
 const headers={"Accept":"application/json"};
 let body;
 if(request.method==="POST"){
  body=await request.text();if(body.length>100000)return new Response("Too large",{status:413});
  headers["Content-Type"]="application/json";
 }
 return fetch(upstream,{method:request.method,headers,body,redirect:"error"});
}};
