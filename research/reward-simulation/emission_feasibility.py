"""Exact research feasibility checks; not active consensus."""
from fractions import Fraction
from four_year_emission import schedule
from capped_issuance import ATOMS_PER_MSV, MAX_SUPPLY, TARGET_BLOCKS

PROBABILITIES = (40, 30, 20, 7, 3)
TIERS = (0, 574449559, 690000000, 699000000, 700000000)


def expected_reward(tiers=TIERS):
    return Fraction(sum(p * v for p, v in zip(PROBABILITIES, tiers)), 100)


def era_feasible(numerator, denominator, max_reward=TIERS[-1]):
    """Necessary capacity bound, including fixed empty probability."""
    limit = Fraction((100 - PROBABILITIES[0]) * max_reward, 100)
    eras = schedule(numerator, denominator)
    return all(Fraction(e.budget_atoms, e.blocks) <= limit for e in eras)


def main():
    print("Research only; no consensus activation")
    print("Lifetime expected MSV:", float(expected_reward() * TARGET_BLOCKS / ATOMS_PER_MSV))
    for n, d in ((1, 2), (3, 4), (1, 1)):
        first = schedule(n, d)[0]
        print(n, d, "first era MSV/block:", float(Fraction(first.budget_atoms, first.blocks * ATOMS_PER_MSV)),
              "capacity bound passes:", era_feasible(n, d))


if __name__ == "__main__":
    main()
