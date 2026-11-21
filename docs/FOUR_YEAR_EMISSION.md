# Four-year emission eras for MAXSAVE

The 99-year target fits 24 full four-year eras and a three-year closing
era. At the draft interval of 120 seconds, the model schedules 26,034,485
blocks. Boundaries use the cumulative target year count and a mean year of
365.2425 days, with one floor to a block height at each boundary. Real
calendar dates depend on block production.

Each era's budget weight is its block count times a geometric per-block
rate. The model compares two rates and rounds cumulative allocations in
integer atoms. Successive differences distribute exactly 99,000,000 MSV
across all scheduled blocks, including rounding residues.

| Reduction every four years | First era allocation | Final three-year allocation | Final average per block |
| --- | ---: | ---: | ---: |
| 50% | 49,499,994.254 MSV | 2.213 MSV | 0.0000028049 MSV |
| 25% | 24,770,187.253 MSV | 18,640.654 MSV | 0.0236279467 MSV |

Both curves schedule positive issuance through the end. Bitcoin-style
halving heavily front-loads issuance. Under this cap and horizon, the
closing subsidy would need to be assessed alongside fees and the work
needed to secure low-activity periods. A smaller reduction preserves
more late subsidy at the cost of lower early rewards. After the target
height, neither schedule allocates additional subsidy.

These are exact deterministic budget schedules. The discovery lottery
still needs a rule for spending each era budget, handling leftover atoms
and delayed rewards at boundaries. Simply scaling the lottery mean to
the era budget does not reproduce exact issuance. The prototype ledger
continues to use its existing test rewards.

Mining continuity is a separate rule. Even if issuance is scheduled for
99 years, a very slow surviving miner may have trouble producing the
first block after a sudden hash-rate collapse. A follow-up difficulty
model should measure time to first block and subsequent recovery under
an explicit single-miner scenario.

```bash
cd research/reward-simulation
python3 -B four_year_emission.py
python3 -B -m unittest -v
```
