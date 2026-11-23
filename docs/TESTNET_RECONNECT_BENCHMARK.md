# Local testnet reconnect benchmark

Run on a POSIX host with Python 3.8+ after installing the local dependencies.

```bash
python3 -m pip install --only-binary=:all: -r requirements-local.txt
python3 -B -m maxsave.testnet_benchmark --blocks 100 --rounds 3 --offline-blocks 25
python3 -B -m maxsave.testnet_benchmark --blocks 1000 --rounds 5 --offline-blocks 100
python3 -B -m maxsave.testnet_benchmark --blocks 5000 --rounds 10 --offline-blocks 100
```

The controller mines an initial chain, sends it to two separate loopback
node processes, and forcibly stops one after its last acknowledgment.
The observer remains online while the controller extends the chain. On
each restart, the recovering node must report its prior tip before it can
receive the missing suffix. The controller immediately repeats sync and
checks that no block bodies are sent. Both SQLite stores are replayed
and compared against the controller's final ledger snapshot.

Startup time includes process creation, imports, SQLite open, validation
and replay before readiness. Sync time includes block-ID probes, submission,
validation and per-block commit. Mining and observer sync run
outside these measured intervals. The workload
uses empty reward tiers and fresh keys. This keeps UTXO growth and signature
verification outside the benchmark.

## Cloud measurements

Linux x86-64, Intel Xeon Platinum 8573C, Python 3.12.14. Each row is one
run. Restart and catch-up columns are medians across the listed rounds.

| Initial → final blocks | Restarts | Initial sync | Restart to ready | Catch-up | Final database |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 → 175 | 3 | 0.156 s | 0.062 s | 25 blocks in 0.042 s | 44 KiB |
| 1,000 → 1,500 | 5 | 1.449 s | 0.066 s | 100 blocks in 0.153 s | 308 KiB |
| 5,000 → 6,000 | 10 | 6.063 s | 0.113 s | 100 blocks in 0.129 s | 1,208 KiB |

Times represent one cloud filesystem and one loopback transport. They do
not measure production PoW, transaction-heavy workloads, independent
hosts, power loss, or Catalina. Restart still validates the full block
history. The sender also walks its active branch before probing, even when
the receiver already knows the tip.

## Signed workload

Add `--signed` to enable Dust-tier test rewards and one signed transfer
per block starting at height four. Each transfer sends one atom to a
second wallet and returns change. Both stores must replay to the same
tip and state. The benchmark checks issued supply against the sum of
unspent outputs and checks the recipient balance against the transfer
count.

```bash
python3 -B -m maxsave.testnet_benchmark --blocks 1000 --rounds 5 --offline-blocks 100
python3 -B -m maxsave.testnet_benchmark --blocks 1000 --rounds 5 --offline-blocks 100 --signed
```

| Workload at height 1,500 | Transfers | UTXOs | Initial sync | Median restart | Median 100-block catch-up |
| --- | ---: | ---: | ---: | ---: | ---: |
| Empty | 0 | 0 | 1.372 s | 0.064 s | 0.130 s |
| Signed | 1,497 | 2,996 | 1.585 s | 0.363 s | 0.172 s |

These are single cloud runs. The comparison measures the combined effect
of signatures, larger payloads, reward processing and copying UTXO
snapshots. It does not isolate the cost of signature verification. A
separate regression test checks that conflicting signed spends on competing
branches settle only on the winning branch, and that the losing spend
cannot be replayed after its input is consumed there.

On 23 November 2026, a clean `local`-profile run with `--blocks 100
--rounds 3 --offline-blocks 25 --signed` reached height 175 with 172 signed
transfers and 346 UTXOs. Every restart recovered its prior tip and caught up
by 25 blocks. The immediate second sync submitted zero blocks in all three
rounds. This run used loopback processes on one Linux x86-64 host.

## Automatic relay

