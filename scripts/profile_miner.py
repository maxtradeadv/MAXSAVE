"""Desktop miner with timing, configured peer transport and optional public gossip."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
from functools import wraps
from pathlib import Path
import sys
from time import monotonic
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


from scripts.miner_console import metric, tagged


def mesh_journal(factory):
    """Opt-in release recovery for existing peer journals as well as empty ones."""
    @wraps(factory)
    def open_journal(*args, **kwargs):
        from scripts import mesh_release
        from release_checkpoint import read_release
        if kwargs.get("checkpoint") is None:
            return factory(*args, **kwargs)
        kwargs["release_resume"] = True
        # restore_local_prefix rechecks the pin, genesis and exact local frames.
        # An installation missing the bundled checkpoint may have only the cached JSON.
        if read_release(mesh_release.GENESIS) is None:
            with patch.object(mesh_release.release, "FILE", mesh_release.cache_path()):
                return factory(*args, **kwargs)
        return factory(*args, **kwargs)
    return open_journal


class Timing:
    def __init__(self, clock=monotonic, emit=print, metrics=None):
        self.metrics = metrics
        self.clock, self.emit = clock, emit
        self.start = None
        self.seconds = defaultdict(float)
        self.hashes = 0

    def measure(self, name, call):
        @wraps(call)
        def timed(*args, **kwargs):
            start = self.clock()
            if self.start is None and name == "hash":
                self.start = start
            try:
                result = call(*args, **kwargs)
            finally:
                end = self.clock()
                if self.start is not None:
                    self.seconds[name] += end - start
            if name == "hash":
                if self.metrics is not None:
                    self.metrics.batch(end, result.attempts)
                self.hashes += result.attempts
                elapsed = end - self.start
                if elapsed >= 60:
                    s = self.seconds
                    other = max(0, elapsed - sum(s.values()))
                    active = self.hashes / s["hash"] if s["hash"] else 0
                    if self.metrics is not None:
                        self.metrics.emit(dict(profile_s=elapsed, hash_s=s["hash"], attempts=self.hashes))
                    self.emit(f"[profil] {elapsed:.1f}s · {self.hashes} hash · "
                              f"efektif {self.hashes/elapsed:.1f} H/s · aktif {active:.1f} H/s · "
                              f"hash {s['hash']:.1f}s · sync {s['sync']:.1f}s · "
                              f"transaksi {s['packages']:.1f}s · kirim {s['send']:.1f}s · "
                              f"lain {other:.1f}s", flush=True)
                    self.start = end
                    self.hashes = 0
                    s.clear()
            return result
        return timed


def main(*, mesh_only=False):
    started = monotonic()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--mine", required=True)
    parser.add_argument("--threads", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--light", action="store_true")
    if not mesh_only:
        parser.add_argument("--hemat", action="store_true", help="Reduce redundant cloud reads")
    else:
        parser.set_defaults(hemat=False)
    parser.add_argument("--overlap", action="store_true", help="Overlap status, mempool and delivery with hashing")
    parser.add_argument("--peer", action="append", default=[], help="Independent peer, disables official gateways")
    parser.add_argument("--peer-seeds", type=Path, help="Local JSON array of independent peer URLs")
    parser.add_argument("--peer-operators", type=Path, help="Local hostname-to-operator JSON for checkpoint recovery")
    parser.add_argument("--serve-peer", type=int, help="Explicit loopback listener port")
    parser.add_argument("--resume-offline", action="store_true")
    parser.add_argument("--gossip", action="store_true", help="Exchange public HTTPS peer addresses and relay public blocks on outage")
    parser.add_argument("--asn-map", type=Path, help="Optional local prefix-to-ASN JSON for discovery")
    parser.add_argument("--announce-url", help="Opt in to sharing your existing public HTTPS peer address")
    parser.add_argument("--peer-kib", type=int, help="Aggregate miner peer payload KiB/s, 16..65536")
    parser.add_argument("--lan", action="store_true", help="Resolve maxsave.local over system mDNS with HTTPS")
    parser.add_argument("--browse-lan", action="store_true", help="Discover up to two local HTTPS peers via DNS-SD")
    parser.add_argument("--recover-release", action="store_true",
                        help="Recover a missing pinned checkpoint from configured peers before mining")
    parser.add_argument("--mesh-metrics", action="store_true",
                        help="Print local aggregate peer and first mining batch timings")
    parser.add_argument("--public-monitor", action="store_true",
                        help="Send wallet address, device identity, label and hashrate to the public Cloudflare monitor")
    parser.add_argument("--monitor-relay", action="append", default=[],
                        help="Replace the public monitor with 1–4 trusted HTTPS origins (repeat for each)")
    parser.add_argument("--monitor-directory", type=Path,
                        help="Trusted local JSON array of HTTPS origins, select at most four per device")
    args = parser.parse_args()
    if args.monitor_directory:
        import json
        if args.monitor_relay or not args.public_monitor:
            parser.error("--monitor-directory requires --public-monitor and excludes --monitor-relay")
        try:
            with args.monitor_directory.open("rb") as stream:
                data = stream.read(131073)
            if len(data) > 131072:
                raise ValueError
            args.monitor_relay = json.loads(data)
            if not isinstance(args.monitor_relay, list) or not 1 <= len(args.monitor_relay) <= 256:
                raise ValueError
        except (OSError, ValueError, RecursionError):
            parser.error("Expected a local JSON array of 1–256 trusted monitor origins")
    if not args.monitor_directory and args.monitor_relay and (not args.public_monitor or len(args.monitor_relay)>4):
        parser.error("--monitor-relay requires --public-monitor and at most four origins")
    if args.browse_lan:
        from scripts.mesh_lan import browse
        try:
            discovered = browse()
        except ImportError:
            parser.error("--browse-lan requires optional zeroconf (see NETWORK_ROADMAP.md)")
        if not discovered and not (args.peer or args.peer_seeds or args.lan):
            parser.error("No local MAXSAVE services found")
        args.peer.extend(discovered)
    if args.lan:
        args.peer.append("https://maxsave.local:8443/api/v2/")
    if not args.peer and not args.peer_seeds and not args.hemat:
        from maxsave.network import default_data_dir
        seeds = default_data_dir("discovery")/"peer-seeds-v2.json"
        if seeds.exists() or seeds.is_symlink():
            args.peer_seeds = seeds
    if mesh_only and not (args.peer or args.peer_seeds):
        parser.error("Configure --peer, --peer-seeds, --lan or a local peer-seeds-v2.json")
    if args.peer or args.peer_seeds:
        args.overlap = True
    if args.peer_kib is not None and (not (args.peer or args.peer_seeds) or not 16 <= args.peer_kib <= 65536):
        parser.error("--peer-kib needs independent peers and 16..65536 KiB/s")
    if args.announce_url and not (args.gossip and args.serve_peer):
        parser.error("--announce-url requires --gossip and --serve-peer")
    if args.asn_map and not args.gossip:
        parser.error("--asn-map requires --gossip")
    independent = bool(args.peer or args.peer_seeds)
    if args.peer_operators and not args.recover_release:
        parser.error("--peer-operators requires --recover-release")
    if args.public_monitor and not independent:
        parser.error("--public-monitor requires independent peers")
    if args.recover_release and not independent:
        parser.error("--recover-release requires independent peers")
    if args.mesh_metrics and not independent:
        parser.error("--mesh-metrics requires independent peers")
    if (args.serve_peer is not None or args.resume_offline) and not independent:
        parser.error("Specify an independent peer first")
    if args.gossip and not (independent and args.overlap):
        parser.error("--gossip requires --overlap and independent peers")
    if args.hemat and independent:
        parser.error("--hemat selects the cloud comparison mode")
    from maxsave.online_wallet import ensure_native, native_path, node
    if independent:
        if args.mesh_metrics:
            import secrets
            trial = dict(trial_id=secrets.token_hex(8), light=args.light, threads=args.threads,
                         recover_release=args.recover_release,
                         journal_present=(Path.home() / ".maxsave-online" / "v2.sqlite3").exists())
            metric(trial)
        from peer_discovery import configured_peers
        from urllib.parse import urlsplit
        endpoints = configured_peers(args.peer, args.peer_seeds, exclude_port=args.serve_peer)
        if not endpoints:
            parser.error("An independent seed is required")
        for url in endpoints:
            host = urlsplit(url).hostname.rstrip(".")
            if host.endswith((".maxsave.workers.dev", ".githubusercontent.com")) or host == "github.com":
                parser.error("Use an independent endpoint")
        from maxsave import native_release
        # Keep signature verification. Never download on the independent path.
        with patch.object(native_release, "download_archive",
                          side_effect=RuntimeError("Local verified engine ZIP required for peer mode")):
            ensure_native()
        if args.recover_release:
            from scripts.mesh_release import load_operators, recover_release
            try:
                operators = load_operators(args.peer_operators, endpoints)
                sources = set()
                if recover_release(endpoints, (args.peer_kib or 1024) * 1024,
                                   operators=operators, sources=sources):
                    if args.mesh_metrics:
                        counts = {"release_sources": len(sources)}
                        if operators:
                            counts["release_operator_labels"] = len({operators[u] for u in sources})
                        metric(counts)
                    tagged("[net] checkpoint peer terverifikasi", flush=True)
            except (OSError, ValueError) as exc:
                parser.error(str(exc))
    else:
        ensure_native()
    metrics = None
    if args.mesh_metrics:
        from scripts.mesh_health import MeshMetrics
        metrics = MeshMetrics(started, metric)
    timing = Timing(emit=tagged, metrics=metrics)
    argv = [sys.argv[0], "--address", args.mine, "--threads", str(args.threads),
            "--native", str(native_path())]
    if args.light:
        argv.append("--light")
    if independent:
        argv.append("--no-cloudflare")
        for url in endpoints:
            argv.extend(["--peer", url])
        if args.serve_peer is not None:
            argv.extend(["--serve-peer", str(args.serve_peer)])
        if args.resume_offline:
            argv.append("--resume-offline")
    with ExitStack() as stack:
        stack.enter_context(patch.object(sys, "argv", argv))
        if args.public_monitor:
            # Scope consent to this invocation. Leave peer-only routing unchanged.
            runtime = Path(__file__).resolve().parents[1] / "research" / "mobile-miner"
            try:
                with patch.object(sys, "path", [str(runtime)] + sys.path):
                    from public_telemetry_runtime import mesh_monitor_opt_in, monitor_origins
            except ImportError:
                tagged("[net] monitor publik tidak tersedia · mining tetap berjalan", flush=True)
            else:
                try:
                    origins = monitor_origins(args.monitor_relay)
                except ValueError:
                    parser.error("Expected distinct public HTTPS monitor origins without paths or credentials")
                token = mesh_monitor_opt_in.set(origins)
                stack.callback(mesh_monitor_opt_in.reset, token)
        if independent and args.recover_release:
            stack.enter_context(patch.object(node, "ResearchJournal", mesh_journal(node.ResearchJournal)))
        if args.overlap:
            from scripts.peer_pipeline import install
            from scripts.independent_directory import load_groups
            relay = stack.enter_context(install(node, independent, gossip=args.gossip,
                                                mapping=load_groups(args.asn_map, precise=True), own_url=args.announce_url,
                                                rate=(args.peer_kib or 1024)*1024))
            if independent:
                relay.active_first = args.recover_release
            if metrics is not None:
                relay.metrics = metrics
            tagged("[profil] overlap · " + ("peer" if independent else "hemat"))
        elif args.hemat:
            from scripts.low_traffic import LowTrafficRelay
            stack.enter_context(patch.object(node, "CloudMinerRelay", LowTrafficRelay))
            tagged("[profil] mode hemat", flush=True)
            relay = LowTrafficRelay
        else:
            relay = node.PeerClient if independent else node.CloudMinerRelay
        for cls, method, label in (
                (node.MiningScheduler, "run_slice", "hash"),
                (relay, "sync", "sync"),
                (relay, "packages", "packages"),
                (relay, "flush_deliveries", "send")):
            stack.enter_context(patch.object(cls, method, timing.measure(label, getattr(cls, method))))
        if sys.stdout.isatty():
            stack.enter_context(patch.object(node, "print", tagged, create=True))
        return node.main()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("MAXSAVE dihentikan.")
