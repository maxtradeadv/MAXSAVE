"""Summarize chronological prune_miner --sample JSON lines from one miner."""
import json
import sys


def summarize(lines):
    first = last = None
    count = peak = 0
    low = None
    gap = busy = 0
    for line in lines:
        row = json.loads(line)
        stamp, size, free = (row.get(k) for k in ("timestamp", "total_bytes", "free_bytes"))
        if any(type(v) is not int or v < 0 for v in (stamp, size, free)):
            raise ValueError("invalid storage sample")
        if last is not None and stamp < last[0]:
            raise ValueError("samples must be chronological")
        if last is not None:
            gap = max(gap, stamp-last[0])
        busy += row.get("status") == "busy"
        last = stamp, size
        if first is None:
            first = last
        count += 1
        peak = max(peak, size)
        low = free if low is None else min(low, free)
    if not first or first[0] == last[0]:
        raise ValueError("need at least two different sample times")
    return dict(samples=count, busy_samples=busy, longest_gap_seconds=gap, elapsed_seconds=last[0]-first[0],
                change_bytes=last[1]-first[1], peak_sample_bytes=peak, min_free_bytes=low)


if __name__ == "__main__":
    print(json.dumps(summarize(sys.stdin)))
