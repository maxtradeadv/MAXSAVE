"""Offline preflight or privacy-filtered summary of one desktop mesh trial."""
import argparse
import json
import math
from pathlib import Path
import platform
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def preflight(seeds):
    from maxsave.native_release import PLATFORMS, signed_digest, find_archive
    from scripts.mesh_release import public_bytes, independent_address
    from peer_discovery import configured_peers

    variant = PLATFORMS.get(platform.system())
    x64 = platform.machine().lower() in ("x86_64", "amd64")
    verified = False
    if variant and x64:
        name = "maxsave-engine-" + variant
        digest = signed_digest(name + ".zip")
        local = name + ".verified.zip"
        verified = find_archive([ROOT / local, Path.home()/".cache"/"maxsave"/"native"/digest/local,
                                 Path.home()/"Downloads"/(name+".zip")], digest) is not None
    try:
        public_bytes()
        checkpoint = True
    except ValueError:
        checkpoint = False
    hosts = {urlsplit(independent_address(u)).hostname for u in configured_peers([], seeds)}
    return dict(platform=variant if x64 else None, signed_zip=verified,
                local_checkpoint=checkpoint, configured_https_hosts=len(hosts),
                network_tested=False)


def summarize(lines):
    result = dict(audit_before_batch=False, audit_match_height=None, audit_failed=False,
                  first_alignment_s=None, first_batch_s=None, recovery_count=0,
                  max_recovery_s=None, isolation_events=0)
    started = False
    for line in lines:
        if "verifikasi historis · " in line:
            started = True
        if "validasi gagal · " in line or "historical audit mismatch" in line:
            result["audit_failed"] = True
        match = re.search(r"state cabang aktif cocok · blok (\d+)$", line)
        if match:
            result["audit_match_height"] = int(match[1])
        if not line.startswith("[mesh] "):
            continue
        event = json.loads(line[7:])
        if not isinstance(event, dict):
            raise ValueError("invalid metrics")
        if event.get("state") == "isolated":
            result["isolation_events"] += 1
        for key in ("first_alignment_s", "first_batch_s", "recovery_s"):
            if key not in event:
                continue
            value = event[key]
            if type(value) not in (int, float) or not 0 <= value <= 1e9 or not math.isfinite(value):
                raise ValueError("invalid duration")
            if key == "recovery_s":
                result["recovery_count"] += 1
                result["max_recovery_s"] = max(value, result["max_recovery_s"] or 0)
                continue
            if result[key] is not None:
                raise ValueError("use one session per log")
            result[key] = value
            if key == "first_batch_s":
                result["audit_before_batch"] = started
    if result["first_batch_s"] is None or result["first_alignment_s"] is None:
        raise ValueError("missing startup metrics")
    if result["first_batch_s"] < result["first_alignment_s"]:
        raise ValueError("invalid event times")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--seeds", type=Path)
    mode.add_argument("--log", type=Path)
    args = parser.parse_args()
    try:
        if args.log:
            with args.log.open(encoding="utf-8-sig") as stream:
                output = summarize(stream)
        else:
            output = preflight(args.seeds)
    except (OSError, ValueError, RuntimeError, RecursionError):
        parser.error("Check the local manifest, seed list or single-session UTF-8 log")
    print(json.dumps(output))
    if output.get("audit_failed") or args.seeds and not (output["signed_zip"] and output["configured_https_hosts"]):
        sys.exit(1)
