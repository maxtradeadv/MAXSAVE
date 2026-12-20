"""Build review files from a locally verified 60-block extension. Never publish."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

import advance_mining_release as advance
import release_checkpoint as pinned


def replace_one(text, old, new):
    if text.count(old) != 1:
        raise ValueError("release template mismatch")
    return text.replace(old, new)


def review_files(previous, raw):
    """Internal formatter. Only call with the result of build_native."""
    current = json.loads(raw)
    start, end = map(advance.height, (previous, current))
    cursor, backup = current["cursor"], len(current["backupOrder"])
    if (end <= start or end % advance.INTERVAL or cursor != pinned.COIN_SEQUENCE + end - start
            or backup != pinned.BACKUP_SEQUENCE + end - start
            or current["tip"] != current["lastId"]
            or current["entries"][cursor-1][0] != current["tip"]
            or current["backupOrder"][-1] != cursor-1):
        raise ValueError("unexpected release boundaries")
    digest = hashlib.sha256(raw).hexdigest()
    desktop = "engine-v2/release_checkpoint.py"
    mobile = "research/mobile-miner/chainstate-cache.mjs"
    doc = "docs/MINING_CHECKPOINT.md"
    files = {}
    for path, labels in ((desktop, ("COIN_SEQUENCE = ", "BACKUP_SEQUENCE = ")),
                         (mobile, ("RELEASE_COIN=", "RELEASE_BACKUP="))):
        text = (advance.ROOT/path).read_text(encoding="utf8")
        text = replace_one(text, pinned.PIN, digest)
        for label, old, new in zip(labels, (pinned.COIN_SEQUENCE, pinned.BACKUP_SEQUENCE),
                                   (cursor, backup)):
            text = replace_one(text, label+str(old), label+str(new))
        if path == mobile:
            matches = re.findall(r'const PREVIOUS_AUDIT_PIN="([0-9a-f]{64})";', text)
            if len(matches) != 1:
                raise ValueError("invalid audit template")
            text = replace_one(text, matches[0], pinned.PIN)
        files[path] = text.encode()
    text = (advance.ROOT/doc).read_text(encoding="utf8")
    for old, new in ((pinned.PIN, digest), (previous["tip"], current["tip"]),
                     (f"height {start:,}.", f"height {end:,}."),
                     (f"Coin sequence {pinned.COIN_SEQUENCE:,}", f"Coin sequence {cursor:,}"),
                     (f"backup sequence {pinned.BACKUP_SEQUENCE:,}", f"backup sequence {backup:,}")):
        text = replace_one(text, old, new)
    files[doc] = text.encode()
    files["maxsave/mining-checkpoint-v1.json"] = raw
    expected = dict(height=end, issued=int(current["entries"][cursor-1][7]),
                    previousHeight=start, previousPin=pinned.PIN)
    files["tests/release_expectations.json"] = (json.dumps(expected, indent=2)+"\n").encode()
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", required=True)
    parser.add_argument("--secure-jit", action="store_true")
    parser.add_argument("--via-mobile", action="store_true")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("provide a new review directory")
    previous = pinned.read_release(advance.GENESIS)
    if not previous:
        parser.error("installed release invalid")
    request = (advance.mobile_request if args.via_mobile else
               advance.PeerClient((advance.URL, advance.PUBLIC_BACKUP_URL),
                                  advance.GENESIS, timeout=20).request)
    statuses = {}
    target = advance.ready_height(previous, request, statuses)
    if not target:
        print("No aligned extension available")
        return
    raw = advance.build_native(args, previous, request, target, statuses)
    files = review_files(previous, raw)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        stage = Path(temp)/"review"
        for path, data in files.items():
            dest = stage/path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        if args.output.exists() or args.output.is_symlink():
            raise FileExistsError(args.output)
        stage.rename(args.output)
    print("Review only", target, hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
