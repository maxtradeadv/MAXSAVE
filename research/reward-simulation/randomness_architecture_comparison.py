#!/usr/bin/env python3
"""Experiment 7: compare reward-selection timing in three toy models."""
import random

from simulate import CLASSES


SEED = 20261121
TRIALS = 20_000
CANDIDATE_COUNTS = (1, 2, 10, 100)
ARCHITECTURES = ("Header", "Delayed (ideal)", "Fixed VRF-like (ideal)")

# Use the same cumulative boundaries for simulation and analytical results.
BOUNDARIES = tuple(round(sum(p for _, p, _ in CLASSES[:i]), 12)
                   for i in range(1, len(CLASSES)))


def tier_index(roll):
    for index, boundary in enumerate(BOUNDARIES):
        if roll < boundary:
            return index
    return len(BOUNDARIES)


def expected_probabilities(draws):
    """P(tier i) = P(max roll below upper bound) - P(below lower bound)."""
    cumulative = (0.0,) + BOUNDARIES + (1.0,)
    return tuple(upper ** draws - lower ** draws
                 for lower, upper in zip(cumulative, cumulative[1:]))


def compare(trials=TRIALS, seed=SEED, candidate_counts=CANDIDATE_COUNTS):
    """Return tier counts keyed by candidate budget and architecture."""
    rng = random.Random(seed)
    budgets = sorted(set(candidate_counts))
    if trials < 1 or not budgets or budgets[0] < 1:
        raise ValueError("trials and candidate budgets must be positive")

    results = {
        budget: {name: [0] * len(CLASSES) for name in ARCHITECTURES}
        for budget in budgets
    }
    for _ in range(trials):
        delayed = tier_index(rng.random())
        fixed = tier_index(rng.random())
        best_roll = 0.0
        previous_budget = 0
        for budget in budgets:
            # Give larger budgets the smaller budget's candidates plus extra draws.
            for _ in range(previous_budget, budget):
                best_roll = max(best_roll, rng.random())
            results[budget][ARCHITECTURES[0]][tier_index(best_roll)] += 1
            results[budget][ARCHITECTURES[1]][delayed] += 1
            results[budget][ARCHITECTURES[2]][fixed] += 1
            previous_budget = budget
    return results


def main():
    print("MAXSAVE Experiment 7 — toy randomness architecture comparison")
    print(f"Seed {SEED}, {TRIALS:,} trials; observed Rare vs analytical Rare")
    for budget, architectures in compare().items():
        print(f"Selectable header candidates: {budget}")
        for name, counts in architectures.items():
            draws = budget if name == ARCHITECTURES[0] else 1
            print(f"  {name:24s} {counts[-1] / TRIALS:7.2%} / "
                  f"{expected_probabilities(draws)[-1]:.2%}")


if __name__ == "__main__":
    main()
