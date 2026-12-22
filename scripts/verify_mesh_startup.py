"""Time a fresh desktop mesh on loopback with a signed local ZIP (POSIX)."""
import argparse
from contextlib import ExitStack
import json
from multiprocessing import get_context
import os
import platform
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.mesh_field import AuditProfile, PostAudit
from scripts.verify_peer_pipeline import GENESIS, Listener, Receiver, open_journal, stop
from maxsave.native_release import PLATFORMS, find_archive, install_native, signed_digest
import release_checkpoint


def serve_release(native, path, pipe, traffic, ranges, offsets, interrupt, dropped):
    with ExitStack() as stack:
        from scripts.mesh_release import page

        def tracked_page(route):
            result = page(route)
            if ranges.value < len(offsets):
                offsets[ranges.value] = result["offset"]
            ranges.value += 1
            return result

        stack.enter_context(patch("scripts.mesh_release.page", tracked_page))
        journal = open_journal(stack, native, path)
        snapshot = release_checkpoint.read_release(GENESIS)
        if not release_checkpoint.install(journal, snapshot):
            raise RuntimeError("cannot seed temporary journal")
        receiver = Receiver()
        charge = receiver.budget.charge

        def count(size):
            charge(size)
            traffic.value += size

        receiver.budget.charge = count
        server = stack.enter_context(Listener(("127.0.0.1", 0), journal, GENESIS,
                                              pipeline=receiver))
        if interrupt:
            class Interrupted(server.RequestHandlerClass):
                def reply(self, obj, status=200):
                    if (not dropped.value and status == 200 and
                            self.path.startswith("/api/v2/mining-release?") and obj["offset"] > 0):
                        raw = json.dumps(obj, separators=(",", ":")).encode("ascii")
                        partial = raw[:len(raw)//2]
                        self.close_connection = True
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(raw)))
                        self.end_headers()
                        self.wfile.write(partial)
                        count(len(partial))
                        dropped.value = len(partial)
                        return
                    return super().reply(obj, status)
            server.RequestHandlerClass = Interrupted
        server.timeout = .1
        height = journal.chain.entries[journal.chain.tip].height
        pipe.send((server.server_port, height, len(snapshot["frames"])))
        while not pipe.poll():
            server.handle_request()


class Startup:
    """Read launcher markers in order. Never include wallet or peer data."""

    def __init__(self, height):
        self.height = height
        self.aligned = None
        self.audit = False

    def receive(self, line):
        if not line.startswith("[mesh] "):
            match = re.search(r"verifikasi historis · [0-9]+/([0-9]+)$", line)
            if match and int(match[1]) == self.height:
                self.audit = True
            return None
        event = json.loads(line[7:])
        if "first_alignment_s" in event:
            self.aligned = event["first_alignment_s"]
        if "first_batch_s" not in event:
            return None
        if self.aligned is None:
            raise RuntimeError("batch without peer alignment")
        if not self.audit:
            raise RuntimeError("no background audit marker for release height before batch")
        return dict(first_batch_s=event["first_batch_s"], within_60s=event["within_60s"],
                    first_alignment_s=self.aligned, audit_started=True)


