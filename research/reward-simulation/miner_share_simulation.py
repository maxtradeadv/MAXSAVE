#!/usr/bin/env python3
"""MAXSAVE proportional work-share toy model; not security evidence."""
import random

TIERS = [("Empty", .40, 0.0), ("Dust", .30, .05050505),
         ("Small", .20, .25252525), ("Large", .07, 2.52525253),
         ("Rare", .03, 25.25252525)]

def tier(rng):
    x = rng.random()
    c = 0.
    for name, p, multiplier in TIERS:
        c += p
        if x < c:
            return name, multiplier
    return TIERS[-1][0], TIERS[-1][2]

def run(blocks=1_000_000, small_share=.01, seed=20261119):
    rng = random.Random(seed)
    small_blocks = 0
    small_reward = 0.
    large_blocks = 0
    large_reward = 0.
    tier_counts = {name: 0 for name, _, _ in TIERS}
    for _ in range(blocks):
        name, m = tier(rng)
        tier_counts[name] += 1
        if rng.random() < small_share:
            small_blocks += 1
            small_reward += m
        else:
            large_blocks += 1
            large_reward += m
    print("MAXSAVE miner-share toy model — not protocol evidence")
    print(f"Blocks simulated: {blocks:,}")
    print(f"Small miner work share: {small_share:.2%}")
    print(f"Small miner block share observed: {small_blocks/blocks:.4%}")
    print(f"Small miner multiplier total: {small_reward:.6f}")
    print(f"Large group block share observed: {large_blocks/blocks:.4%}")
    print(f"Large group multiplier total: {large_reward:.6f}")
    print("Tier frequencies:", tier_counts)
    print("This tests a simplified random winner model only; it does not test")
    print("ASIC resistance, reward grinding, pools, or consensus security.")

if __name__ == "__main__":
    run()
