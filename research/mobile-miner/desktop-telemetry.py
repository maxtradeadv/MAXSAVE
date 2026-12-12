"""Read desktop miner speed reports without modifying the miner or its engine."""
import argparse
import json
import math
import re
import sys
import time

ANSI = re.compile(r"\x1b\[[0-9;]*m")
REPORT = re.compile(
    r"speed 10s/60s/15m ([-0-9.]+) ([-0-9.]+) ([-0-9.]+)"
    r" H/s max ([0-9.]+) H/s · ([0-9,]+) hashes"
)
WORKER = re.compile(r"[a-zA-Z0-9_-]{1,32}")
ADDRESS = re.compile(r"[a-f0-9]{64}")


def parse_report(line):
    if len(line) > 4096:
        return None
    match = REPORT.search(ANSI.sub("", line))
    if not match:
        return None
    try:
        rates = [None if value == "-" else float(value) for value in match.groups()[:4]]
        hashes = int(match[5].replace(",", ""))
    except ValueError:
        return None
    if any(value is not None and (not math.isfinite(value) or not 0 <= value <= 1e12)
           for value in rates) or not 0 <= hashes <= 2**53 - 1:
        return None
    return dict(zip(("rate_10s", "rate_60s", "rate_15m", "peak_hs"), rates),
                total_hashes=hashes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--address", required=True)
    args = parser.parse_args()
    if not WORKER.fullmatch(args.worker) or not ADDRESS.fullmatch(args.address):
        parser.error("Use a worker label and a 64-character public wallet address.")
    # This standalone adapter emits local JSON only. No secrets, network,
    # miner control, or ledger authority. Report counters are session-local.
    for line in sys.stdin:
        report = parse_report(line)
        if report is not None:
            print(json.dumps(dict(report, schema=1, worker=args.worker,
                                  address=args.address, timestamp=int(time.time()),
                                  source="miner-reported", ledger_authority=False)),
                  flush=True)


if __name__ == "__main__":
    main()
