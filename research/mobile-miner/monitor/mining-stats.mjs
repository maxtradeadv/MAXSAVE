import {hex, sha} from "../header-chain.mjs";

const networkWindow = 24;

export function summarizeMining(chain, address, recentLimit = 20) {
  const tip = chain.entries.get(chain.tip);
  let successor = null;
  let blocks = 0;
  let earned = 0n;
  const recent = [];
  const networkRecent = [];
  let oldest = tip;
  for (let entry = tip; entry.height > 0; entry = chain.entries.get(entry.parent)) {
    const payout = successor?.state.coins.get(successor.id + ":reward");
    const sample = {
      height: entry.height,
      timestamp: entry.timestamp,
      reward: successor ? payout?.atoms ?? 0n : null,
    };
    if (networkRecent.length < networkWindow) {
      networkRecent.push(sample);
      oldest = entry;
    }
    if (address && entry.state.pendingMiner === address) {
      const reward = payout?.owner === address ? payout.atoms : 0n;
      blocks++;
      earned += reward;
      if (recent.length < recentLimit) {
        recent.push({...sample, reward: successor ? reward : null});
      }
    }
    if (!address && networkRecent.length === networkWindow) break;
    successor = entry;
  }
  const elapsed = tip.timestamp - oldest.timestamp;
  const networkHashrate = elapsed > 0n ? Number(tip.work - oldest.work) / Number(elapsed) : null;
  return {tip, networkReward: tip.state?.issued ?? 0n, networkHashrate, networkRecent, blocks, earned, recent};
}

export async function acceptArchiveRow(chain, row, cursor, now) {
  if (row?.seq !== cursor + 1 || typeof row.data !== "string" || row.data.length > 87600) {
    throw new Error("Urutan frame relay tidak valid.");
  }
  const data = Uint8Array.from(atob(row.data), char => char.charCodeAt(0));
  const raw = data.subarray(0, 120);
  if (data.length > 65656 || hex(raw.subarray(8, 40)) !== row.parent ||
      hex(await sha(await sha(raw))) !== row.id) {
    throw new Error("Identitas frame relay tidak cocok.");
  }
  return chain.accept(raw, data.subarray(120), now);
}
