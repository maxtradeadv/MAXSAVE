import {hex, sha} from "../header-chain.mjs";

export function summarizeMining(chain, address, recentLimit = 20) {
  const tip = chain.entries.get(chain.tip);
  let successor = null;
  let blocks = 0;
  let earned = 0n;
  const recent = [];
  if (address) {
    for (let entry = tip; entry.height > 0; entry = chain.entries.get(entry.parent)) {
      if (entry.state.pendingMiner === address) {
        const payout = successor?.state.coins.get(successor.id + ":reward");
        const reward = payout?.owner === address ? payout.atoms : 0n;
        blocks++;
        earned += reward;
        if (recent.length < recentLimit) {
          recent.push({height: entry.height, timestamp: entry.timestamp, reward: successor ? reward : null});
        }
      }
      successor = entry;
    }
  }
  return {tip, networkReward: tip.state?.issued ?? 0n, blocks, earned, recent};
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
