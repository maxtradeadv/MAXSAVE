# MAXSAVE — Whitepaper Draft v0.1

**Working ticker:** MSV  
**Working title:** Eye Caching Coin  
**Tagline:** Dig Smart, Not Just Fast.  
**Status:** Research draft; not a launch specification.

## 1. Purpose

MAXSAVE explores an independent Layer-1 cryptocurrency whose mining design aims to make participation practical on ordinary home CPUs and reduce the advantage of specialized hardware. It also experiments with variable discovery-style rewards, inspired by the uncertainty of prospecting.

Fairness is a design goal, not a proven property. The protocol must be tested against nonce grinding, hardware optimization, withholding, pool concentration, and consensus attacks.

## 2. Proposed principles

- No premine in the current proposal.
- No founder or developer mining privilege.
- No special reward for the creator.
- Public, independently verifiable rules.
- Open-source implementation.
- Maximum supply: 99,000,000 MSV.
- Proof of Work consensus for the prototype.
- Home-CPU-oriented mining as a research goal, not a guarantee.
- Target block interval: 120 seconds (initial proposal).
- Target distribution horizon: approximately 99 years (not a calendar promise).

## 3. Supply and emission arithmetic

At a 120-second target block interval, 99 years is approximately 26.03 million blocks. Dividing 99 million coins by that number yields an average emission budget of approximately 3.80265 MSV per block.

This is an average budget, not a fixed block reward. A probabilistic reward distribution must be calibrated and its variance evaluated. The consensus rules must enforce the hard cap and prevent reward claims above the remaining emission budget.

## 4. Discovery-style reward research

The first illustrative reward classes (not final parameters):

| Class | Probability | Raw reward |
|---|---:|---:|
| Empty | 40% | 0 |
| Dust | 30% | 0.2 |
| Small | 20% | 1 |
| Large | 7% | 10 |
| Rare | 3% | 100 |

This illustrative distribution has an expected raw reward of 3.96 MSV per block, which is above the 3.80265 MSV average budget. It therefore needs calibration or a different emission mechanism before it can be used.

## 5. Critical randomness issue

A miner may search different nonces and potentially select among valid block candidates. If reward tiers are derived from miner-controlled block data, this can create reward-grinding incentives. Random rewards are not automatically fair.

Research must evaluate randomness designs, candidate grinding, withholding, delayed reward assignment, and the tradeoffs of any external or multi-block randomness source. No design should be adopted without analysis and testing.

## 6. Mining algorithm research

The working name is **Eye Caching Hash (ECash)**, subject to name collision review. It is not yet a defined cryptographic algorithm.

Research goals:
- memory-hard work,
- sensitivity to memory latency and memory capacity,
- CPU accessibility,
- measurable comparison across CPU, GPU, and specialized hardware,
- cryptographic review and reproducible benchmarks.

No algorithm can be guaranteed ASIC-proof. The goal is to measure and limit advantages, not make an unsupported promise.

## 7. Prototype roadmap

1. Simulate reward distributions and emission variance.
2. Specify the randomness and anti-grinding model.
3. Prototype and benchmark candidate memory-hard work functions.
4. Implement a local node, block format, validation, and chain rules.
5. Implement a CPU miner and wallet.
6. Build a multi-node testnet.
7. Threat-model, test, and audit before any public mainnet.

## 8. Non-goals for the prototype

- No real-money launch.
- No exchange listing promises.
- No claim of security or ASIC resistance before independent testing.
- No irreversible mainnet launch until consensus rules are reviewed.

## 9. Initial decision

The project prioritizes fairness and verifiability over founder advantage. The founder is subject to the same mining rules as everyone else if and when a network launches.
