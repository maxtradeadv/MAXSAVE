// Research-only public monitor data model. Never use telemetry for ledger decisions.
import {verifyReport} from "./public-telemetry-mobile.mjs";

const MAX_RELAYS=8, MAX_REPORTS=2048, MAX_IDENTITIES=2048;
export async function summarizePublicReports(snapshots,now,crypto=globalThis.crypto,policy={}){
  if(!Number.isSafeInteger(now)||now<0||!Array.isArray(snapshots)||snapshots.length>MAX_RELAYS)
    throw new Error("Invalid observation window");
  const {operators=null,minOperators=1,maxMilliHs=null,localWallet=null}=policy;
  if(operators!==null&&(!Array.isArray(operators)||operators.length!==snapshots.length||
     operators.some(op=>typeof op!=="string"||!/^[a-z0-9_-]{1,40}$/.test(op)))||
     !Number.isSafeInteger(minOperators)||minOperators<1||minOperators>1&&(!operators||new Set(operators).size<minOperators)||
     maxMilliHs!==null&&(!Number.isSafeInteger(maxMilliHs)||maxMilliHs<1)||
     localWallet!==null&&(typeof localWallet!=="string"||!/^[a-f0-9]{64}$/.test(localWallet)))
    throw Error("Invalid monitor policy");
  let checked=0,available=0,rejected=0;
  const selected=new Map();
  for(const [index,snapshot] of snapshots.entries()){
    const operator=operators?.[index]??"unlabelled";
    // null means unavailable; empty array means successfully observed no reports.
    if(snapshot===null)continue;
    if(!Array.isArray(snapshot)||snapshot.length>MAX_REPORTS-checked)throw new Error("Observation budget exceeded");
    checked+=snapshot.length;available++;
    for(const envelope of snapshot){
      const stamp=envelope?.report?.timestamp;
      if(!Number.isSafeInteger(stamp)||stamp>now+300||now-stamp>72*3600||!await verifyReport(envelope,stamp,crypto)){rejected++;continue;}
      const r=envelope.report,old=selected.get(r.identity);
      if(!old){
        if(selected.size>=MAX_IDENTITIES)throw new Error("Identity budget exceeded");
        selected.set(r.identity,{report:r,conflict:false,seen:new Set([operator])});
      }else if(r.timestamp>old.report.timestamp){
        selected.set(r.identity,{report:r,conflict:false,seen:new Set([operator])});
      }else if(r.timestamp===old.report.timestamp&&(r.rate_milli_hs!==old.report.rate_milli_hs||
                r.wallet!==old.report.wallet||r.device!==old.report.device)){
        old.conflict=true;
      }else if(r.timestamp===old.report.timestamp){
        old.seen.add(operator);
      }
    }
  }
  // Resolve conflicts across the full sample before applying the local filter.
  const rows=[...selected.values()].filter(x=>!x.conflict&&
    (localWallet===null||x.report.wallet===localWallet));
  const active=rows.filter(x=>now-x.report.timestamp<=76*60);
  const high=x=>maxMilliHs!==null&&x.report.rate_milli_hs>maxMilliHs;
  const screened=active.filter(x=>!high(x)&&x.seen.size>=minOperators);
  const total=rows.reduce((sum,x)=>sum+BigInt(x.report.rate_milli_hs),0n);
  return Object.freeze({source:"miner-reported",ledgerAuthority:false,
    ...(localWallet!==null?{scope:"sampled-wallet"}:{}),
    ...(operators||maxMilliHs!==null?{screening:{
      minOperators,maxMilliHs,
      aboveLimit:available?active.filter(high).length:null,
      insufficientOperators:available?active.filter(x=>x.seen.size<minOperators).length:null,
      identities:available?screened.length:null,
      milliHs:available?screened.reduce((n,x)=>n+BigInt(x.report.rate_milli_hs),0n).toString():null
    }}:{}),
    activeIdentities:available?active.length:null,
    activeMilliHs:available?active.reduce((sum,x)=>sum+BigInt(x.report.rate_milli_hs),0n).toString():null,
    observedIdentities:available?rows.length:null,
    reportedMilliHs:available?total:null,
    availableRelays:available,configuredRelays:snapshots.length,
    conflictingIdentities:[...selected.values()].filter(x=>x.conflict).length,
    rejectedReports:rejected,observedAt:now,
    // These are partial observations even when every configured relay responds.
    networkCoverageKnown:false});
}

