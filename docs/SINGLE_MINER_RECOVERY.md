# Single-miner recovery after a hash-rate collapse

MAXSAVE aims to let a single surviving node and miner resume a valid
chain. A surviving computer needs a valid copy of the chain and enough
time to meet the active proof-of-work target. This study isolates the
wait for the first block after a sudden decrease in hashing capacity.

## First-block model

At normal difficulty the network finds a block every 120 seconds in
expectation. If fraction s of the old work rate survives, the first
block follows an exponential waiting time with rate s/120 per second.
The hypothetical recovery mode switches to an easier target after
1,800 seconds without a block. It multiplies the arrival rate by
1,000. The switch time is assumed to be known consistently by every
observer. This is an idealization with no implemented timestamp rule.

| Surviving work | P95 wait at existing target | P95 wait with hypothetical easing |
| ---: | ---: | ---: |
| 1% | 9.99 h | 0.51 h |
| 0.1% | 99.86 h | 0.60 h |
| 0.01% | 998.58 h | 1.50 h |
| 0.001% | 9,985.77 h | 10.49 h |

P95 is a probability threshold. Even in this model 5% of waits exceed
it. A retarget based only on completed blocks cannot ease the first
block after a stall.

## Chain work and emission

If a recovery block has 1/1,000 the work of a regular block, about 1,000
such blocks match the old block's work. Height alone would overvalue
that branch. The real comparison must use validated targets and work
per block. A lighter block also buys less protection against reorgs.

The 1,000× easing gives an expected 1,200-second interval at 0.01% of
the previous hash rate. At 1% it yields 12 seconds. If the original
hash rate returns while easing stays in effect, the model yields
0.12 seconds. Height-based emission would slow down or accelerate
accordingly. A recovery target therefore needs a rule for returning
to normal and must be tested against the four-year issuance model.

Before testing a concrete target rule, define how validators derive time
from branch history, what happens when clocks disagree, and which upper
target bounds apply. A future-dated header must not be able to trigger
easing arbitrarily. Compare candidates across honest delays, hash-rate
drops and returns, and competing branches. No recovery rule is activated
in the prototype by this study.

```bash
cd research/reward-simulation
python3 -B single_miner_recovery.py
python3 -B -m unittest test_single_miner_recovery -v
```

## Staged candidate

The second model compares the fixed 1,000× switch with a staged
schedule: 10× at 30 minutes, 100× at one hour, and 1,000× at two hours.
It integrates the expected arrival rate over each time window to compute
the first-block quantile.

| Surviving work | Fixed P95 | Staged P95 | Easing at staged P95 |
| ---: | ---: | ---: | ---: |
| 1% | 0.51 h | 1.04 h | 100× |
| 0.1% | 0.60 h | 1.94 h | 100× |
| 0.01% | 1.50 h | 2.89 h | 1,000× |
| 0.001% | 10.49 h | 11.88 h | 1,000× |

The staged schedule trades a longer wait for a higher-work recovery
block at the P95 threshold in the two less severe scenarios. The severe
cases reach the same maximum easing with additional waiting. The
model still assumes a common reference clock and does not set difficulty
after the first recovery block.

```bash
cd research/reward-simulation
python3 -B staged_difficulty_recovery.py
python3 -B -m unittest test_staged_difficulty_recovery -v
```

## Branch time and target rebound

The local time fixture requires a candidate timestamp greater than its
parent's. Target selection uses that gap and the staged schedule. The
node's clock only determines whether to defer a future-dated header.
With the illustrative 60-second tolerance, a receiver can accept a
timestamp of 1,800 at local time 1,740. Two receivers may therefore
admit the same header at different times, while computing the same
target and work. Work is `floor(2^256 / (target + 1))`, with the target
bounded to the 256-bit range. The fixture does not model propagation,
clock synchronization, timestamp incentives, or repeated stalls.
Parent-relative time and the 60-second tolerance are research inputs.

A separate model starts after a block found at 1,000× easing, holds
hash rate constant, and hardens at each following block. Elapsed time
below covers only the remaining eased blocks and excludes the wait
for the first block at normal difficulty.

| Hardening per block | Remaining eased blocks | Mean elapsed at full hash rate | Mean elapsed at 0.01% hash rate |
| --- | ---: | ---: | ---: |
| Immediate reset | 0 | 0 s | 0 s |
| 10× | 2 | 13.2 s | 36.7 h |
| 2× | 9 | 122.64 s | 14.2 days |

An immediate reset can leave a surviving miner at the old difficult
target for its very next block. Gradual hardening extends the period
of potentially accelerated issuance when mining power returns. Neither
model activates a rule. The next comparison should simulate repeated
stalls and rebounds with changing hash rates, then compare chain work
and cumulative emission against the 99-year schedule.

```bash
cd research/reward-simulation
python3 -B difficulty_rebound.py
python3 -B -m unittest test_recovery_clock test_difficulty_rebound -v
```
