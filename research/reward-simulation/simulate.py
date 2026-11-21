#!/usr/bin/env python3
"""MAXSAVE reward distribution toy simulation. Not consensus code."""
import random
import statistics

CLASSES = [("Empty", .40, 0.), ("Dust", .30, .2),
           ("Small", .20, 1.), ("Large", .07, 10.), ("Rare", .03, 100.)]

def run(samples=100_000, seed=20261119):
    rng = random.Random(seed)
    rewards = []
    for _ in range(samples):
        r = rng.random()
        cumulative = 0.0
        reward = 0.0
        for name, probability, amount in CLASSES:
            cumulative += probability
            if r < cumulative:
                reward = amount
                break
        rewards.append(reward)
    print(f"Samples: {samples:,}")
    print(f"Seed: {seed}")
    print(f"Raw expected reward per sample (theoretical): {sum(p * a for _, p, a in CLASSES):.6f} MSV")
    print(f"Simulated mean: {statistics.mean(rewards):.6f} MSV")
    print(f"Total in sample: {sum(rewards):,.2f} MSV")
    print("Observed frequencies:")
    for name, probability, amount in CLASSES:
        count = sum(1 for x in rewards if x == amount)
        print(f"  {name:>6}: {count/samples:.3%} (target {probability:.3%}), reward={amount:g}")

if __name__ == "__main__":
    run()
