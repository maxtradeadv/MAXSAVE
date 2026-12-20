"""Offline request model. Does not contact relays or GitHub."""
import argparse
import csv
import sys


def rates(lean, full=1, restarts=0):
    """Mean requests per minute for one desktop, two healthy official routes."""
    if not 1 <= full <= 12 or not 0 <= restarts <= 60:
        raise ValueError("expected 1..12 full rounds/min and 0..60 restarts/hour")
    sync = 5*full + 2*(12-full) if lean else 5*12
    mempool = 6 if lean else 12
    # One backup peer-list read per minute. Assume a successful hourly report.
    # Charge a fresh directory read per restart, capped at normal discovery rate.
    mobile = min(1, (1+restarts)/60) if lean else 1
    github = min(1, (1/24+restarts)/60) if lean else 1
    return sync + mempool + 1 + mobile + 3/60, github


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--miners", type=int, nargs="+", default=[1000, 100000, 1000000, 5000000])
    parser.add_argument("--full", type=int, default=1, help="full checks including changed rounds per minute")
    parser.add_argument("--restarts", type=float, default=0, help="additional directory fetches per miner per hour")
    args = parser.parse_args()
    if any(n <= 0 for n in args.miners):
        parser.error("miners must be positive")
    out = csv.writer(sys.stdout)
    out.writerow(["miners", "mode", "destination", "per_second", "per_minute", "per_hour", "per_day"])
    for n in args.miners:
        for lean in (False, True):
            for site, rate in zip(("Cloudflare", "GitHub"), rates(lean, args.full, args.restarts)):
                out.writerow([n, "hemat" if lean else "standard", site,
                              *(round(n*rate*scale, 2) for scale in (1/60, 1, 60, 1440))])


if __name__ == "__main__":
    main()
