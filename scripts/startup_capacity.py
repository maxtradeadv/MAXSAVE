"""Offline FIFO model of fresh checkpoint transfers, not a live load test."""
import argparse
import json
import random


def capacity(nodes, payload_bytes, mbps, spread, seed=230):
    if (any(type(n) is not int or n < 1 for n in (nodes, payload_bytes, mbps, spread))
            or nodes > 1000000 or spread > 86400):
        raise ValueError("invalid startup scenario")
    arrivals = [0] * spread
    rng = random.Random(seed)
    for _ in range(nodes):
        arrivals[rng.randrange(spread)] += 1

    # One work-conserving FIFO link. Work is in bytes, time in seconds.
    rate = mbps * 125000
    backlog = peak = 0
    batches = []
    for count in arrivals:
        backlog = max(0, backlog - rate)
        if count:
            batches.append((backlog, count))
            backlog += count * payload_bytes
            peak = max(peak, backlog)

    def completed(seconds):
        # Count transfers finishing within this delay from their own arrival.
        return sum(min(count, max(0, seconds * rate - queued) // payload_bytes)
                   for queued, count in batches)

    low, high = 0, (peak + rate - 1) // rate
    while low < high:
        mid = (low + high) // 2
        if 100 * completed(mid) >= 95 * nodes:
            high = mid
        else:
            low = mid + 1
    return dict(model="fifo-payload-only", nodes=nodes, payload_bytes=payload_bytes,
                spread_s=spread, seed=seed, link_mbps=mbps, total_bytes=nodes * payload_bytes,
                peak_starts_per_s=max(arrivals), transfer_within_60s=completed(60),
                transfer_p95_s_ceiling=low)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload-bytes", type=int, required=True)
    parser.add_argument("--mbps", type=int, required=True)
    parser.add_argument("--spread", type=int, default=86400)
    parser.add_argument("--seed", type=int, default=230)
    args = parser.parse_args()
    for size in (10000, 100000, 1000000):
        print(json.dumps(capacity(size, args.payload_bytes, args.mbps, args.spread, args.seed)))