export function publicMonitorText(summary){
  const fmt=new Intl.NumberFormat("id-ID");
  const rate=summary.reportedMilliHs;
  const fraction=rate===null?"":(rate%1000n).toString().padStart(3,"0").replace(/0+$/,"");
  return {
    workers:summary.observedIdentities===null?"—":fmt.format(summary.observedIdentities),
    hashrate:rate===null?"—":fmt.format(rate/1000n)+(fraction?","+fraction:"")+" H/s",
    coverage:fmt.format(summary.availableRelays)+"/"+fmt.format(summary.configuredRelays)+" relay teramati",
    note:"Identitas dan hashrate dilaporkan miner; cakupan jaringan tidak diketahui. Bukan estimasi PoW atau bukti saldo."
  };
}

// Render into the existing hidden worker panel only when explicitly called by a
// future integration. No requests, storage, timer, RandomX or automatic activation.
export function renderPublicMonitor(panel,summary){
  const values=publicMonitorText(summary),doc=panel.ownerDocument;
  const title=doc.createElement("h2");title.id="workers-title";title.textContent="Hashrate & mining workers";
  const grid=doc.createElement("div");grid.className="stat-grid";
  for(const [label,value] of [["Identitas telemetry teramati",values.workers],["Hashrate yang dilaporkan",values.hashrate]]){
    const stat=doc.createElement("div");stat.className="stat";
    const caption=doc.createElement("span");caption.textContent=label;
    const strong=doc.createElement("strong");strong.textContent=value;
    stat.append(caption,strong);grid.append(stat);
  }
  const status=doc.createElement("p");status.className="details";status.textContent=values.coverage+" · "+(summary.availableRelays?"Observasi parsial":"Data tidak tersedia");
  const note=doc.createElement("p");note.className="details";note.textContent=values.note;
  panel.replaceChildren(title,grid,status,note);panel.hidden=false;
}

const claimHex=/^[a-f0-9]{64}$/;
const claimGenesis="c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389";
export async function verifyDeviceClaim(envelope,crypto=globalThis.crypto){
  try{
    if(!envelope||Object.keys(envelope).sort().join(",")!=="report,signature")return false;
    const r=envelope.report;
    if(!r||Object.keys(r).sort().join(",")!=="address,block_id,genesis,identity,schema"||
      r.schema!==1||r.genesis!==claimGenesis||![r.address,r.block_id,r.identity].every(v=>typeof v==="string"&&claimHex.test(v))||
      typeof envelope.signature!=="string"||!/^[a-f0-9]{128}$/.test(envelope.signature))return false;
    const bytes=s=>Uint8Array.from(s.match(/../g),v=>parseInt(v,16));
    const key=await crypto.subtle.importKey("raw",bytes(r.identity),"Ed25519",false,["verify"]);
    const payload=new TextEncoder().encode("MAXSAVE/device-block-claim/v1\0"+JSON.stringify(r,Object.keys(r).sort()));
    return await crypto.subtle.verify("Ed25519",key,bytes(envelope.signature),payload);
  }catch{return false;}
}

// Requires an independently verified, complete active-chain view. A device
// signature proves only who made the claim, not who physically mined a block.
// Never infer a device from a wallet address or an orphaned block.
export async function summarizeDeviceClaims(chain,address,claims,crypto=globalThis.crypto){
  if(typeof address!=="string"||!claimHex.test(address)||!Array.isArray(claims)||claims.length>2048)
    throw Error("Invalid claim page");
  const candidates=new Map();
  for(const envelope of claims){
    if(!await verifyDeviceClaim(envelope,crypto)||envelope.report.address!==address)continue;
    const {block_id,identity}=envelope.report;
    if(!candidates.has(block_id))candidates.set(block_id,new Set());
    candidates.get(block_id).add(identity);
  }
  const history=[];
  let entry=chain.entries.get(chain.tip),successor=null;
  if(!entry)throw Error("Missing active tip");
  while(entry.parent){
    if(entry.state?.pendingMiner===address){
      const ids=[...(candidates.get(entry.id)??[])];
      let reward=null;
      if(successor){
        if(typeof successor.state?.issued!=="bigint"||typeof entry.state?.issued!=="bigint"||successor.state.issued<entry.state.issued)
          throw Error("Incomplete verified reward state");
        reward=successor.state.issued-entry.state.issued;
      }
      history.push({blockId:entry.id,height:entry.height,timestamp:entry.timestamp,rewardAtoms:reward,
        claimedIdentity:ids.length===1?ids[0]:null,
        attribution:ids.length===1?"device-reported":ids.length?"conflicting-claims":"unknown",
        ledgerVerified:true,deviceVerified:false});
    }
    successor=entry;
    entry=chain.entries.get(entry.parent);
    if(!entry)throw Error("Incomplete active chain");
  }
  return history;
}

