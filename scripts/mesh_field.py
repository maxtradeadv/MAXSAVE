"""Offline preflight or privacy-filtered summary of one desktop mesh trial."""
import argparse
import json
import math
from pathlib import Path
import platform
import re
from statistics import median
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def preflight(seeds, peer_operators=None):
    from maxsave.native_release import PLATFORMS, signed_digest, find_archive
    from scripts.mesh_release import public_bytes, independent_address, load_operators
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
    urls = configured_peers([], seeds)
    hosts = {urlsplit(independent_address(u)).hostname for u in urls}
    operators = load_operators(peer_operators, urls)
    return dict(platform=variant if x64 else None, signed_zip=verified,
                local_checkpoint=checkpoint, configured_https_hosts=len(hosts),
                operator_labels=len(set(operators.values())) if operators else None, network_tested=False)


DEVICES = ("imac", "windows", "macbook", "linux")
GROUP = ("device", "light", "threads", "journal_present", "recover_release")


def validate(row):
    if not isinstance(row, dict) or row.get("device") not in DEVICES or not re.fullmatch(
            "[0-9a-f]{16}", str(row.get("trial_id", ""))) or type(row["trial_id"]) is not str:
        raise ValueError("invalid trial")
    if type(row.get("threads")) is not int or not 1 <= row["threads"] <= 4:
        raise ValueError("invalid threads")
    for key in ("light", "journal_present", "recover_release", "audit_failed", "audit_before_batch"):
        if type(row.get(key)) is not bool:
            raise ValueError("invalid flag")
    for key in ("first_alignment_s", "first_batch_s", "audit_match_height", "within_60s"):
        if key not in row:
            raise ValueError("missing field")
    height = row["audit_match_height"]
    if height is not None and (type(height) is not int or height < 0):
        raise ValueError("invalid height")
    alignment, batch = row["first_alignment_s"], row["first_batch_s"]
    for value in (alignment, batch):
        if value is not None and (type(value) not in (float, int) or not 0 <= value <= 1e9):
            raise ValueError("invalid timing")
    within = row["within_60s"]
    if batch is None:
        if within is not None or row["audit_before_batch"]:
            raise ValueError("missing batch")
    elif (alignment is None or alignment > batch or type(within) is not bool
          or batch != 60 and within != (batch < 60)):
        raise ValueError("invalid startup")


def compare(rows):
    groups, seen = {}, set()
    for row in rows:
        validate(row)
        if row["trial_id"] in seen:
            raise ValueError("duplicate trial")
        seen.add(row["trial_id"])
        groups.setdefault(tuple(row[k] for k in GROUP), []).append(row)
    output = []
    for key, trials in sorted(groups.items()):
        completed = [r for r in trials if r["first_batch_s"] is not None]
        output.append(dict(zip(GROUP, key), sessions=len(trials),
                           incomplete=len(trials) - len(completed),
                           median_batch_s=median(r["first_batch_s"] for r in completed) if completed else None,
                           within_60s=sum(r["within_60s"] and not r["audit_failed"] for r in completed),
                           audit_before_batch=sum(r["audit_before_batch"] for r in completed),
                           audit_matches=sum(r["audit_match_height"] is not None and not r["audit_failed"]
                                             for r in trials),
                           audit_failures=sum(r["audit_failed"] for r in trials)))
    return dict(groups=output, audit_failed=any(g["audit_failures"] for g in output))


def read_trial(path):
    with path.open("rb") as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        raise ValueError("oversized summary")
    return json.loads(raw.decode("utf-8-sig"))


