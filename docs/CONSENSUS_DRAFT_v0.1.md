# MAXSAVE consensus draft v0.1

Status: research proposal for local development. Experiment 10 verifies
integer issuance arithmetic and sequential settlement with reorg replay.
The block, transaction, PoW, randomness and maturity rules below require
review and implementation.

## Chain and validation

- Genesis creates zero spendable MSV. Every miner follows the same rules,
  with zero premine, zero founder allocation and no privileged keys.
- A candidate block references a valid parent and commits to its transaction
  contents and reward recipient. The eventual encoding must be canonical
  and versioned. Validate block limits, transaction structure, signatures,
  unlocked and unspent inputs, and monetary conservation before accepting a
  block's state. Fees transfer existing value and are excluded from issuance.
- The proposed fork choice is greatest total validated work. For a uniform
  256-bit PoW digest accepted when its integer value is at most target
  `T`, the proposed work increment is `floor(2^256 / (T + 1))`. Validate the
  target from the parent history before adding work. On equal work the node
  may keep its current tip and switch when a valid branch has more work.
  The PoW function, target limits, timestamps and retarget rules remain open.
  The 120-second interval is an emission-model input.
- A branch switch disconnects the old suffix newest-first and connects the
  replacement oldest-first. Undo both issuance and transaction state,
  including payouts to shared commitments whose sources were disconnected.
  A spend of a removed reward must be revalidated against the new branch.
  Applying a valid branch after rollback must produce clean-replay state.
  Persistent state updates and undo data need crash-consistency tests.

## Delayed reward candidate

For a fixed source delay `d >= 1`, the canonical block at height `h + d`
would settle the commitment at height `h`, using a deterministic tier
function defined by a future revision. The source and commitment must lie
on the same valid branch. Experiment 10 uses `d = 1` and supplied tiers.
A missing source leaves a commitment pending. The experiment reserves no
supply for pending commitments, so their eventual payouts can be clipped
to zero. There is no unconditional claim against the remaining supply.

A settled payout should be represented as a branch-local output identified
by its commitment and source. A proposed maturity rule would permit spending
at or after the source height plus a positive maturity interval. The
interval, output encoding, source construction and exact commitment fields
remain open. Maturity increases the work needed to undo a spend on a typical
branch and does not make a payout final. A deterministic source-selection rule
must account for selective publication and competing forks.

## Experiment 10 issuance rules

The model proposes eight decimal places per MSV, or 100,000,000 atoms.
The hard cap is 9,900,000,000,000,000 atoms. For an illustrative 99-year
target at 120 seconds per block, using a 365.2425-day mean year and flooring
once yields 26,034,485 target blocks. The current illustrative lottery has
mean `198/50` raw units. For a tier worth `r` raw tenths, calculate

```text
nominal = floor(cap_atoms * r * 50 / (target_blocks * 10 * 198))
issued_now = min(nominal, cap_atoms - cumulative_issued)
cumulative_issued += issued_now
```

The model applies that formula in ascending source height on each branch.
There is a single floor at the end of the rational expression, and it drops
any fractional atom. A zero payout still settles the commitment. Issuance
counts every created reward, including immature rewards. Spending or burning
rewards does not reopen headroom. Replay computes issuance from the selected
branch's settlements. Production optimizations must preserve this ordering
and use sufficiently wide integer intermediates.

For any opening total inside the cap and any nonnegative nominal reward,
the increment is bounded by the remaining headroom. This preserves the cap
inductively on every replayed branch. Constant tier scaling targets the
expected issuance rate before clipping. Lottery variance, rounding and
actual block timing affect the time at which issuance reaches the cap.
The model does not define a final emission curve or guarantee exhaustion.

### Near-cap test vector

With 10 MSV of headroom, the old branch awards Alice all 1,000,000,000
remaining atoms. On the replacement branch Alice receives 19,205,296 atoms
and Carol receives 980,794,704. Both branch totals reach the same cap.
The CLI uses an artificial opening balance to isolate this boundary.

```bash
cd research/reward-simulation
python3 -B capped_issuance.py
python3 -B -m unittest -v
```

The next research milestone is a reproducible CPU PoW comparison. Record
single- and multi-thread throughput, memory footprint and one-proof
verification cost on available platforms. Candidate selection needs evidence
about hardware tradeoffs and integration with deterministic validation.

A separate [four-year era comparison](FOUR_YEAR_EMISSION.md) explores
subsidy reductions over the 99-year target. Era rules are still open.