// Historic samples are verified against their own signed observation timestamp;
// this does not mean the reported rate was physically measured. Missing hours
// stay null rather than implying zero hashrate.
export async function hourlyRateSeries(envelopes,identity,now,crypto=globalThis.crypto){
  if(typeof identity!=="string"||!claimHex.test(identity)||!Number.isSafeInteger(now)||now<0||
     !Array.isArray(envelopes)||envelopes.length>2048)throw Error("Invalid history");
  const end=Math.floor(now/3600),start=end-71;
  const selected=new Map();
  for(const envelope of envelopes){
    const r=envelope?.report;
    if(!r||r.identity!==identity||!Number.isSafeInteger(r.timestamp)||r.timestamp<0||r.timestamp>now)continue;
    const hour=Math.floor(r.timestamp/3600);
    if(hour<start||hour>end||!await verifyReport(envelope,r.timestamp,crypto))continue;
    const old=selected.get(hour);
    if(!old)selected.set(hour,{stamp:r.timestamp,rate:r.rate_milli_hs,conflict:false});
    else if(r.timestamp!==old.stamp||r.rate_milli_hs!==old.rate)old.conflict=true;
  }
  return Array.from({length:72},(_,i)=>{
    const hour=start+i,entry=selected.get(hour);
    return {timestamp:hour*3600,rateHs:entry&&!entry.conflict?entry.rate/1000:null};
  });
}

export function groupDeviceHistory(rows){
  const groups=new Map();
  for(const row of rows){
    const id=row.claimedIdentity??"unknown";
    let g=groups.get(id);
    if(!g){g={identity:id,blocks:0,rewardAtoms:0n,pending:0};groups.set(id,g);}
    g.blocks++;
    if(row.rewardAtoms===null)g.pending++;
    else g.rewardAtoms+=row.rewardAtoms;
  }
  return [...groups.values()].sort((a,b)=>b.blocks-a.blocks||a.identity.localeCompare(b.identity));
}
export function renderDeviceHistory(panel,groups,{truncated=false,storageUnavailable=false,formatReward}){
  const doc=panel.ownerDocument;
  const heading=doc.createElement("h2");heading.id="workers-title";heading.textContent="Riwayat perangkat";
  const note=doc.createElement("p");note.className="details";
  note.textContent="Blok dan reward dari snapshot blockchain terverifikasi. Identitas perangkat berdasarkan laporan lokal, bukan bukti perangkat fisik.";
  if(truncated)note.textContent+=" Sebagian laporan belum dimuat; blok lainnya masuk Unknown.";
  if(storageUnavailable)note.textContent+=" Penyimpanan perangkat tidak tersedia.";
  const table=doc.createElement("table");table.className="device-history";
  const header=doc.createElement("thead"),tr=doc.createElement("tr");
  for(const label of ["Perangkat","Blok","Reward"]){const th=doc.createElement("th");th.scope="col";th.textContent=label;tr.append(th);}
  header.append(tr);table.append(header);
  const body=doc.createElement("tbody");
  const fmt=new Intl.NumberFormat("id-ID");
  for(const group of groups){
    const row=doc.createElement("tr");
    for(const value of [group.identity==="unknown"?"Unknown":"Perangkat "+group.identity.slice(0,12),
      fmt.format(group.blocks),formatReward(group.rewardAtoms)+(group.pending?" · "+fmt.format(group.pending)+" pending":"")]){
      const cell=doc.createElement("td");cell.textContent=value;row.append(cell);
    }
    body.append(row);
  }
  table.append(body);
  if(!groups.length){const empty=doc.createElement("p");empty.className="details";empty.textContent="Belum tersedia riwayat blok wallet.";panel.replaceChildren(heading,empty,note);}
  else panel.replaceChildren(heading,table,note);
}
