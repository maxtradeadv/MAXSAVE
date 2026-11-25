# Selected annual emission candidate — 60 seconds

User-selected configuration: 60-second mean block interval, 99 years,
99 million MSV hard cap, 2% annual reduction, probabilities 5/46/30/16/3
and tier proportions 0:1:2:3:6. The values chosen in the simulator were
year 99 values, not initial rewards.

| Tier | Probability | Year 1 MSV | Year 99 MSV |
|---|---:|---:|---:|
| Empty | 5% | 0 | 0 |
| Dust | 46% | 2.53128235 | 0.34953929 |
| Small | 30% | 5.06256471 | 0.69907859 |
| Large | 16% | 7.59384706 | 1.04861789 |
| Unique Nugget | 3% | 15.18769413 | 2.09723578 |

99 annual budgets allocate exactly 99 million MSV at 52,068,970
commitments, using cumulative integer floors and a mean Gregorian year.
The nominal reward expectation is just below the cap due to rounding.
Actual lottery issuance is not guaranteed to exhaust the cap. The replay
model illustrates a cumulative unlocked budget with carry-forward and
clipping, not a selected final policy. A final settlement may occur one
block after the last commitment. Unspent budget is not automatically paid.
The 95% figure is a nominal non-empty tier probability conditional on
winning a block, not a guarantee of a positive actual payment under clipping.

Run from research/reward-simulation:
    python -B annual_emission_candidate.py
    python -B -m unittest test_annual_emission_candidate -v

No changes to Discovery consensus, genesis, wallet, miner, or production.
Annual timing is height-based, not calendar-enforced. Difficulty adjustment,
secure lottery source, versioned activation, and reorg/issuance tests are
required before deploying consensus. This supersedes the earlier 120-second
0.5%-per-four-year candidate as the current research preference only.