`test_signed_transfer_is_retried_after_receiver_returns` verifies the
isolated testnet profile with the VPN option and a source allowlist over
loopback. After three blocks synchronize, the receiver stops and the
sender records a signed payment while the receiver is offline. The
receiver restores its SQLite state and the running sender relays one
missing block automatically. Both peers must report the same active
tip and receipt, and the recipient must have exactly the amount sent.

`test_relay_reports_known_sender_tip_on_inactive_branch` verifies that the
receiver can store the sender's tip while it still follows a different branch
at the same height. Relay reports the sender's tip as inactive until the
receiver adopts its branch. A listener from before the active-branch query
can acknowledge blocks and reports no active-branch confirmation.

For the two-device check over separate internet connections, follow
[the private VPN procedure](FIRST_MINING.md#trial-lintas-jaringan-melalui-vpn-privat).

## Warm wallet and relay snapshots

Wallet and relay readers compare the saved block rows with their previously
validated snapshot. An unchanged prefix is retained and new rows are
validated after SQLite closes its read transaction. The first load still
validates the complete history, and a changed or shortened prefix starts
a fresh replay. A writable wallet operation uses a separate copy of the validated
snapshot, so aborted writes cannot pollute reads.

In one Linux cloud run with 1,900 test reward blocks, full replay took
a median of 0.112 s and a warm unchanged snapshot returned in 0.001 s
(three samples each). These timings cover store reads and replay only.
They do not establish Windows-to-Mac transfer or relay latency.

### Bounded Discovery replay

On 23 November 2026, Linux x86-64 with an Intel Xeon Platinum 8573C and
Python 3.12.14 replayed three synthetic Discovery histories. Each started
from `DISCOVERY_GENESIS`, used `mine_on_tip` and the same synthetic reward
address (`"11" * 32`), and saved the resulting active blocks with `BlockStore.append_batch`.
Three fresh Python processes opened each database and timed the first and
second `restore_cached()` calls. Every replay matched the expected tip and
the sum of the UTXOs matched issuance. These are median times and median
peak resident memory of the reader process. The first call had an empty
validated snapshot cache. The filesystem cache was uncontrolled.

| Discovery height | UTXOs | First replay | Warm unchanged read | Peak RSS | SQLite file |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 297 | 20.4 ms | 1.7 ms | 19,840 KiB | 256 KiB |
| 1,000 | 597 | 43.1 ms | 3.5 ms | 26,624 KiB | 448 KiB |
| 2,000 | 1,161 | 149.1 ms | 7.5 ms | 52,224 KiB | 828 KiB |

After changing the cache to read only appended rows, the same workload
gave these three-process medians:

| Discovery height | UTXOs | First replay | Warm unchanged read | Peak RSS |
| ---: | ---: | ---: | ---: | ---: |
| 500 | 297 | 14.7 ms | 0.51 ms | 21,248 KiB |
| 1,000 | 597 | 47.4 ms | 0.61 ms | 27,996 KiB |
| 2,000 | 1,161 | 135.7 ms | 0.79 ms | 53,204 KiB |

This workload covers reward UTXO growth and omits signed transfers, forks,
concurrent writers, browsers, and network I/O. Each retained block state has
its own UTXO map. The warm-read improvement leaves cold replay and its
memory cost in place. The measurements end at height 2,000. The approximately 21,000-block Discovery
trial on a Mac was reported by the operator. The audit did not rerun or
measure its replay, memory use, lock recovery, or transfer delivery. Collect
those measurements on a representative copy before setting preview load
expectations.

## Wallet send while mining

An accepted wallet send wakes the configured relay immediately. Periodic
retries continue for offline peers and blocks written by the separate CPU
miner. The receiving browser updates on its next status poll.

A Linux loopback rehearsal began with 1,900 Discovery Testnet blocks
already synchronized and a separate continuous miner running. Sending
one atom more than the current spendable balance was rejected in 10 ms.
Sending the full 7,207.09257450 MSV test balance returned its local
receipt in 163 ms and reached the receiving node in 491 ms from request
start. The miner resumed automatically on the transfer block. The
receiver verified one output for the entire requested amount. Times
exclude the browser refresh and apply to this run.
