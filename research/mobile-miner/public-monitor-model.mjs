// Research-only public monitor data model. Never use telemetry for ledger decisions.
import {verifyReport} from "./public-telemetry-mobile.mjs";

const MAX_RELAYS=8, MAX_REPORTS=2048, MAX_IDENTITIES=2048;
export async function summarizePublicReports(snapshots,now,crypto=globalThis.crypto){
  if(!Number.isSafeInteger(now)||now<0||!Array.isArray(snapshots)||snapshots.length>MAX_RELAYS)
    throw new Error("Invalid observation window");
  let checked=0,available=0,rejected=0;
  const selected=new Map();
  for(const snapshot of snapshots){
    // null means unavailable; empty array means successfully observed no reports.
    if(snapshot===null)continue;
    if(!Array.isArray(snapshot)||snapshot.length>MAX_REPORTS-checked)throw new Error("Observation budget exceeded");
    checked+=snapshot.length;available++;
    for(const envelope of snapshot){
      if(!await verifyReport(envelope,now,crypto)){rejected++;continue;}
      const r=envelope.report,old=selected.get(r.identity);
      if(!old){
        if(selected.size>=MAX_IDENTITIES)throw new Error("Identity budget exceeded");
        selected.set(r.identity,{report:r,conflict:false});
      }else if(r.timestamp>old.report.timestamp){
        selected.set(r.identity,{report:r,conflict:false});
      }else if(r.timestamp===old.report.timestamp&&r.rate_milli_hs!==old.report.rate_milli_hs){
        old.conflict=true;
      }
    }
  }
  const rows=[...selected.values()].filter(x=>!x.conflict);
  const total=rows.reduce((sum,x)=>sum+BigInt(x.report.rate_milli_hs),0n);
  return Object.freeze({source:"miner-reported",ledgerAuthority:false,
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
