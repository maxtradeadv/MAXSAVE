"""Opt-in Coin cache repair beside an already validating MAXSAVE relay."""
import argparse
import base64
import http.client
import json
import random
import re
import sqlite3
import time
import tempfile
import os
from contextlib import closing
from hashlib import sha256
from pathlib import Path

COIN = "coin.maxsave.workers.dev"
GENESIS = "c481fc8b33c7afc45acb8c5d740a81789a69b7895309283aa5145328eef5d389"
LIMIT = 4096
PAGE = 8
MAX_REPLY = 800000


class Hold(Exception):
    pass


class HTTPFailure(Hold):
    def __init__(self, code):
        super().__init__("HTTP %d" % code)
        self.code = code


def require(ok, message):
    if not ok:
        raise Hold(message)


def request(port, route, body=None):
    # No redirects, DNS-based peer hints, credentials or configurable POST target.
    if port is None:
        conn = http.client.HTTPSConnection(COIN, timeout=12)
    else:
        require(body is None, "local API is read-only")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    with closing(conn):
        data = None if body is None else json.dumps(body, separators=(",", ":")).encode()
        conn.request("GET" if data is None else "POST", "/api/v2/"+route, data,
                     {"Content-Type": "application/json", "Cache-Control": "no-cache"})
        with conn.getresponse() as response:
            if response.status != 200:
                raise HTTPFailure(response.status)
            raw = response.read(MAX_REPLY+1)
            require(len(raw) <= MAX_REPLY, "oversized response")
            result = json.loads(raw)
            require(isinstance(result, dict), "invalid response")
            return result


def network(status):
    require(status.get("genesis") == GENESIS and status.get("emission_version") == 4
            and status.get("database_ok") is True, "network or database mismatch")


def frame(row):
    data = base64.b64decode(row["data"], validate=True)
    header = data[:120]
    require(120 <= len(data) <= 65656 and header[:8] == b"MSVPOW02"
            and sha256(sha256(header).digest()).hexdigest() == row["id"]
            and sha256(data[120:]).digest() == header[40:72], "invalid frame")
    return data


