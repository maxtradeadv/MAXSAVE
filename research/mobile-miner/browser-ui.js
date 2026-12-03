"use strict";
const el=id=>document.getElementById(id);
let worker=null;
function finish(status){
 if(worker){worker.terminate();worker=null;}
 el("status").textContent=status;
 el("start").disabled=document.hidden;
 el("stop").disabled=true;
}
el("start").addEventListener("click",()=>{
 if(worker||document.hidden)return;
 for(const id of ["reference","init","rate"])el(id).textContent="—";
 el("count").textContent="0/8";
 el("start").disabled=true;el("stop").disabled=false;
 el("status").textContent="Menyiapkan RandomX…";
 try{
  worker=new Worker("./browser-worker.js");
  worker.onmessage=({data})=>{
   if(data.type==="ready"){el("reference").textContent="PASS · "+data.digest;el("init").textContent=(data.initMs/1000).toFixed(2)+" s";el("status").textContent="Benchmark";}
   else if(data.type==="sample"){el("rate").textContent=data.hashesPerSecond.toFixed(2)+" H/s";el("count").textContent=data.count+"/8";}
   else if(data.type==="done")finish(data.count===8?"Selesai":"Dihentikan");
   else if(data.type==="error")finish("Gagal: "+data.message);
  };
  worker.onerror=e=>finish("Gagal: "+e.message);
  worker.postMessage({type:"start"});
 }catch(e){finish("Gagal: "+e.message);}
});
el("stop").addEventListener("click",()=>finish("Dihentikan"));
document.addEventListener("visibilitychange",()=>{if(document.hidden)finish("Dihentikan: halaman tersembunyi");else el("start").disabled=false;});
window.addEventListener("pagehide",()=>finish("Dihentikan"));
