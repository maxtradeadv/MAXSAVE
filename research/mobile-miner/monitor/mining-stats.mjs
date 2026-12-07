import {hex, sha} from "../header-chain.mjs";

const networkWindow = 24;

export function summarizeMining(chain, address, recentLimit = 20) {
  const tip = chain.entries.get(chain.tip);
  const entries = [tip];
  while (entries.at(-1).parent) entries.push(chain.entries.get(entries.at(-1).parent));
  entries.reverse();
  const oldest = entries[Math.max(1, entries.length - networkWindow)] ?? tip;
  const elapsed = tip.timestamp - oldest.timestamp;
  const networkHashrate = elapsed > 0n ? Number(tip.work - oldest.work) / Number(elapsed) : null;

  const recent = [];
  let blocks = 0, work = 0n, earned = 0n;
  const timeline = entries.map((entry, index) => {
    if (address) {
      if (entry.state?.pendingMiner === address) {
        const successor = entries[index + 1];
        const payout = successor?.state.coins.get(successor.id + ":reward");
        blocks++;
        work += entry.work - entries[index - 1].work;
        recent.push({height: entry.height, timestamp: entry.timestamp, reward: successor ? payout?.atoms ?? 0n : null});
      }
      // A reward enters the cumulative total at the timestamp of its payout block.
      const payout = entry.state?.coins.get(entry.id + ":reward");
      if (payout?.owner === address) earned += payout.atoms;
    }
    return {
      timestamp: entry.timestamp,
      network: {blocks: entry.height, work: entry.work, reward: entry.state?.issued ?? 0n},
      wallet: address ? {blocks, work, reward: earned} : null,
    };
  });
  return {tip, networkHashrate, timeline, recent: recent.slice(Math.max(0, recent.length - recentLimit)).reverse()};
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
