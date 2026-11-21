#!/usr/bin/env python3
"""MAXSAVE normalized lottery: expected multipliers, not consensus code."""
import random
import statistics

CLASSES = [("Empty", .40, 0.), ("Dust", .30, .2),
           ("Small", .20, 1.), ("Large", .07, 10.), ("Rare", .03, 100.)]
RAW_MEAN = sum(p * r for _, p, r in CLASSES)
MULTIPLIERS = [(name, p, r / RAW_MEAN) for name, p, r in CLASSES]

def sample_multiplier(rng):
    x = rng.random()
    cumulative = 0.
    for name, p, mult in MULTIPLIERS:
        cumulative += p
        if x < cumulative:
            return name, mult
    return MULTIPLIERS[-1][0], MULTIPLIERS[-1][2]

def run(samples=1_000_000, seed=20261119):
    rng = random.Random(seed)
    values = []
    counts = {name: 0 for name, _, _ in MULTIPLIERS}
    for _ in range(samples):
        name, m = sample_multiplier(rng)
        counts[name] += 1
        values.append(m)
    theoretical_mean = sum(p * mult for _, p, mult in MULTIPLIERS)
    target_budget = 3.80264862
    print("MAXSAVE normalized lottery — research only")
    print(f"Sample count: {samples:,}")
    print(f"Seed: {seed}")
    print(f"Raw distribution mean: {RAW_MEAN:.8f}")
    print(f"Theoretical normalized multiplier mean: {theoretical_mean:.8f}")
    print(f"Simulated multiplier mean: {statistics.mean(values):.8f}")
    print(f"Budget reference: {target_budget:.8f} MSV/block")
    print(f"Simulated mean reward at reference budget: {statistics.mean(values)*target_budget:.8f} MSV/block")
    print("Observed tier frequencies:")
    for name, p, mult in MULTIPLIERS:
        print(f"  {name:>6}: {counts[name]/samples:.3%} (target {p:.3%}), multiplier={mult:.8f}")
    print("Reminder: expected emission calibration is not a hard-cap mechanism.")
    print("Nonce/reward grinding and consensus security are not tested here.")

if __name__ == "__main__":
    run()
