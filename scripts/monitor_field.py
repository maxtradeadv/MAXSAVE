"""Read one public page per trusted origin. Emit aggregates only."""
import argparse
import http.client
import json
from pathlib import Path
import sys
from time import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"research/mobile-miner"))
from public_telemetry_runtime import HERE, _load, monitor_origins

https = _load("telemetry_field_https", HERE/"public-telemetry-https.py")
protocol = https.protocol


def observe(origins, transport, now):
    pages = []
    more = False
    for origin in origins:
        try:
            page = transport.page(origin, limit=20)
            if not isinstance(page, dict) or "wallet" in page:
                continue
            reports = page.get("reports")
            if not isinstance(reports, list) or len(reports) > 20:
                continue
            if any(not isinstance(e, dict) or not isinstance(e.get("report"), dict) for e in reports):
                continue
            pages.append(reports)
            more |= page.get("next_cursor") is not None
        except (OSError, ValueError, RecursionError, http.client.HTTPException):
            continue
    merged = protocol.merge_signed_snapshots(pages, now, capacity=80)
    active = [r for r in merged["workers"] if now-r["timestamp"] <= 76*60]
    return dict(configured=len(origins), available=len(pages), more_pages=more,
                signed_observed=merged["observed_identities"] if pages else None,
                active=len(active) if pages else None,
                active_milli_hs=sum(r["rate_milli_hs"] for r in active) if pages else None,
                conflicts=merged["conflicts"], full_network=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdin", action="store_true", help="Read one bounded public snapshot from standard input")
    parser.add_argument("origins", nargs="*", help="1–4 HTTPS telemetry origins without paths")
    args = parser.parse_args()
    try:
        if args.stdin:
            if args.origins:
                raise ValueError
            raw = sys.stdin.buffer.read(262145)
            if len(raw) > 262144:
                raise ValueError
            page = json.loads(raw)
            origins = ["stdin"]
            client = SimpleNamespace(page=lambda origin, limit: page)
        elif 1 <= len(args.origins) <= 4:
            origins = monitor_origins(args.origins)
            client = https.PublicHTTPS(list(origins))
        else:
            raise ValueError
    except (ValueError, RecursionError):
        parser.error("Expected 1–4 distinct HTTPS origins")
    result = observe(origins, client, int(time()))
    print(json.dumps(result))
    sys.exit(0 if result["available"] else 1)
