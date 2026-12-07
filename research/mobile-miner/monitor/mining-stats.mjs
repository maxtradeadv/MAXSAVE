import {hex, sha} from "../header-chain.mjs";
import {CAP, HORIZON, YEAR, calendarBudget} from "../emission.mjs";

const secondsPerDay = 86400n;
const jakartaOffset = 7n * 3600n;

export function summarizeMining(chain, address) {
  const tip = chain.entries.get(chain.tip);
  const entries = [tip];
  while (entries.at(-1).parent) entries.push(chain.entries.get(entries.at(-1).parent));
  entries.reverse();

  const timeline = [];
  let blocks = 0, earned = 0n;
  for (const entry of entries) {
    if (address) {
      if (entry.state?.pendingMiner === address) blocks++;
      // A reward enters the cumulative total at the timestamp of its payout block.
      const payout = entry.state?.coins.get(entry.id + ":reward");
      if (payout?.owner === address) earned += payout.atoms;
    }
    const day = Number((entry.timestamp + jakartaOffset) / secondsPerDay);
    const point = {
      day,
      network: {blocks: entry.height, reward: entry.state?.issued ?? 0n},
      wallet: address ? {blocks, reward: earned} : null,
    };
    if (timeline.at(-1)?.day === day) timeline[timeline.length - 1] = point;
    else timeline.push(point);
  }

  const elapsed = chain.elapsed(tip);
  if (elapsed >= HORIZON) return {timeline, yearEnd: null};
  // Match the desktop miner's annual pacing estimate from the verified chain.
  const year = elapsed / YEAR + 1n;
  const end = year * YEAR;
  const reward = calendarBudget(CAP, end) - timeline.at(-1).network.reward;
  const yearEnd = {
    year: Number(year),
    blocks: Math.max(0, Number(end / 60n) - tip.height),
    reward: reward > 0n ? reward : 0n,
  };
  return {timeline, yearEnd};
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
