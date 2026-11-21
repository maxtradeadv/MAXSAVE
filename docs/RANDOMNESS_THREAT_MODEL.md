# Experiment 7 — Randomness Architecture Comparison

MAXSAVE studies whether a miner can improve its discovery reward by choosing
which candidate becomes part of the chain. This experiment isolates the timing
of reward selection. A seeded Python PRNG supplies simulated rolls. There is
no PoW race, network, block hash construction, or VRF implementation.

## Attacker control and timing

- Before publication, miners can change nonces and other permitted header
  inputs, including fields derived from transaction ordering and coinbase
  contents. If a candidate reveals its reward tier, a miner can self-select by
  publishing favorable candidates or discarding unfavorable ones. Even using
  the winning PoW hash for the tier permits conditional publication. The cost
  depends on the valid-work rate, reward spread and competing miners.
- Before a VRF evaluation, miners may generate keys, register multiple Sybil
  identities, or select among admissible inputs. A verifiable output for one
  key and input limits evaluations only if the protocol binds both in advance
  and controls eligibility. A miner who learns the output can withhold it.
- Once a winner is committed, future miners can still choose whether to
  publish a source block. They may mine competing forks, censor transactions
  or commitments, and cooperate with the earlier winner. A reorganization can
  replace the source block or the commitment after a tier was observed.
  Confirmation depth changes the cost and latency of this behavior.

## Compared models

| Model | Timing and simulated control | Tradeoffs and missing behavior |
| --- | --- | --- |
| A. Header/nonce | The miner sees independent tier rolls for all selectable candidates and publishes the highest tier. | Simple to verify given a block, but tier visibility enables selection. The budget is the number of selectable candidates, not the number of raw nonce hashes. Work cost, correlations, competing publication and profitability are omitted. |
| B. Delayed future block | The earlier winner and reward eligibility are fixed before the source roll. Future publication is idealized as honest and the source roll as independent. | Later revelation limits earlier selection in this model. A real chain must account for withholding, censorship, collusion, forks, reorgs, delay and payout availability. |
| C. Fixed VRF-like input | A fixed eligible key and input are assumed and exactly one roll is available per trial. | A VRF could give a publicly verifiable result for a bound input and key. This placeholder omits key and input grinding, Sybil registration, proof verification, trusted setup or committee assumptions where applicable, selective revelation and fallback rules. |

## Results

Run from the repository root on Catalina or another system with Python 3.8+.

```bash
cd research/reward-simulation
python3 -B randomness_architecture_comparison.py
python3 -B -m unittest -v
```

Seed 20261121, 20,000 trials. Each row reuses the same rolls for B and C to
isolate the header budget. Each higher header budget extends the lower budget
by adding independent candidates in the same trial.

| Selectable candidates | A observed Rare | A analytical Rare | B observed Rare | C observed Rare |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2.97% | 3.00% | 2.94% | 3.01% |
| 2 | 5.96% | 5.91% | 2.94% | 3.01% |
| 10 | 26.19% | 26.26% | 2.94% | 3.01% |
| 100 | 95.28% | 95.24% | 2.94% | 3.01% |

For independent candidates with a 3% Rare rate, the probability that at least
one of `k` candidates is Rare is `1 - 0.97**k`. Each ideal model has a 3%
analytical Rare rate because the experiment fixes one roll per trial. These
results quantify selection under the stated assumptions. The economic results
of real withholding and the security of the randomness source remain open.

## Open protocol questions

The next randomness experiment should compare expected payout and publication
rates when miners with different shares of work can withhold either an
eligible PoW block or the source block for a delayed reward. Define the
competing publication process, reward delay, forgone reward and energy costs,
and distinguish revenue per unit work from the share of published Rare
blocks. Include a no-withholding control and state when the model allows the
attacker to learn the tier. Fork and reorg analysis must track commitment and
payout on each branch.

Before choosing a randomness design for consensus, specify the commitment
point, identity and input eligibility, handling of missing reveals,
canonical source selection across forks, and maturity and rollback rules.
Supply accounting must cap issued plus reserved payouts in integer units at
99,000,000 MSV and handle competing branches without duplicate payouts.
