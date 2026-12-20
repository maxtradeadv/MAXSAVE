"""Opt-in timing for one desktop miner. No extra network requests or wallet access."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
from functools import wraps
from pathlib import Path
import sys
from time import monotonic
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class Timing:
    def __init__(self, clock=monotonic, emit=print):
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
                self.hashes += result.attempts
                elapsed = end - self.start
                if elapsed >= 60:
                    s = self.seconds
                    other = max(0, elapsed - sum(s.values()))
                    active = self.hashes / s["hash"] if s["hash"] else 0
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mine", required=True)
    parser.add_argument("--threads", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--light", action="store_true")
    parser.add_argument("--hemat", action="store_true", help="Reduce redundant cloud reads")
    args = parser.parse_args()
    from maxsave.online_wallet import ensure_native, native_path, node
    ensure_native()
    timing = Timing()
    argv = [sys.argv[0], "--address", args.mine, "--threads", str(args.threads),
            "--native", str(native_path())]
    if args.light:
        argv.append("--light")
    with ExitStack() as stack:
        stack.enter_context(patch.object(sys, "argv", argv))
        if args.hemat:
            from scripts.low_traffic import LowTrafficRelay
            stack.enter_context(patch.object(node, "CloudMinerRelay", LowTrafficRelay))
            print("[profil] mode hemat", flush=True)
        for cls, method, label in (
                (node.MiningScheduler, "run_slice", "hash"),
                (node.CloudMinerRelay, "sync", "sync"),
                (node.CloudMinerRelay, "packages", "packages"),
                (node.CloudMinerRelay, "flush_deliveries", "send")):
            stack.enter_context(patch.object(cls, method, timing.measure(label, getattr(cls, method))))
        return node.main()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("MAXSAVE dihentikan.")
