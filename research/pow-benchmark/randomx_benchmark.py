#!/usr/bin/env python3
"""Run one upstream RandomX v2.0.1 benchmark and check its digest."""
import argparse
import platform
import re
import subprocess

try:
    import resource
except ImportError:
    resource = None


REFERENCE = "b85d79e080b10b6ad28c2e6c993601a1361917dba979e03a0a8f7248aaf4ba52"


def check_digest(output):
    matches = re.findall(r"^Calculated result: ([0-9a-f]{64})$", output, re.MULTILINE)
    if matches != [REFERENCE]:
        raise ValueError("RandomX v2 benchmark digest did not match the pinned reference")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", help="path to the upstream randomx-benchmark binary")
    parser.add_argument("mode", choices=("mine", "verify"))
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--init", type=int, default=1)
    parser.add_argument("--interpreter", action="store_true")
    args = parser.parse_args()
    if args.threads < 1 or args.init < 1:
        parser.error("thread counts must be positive")
    if args.mode == "verify" and (args.threads != 1 or args.init != 1):
        parser.error("measure light verification with one thread")
    command = [args.binary, "--" + args.mode, "--v2", "--nonces", "1000",
               "--seed", "0", "--threads", str(args.threads), "--init", str(args.init)]
    if not args.interpreter:
        command.extend(["--jit", "--secure"])
    if args.mode == "verify":
        command.append("--noBatch")
    result = subprocess.run(command, stdout=subprocess.PIPE, text=True)
    print(result.stdout, end="")
    result.check_returncode()
    check_digest(result.stdout)
    system = platform.system()
    if resource is not None and system in ("Darwin", "Linux"):
        rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        divisor = 1024 ** 2 if system == "Darwin" else 1024
        print(f"Peak child RSS: {rss / divisor:.1f} MiB")
    print("Digest matches pinned v2 reference.")


if __name__ == "__main__":
    main()
