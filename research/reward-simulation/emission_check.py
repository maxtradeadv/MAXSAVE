#!/usr/bin/env python3
"""MAXSAVE emission sanity check: toy model, not production consensus code."""
import random
import statistics

CLASSES = [("Empty", .40, 0.), ("Dust", .30, .2),
           ("Small", .20, 1.), ("Large", .07, 10.), ("Rare", .03, 100.)]
CAP = 99_000_000
YEARS = 99
BLOCK_SECONDS = 120
SECONDS_PER_YEAR = 365.2425 * 24 * 60 * 60
TARGET_BLOCKS = YEARS * SECONDS_PER_YEAR / BLOCK_SECONDS
TARGET_MEAN = CAP / TARGET_BLOCKS
RAW_MEAN = sum(p * r for _, p, r in CLASSES)
SCALE = TARGET_MEAN / RAW_MEAN

def sample(rng):
    x = rng.random()
    cumulative = 0
    for name, p, reward in CLASSES:
        cumulative += p
        if x < cumulative:
            return reward
    return CLASSES[-1][2]

def run(samples=1_000_000, seed=20261119):
    rng = random.Random(seed)
    raw = [sample(rng) for _ in range(samples)]
    adjusted = [x * SCALE for x in raw]
    print("MAXSAVE toy emission check — not production consensus")
    print(f"99-year target blocks (approx): {TARGET_BLOCKS:,.0f}")
    print(f"Average emission budget per block: {TARGET_MEAN:.8f} MSV")
    print(f"Illustrative distribution mean: {RAW_MEAN:.8f} MSV")
    print(f"Scale factor for mean calibration: {SCALE:.8f}")
    print(f"Sample count: {samples:,}")
    print(f"Raw simulated mean: {statistics.mean(raw):.8f} MSV")
    print(f"Adjusted simulated mean: {statistics.mean(adjusted):.8f} MSV")
    print(f"Adjusted sample total: {sum(adjusted):,.2f} MSV")
    print("Important: scaling the expected mean does NOT enforce the hard cap.")
    print("Consensus still needs an explicit remaining-supply rule and a carefully")
    print("designed emission schedule; random jackpots may alter the calendar duration.")

if __name__ == "__main__":
    run()
