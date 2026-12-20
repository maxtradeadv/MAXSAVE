"""Prepare an aligned release candidate. No remote ledger or automatic pin changes."""
import base64
import hashlib
import json
from pathlib import Path
import os
import runpy
import tempfile
import time
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "engine-v2")]
from online_node import GENESIS, URL
from peer_v2 import MAX_BODY, PUBLIC_BACKUP_URL, PeerClient, blocks_route, page_limit
from pow_header_candidate import ResearchHeader
from release_checkpoint import read_release
from rolling_state import INTERVAL

LIMIT = 4 * 1024 * 1024


def height(snapshot):
    heights = {snapshot["genesis"]: 0}
    for ident, parent, *_ in snapshot["entries"]:
        heights[ident] = heights[parent] + 1
    return heights[snapshot["tip"]]


def suffix(fetch, sequence, boundary, parent, count, status=None):
    """Recheck the old cursor and consume only contiguous direct descendants."""
    after = sequence - 1
    frames = []
    while len(frames) < count:
        limit = page_limit(status or {}, sequence + count, after)
        rows = fetch(blocks_route(after, limit))["blocks"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= limit:
            raise ValueError("checkpoint not ready or invalid page")
        for row in rows:
            after += 1
            if type(row["seq"]) is not int or row["seq"] != after:
                raise ValueError("noncontiguous cursor")
            data = row["data"]
            if not isinstance(data, str) or len(data) > 87600:
                raise ValueError("invalid frame")
            raw = base64.b64decode(data, validate=True)
            header = ResearchHeader.decode(raw[:120])
            if (len(raw) > 65656 or row["id"] != header.block_id.hex()
                    or header.payload_hash != hashlib.sha256(raw[120:]).digest()):
                raise ValueError("frame identity mismatch")
            if after == sequence:
                if data != boundary:
                    raise ValueError("relay boundary changed")
                continue
            if header.parent.hex() != parent:
                raise ValueError("fork or reordered relay requires manual review")
            frames.append(data)
            parent = row["id"]
            if len(frames) == count:
                break
    return frames, parent


def mobile_request(url, path):
    """Use only the two fixed Mobile routes, with system HTTPS proxy support."""
    from urllib.request import build_opener, HTTPRedirectHandler, Request

    class RejectRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    base = {URL: "https://mobile.maxsave.workers.dev/api/v2/",
            PUBLIC_BACKUP_URL: PUBLIC_BACKUP_URL}[url]
    req = Request(base + path, headers={"User-Agent": "MAXSAVE-Checkpoint/1", "Accept": "application/json"})
    with build_opener(RejectRedirect).open(req, timeout=20) as response:
        raw = response.read(MAX_BODY + 1)
        if response.status != 200 or len(raw) > MAX_BODY:
            raise ValueError("invalid Mobile response")
    return json.loads(raw)


def ready_height(snapshot, request, statuses=None):
    """Status is a scheduling hint only. Confirm the full path in advance()."""
    start = height(snapshot)
    cursor = snapshot["cursor"]
    gap = INTERVAL - start % INTERVAL
    if cursor + gap > 4096:
        raise ValueError("Coin capacity exceeded, review archive ordering")

    def status(url, key):
        reply = request(url, "status")
        if (not isinstance(reply, dict) or reply.get("genesis") != GENESIS.hex()
                or reply.get("database_ok") is not True or reply.get("emission_version") != 4
                or type(reply.get(key)) is not int or reply[key] < 0):
            raise ValueError("invalid relay status")
        if statuses is not None:
            statuses[url] = reply
        return reply

    count = status(URL, "cached_blocks")["cached_blocks"]
    if count > 4096 or count < cursor:
        raise ValueError("unexpected Coin cursor")
    if count < cursor + gap:
        return None
    backup = status(PUBLIC_BACKUP_URL, "journal_sequence")
    tip = backup.get("local_height")
    if type(tip) is not int or tip < start or backup["journal_sequence"] < len(snapshot["backupOrder"]):
        raise ValueError("unexpected backup status")
    limit = min(tip, start + count - cursor,
                start + backup["journal_sequence"] - len(snapshot["backupOrder"]))
    target = limit - limit % INTERVAL
    return target if target > start else None


def wait_for_height(snapshot, request, seconds, sleep=time.sleep):
    while True:
        try:
            target = ready_height(snapshot, request)
            if target is not None:
                return target
            print("Waiting for the next checkpoint boundary", flush=True)
        except OSError as error:
            print("Relay unavailable", type(error).__name__, flush=True)
        sleep(seconds)


def write_candidate(output, data):
    """Expose a complete file only, without replacing a concurrent publisher's file."""
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            os.link(temp, output)
        finally:
            temp.unlink()


def advance(snapshot, request, rebuild, verify, target=None, statuses=None):
    cursor = snapshot["cursor"]
    order = snapshot["backupOrder"]
    old = snapshot["frames"]
    start = height(snapshot)
    if target is None:
        target = start + INTERVAL - start % INTERVAL
    if type(target) is not int or target <= start or target % INTERVAL:
        raise ValueError("invalid checkpoint height")
    count = target - start
    if cursor + count > 4096:
        raise ValueError("Coin capacity exceeded, review archive ordering")
    statuses = statuses or {}
    frames, tip = suffix(lambda path: request(URL, path), cursor,
                         old[cursor-1], snapshot["tip"], count, statuses.get(URL))
    backup = suffix(lambda path: request(PUBLIC_BACKUP_URL, path), len(order),
                    old[order[-1]], snapshot["tip"], count, statuses.get(PUBLIC_BACKUP_URL))
    if (frames, tip) != backup:
        raise ValueError("relay suffixes disagree")
    # Keep backup-only side branches after the contiguous Coin prefix.
    indexes = [i if i < cursor else i + count for i in order]
    indexes.extend(range(cursor, cursor + count))
    combined = old[:cursor] + frames + old[cursor:]
    if sum(map(len, combined)) > LIMIT:
        raise ValueError("frames exceed release limit")
    result = rebuild(combined, verify, cursor + count, indexes)
    if len(result) > LIMIT:
        raise ValueError("candidate exceeds release limit")
    candidate = json.loads(result)
    if candidate["tip"] != tip or height(candidate) != start + count:
        raise ValueError("unexpected verified checkpoint")
    return result


def publish_once(snapshot, request, directory, build, statuses=None):
    """Publish one complete local candidate only after verifying a strict extension."""
    from archive_io import atomic, read_small
    path = directory/"candidate-latest.json"
    previous = snapshot
    if path.exists():
        previous = json.loads(read_small(path, LIMIT))
    target = ready_height(snapshot, request, statuses)
    if target is None or target <= max(height(previous), height(snapshot)):
        return False
    result = build(target)
    current = json.loads(result)
    if (len(result) > LIMIT or height(current) != target or
            current["genesis"] != GENESIS.hex() or previous["genesis"] != current["genesis"]):
        raise ValueError("invalid candidate")
    parents = {entry[0]: entry[1] for entry in current["entries"]}
    ancestor = current["tip"]
    for _ in range(target - height(previous)):
        ancestor = parents[ancestor]
    if ancestor != previous["tip"]:
        raise ValueError("published branch changed, manual review required")
    atomic(path, result)
    print("published candidate", target, current["tip"], hashlib.sha256(result).hexdigest(), flush=True)
    return True


def build_native(args, snapshot, request, target, statuses=None):
    from contextlib import ExitStack
    from randomx_native_session import NativeSession
    rebuild = runpy.run_path(str(ROOT / "scripts/build-mining-checkpoint.py"))["build"]
    with ExitStack() as resources:
        session = None

        def verify(key, raw):
            nonlocal session
            if session is None or session.key != key:
                resources.close()
                session = NativeSession(args.native, key, secure_jit=args.secure_jit)
                resources.callback(session.close)
            return session(key, raw)

        result = advance(snapshot, request, rebuild, verify, target, statuses)
    return result


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native")
    parser.add_argument("--secure-jit", action="store_true")
    parser.add_argument("--via-mobile", action="store_true",
                        help="read both relay routes via the Mobile HTTPS gateway")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", type=int, metavar="SECONDS",
                      help="wait for an aligned height, build the latest candidate once and exit")
    mode.add_argument("--publish-dir", type=Path, help="publish latest verified candidate locally if due")
    mode.add_argument("--check", action="store_true", help="only check readiness")
    parser.add_argument("output", nargs="?", type=Path)
    args = parser.parse_args()
    snapshot = read_release(GENESIS)
    if args.watch is not None and args.watch < 60:
        parser.error("polling requires at least 60 seconds")
    if args.publish_dir and args.output:
        parser.error("--publish-dir does not take an output filename")
    if not args.check and (not args.native or not (args.output or args.publish_dir)):
        parser.error("provide --native and output")
    if not snapshot or (args.output and args.output.exists()):
        parser.error("need a valid pinned release and unused output path")
    request = mobile_request if args.via_mobile else PeerClient((URL, PUBLIC_BACKUP_URL), GENESIS, timeout=20).request
    if args.check:
        target = ready_height(snapshot, request)
        if target:
            print("ready", target)
        else:
            print("waiting", (height(snapshot) // INTERVAL + 1) * INTERVAL)
        return
    target = wait_for_height(snapshot, request, args.watch) if args.watch else None
    if args.publish_dir:
        from maxsave.local import wallet_writer
        statuses = {}
        with wallet_writer(args.publish_dir):
            publish_once(snapshot, request, args.publish_dir,
                         lambda h: build_native(args, snapshot, request, h, statuses), statuses)
        return
    result = build_native(args, snapshot, request, target)
    data = json.loads(result)
    write_candidate(args.output, result)
    print("height", height(data), "tip", data["tip"], "Coin", data["cursor"],
          "backup", len(data["backupOrder"]), "SHA256", hashlib.sha256(result).hexdigest())


if __name__ == "__main__":
    main()
