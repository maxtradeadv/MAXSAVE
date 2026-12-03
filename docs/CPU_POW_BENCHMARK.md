# Experiment 11 — CPU PoW cost baseline

This benchmark compares double SHA-256 with two parameter sets of the
standard scrypt function. The benchmark input is a fixed domain label
and padding followed by an unsigned 64-bit little-endian nonce. For
scrypt, the same bytes are used as input and salt, with `r=8`,
`p=1` and 32-byte output. These are benchmark profiles. The block
header format and production mining function remain open.

## Reproduce

Run on Python 3.8 or newer with an OpenSSL build that exposes
`hashlib.scrypt`. There are no Python package dependencies.

```bash
cd research/pow-benchmark
python3 -B cpu_pow_benchmark.py --workers 2
python3 -B -m unittest -v
```

The script compares one worker with the requested number of worker
processes, using disjoint nonce ranges. It measures aggregate hashes
per second after a warm-up round, including task dispatch and result
collection. It reports the largest peak resident set of a measured
worker on Linux and macOS. This includes the Python runtime and counts
per-worker memory, so it cannot be read as aggregate memory or as a
direct measurement of the hash function's scratch space.

Verification latency is the median of 31 calls in the main process.
Each call recomputes one digest and checks its big-endian integer value
against a target. The benchmark uses an accepting target to measure
that path. The tests independently check the inclusive target boundary
and rejection one unit below the digest.

## First cloud run

Intel Xeon Platinum 8573C, Linux x86-64, Python 3.12.14, OpenSSL 3.5.8.
The container CPU quota was equivalent to four CPUs. Values are from
one run and reflect Python and its underlying crypto libraries.

| Profile | Estimated scratch per hash | 1 worker hashes/s | 2 workers hashes/s | Peak worker RSS | Median verify |
| --- | ---: | ---: | ---: | ---: | ---: |
| SHA-256d | Small | 1,388,334 | 2,237,298 | 15.5 MiB | 0.94 µs |
| scrypt N=1024 | 1 MiB | 466 | 950 | 16.5 MiB | 1,745 µs |
| scrypt N=16384 | 16 MiB | 32 | 57 | 32.3 MiB | 28,295 µs |

The scratch estimates for scrypt use `128 * N * r` bytes for the
main ROMix array. Raising N slowed both mining and single-proof
verification on this host. A more expensive verification step can
increase node resource use during sync or bursts of candidate headers.
This test measures neither optimized miner throughput nor the advantage of
GPUs or ASICs. The speed ratios include Python overhead and describe these
implementations and inputs.

Catalina remains unmeasured. Record CPU model and repeat trials before
comparing across machines. A later round should compare an established
CPU-oriented native candidate such as RandomX, including initialization,
resident memory and verification in its supported modes. Retain SHA-256d
as a baseline. Parameter selection needs agreement on an acceptable
verification budget and evidence across host classes.

References: [RFC 7914](https://www.rfc-editor.org/rfc/rfc7914),
[RandomX](https://github.com/tevador/RandomX).
