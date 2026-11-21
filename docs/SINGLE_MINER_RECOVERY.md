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
