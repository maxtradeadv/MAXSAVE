"""User-selected annual emission candidate; research only, no consensus activation."""
from dataclasses import dataclass
from fractions import Fraction
from bisect import bisect_left
from capped_issuance import MAX_SUPPLY, ATOMS_PER_MSV

PROBABILITIES = (5, 46, 30, 16, 3)
RELATIVE_TIERS = (0, 1, 2, 3, 6)
INTERVAL_SECONDS = 60
YEARS = 99
RATIO = (49, 50)
BOUNDARIES = tuple(y * 3652425 * 86400 // (10000 * INTERVAL_SECONDS)
                   for y in range(YEARS + 1))
TARGET_BLOCKS = BOUNDARIES[-1]


@dataclass(frozen=True)
class AnnualEra:
    year: int
    start: int
    end: int
    budget: int
    tiers: tuple

    @property
    def blocks(self):
        return self.end - self.start

    def unlock(self, height):
        offset = height - self.start
        if not 1 <= offset <= self.blocks:
            raise ValueError("height outside annual era")
        return offset * self.budget // self.blocks - (offset - 1) * self.budget // self.blocks


def schedule():
    rates = tuple(49 ** i * 50 ** (YEARS - 1 - i) for i in range(YEARS))
    weights = tuple((BOUNDARIES[i + 1] - BOUNDARIES[i]) * rate
                    for i, rate in enumerate(rates))
    total = sum(weights)
    mean_weight = sum(p * t for p, t in zip(PROBABILITIES, RELATIVE_TIERS))
    cumulative = previous = 0
    rows = []
    for i, (rate, weight) in enumerate(zip(rates, weights)):
        cumulative += weight
        allocated = MAX_SUPPLY * cumulative // total
        tiers = tuple(MAX_SUPPLY * 100 * rate * t // (total * mean_weight)
                      for t in RELATIVE_TIERS)
        rows.append(AnnualEra(i + 1, BOUNDARIES[i], BOUNDARIES[i + 1],
                              allocated - previous, tiers))
        previous = allocated
    return tuple(rows)


def expected_atoms(era):
    return Fraction(sum(p * t for p, t in zip(PROBABILITIES, era.tiers)), 100)


def tier_for_bucket(bucket):
    if type(bucket) is not int or not 0 <= bucket < 100:
        raise ValueError("bucket must be an integer in [0, 100)")
    return bisect_left((4, 50, 80, 96, 99), bucket)


def replay(tiers, eras=None):
    """Illustrative cumulative unlocked-budget cap; carry forward, no final sweep.

    First source block settles nothing; later sources pay the preceding
    commitment at its own annual rate. Inputs are already selected tiers,
    not an approved randomness mechanism. Clipping may alter actual payouts.
    """
    eras = schedule() if eras is None else tuple(eras)
    ends = tuple(e.end for e in eras)
    available = issued = 0
    for source, tier in enumerate(tiers, 1):
        if type(tier) is not int or not 0 <= tier < 5:
            raise ValueError("invalid tier")
        height = source - 1
        if height == 0 or height > ends[-1]:
            yield 0
            continue
        era = eras[bisect_left(ends, height)]
        available += era.unlock(height)
        paid = min(era.tiers[tier], available, MAX_SUPPLY - issued)
        available -= paid
        issued += paid
        yield paid


def main():
    rows = schedule()
    for era in rows:
        if era.year in (1, 2, 25, 50, 75, 99):
            print(era.year, *(f"{t / ATOMS_PER_MSV:.8f}" for t in era.tiers),
                  f"mean={float(expected_atoms(era) / ATOMS_PER_MSV):.8f}")
    expected = sum(expected_atoms(e) * e.blocks for e in rows)
    print("Target commitments:", TARGET_BLOCKS)
    print("Budget atoms:", sum(e.budget for e in rows))
    print("Expected MSV before clipping:", float(expected / ATOMS_PER_MSV))


if __name__ == "__main__":
    main()
