# Experiment 12 — Native RandomX v2 cost baseline

This experiment uses the upstream RandomX benchmark and test suite at
[v2.0.1](https://github.com/tevador/RandomX/tree/aaafe71322df6602c21a5c72937ac284724ae561).
The Python wrapper checks the calculated digest against the upstream v2
reference for 1,000 nonces and seed zero. Both mining and light verification
must reproduce that reference.

## Reproduce

Use CMake, a C/C++ toolchain and Python 3.8 or newer. On Intel macOS use
Xcode Command Line Tools and a CMake build that supports Catalina.

```bash
randomx_dir=/tmp/maxsave-randomx-v201
git clone --depth 1 --branch v2.0.1 https://github.com/tevador/RandomX.git "$randomx_dir"
test "$(git -C "$randomx_dir" rev-parse HEAD)" = aaafe71322df6602c21a5c72937ac284724ae561 || exit 1
cmake -S "$randomx_dir" -B "$randomx_dir/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$randomx_dir/build" --parallel 4 --target randomx-tests randomx-benchmark
"$randomx_dir/build/randomx-tests"

cd research/pow-benchmark
binary="$randomx_dir/build/randomx-benchmark"
python3 -B randomx_benchmark.py "$binary" verify
python3 -B randomx_benchmark.py "$binary" mine --init 2
python3 -B randomx_benchmark.py "$binary" mine --init 2 --threads 2
python3 -B -m unittest -v
```

The wrapper uses upstream JIT with secure page permissions by default.
If a host cannot run JIT, `--interpreter` can check compatibility in a
separate run. Report that mode with its measurements. Mining uses the
upstream batch mode and shares one dataset across threads. Light
verification uses one thread and the unbatched hash API. Its reported
milliseconds per hash are an average over 1,000 hashes after initialization
and exclude the consensus target comparison. Peak RSS is for the entire
native process, including initialization.

## Cloud measurements

Intel Xeon Platinum 8573C, Linux x86-64, four-CPU container quota,
GCC 14.2.0, CMake 3.31.10. Both modes used hardware AES, JIT and standard
memory pages.

| Mode | Hash threads | Initialization | Peak RSS | Steady-state result |
| --- | ---: | ---: | ---: | ---: |
| Light verification | 1 | 1.16 s | 259.8 MiB | 26.56 ms/hash |
| Fast mining | 1 | 24.79 s | 2337.7 MiB | 394.3 hashes/s |
| Fast mining | 2 | 22.79 s | 2337.7 MiB | 550.7 hashes/s |

Each row is a separate process. Both mining runs used two initialization
threads. All three runs matched the pinned reference digest. These are
single-run measurements on one host.

## Interpretation

Fast-mode initialization builds the dataset before steady-state hashing.
Light verification uses the cache without the mining dataset. Compare
these costs with [Experiment 11](CPU_POW_BENCHMARK.md) as order-of-magnitude
observations. Experiment 11 used Python bindings and reported median
verification latency. Experiment 12 uses an upstream native benchmark
and reports a mean. Neither benchmark measured Catalina, GPU or ASIC
performance.

Before choosing a production PoW, measure repeated cold starts and
key changes on the target Intel Mac, then define a verification budget
for low-memory nodes and initial sync. For a local blockchain prototype,
a separately configurable test PoW can exercise block validation while
those measurements remain open. The production candidate also needs a
deterministic header encoding, key schedule and fork-handling rules.