def measure(folder, live, height, light, timeout, peer_only=False, offline=(), full_audit=False, compare=False):
    ports = [*offline, *live]
    urls = [f"http://127.0.0.1:{p}/api/v2/" for p in ports]
    if peer_only:
        seeds = folder / ".maxsave-discovery" / "peer-seeds-v2.json"
        seeds.parent.mkdir()
        seeds.write_text(json.dumps(urls), encoding="utf-8")
        cmd = [sys.executable, "-IBu", "scripts/mesh_loopback_test.py", ",".join(map(str, ports)),
               str(len(offline)), "--recover-release"]
    else:
        cmd = [sys.executable, "-Bu", "scripts/mesh_miner.py", "--peer", urls[-1]]
    cmd.extend(["--mine", secrets.token_hex(32), "--mesh-metrics"])
    if light:
        cmd.append("--light")
    log = folder / "launcher.log"
    env = dict(os.environ, HOME=str(folder), PYTHONIOENCODING="utf-8")
    started = monotonic()
    deadline = started + timeout
    with log.open("w") as output, log.open(encoding="utf-8") as stream:
        proc = subprocess.Popen(cmd, cwd=folder, env=env, stdout=output,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            startup = Startup(height)
            profile = AuditProfile(height)
            baseline = None
            initial = None
            buffered = ""
            while monotonic() < deadline:
                line = stream.readline()
                if not line:
                    if proc.poll() is not None:
                        raise RuntimeError(f"launcher exited with status {proc.returncode}")
                    sleep(.1)
                    continue
                buffered += line
                if not buffered.endswith("\n"):
                    continue
                line, buffered = buffered, ""
                if full_audit:
                    if "validasi gagal · " in line or "historical audit mismatch" in line:
                        raise RuntimeError("audit mismatch")
                    if baseline is not None:
                        comparison = baseline.receive(line)
                        if comparison:
                            return dict(matched, **comparison)
                        continue
                    if compare and "audit tertunda · " in line:
                        raise RuntimeError("audit interrupted during comparison")
                    evidence = profile.receive(line)
                    if evidence:
                        if not evidence["attempts"]:
                            raise RuntimeError("no complete mining profile")
                        if initial is None:
                            raise RuntimeError("audit match before batch")
                        matched = dict(initial, **evidence, launcher_to_match_s=round(monotonic()-started, 3))
                        if not compare:
                            return matched
                        baseline = PostAudit(profile)
                    if initial is not None:
                        continue
                result = startup.receive(line)
                if result is not None:
                    elapsed = monotonic() - started
                    initial = dict(result, light=light, launcher_to_batch_s=round(elapsed, 3),
                                   launcher_within_60s=elapsed <= 60)
                    if not full_audit:
                        return initial
            raise TimeoutError("release audit incomplete" if initial else "first batch not observed")
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGINT)
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


