import {hex, sha} from "../header-chain.mjs";
import {CAP, HORIZON, YEAR, calendarBudget} from "../emission.mjs";

const secondsPerDay = 86400n;
const jakartaOffset = 7n * 3600n;

// Cache by chain identity and wallet; rebuild on reorg.
const summaries = new WeakMap();
export function summarizeMining(chain, address) {
  const tip = chain.entries.get(chain.tip);
  const cached = summaries.get(chain);
  const entries = [];
  let entry = tip;
  const reusable = cached && cached.address === address;
  while (entry && (!reusable || entry.id !== cached.tip)) {
    entries.push(entry);
    entry = entry.parent ? chain.entries.get(entry.parent) : null;
  }
  const append = reusable && entry?.id === cached.tip;
  const timeline = append ? cached.timeline.slice() : [];
  let blocks = append ? cached.blocks : 0;
  let earned = append ? cached.earned : 0n;
  for (const entry of entries.reverse()) {
    if (address) {
      if (entry.state?.pendingMiner === address) blocks++;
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
  summaries.set(chain, {tip: tip.id, address, timeline, blocks, earned});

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

// Read-only period totals from the active, locally verified chain.
// Count each block by its own header timestamp, and reward by its payout timestamp.
// Buckets are (start, end]; cumulative series reset to zero at the period boundary.
export const miningPeriods = Object.freeze({"1h": 3600, "3h": 10800, "24h": 86400, "7d": 604800, "30d": 2592000});
export function summarizeMiningPeriod(chain, address, range, now) {
  const seconds = Object.hasOwn(miningPeriods, range) ? miningPeriods[range] : 0;
  if (!seconds || !Number.isSafeInteger(now)) throw new Error("Periode tidak valid.");
  const start = now - seconds;
  const count = range === "30d" ? 30 : 24;
  const buckets = Array.from({length: count}, () => ({
    network: {blocks: 0, reward: 0n},
    wallet: address ? {blocks: 0, reward: 0n} : null,
  }));
  let entry = chain.entries.get(chain.tip);
  while (entry.parent) {
    const parent = chain.entries.get(entry.parent);
    const timestamp = Number(entry.timestamp);
    // Active-chain timestamps are strictly increasing.
    if (timestamp <= start) break;
    if (timestamp > start && timestamp <= now) {
      const index = Math.min(count - 1, Math.ceil((timestamp - start) * count / seconds) - 1);
      const bucket = buckets[index];
      bucket.network.blocks++;
      bucket.network.reward += (entry.state?.issued ?? 0n) - (parent.state?.issued ?? 0n);
      if (address) {
        if (entry.state?.pendingMiner === address) bucket.wallet.blocks++;
        const payout = entry.state?.coins.get(entry.id + ":reward");
        if (payout?.owner === address) bucket.wallet.reward += payout.atoms;
      }
    }
    entry = parent;
  }
  const point = (timestamp, network, wallet) => ({
    day: (timestamp + Number(jakartaOffset)) / Number(secondsPerDay),
    network: {...network}, wallet: wallet ? {...wallet} : null,
  });
  const network = {blocks: 0, reward: 0n};
  const wallet = address ? {blocks: 0, reward: 0n} : null;
  const timeline = [point(start, network, wallet)];
  for (let i = 0; i < count; i++) {
    network.blocks += buckets[i].network.blocks;
    network.reward += buckets[i].network.reward;
    if (wallet) {
      wallet.blocks += buckets[i].wallet.blocks;
      wallet.reward += buckets[i].wallet.reward;
    }
    timeline.push(point(start + seconds * (i + 1) / count, network, wallet));
  }
  return timeline;
}

// Estimate expected hashes per second from active-chain cumulative work.
// Anchor to the verified tip, not wall-clock time; show the sample timestamp.
export function estimateNetworkHashrate(chain, seconds = 86400) {
  if (!Number.isSafeInteger(seconds) || seconds <= 0) throw new Error("invalid estimation window");
  const tip = chain.entries.get(chain.tip);
  if (!tip?.parent) return null;
  const cutoff = tip.timestamp - BigInt(seconds);
  let start = tip;
  while (start.parent && start.timestamp > cutoff) {
    start = chain.entries.get(start.parent);
    if (!start) return null;
  }
  const elapsed = tip.timestamp - start.timestamp;
  const work = tip.work - start.work;
  const blocks = tip.height - start.height;
  if (blocks < 2 || elapsed <= 0n || work <= 0n) return null;
  const rate = Number(work) / Number(elapsed);
  if (!Number.isFinite(rate)) return null;
  return {rate, blocks, seconds: Number(elapsed), timestamp: Number(tip.timestamp)};
}
