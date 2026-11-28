# C04.9 household hardware trial — MacBookPro9,2

Operator-supplied terminal evidence, 25 November 2026. Not independently rerun in cloud. Upstream RandomX v2.0.1 only; not MAXSAVE production mining or native adapter throughput.

## Environment

MacBookPro9,2, Intel Core i5-3210M 2.50 GHz (Ivy Bridge), 2 physical cores / 4 logical CPUs, RAM 16 GiB, x86_64 macOS Big Sur 11.7.10 (20G1427), AppleClang 13.0.0, CMake 4.1.1, Python 3.13.7, Git 2.32.0. AVX2 absent, AES present. Upstream tag v2.0.1 detached checkout aaafe71322df6602c21a5c72937ac284724ae561. Built randomx-tests and randomx-benchmark in Release, parallel 2; 106 tests passed, AVX2 cache test #102 skipped, 0 failures. Includes v2 interpreter/compiler vectors and SSSE3. Compiler AVX2 build capability is not runtime CPU support.

## Commands

    /usr/bin/time -l ./build/randomx-benchmark --verify --v2 --jit --secure --ssse3 --threads 1 --nonces 1000
    /usr/bin/time -l ./build/randomx-benchmark --mine --v2 --jit --secure --ssse3 --init 2 --threads 1 --nonces 10000
    /usr/bin/time -l ./build/randomx-benchmark --mine --v2 --jit --secure --ssse3 --init 2 --threads 2 --nonces 10000
    /usr/bin/time -l ./build/randomx-benchmark --mine --v2 --jit --secure --ssse3 --init 2 --threads 4 --nonces 10000

All used hardware AES, small pages, batch mode, default seed 0 and secure JIT. Each row is one run, not a statistical sample.

| Mode | Threads | Nonces | Init s | Hash/s | Elapsed s | Max RSS bytes | Swaps |
|---|---:|---:|---:|---:|---:|---:|---:|
| Light | 1 | 1000 | 1.88653 | 44.335 approx (22.5551 ms/hash) | 24.61 | 271552512 | 0 |
| Full | 1 | 10000 | 16.0202 | 243.321 | 57.21 | 2450432000 | 0 |
| Full | 2 | 10000 | 16.5634 | 348.614 | 45.40 | 2450472960 | 0 |
| Full | 4 | 10000 | 16.473 | 365.225 | 43.97 | 2450436096 | 0 |

Light digest matches upstream reference b85d79e080b10b6ad28c2e6c993601a1361917dba979e03a0a8f7248aaf4ba52. All full runs return dba2e89844ef755137e7dae97c78f15bf8146e818e91a18550525f163448f493; not compared to a separate 10000-nonce reference. 2 threads are a candidate for this machine (4 threads add only 4.77% throughput); energy efficiency is unmeasured. Actual RSS approx 259 MiB light / 2.28 GiB full including cache. No claim of absolute ASIC resistance.

## Thermal and remaining gates

powermetrics SMC returned 'unable to get smc values'. Operator's existing iStats then reported 55.63–55.75 C and 1998–2002 RPM after benchmark; not loaded thermal measurements. Repeat a short monitored two-thread run, then four-thread only if temperatures are acceptable; record maximum temperature, fan, throttling, power if available. Stop at sustained 90 C or abnormal behavior; no overnight stress test required. Record ambient and competing workload if known. Need MAXSAVE native adapter parity and benchmark, persistent key change, Catalina iMac and Windows trials. Do not change Discovery wallet, data or genesis.

## Other open blockers

C04.8 native CI passed on Linux/macOS Intel/Windows at a52d1ff; full-memory session smoke Linux only. One macOS wallet regression run failed on failed_payments length (2 vs 1); root cause unresolved, do not weaken assertion. Legacy maxsave Worker preview error operator reports fixed, verify on subsequent commits. G03/G04 real network/deployment still open.

## Extended two-thread run

Operator reported 50000 nonces with identical flags except nonce count: init 17.8325 s, 379.351 H/s, 149.74 s elapsed, max RSS 2450464768 bytes, zero swaps, digest 68a333f236b3362b7b96d7197397891cf2e69a16ab38027e385aacfbc4790bf1. iStats samples 20:32:57–20:37:33 show 56.5–67.25 C and 1989–2008 RPM; exact benchmark start/end not recorded, so not a verified loaded peak. No power or throttling measurement. Two threads remain candidate, not consensus restriction. No overnight test needed.