def run(archive, light, timeout, peer_only=False, offline_seeds=0, dual=False, interrupt=False, full_audit=False, compare=False):
    if interrupt and not dual:
        raise ValueError("interruption requires two peers")
    if not 0 <= offline_seeds <= 7 - int(dual) or ((offline_seeds or dual) and not peer_only):
        raise ValueError("use peer-only and at most eight total seeds")
    variant = PLATFORMS[platform.system()]
    filename = f"maxsave-engine-{variant}.zip"
    data = find_archive([archive], signed_digest(filename))
    if data is None:
        raise ValueError("expected the archive matching the signed release")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        # Only launcher sources and public package inputs enter the fresh home.
        for directory in ("scripts", "maxsave", "engine-v2"):
            (folder / directory).mkdir()
            for source in (ROOT / directory).glob("*.py"):
                shutil.copyfile(source, folder / directory / source.name)
        inputs = ["online-wallet-upgrade.mjs"]
        if not peer_only:
            inputs.append("mining-checkpoint-v1.json")
        for name in inputs:
            shutil.copyfile(ROOT / "maxsave" / name, folder / "maxsave" / name)
        shutil.copytree(ROOT / "maxsave/native-release", folder / "maxsave/native-release")
        (folder / "Downloads").mkdir()
        (folder / "Downloads" / filename).write_bytes(data)
        with patch.dict(os.environ, HOME=tmp), patch(
                "maxsave.native_release.download_archive",
                side_effect=RuntimeError("local archive required")):
            native = install_native(folder / "maxsave-rx-light")
        ctx = get_context("spawn")
        with ExitStack() as servers:
            live, counters = [], []
            dropped = ctx.Value("I", 0)
            for i in range(2 if dual else 1):
                parent, child = ctx.Pipe()
                traffic, ranges = ctx.Value("Q", 0), ctx.Value("I", 0)
                offsets = ctx.Array("I", 3)
                counters.append((traffic, ranges, offsets))
                server = ctx.Process(target=serve_release,
                                     args=(native, folder / f"peer-{i}.db", child, traffic, ranges,
                                           offsets, interrupt and i == 1, dropped))
                server.start()
                child.close()
                servers.callback(stop, server, parent)
                if not parent.poll(90):
                    raise TimeoutError("starting local peer")
                port, height, frames = parent.recv()
                live.append(port)
            with ExitStack() as stack:
                # Reserve closed TCP destinations so no other service can answer.
                offline = []
                for _ in range(offline_seeds):
                    sock = stack.enter_context(socket.socket())
                    sock.bind(("127.0.0.1", 0))
                    offline.append(sock.getsockname()[1])
                result = measure(folder, live, height, light, timeout, peer_only, offline, full_audit, compare)
            if offline_seeds:
                attempted = int((folder / "offline-attempts").read_text(encoding="ascii"))
                if attempted != offline_seeds:
                    raise RuntimeError("not all offline seeds exercised")
                result.update(refused_seeds=attempted)
            if peer_only:
                if (folder / "unexpected-network").exists():
                    raise RuntimeError("launcher attempted a connection outside the test peer")
                from scripts.mesh_release import checked
                checked((folder / ".maxsave-online/public-release-v1.json").read_bytes())
                result.update(recovered_release=True, python_loopback_only=True)
            sizes = [traffic.value for traffic, _, _ in counters]
            pages = [ranges.value for _, ranges, _ in counters]
            if dual and not all(pages):
                raise RuntimeError("expected both peers to supply release ranges")
            if interrupt:
                from archive_io import CHUNK
                if (not dropped.value or pages != [2, 1] or counters[0][2][:2] != [0, CHUNK]
                        or counters[1][2][0] != CHUNK):
                    raise RuntimeError("expected interrupted second range and exact retry")
                result.update(interrupted_bytes=dropped.value, retry_offset=CHUNK)
            return dict(result, height=height, frames=frames, network="loopback",
                        peer_payload_bytes=sum(sizes), payload_by_peer=sizes, ranges_by_peer=pages)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--peer-only", action="store_true",
                        help="Omit the checkpoint and restrict Python networking to a local seed")
    parser.add_argument("--offline-seeds", type=int, default=0, choices=range(8),
                        help="Place this many refused loopback endpoints before the live peer")
    parser.add_argument("--dual", action="store_true", help="Require release ranges from two local peers")
    parser.add_argument("--interrupt", action="store_true",
                        help="Cut the second peer's first range response halfway through (requires --dual)")
    parser.add_argument("--light", action="store_true")
    parser.add_argument("--compare-after", action="store_true",
                        help="Include full audit then five complete post-audit windows")
    parser.add_argument("--full-audit", action="store_true",
                        help="Wait for release state match and measure mining during audit")
    parser.add_argument("--timeout", type=int, help="seconds, default 240 or 10800 for full audit")
    args = parser.parse_args()
    if os.name != "posix" or platform.system() not in PLATFORMS:
        parser.error("requires a supported POSIX system")
    if (args.offline_seeds or args.dual) and not args.peer_only:
        parser.error("--offline-seeds and --dual require --peer-only")
    if args.interrupt and not args.dual:
        parser.error("--interrupt requires --dual")
    if args.dual and args.offline_seeds > 6:
        parser.error("at most six offline seeds with --dual")
    if args.compare_after:
        args.full_audit = True
    if args.timeout is None:
        args.timeout = 10800 if args.full_audit else 240
    if not 1 <= args.timeout <= (14400 if args.full_audit else 1200):
        parser.error("timeout must be 1..1200 seconds, or up to 14400 with --full-audit")
    print(json.dumps(run(args.archive, args.light, args.timeout, args.peer_only, args.offline_seeds, args.dual, args.interrupt, args.full_audit, args.compare_after)))
