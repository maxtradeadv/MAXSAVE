#!/usr/bin/env python3
"""MAXSAVE experiment 5: jackpot variance for small miners.
Poisson approximation to Rare jackpot counts; toy research model only.
"""
import math
import random

SEED = 20261119
TRIALS = 5000
BLOCKS_PER_TRIAL = 100_000
RARE_PROBABILITY = 0.03
SHARES = [0.001, 0.01, 0.10]
rng = random.Random(SEED)

# Knuth Poisson sampler, used here for the small expected jackpot counts.
def poisson(lam):
    limit = math.exp(-lam)
    count = 0
    product = 1.0
    while product > limit:
        count += 1
        product *= rng.random()
    return count - 1

print("MAXSAVE jackpot variance simulation — research only")
print(f"Trials per scenario: {TRIALS:,}")
print(f"Blocks per trial: {BLOCKS_PER_TRIAL:,}")
print(f"Rare-tier chance per miner-won block: {RARE_PROBABILITY:.1%}")
print("Rare counts use a Poisson approximation to the binomial model.")
print()

for share in SHARES:
    expected_jackpots = BLOCKS_PER_TRIAL * share * RARE_PROBABILITY
    jackpot_counts = [poisson(expected_jackpots) for _ in range(TRIALS)]
    zero_rate = sum(x == 0 for x in jackpot_counts) / TRIALS
    sorted_counts = sorted(jackpot_counts)
    p50 = sorted_counts[int(0.50 * TRIALS)]
    p90 = sorted_counts[int(0.90 * TRIALS)]
    p99 = sorted_counts[int(0.99 * TRIALS)]
    print(f"Miner work share: {share:.1%}")
    print(f"  Expected Rare jackpots/trial: {expected_jackpots:.3f}")
    print(f"  Simulated average Rare jackpots/trial: {sum(jackpot_counts)/TRIALS:.3f}")
    print(f"  Trials with zero Rare jackpots: {zero_rate:.2%} (theory approx {math.exp(-expected_jackpots):.2%})")
    print(f"  Rare jackpot count percentiles (50/90/99): {p50}/{p90}/{p99}")
    print()
print("Interpretation: this estimates jackpot frequency and variance only.")
print("It does not establish fairness, ASIC resistance, secure randomness, or consensus security.")
