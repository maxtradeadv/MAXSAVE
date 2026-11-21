# Experiment 8 — Reward withholding in a one-tip race

Experiment 7 counts selectable candidates without charging for the work that
found them. This model instead charges for every discovered candidate, even
when the attacker discards it.

## Rules and assumptions

Each discovery costs one normalized unit of aggregate work. The attacker finds
it with probability `a`, its modeled share of work. The candidate reveals a
tier drawn independently from the original lottery. The honest network always
publishes. Publication immediately advances the only tip. Discarding a
candidate spends the discovery's work and leaves the tip unchanged. Either side
can win the next discovery. Difficulty, fees, propagation delays, explicit
energy prices and clock time are outside the model.

- **Header:** Publication pays the current winner. Under Rare-only the
  attacker discards its own candidates when their tier is below Rare.
- **Delayed:** Publication fixes the current winner as the recipient of the
  next published block's source roll. Its source roll pays the previous
  published winner, if any. The attacker discards its own candidate only when
  that candidate would pay a non-Rare tier to the attacker as previous winner.
  A discard leaves the same recipient pending and sacrifices the chance to
  become the next pending winner. The first block has no preceding recipient.
  The final pending reward remains unsettled.
- **Control:** Both sides publish every discovery, using the corresponding
  payout timing. Each policy uses the same seeded discovery stream.

The attacker learns the tier at discovery, before deciding whether to publish.
The energy proxy is the attacker discovery count. In an independent race it
scales with attacker work in expectation. Gross reward/work is raw reward
divided by that count, with discarded discoveries included. With a constant
energy cost per work unit, subtracting that cost from both policies leaves
their difference unchanged. Raw lottery rewards are illustrative units.

## Prediction and measured results

Let `p = 0.03` be the Rare probability. The full expected reward is 3.96
and the non-Rare tiers contribute 0.96 to that mean. In the header
Rare-only case the publication rate is `1 - a*(1-p)` and expected attacker
reward per attacker discovery is 3.00.

In the delayed model, the pending owner switches from honest to attacker with
probability `a` per discovery and from attacker to honest with probability
`1-a`. Rejections leave ownership unchanged. Therefore the stationary
probability of an attacker-owned pending reward is `a`. Rare-only publication
is `1 - a*a*(1-p)`. Attacker rewards per aggregate discovery are
`a * ((1-a)*3.96 + a*3.00)`: a pending attacker reward draws from the
full lottery on honest discoveries and pays only Rare on attacker
discoveries. Dividing by the attacker's work share gives `3.96 - a*0.96`.
The always-publish control has publication rate 1 and reward/work 3.96
in both models in the long run.

All Rare discoveries are published under both policies. The overall Rare
fraction of settled payouts approaches `p / publication_rate`, while the
attacker's share of Rare payouts approaches `a`. Rejection raises the Rare
fraction by removing non-Rare payouts from the denominator.

| Attacker work share | Model | Published under Rare-only | Control reward/work | Rare-only reward/work | Rare among Rare-only payouts |
| ---: | --- | ---: | ---: | ---: | ---: |
| 10% | Header | 90.30% | 3.8861 | 2.8992 | 3.31% |
| 10% | Delayed | 99.00% | 4.0726 | 3.9743 | 3.02% |
| 30% | Header | 70.67% | 3.9273 | 2.9535 | 4.23% |
| 30% | Delayed | 91.13% | 3.9693 | 3.6695 | 3.28% |
| 50% | Header | 51.36% | 3.9358 | 2.9828 | 5.82% |
| 50% | Delayed | 75.58% | 3.9337 | 3.4529 | 3.96% |

All control cases published 100% of discoveries and had 2.99% Rare among
settled payouts. The simulation uses 200,000 discoveries per case and seed
20261121.

Run from the repository root with Python 3.8 or newer.

```bash
cd research/reward-simulation
python3 -B reward_withholding_simulation.py
python3 -B -m unittest -v
```

## Scope of the result

Rare-only discarding lowers modeled revenue and slows publication even though
it raises the Rare fraction. This experiment covers one policy with instant
publication, one tip, and a one-block payout delay. A competing branch can
change both which source roll survives and who receives it. The next model
should track branch-local pending rewards and compare rollback and replay
across reorgs before a randomness architecture is selected for consensus.