class AuditProfile:
    """Completed mining windows during the first historical verification."""
    def __init__(self, height=None):
        self.target = height
        self.height = None
        self.duration = self.active = self.attempts = self.windows = 0
        self.finished = False

    def receive(self, line):
        if self.finished:
            return
        if self.height is None:
            start = re.search(r"verifikasi historis · ([0-9]+)/([0-9]+)$", line)
            if start and (self.target is None or (int(start[1]) == 0 and int(start[2]) == self.target)):
                self.height = int(start[2])
            return
        if line.startswith("[mesh] "):
            event = json.loads(line[7:])
            if isinstance(event, dict) and "profile_s" in event:
                elapsed, active, attempts = (event.get(k) for k in ("profile_s", "hash_s", "attempts"))
                if (type(elapsed) not in (int, float) or type(active) not in (int, float)
                        or not 60 <= elapsed < 86400 or not 0 < active <= elapsed
                        or type(attempts) is not int or not 0 <= attempts < 2**63):
                    raise ValueError("invalid profile")
                self.duration += elapsed
                self.active += active
                self.attempts += attempts
                self.windows += 1
        match = re.search(r"state cabang aktif cocok · blok ([0-9]+)$", line)
        if match and int(match[1]) == self.height:
            self.finished = True
            return self.summary()

    def summary(self):
        return dict(audit_target_height=self.height,
                    audit_match_height=self.height if self.finished else None,
                    windows=self.windows, profile_s=round(self.duration, 3), attempts=self.attempts,
                    effective_hs=round(self.attempts/self.duration, 3) if self.duration else None,
                    active_hs=round(self.attempts/self.active, 3) if self.active else None,
                    active_fraction=round(self.active/self.duration, 5) if self.duration else None,
                    at_least_90_percent=self.active >= .9*self.duration if self.attempts else None)


class PostAudit:
    """Discard the window crossing the match and collect only idle-audit windows."""
    def __init__(self, during):
        self.during = during
        self.after = AuditProfile()
        self.after.height = during.height
        self.crossing = True

    def receive(self, line):
        if "verifikasi historis · " in line or "audit tertunda · " in line:
            raise RuntimeError("audit restarted during baseline")
        if not line.startswith("[mesh] "):
            return
        count = self.after.windows
        self.after.receive(line)
        if count == self.after.windows:
            return
        if self.crossing:
            self.crossing = False
            self.after = AuditProfile()
            self.after.height = self.during.height
        elif self.after.windows == 5:
            if not self.after.attempts:
                raise RuntimeError("empty baseline")
            ratio = (self.during.attempts * self.after.duration /
                     (self.during.duration * self.after.attempts))
            return dict(post_windows=self.after.windows, post_attempts=self.after.attempts,
                        post_s=round(self.after.duration, 3),
                        post_hs=round(self.after.attempts / self.after.duration, 3),
                        throughput_ratio=round(ratio, 5), throughput_ge_90=ratio >= .9)


def summarize(lines, device=None):
    result = dict(audit_before_batch=False, audit_match_height=None, audit_failed=False,
                  first_alignment_s=None, first_batch_s=None, recovery_count=0,
                  max_recovery_s=None, isolation_events=0)
    started = False
    if device:
        result.update(device=device, within_60s=None)
    metrics_seen = False
    profile = AuditProfile()
    for line in lines:
        profile.receive(line)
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
        if "trial_id" in event:
            if metrics_seen:
                raise ValueError("use one session per log")
            if device:
                for field in ("trial_id", *GROUP[1:]):
                    result[field] = event.get(field)
        metrics_seen = True
        if "release_sources" in event:
            count = event["release_sources"]
            labels = event.get("release_operator_labels")
            if ("release_sources" in result or type(count) is not int or not 1 <= count <= 8
                    or labels is not None and (type(labels) is not int or not 1 <= labels <= count)):
                raise ValueError("invalid recovery counters")
            result.update(release_sources=count, release_operator_labels=labels)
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
                if device:
                    result["within_60s"] = event.get("within_60s")
    if profile.windows and not result["audit_failed"]:
        result["audit_profile"] = profile.summary()
    if device:
        validate(result)
        return result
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
    mode.add_argument("--compare", type=Path, nargs="+")
    parser.add_argument("--device", choices=DEVICES)
    parser.add_argument("--peer-operators", type=Path)
    args = parser.parse_args()
    if args.device and not args.log:
        parser.error("--device requires --log")
    if args.compare and len(args.compare) > 100:
        parser.error("maximum 100 trials")
    if args.peer_operators and not args.seeds:
        parser.error("--peer-operators requires --seeds")
    try:
        if args.log:
            with args.log.open(encoding="utf-8-sig") as stream:
                output = summarize(stream, args.device)
        elif args.compare:
            output = compare(read_trial(path) for path in args.compare)
        else:
            output = preflight(args.seeds, args.peer_operators)
    except (OSError, ValueError, RuntimeError, RecursionError):
        parser.error("Check the local manifest, seed list single-session UTF-8 log or distinct trial summaries")
    print(json.dumps(output))
    if output.get("audit_failed") or args.seeds and not (output["signed_zip"] and output["configured_https_hosts"]):
        sys.exit(1)
