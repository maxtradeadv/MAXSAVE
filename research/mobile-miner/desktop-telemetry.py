"""Read desktop miner speed reports without modifying the miner or its engine."""
import argparse
import json
import math
import os
import queue
import threading
import urllib.request
import urllib.error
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
IMAC_ENDPOINT = "https://imac.tail676c17.ts.net:8443/api/v2/monitor-telemetry"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def send_report(report, token, endpoint=ENDPOINT):
    if endpoint not in (ENDPOINT, IMAC_ENDPOINT):
        raise ValueError("Unapproved telemetry endpoint")
    request = urllib.request.Request(
        endpoint, data=json.dumps(report).encode("utf-8"),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "User-Agent": "MAXSAVE-Telemetry/1.0"},
        method="POST")
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=5) as response:
        return response.status == 200


class Sender:
    """Bounded asynchronous delivery; never hold up the miner's log reader."""
    def __init__(self, token, endpoint=ENDPOINT, label="cloudflare"):
        self.endpoint = endpoint
        self.label = label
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
                if send_report(report, self.token, self.endpoint):
                    print(f"Telemetry {self.label}: accepted", file=sys.stderr, flush=True)
            except urllib.error.HTTPError as error:
                print(f"Telemetry {self.label}: HTTP {error.code}", file=sys.stderr, flush=True)
            except Exception as error:
                print(f"Telemetry {self.label}: {type(error).__name__}", file=sys.stderr, flush=True)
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
    imac_token = os.environ.get("MAXSAVE_IMAC_TELEMETRY_WRITE_TOKEN", "")
    if args.send and ((not token and not imac_token) or (token and not ADDRESS.fullmatch(token))):
        parser.error("Set at least one valid telemetry write token.")
    if args.send and imac_token and (not ADDRESS.fullmatch(imac_token) or imac_token == token):
        parser.error("Use a separate 64-character iMac telemetry write token.")
    senders = [Sender(token)] if args.send and token else []
    if args.send and imac_token:
        senders.append(Sender(imac_token, IMAC_ENDPOINT, "imac"))
    # Default stays local-only. Counters are session-local.
    for line in sys.stdin:
        report = parse_report(line)
        if report is not None:
            value = dict(report, schema=1, worker=args.worker,
                         address=args.address, timestamp=int(time.time()),
                         source="miner-reported", ledger_authority=False)
            print(json.dumps(value), flush=True)
            for sender in senders:
                sender.offer(value)


if __name__ == "__main__":
    main()
