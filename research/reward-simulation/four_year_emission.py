"""Research comparison of four-year integer emission schedules."""
from dataclasses import dataclass

from capped_issuance import ATOMS_PER_MSV, MAX_SUPPLY, TARGET_BLOCKS


ERA_END_YEARS = (*range(4, 99, 4), 99)


@dataclass(frozen=True)
class Era:
    end_year: int
    start_height: int
    end_height: int
    budget_atoms: int

    @property
    def blocks(self):
        return self.end_height - self.start_height

    def scheduled_atoms(self, height):
        """Use consecutive cumulative floors to distribute atoms exactly."""
        offset = height - self.start_height
        if not 1 <= offset <= self.blocks:
            raise ValueError("height outside era")
        return (offset * self.budget_atoms // self.blocks
                - (offset - 1) * self.budget_atoms // self.blocks)


def schedule(numerator=1, denominator=2):
    """Weight each era's per-block budget by successive reduction ratios."""
    if (type(numerator) is not int or type(denominator) is not int
            or not 0 < numerator <= denominator):
        raise ValueError("reduction ratio must be positive and at most one")
    boundaries = (0,) + tuple(year * 3652425 * 86400 // (10000 * 120)
                              for year in ERA_END_YEARS)
    last = len(ERA_END_YEARS) - 1
    weights = [(end - start) * numerator ** i * denominator ** (last - i)
               for i, (start, end) in enumerate(zip(boundaries, boundaries[1:]))]
    total = sum(weights)
    cumulative = allocated = 0
    eras = []
    for i, weight in enumerate(weights):
        cumulative += weight
        next_allocated = MAX_SUPPLY * cumulative // total
        eras.append(Era(ERA_END_YEARS[i], boundaries[i], boundaries[i + 1],
                        next_allocated - allocated))
        allocated = next_allocated
    return tuple(eras)


def main():
    print(f"{TARGET_BLOCKS:,} target blocks over 99 years")
    for label, ratio in (("50% reduction", (1, 2)), ("25% reduction", (3, 4))):
        eras = schedule(*ratio)
        print(label)
        for era in (eras[0], eras[-1]):
            budget = era.budget_atoms / ATOMS_PER_MSV
            print(f"  Year {era.end_year:2}: {era.blocks:,} blocks, "
                  f"{budget:,.8f} MSV total, {budget / era.blocks:.10f} MSV/block")


if __name__ == "__main__":
    main()
