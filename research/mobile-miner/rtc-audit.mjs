// Optional manual pairing for up to eight public relay blocks. Never expose the outbox.
import {HeaderChain,concat,hex} from "./header-chain.mjs";

const LIMIT=120+65536, CHUNK=16384, LABEL="maxsave-block-v1";
const SERIES="maxsave-series-v1", MAX_BLOCKS=8;

export async function auditBlock(chain,data,now){
 return auditSeries(chain,[data],now);
}

export async function auditSeries(chain,blocks,now,signal){
 if(!Array.isArray(blocks)||!blocks.length||blocks.length>MAX_BLOCKS||
    typeof chain.nextState!=="function")throw Error("Invalid audit input");
 const trial=new HeaderChain(chain.id,chain.hash,chain.nextState);
 trial.entries=new Map(chain.entries);
 trial.tip=chain.tip;
 let entry;
 for(const data of blocks){
  if(signal?.aborted||!(data instanceof Uint8Array)||data.length<120||data.length>LIMIT)
   throw Error("Invalid audit input");
  const parent=entry?.id;
  entry=await trial.accept(data.slice(0,120),data.slice(120),now);
  if(signal?.aborted)throw Error("Audit stopped");
  if(parent&&entry.parent!==parent)throw Error("Discontinuous audit");
 }
 return {id:entry.id,height:entry.height,known:chain.entries.has(entry.id),count:blocks.length};
}

export function manualAudit(signal,budget){
 // A relay journal may interleave side branches. Follow locally checked IDs.
 const recent=[];
 function suffix(){
  const frames=[];
  let current=recent[recent.length-1];
  while(current&&frames.length<MAX_BLOCKS){
   frames.unshift(current.data);
   current=recent.find(f=>f.id&&f.id===current.parent);
  }
  return frames;
 }
 let inbox=null,connection=null,result="idle";
 function close(){
  const old=connection;
  connection=null;
  if(old){clearTimeout(old.timer);old.pc.close();}
 }
 signal.addEventListener("abort",()=>{close();recent.length=0;inbox=null;},{once:true});

 async function pair(offer,count=1){
  const sender=offer===undefined;
  if(signal.aborted||connection||inbox||result==="checking")throw Error("Audit unavailable");
  if(sender&&(!Number.isInteger(count)||count<1||count>suffix().length))throw Error("No recent relay block");
  const blocks=sender?suffix().slice(-count):null;
  const pc=new RTCPeerConnection({iceServers:[]});
  const session={pc};
  connection=session;
  result="pairing";
  function ensure(){
   if(connection!==session)throw Error("Pair expired");
  }
  function fail(){
   if(connection!==session)return;
   // The peer can close immediately after the receipt. Transport events
   // must not overwrite a complete block waiting for local validation.
   if(!inbox)result="closed";
   close();
  }
  session.timer=setTimeout(fail,90000);
  pc.onconnectionstatechange=()=>{if(pc.connectionState==="failed")fail();};
  function remote(type,sdp){
   ensure();
   if(typeof sdp!=="string"||sdp.length>16384||
      sdp.match(/^m=.*$/gm)?.length!==1||!/^m=application /m.test(sdp))
    throw Error("Invalid pairing data");
   return pc.setRemoteDescription({type,sdp});
  }
  function channel(dc){
   if(connection!==session||session.dc||![LABEL,SERIES].includes(dc.label)||!dc.ordered){
    dc.close();fail();return;
   }
   session.dc=dc;
   dc.binaryType="arraybuffer";
   dc.onerror=dc.onclose=fail;
   const buf=new Uint8Array(LIMIT);
   const series=dc.label===SERIES,received=[];
   let size=0;
   if(sender)dc.onopen=()=>{
    try{
     ensure();
     budget.charge(blocks.reduce((n,b)=>n+b.length,0));
     for(const [index,block] of blocks.entries()){
      for(let i=0;i<block.length;i+=CHUNK)dc.send(block.slice(i,i+CHUNK));
      dc.send(index===blocks.length-1?"end":"next");
     }
    }catch{fail();}
   };
   dc.onmessage=({data})=>{
    try{
     ensure();
     if(sender){
      if(data!=="received")throw Error();
      result="sent";close();return;
     }
     if(series&&data==="next"&&size>=120&&received.length<MAX_BLOCKS-1){
      received.push(buf.slice(0,size));size=0;return;
     }
     if(data==="end"&&size>=120&&!inbox){
      dc.send("received");
      received.push(buf.slice(0,size));inbox=received;result="queued";
      dc.onmessage=null;
      dc.onclose=()=>{if(connection===session)close();};
      return;
     }
     if(!(data instanceof ArrayBuffer)||!data.byteLength||data.byteLength>CHUNK||
        size%CHUNK||size+data.byteLength>LIMIT)throw Error();
     budget.charge(data.byteLength);
     buf.set(new Uint8Array(data),size);
     size+=data.byteLength;
    }catch{fail();}
   };
  }
  try{
   if(sender){
    channel(pc.createDataChannel(count===1?LABEL:SERIES));
    session.finish=async answer=>{
     try{await remote("answer",answer);}catch(error){fail();throw error;}
    };
   }else{
    pc.ondatachannel=e=>channel(e.channel);
    await remote("offer",offer);
   }
   await pc.setLocalDescription(sender?await pc.createOffer():await pc.createAnswer());
   if(pc.iceGatheringState!=="complete")await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error("ICE timeout")),8000);
    pc.onicegatheringstatechange=()=>{
     if(pc.iceGatheringState==="complete"){clearTimeout(timer);resolve();}
    };
   });
   ensure();
   if(!/^a=candidate:/m.test(pc.localDescription.sdp))throw Error("No direct ICE candidate");
   return pc.localDescription.sdp;
  }catch(error){fail();throw error;}
 }
 const api=Object.freeze({
  offer:(count=1)=>pair(undefined,count),
  answer:sdp=>{if(typeof sdp!=="string")throw Error("Missing offer");return pair(sdp);},
  finish:sdp=>{
   if(!connection?.finish)throw Error("No pending offer");
   const finish=connection.finish;
   delete connection.finish;
   return finish(sdp);
  },
  available:()=>suffix().length,
  status:()=>result,
  cancel:()=>{close();inbox=null;if(result!=="checking")result="closed";}
 });
 return {api,
  remember(frame){
   if(!signal.aborted&&frame.raw.length===120&&frame.payload.length<=65536)
   {
    if(frame.id&&recent.some(item=>item.id===frame.id))return;
    recent.push({id:frame.id,parent:hex(frame.raw.slice(8,40)),data:concat(frame.raw,frame.payload)});
    if(recent.length>MAX_BLOCKS)recent.shift();
   }
  },
  async drain(chain,now){
   if(!inbox||signal.aborted)return;
   const block=inbox;
   inbox=null;close();result="checking";
   try{result=Object.freeze(await auditSeries(chain,block,now,signal));}
   catch{result="unverified";}
  }
 };
}
