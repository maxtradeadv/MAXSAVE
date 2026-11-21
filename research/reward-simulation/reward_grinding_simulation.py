#!/usr/bin/env python3
"""MAXSAVE experiment 6: toy reward-grinding illustration.
Each candidate nonce independently receives a tier. A miner may select the best
candidate among K attempts. This intentionally demonstrates a flaw in assigning
reward tiers independently of the winning PoW hash. Not protocol evidence.
"""
import random

SEED = 20261120
SAMPLES = 500_000
TIER_PROB = [("Empty", 0.40, 0), ("Dust", 0.30, 1), ("Small", 0.20, 2),
             ("Large", 0.07, 3), ("Rare", 0.03, 4)]
ATTEMPTS = [1, 2, 10, 100]
rng = random.Random(SEED)

# Assign a tier by a random value; tier rank is used only to choose the best.
def tier_draw():
    x = rng.random()
    cumulative = 0.0
    for name, p, rank in TIER_PROB:
        cumulative += p
        if x < cumulative:
            return name, rank
    return "Rare", 4

print("MAXSAVE reward-grinding toy experiment — research only")
print(f"Samples: {SAMPLES:,} blocks per attempts scenario")
print("Illustration: miner chooses the best tier among candidate nonces")
print("This is a deliberately vulnerable lottery design, not proposed consensus.\n")
for k in ATTEMPTS:
    counts = {name: 0 for name, _, _ in TIER_PROB}
    for _ in range(SAMPLES):
        best_name, best_rank = tier_draw()
        for _ in range(k - 1):
            name, rank = tier_draw()
            if rank > best_rank:
                best_name, best_rank = name, rank
        counts[best_name] += 1
    print(f"Candidate nonce attempts per block: {k}")
    for name, _, _ in TIER_PROB:
        print(f"  {name}: {counts[name]/SAMPLES:.3%}")
    print()
print("Conclusion: if rewards are independently selectable by nonce, grinding can")
print("bias outcomes. Reward tiers must be coupled to a secure, non-grindable")
print("consensus mechanism and constrained by valid work/supply rules.")