class Backfill:
    def __init__(self, journal, port, publish=False, call=request, sleep=time.sleep):
        self.uri = journal.resolve(strict=True).as_uri()+"?mode=ro"
        self.port = port
        self.publish = publish
        self.call = call
        self.sleep = sleep
        self.cursor = None
        self.covered = None
        self.failures = 0

    def coin_count(self):
        status = self.call(None, "status")
        network(status)
        n = status["cached_blocks"]
        require(status["cache_limit"] == LIMIT and type(n) is int and 0 <= n <= LIMIT,
                "unexpected cache configuration")
        return n

    def local_tip(self):
        status = self.call(self.port, "status")
        network(status)
        tip = status["local_tip"]
        require(status.get("branch_locator") is True and re.fullmatch("[0-9a-f]{64}",tip)
                and type(status["local_height"]) is int and status["local_height"] > 0,
                "local node not ready")
        return tip

    def local_bytes(self, key):
        # Close each reader before any network I/O. Do not hold up the SQLite writer.
        with closing(sqlite3.connect(self.uri, uri=True, timeout=1)) as db:
            row = db.execute("SELECT raw,payload FROM lab_blocks WHERE block_id=?",
                             (bytes.fromhex(key),)).fetchone()
        require(row is not None, "block absent in local journal")
        return row[0]+row[1]

    def page(self, after, count):
        rows = self.call(None, "blocks?after="+str(after))["blocks"]
        require(type(rows) is list and len(rows)==count, "cache changed or short page")
        seen = {}
        for i, row in enumerate(rows, after+1):
            data = frame(row)
            require(row["seq"] == i and row["parent"] == data[8:40].hex()
                    and row["id"] not in seen, "invalid cache sequence")
            seen[row["id"]] = data
        return seen

    def find(self, n, tip):
        # Walk backwards across unrelated forks, at most two cache pages per tick.
        end = n if self.cursor is None else min(n,self.cursor)
        for _ in range(2):
            start = max(0,end-PAGE)
            if end:
                page = self.page(start,min(PAGE,n-start))
                keys = list(page)[:end-start]
            else:
                keys, page = [], {}
            locator = list(reversed(keys))
            if start == 0:
                locator.append(GENESIS)
            try:
                branch = self.call(self.port, "branch?id="+"&id=".join(locator))
            except HTTPFailure as exc:
                if exc.code != 404 or not start:
                    raise
                end = self.cursor = start
                continue
            require(branch["genesis"] == GENESIS and branch["tip"] == tip
                    and branch["common"] in locator, "branch changed")
            parent = branch["common"]
            if parent != GENESIS:
                require(self.local_bytes(parent)==page[parent], "anchor mismatch")
            rows = branch["blocks"]
            require(type(rows) is list and len(rows)<=PAGE, "invalid branch page")
            batch = []
            for row in rows:
                data = frame(row)
                require(data[8:40].hex()==parent and self.local_bytes(row["id"])==data,
                        "non-contiguous or unverified source")
                parent = row["id"]
                batch.append((parent,data))
            require(parent==tip or len(batch)==PAGE, "incomplete branch")
            self.cursor = None
            return batch
        return None

    def tick(self):
        tip = self.local_tip()
        if self.covered and self.covered[0]==tip and time.monotonic()<self.covered[1]:
            return "idle", 120
        self.covered = None
        n = self.coin_count()
        if n==LIMIT:
            return "cache full", 3600
        batch = self.find(n,tip)
        if batch is None:
            return "searching older anchors", 60
        if not batch:
            self.covered = (tip,time.monotonic()+900)
            return "tip present", 120
        batch = batch[:LIMIT-n]
        if not self.publish:
            return "preview %d blocks, zero POST" % len(batch), 180
        # Allow another operator to finish first. Cache admission is idempotent by ID.
        self.sleep(random.uniform(1,6))
        require(self.coin_count()==n, "cache moved, rescan")
        for i,(key,data) in enumerate(batch):
            if i:
                self.sleep(1)
            require(self.local_tip()==tip, "local tip changed, rescan")
            ack = self.call(None, "blocks", dict(type="block", genesis=GENESIS,
                            emission_version=4, data=base64.b64encode(data).decode("ascii")))
            require(ack.get("cached") is True and ack.get("id")==key, "bad acknowledgement")
        count = self.coin_count()
        require(n<count<=n+PAGE, "cache changed, verify on next pass")
        readback = self.page(n,count-n)
        require(all(readback.get(k)==v for k,v in batch), "readback incomplete")
        require(self.local_tip()==tip, "local tip changed after publication")
        return "readback %d through %s" % (len(batch),batch[-1][0][:12]), 60

    def step(self):
        try:
            result = self.tick()
        except Exception as exc:
            self.failures = min(self.failures+1,6)
            delay = min(1800,60*2**(self.failures-1))
            if isinstance(exc,HTTPFailure) and exc.code in (429,507):
                delay = max(900,delay)
            return "HOLD "+(str(exc) if isinstance(exc,Hold) else type(exc).__name__),delay
        self.failures = 0
        return result


def report(directory, status, delay):
    target=directory/"backfill-status.json"
    with tempfile.NamedTemporaryFile(mode="w",dir=directory,delete=False) as f:
        json.dump(dict(time=time.strftime("%Y-%m-%d %H:%M:%S"),result=status,
                       retry_seconds=delay),f)
    try:
        os.replace(f.name,target)
    except OSError:
        Path(f.name).unlink()
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--journal",type=lambda value: Path(value).expanduser(),required=True)
    p.add_argument("--port",type=int,default=18444)
    p.add_argument("--publish",action="store_true",help="allow sending public blocks to Coin")
    p.add_argument("--watch",action="store_true",help="repeat until stopped")
    p.add_argument("--report",action="store_true",help="store latest status beside journal")
    args=p.parse_args()
    if not 1024<=args.port<=65535:
        p.error("invalid port")
    job=Backfill(args.journal,args.port,args.publish)
    last=None
    while True:
        status,delay=job.step()
        if args.report:
            try:
                report(args.journal.parent,status,delay)
            except OSError:
                print("Status file unavailable",flush=True)
        if last!=status:
            print(time.strftime("%Y-%m-%d %H:%M:%S"),status,flush=True)
        if not args.watch:
            return 1 if status.startswith("HOLD") else 0
        last=status
        time.sleep(delay+random.uniform(0,15))


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
