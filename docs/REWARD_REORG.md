# Experiment 9 — Delayed rewards across forks and reorgs

This experiment extends the one-block delay from Experiment 8 to competing
branches. Each block commits its miner as the recipient, and the next block
on the active branch supplies the reward tier. The tip's reward is pending.
Blocks have explicit IDs, parents and tiers for reproducible scenarios. The
caller supplies the active branch, so the model does not select a fork by work
or generate secure randomness.

When switching branches, the ledger finds the shared prefix, removes
payouts whose sources were disconnected, then applies payouts from newly
connected sources. A payout is indexed by the commitment block ID and records
its source block ID. The first disconnected source can have a parent in the
shared prefix, so its payout must be undone even though the commitment survives.
A zero payout still resolves the commitment, and the balances sum only the
active payouts. Amounts use integer tenths of the illustrative raw reward unit.

| Commitment | Before reorg | After reorg |
| --- | --- | --- |
| Shared root (Alice) | 100 via old-1 | 0.2 via new-1 |
| old-1 (Bob) | 10 via old-2 | Removed |
| new-1 (Carol) | Absent | 100 via new-2 |

The new tip, new-2, remains pending. The regression suite checks replay
equivalence across 200 seeded branch activations, including different roots,
extensions and truncations. It also checks same-tip activation, switching back,
zero payouts and rejection of malformed paths before state changes.

```bash
cd research/reward-simulation
python3 -B reward_reorg_simulation.py
python3 -B -m unittest -v
```

The model tracks payouts in memory. It has no spendable outputs, payout
maturity, fork-choice rule, durable undo log, or supply cap. The example shows
that a surviving commitment can lose a Rare payout when the source changes.
It does not estimate the cost or profitability of causing that change.

For the draft consensus specification, define fork choice, source and
maturity heights, transaction validity after a reward rollback, and explicit
integer-unit issuance and reservations. Test near-cap settlement and reorgs
before relying on either the reward ledger or proposed emission schedule.
