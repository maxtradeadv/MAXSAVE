"""Candidate declining common rewards with a fixed 7 MSV nugget; research only."""
from fractions import Fraction
from capped_issuance import ATOMS_PER_MSV, MAX_SUPPLY
from emission_feasibility import PROBABILITIES, expected_reward
from four_year_emission import schedule

# Illustrative parameters, not a selected consensus policy.
RATIO = (199, 200)
NUGGET = 7 * ATOMS_PER_MSV
SHAPE = (650, 690, 699)


def candidate(numerator=RATIO[0], denominator=RATIO[1]):
    """Scale common tiers together, preserving their order and the fixed nugget."""
    result = []
    fixed = Fraction(PROBABILITIES[-1] * NUGGET, 100)
    shape_mean = sum(p * v for p, v in zip(PROBABILITIES[1:4], SHAPE))
    for era in schedule(numerator, denominator):
        mean = Fraction(era.budget_atoms, era.blocks)
        scale = (mean - fixed) * 100 / shape_mean
        if scale <= 0:
            raise ValueError("budget cannot fund fixed nugget")
        common = tuple(int(scale * weight) for weight in SHAPE)
        tiers = (0, *common, NUGGET)
        if not all(a < b for a, b in zip(tiers, tiers[1:])):
            raise ValueError("budget exceeds ordered tier capacity")
        result.append((era, tiers))
    return tuple(result)


def expected_total(rows):
    return sum(expected_reward(tiers) * era.blocks for era, tiers in rows)


def main():
    rows = candidate()
    print("Research only; 0.5% reduction in expected reward per four-year era")
    for era, tiers in rows:
        print(era.end_year, *(f"{v / ATOMS_PER_MSV:.8f}" for v in tiers),
              f"mean={float(expected_reward(tiers) / ATOMS_PER_MSV):.8f}")
    print("Expected MSV before hard cap:", float(expected_total(rows) / ATOMS_PER_MSV))
    print("Expected rounding shortfall MSV:", float((MAX_SUPPLY - expected_total(rows)) / ATOMS_PER_MSV))


if __name__ == "__main__":
    main()
