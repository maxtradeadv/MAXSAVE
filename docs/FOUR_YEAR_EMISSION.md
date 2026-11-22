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

## Budgeted discovery reward candidate

This alternative unlocks the deterministic subsidy in height order but
uses it as a spending limit for a lottery. A source at height h+1
settles the commitment at height h. Its tier comes from the source,
while its budget comes from the commitment's era. Genesis has no
commitment. A final settlement can occur one block after the last
scheduled commitment.

For each settlement, add the scheduled atoms for the commitment height
to that era's unspent balance. Compute nominal reward by scaling the
tier's raw reward to the era's mean per-block budget, then floor once.
Pay the smaller of nominal reward and the unlocked unspent balance.
Any unpaid budget remains available to later settlements within the
same era. At the era boundary, unused budget expires. This candidate
can leave total issuance below 99,000,000 MSV, even after the final
settlement. It has no automatic sweep or rollover. Early jackpots can
be clipped, so the nominal tier ratio is not necessarily the realized
payout ratio.

Every settlement preserves the invariant that the total paid in the era
plus its unspent balance equals the amount unlocked so far. A reorg
replays source tiers from the winning branch. The tests include a
replacement source for the final commitment of an era, and verify that
it neither preserves the removed payout nor draws from the next era.

This model accepts supplied tiers and activates no consensus rule.
Comparing expiry with bounded carry-over and measuring clipping under
candidate randomness remain open. In particular, eligibility and
publication incentives depend on how the source actually determines
the tier.

```bash
cd research/reward-simulation
python3 -B -m unittest test_era_reward_budget -v
```

## Expiry versus bounded carry-over

A later candidate allows the next era to inherit the smaller of the
previous unspent balance and a configured percentage of the receiving
era's budget. The carry consists only of previously unlocked atoms.
It can be spent at the first settlement of the receiving era, but it
does not change nominal reward scaling or unlock any future subsidy.
The excess expires, and any final remainder stays unissued.

The comparison uses the first four eras of the 25%-reduction schedule.
Each is shortened to 10,000 commitments, with the budget reduced
proportionally to preserve its approximate per-block rate. Each of 20
seeds supplies one sequence of independent tiers shared by all three
policies. These short eras create more frequent boundary effects than
the proposed schedule. The table cannot be extrapolated to 99 years.

| Carry cap relative to next-era budget | Median Rare payouts clipped | Median budget unissued | Median cumulative carry / total budget |
| --- | ---: | ---: | ---: |
| 0% | 8.60% | 3.02% | 0.00% |
| 1% | 7.35% | 2.52% | 0.63% |
| 5% | 4.38% | 1.78% | 2.30% |

A payout is clipped if its actual amount is below its nominal tier.
Unissued budget includes expiry and the ending balance. Cumulative
carry sums all boundary transfers, so an atom can be counted at more
than one boundary if it remains unused. A cap reduces the incentive
impact of passing large balances between eras. Larger caps can still
concentrate payouts near a boundary, so the production policy remains
open. The tests verify the cap and recompute carry when a reorg changes
prior-era payouts.

```bash
cd research/reward-simulation
python3 -B era_carryover_comparison.py
python3 -B -m unittest test_era_reward_budget test_era_carryover_comparison -v
```

### Full-length boundary comparison

The first two eras of the 25%-reduction schedule contain 2,103,796
commitments in total. This run uses three fixed seeds and the same
tiers for each policy within a seed. It measures payouts for the first
1,000 commitments in era two as a percentage of the scheduled unlock
for that window. A ratio above 100% comes from atoms unlocked in era
one. Each payout is still charged to available funds.

```bash
cd research/reward-simulation
python3 -B era_carryover_comparison.py --full-eras --seeds 3
```

| Carry cap | Median clipped Rare | Median budget unissued | Median first 1,000 payouts / newly unlocked budget |
| --- | ---: | ---: | ---: |
| 0% | 0.48% | 0.44% | 96.55% |
| 1% | 0.21% | 0.36% | 107.37% |
| 5% | 0.21% | 0.36% | 107.37% |

These three seeds show the same rounded medians at the two positive
limits. The 1% cap is worth comparing further because the larger
allowance showed no extra improvement in these medians. The result
does not characterize rare boundary concentrations, adversarial
source selection, or all 25 eras.

## Proportional discovery rewards with a 7 MSV Unique Nugget

Each nominal reward is 7% of its historical raw amount, preserving the
ratios used by the previous 25 MSV candidate. The amounts are exact in atoms.

| Tier | Historical raw amount | Nominal MSV |
| --- | ---: | ---: |
| Empty | 0 | 0 |
| Dust | 0.2 | 0.014 |
| Small | 1 | 0.07 |
| Large | 10 | 0.7 |
| Unique Nugget | 100 | 7 |

At the historical 3% frequency, the nugget alone would cost 5,467,241.85
MSV in expectation over 26,034,485 eligible blocks. With all historical
weights, the mean is 0.2772 MSV per block, or 7,216,759.242 MSV over the
target horizon before era limits. The fixed weights alone would distribute
much less than the 99 million MSV cap. The old nugget rate still implies
0.21 MSV per block, more than the entire closing-era budget per block
under either reduction schedule.

Reserving up to one quarter of each era's budget leaves this funding
capacity for whole 7 MSV prizes. Unreserved atoms remain available to
other tiers.

| Reduction every four years | First four years, prizes funded | Final three years, prizes funded |
| --- | ---: | ---: |
| 25% | 884,649 | 665 |
| 50% | 1,767,856 | 0 |

Funding capacity can exceed the number of eligible blocks, while the
realized award rate is capped at one prize per block. With the 25%
reduction model, 665 prizes across 788,924 closing-era blocks would be
about one prize per 1,186 eligible blocks if all funded prizes were paid.
This is a budget ceiling. It does not determine the probability, winner
selection, or payout timing. Existing local and isolated testnet chains
keep their current reward rules.

```bash
cd research/reward-simulation
python3 -B unique_nugget_budget.py
python3 -B -m unittest test_unique_nugget_budget -v
```

### Raising the other tiers with the nugget fixed at 7 MSV

For a uniform-horizon comparison, preserve the historical probabilities
of 40%, 30%, 20%, 7%, and 3%. Fix the Small and Large rewards at 6.90
and 6.99 MSV, respectively, then solve for Dust using the lifetime
target mean. Floor Dust once to an integer number of atoms.

| Tier | Probability | MSV |
| --- | ---: | ---: |
| Empty | 40% | 0 |
| Dust | 30% | 5.74449559 |
| Small | 20% | 6.90 |
| Large | 7% | 6.99 |
| Unique Nugget | 3% | 7 |

The expected reward is 3.802648677 MSV per block, or
98,999,999.941626345 MSV over 26,034,485 blocks before enforcing the
hard cap. Lottery variance still affects actual issuance. The gap
between Large and the Unique Nugget is only 0.01 MSV.

The existing four-year geometric curves cannot use this table while
keeping the current block interval and at most one reward per block.
Their first-era means are 23.5480885535 MSV (25% reduction) and
47.0577891146 MSV (50% reduction), both above 7 MSV even if every block
paid a nugget. A different era curve, block interval, or payout model
is required to combine the lifetime target with declining eras.
