"""Read desktop miner speed reports without modifying the miner or its engine."""
import argparse
import json
import math
import os
import queue
import threading
import urllib.request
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


ENDPOINT = "https://mobile.maxsave.workers.dev/api/v2/monitor-telemetry"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_report(report, token):
    request = urllib.request.Request(
        ENDPOINT, data=json.dumps(report).encode("utf-8"),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method="POST")
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=5) as response:
        return response.status == 200


class Sender:
    """Bounded asynchronous delivery; never hold up the miner's log reader."""
    def __init__(self, token):
        self.token = token
        self.pending = queue.Queue(maxsize=1)
        self.last = float("-inf")
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def offer(self, report):
        now = time.monotonic()
        if now - self.last < 65:
            return
        try:
            self.pending.put_nowait(report)
        except queue.Full:
            return
        self.last = now

    def run(self):
        while True:
            report = self.pending.get()
            try:
                send_report(report, self.token)
            except Exception:
                print("Telemetry unavailable; mining unaffected.", file=sys.stderr, flush=True)
            finally:
                self.pending.task_done()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--address", required=True)
    parser.add_argument("--send", action="store_true", help="Opt in to private HTTPS telemetry")
    args = parser.parse_args()
    if not WORKER.fullmatch(args.worker) or not ADDRESS.fullmatch(args.address):
        parser.error("Use a worker label and a 64-character public wallet address.")
    token = os.environ.get("MAXSAVE_TELEMETRY_WRITE_TOKEN", "")
    if args.send and not ADDRESS.fullmatch(token):
        parser.error("Set MAXSAVE_TELEMETRY_WRITE_TOKEN in the local environment.")
    sender = Sender(token) if args.send else None
    # Default stays local-only. Counters are session-local.
    for line in sys.stdin:
        report = parse_report(line)
        if report is not None:
            value = dict(report, schema=1, worker=args.worker,
                         address=args.address, timestamp=int(time.time()),
                         source="miner-reported", ledger_authority=False)
            print(json.dumps(value), flush=True)
            if sender:
                sender.offer(value)


if __name__ == "__main__":
    main()
