#!/usr/bin/env python3
"""Experiment 11: local CPU cost of candidate hash functions."""
import argparse
import hashlib
import multiprocessing
import os
import platform
import ssl
import statistics
import time

try:
    import resource
except ImportError:
    resource = None


PREFIX = b"MAXSAVE experiment 11" + bytes(50)
MAX_TARGET = (1 << 256) - 1
PROFILES = {"sha256d": 0, "scrypt-1024": 1024, "scrypt-16384": 16384}


def proof_digest(profile, nonce):
    data = PREFIX + nonce.to_bytes(8, "little")
    n = PROFILES[profile]
    if n == 0:
        return hashlib.sha256(hashlib.sha256(data).digest()).digest()
    return hashlib.scrypt(data, salt=data, n=n, r=8, p=1, dklen=32,
                          maxmem=32 * 1024 * 1024)


def verify(profile, nonce, target):
    if type(target) is not int or not 0 <= target <= MAX_TARGET:
        raise ValueError("target must fit in 256 bits")
    return int.from_bytes(proof_digest(profile, nonce), "big") <= target


def peak_rss_mib():
    if resource is None or platform.system() not in ("Darwin", "Linux"):
        return None
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = 1024 ** 2 if platform.system() == "Darwin" else 1024
    return rss / divisor


def hash_batch(job):
    profile, start, count = job
    for nonce in range(start, start + count):
        proof_digest(profile, nonce)
    return count, peak_rss_mib()


def throughput(profile, count, workers):
    jobs = [(profile, i * count, count) for i in range(workers)]
    with multiprocessing.get_context("spawn").Pool(workers) as pool:
        pool.map(hash_batch, [(profile, 0, 1)] * workers, chunksize=1)
        start = time.perf_counter()
        results = pool.map(hash_batch, jobs, chunksize=1)
        elapsed = time.perf_counter() - start
    rss = [memory for _, memory in results if memory is not None]
    return sum(hashes for hashes, _ in results) / elapsed, max(rss, default=None)


def verification_us(profile, count):
    verify(profile, 0, MAX_TARGET)
    timings = []
    for nonce in range(count):
        start = time.perf_counter_ns()
        verify(profile, nonce, MAX_TARGET)
        timings.append(time.perf_counter_ns() - start)
    return statistics.median(timings) / 1_000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--verify-samples", type=int, default=31)
    args = parser.parse_args()
    if args.workers < 2 or args.verify_samples < 1:
        parser.error("--workers must be at least 2 and --verify-samples positive")
    if not hasattr(hashlib, "scrypt"):
        parser.error("this Python build needs hashlib.scrypt (OpenSSL)")
    print(f"{platform.platform()} | Python {platform.python_version()} | {ssl.OPENSSL_VERSION}")
    print(f"Logical CPUs reported: {os.cpu_count()}; verification samples: {args.verify_samples}")
    print("Profile       Workers   Hashes/s   Peak worker RSS MiB   Verify median µs")
    for profile, n in PROFILES.items():
        count = 500_000 if n == 0 else 2_097_152 // n
        verify_us = verification_us(profile, args.verify_samples)
        for workers in (1, args.workers):
            rate, rss = throughput(profile, count, workers)
            peak = "n/a" if rss is None else f"{rss:.1f}"
            print(f"{profile:13} {workers:7d} {rate:10,.1f} {peak:>21} {verify_us:18,.2f}")


if __name__ == "__main__":
    main()
