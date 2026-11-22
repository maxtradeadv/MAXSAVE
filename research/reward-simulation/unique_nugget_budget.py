"""Budget a literal 100 MSV prize without defining how winners are selected."""
from dataclasses import dataclass
from fractions import Fraction

from capped_issuance import ATOMS_PER_MSV, TARGET_BLOCKS
from four_year_emission import schedule


NUGGET_ATOMS = 100 * ATOMS_PER_MSV
OLD_PROBABILITY = Fraction(3, 100)


@dataclass(frozen=True)
class NuggetBudget:
    blocks: int
    awards: int
    other_atoms: int

    @property
    def max_award_rate(self):
        return Fraction(self.awards, self.blocks)


def allocate(era, fraction=Fraction(1, 4)):
    """Reserve whole prizes from up to the given share of the era budget."""
    if not 0 <= fraction <= 1:
        raise ValueError("invalid budget share")
    awards = int(era.budget_atoms * fraction // NUGGET_ATOMS)
    return NuggetBudget(era.blocks, awards, era.budget_atoms - awards * NUGGET_ATOMS)


def main():
    old_cost_msv = OLD_PROBABILITY * TARGET_BLOCKS * NUGGET_ATOMS / ATOMS_PER_MSV
    print(f"Old 3% rate, expected nugget cost alone: {int(old_cost_msv):,} MSV")
    for label, ratio in (("25% reduction", (3, 4)), ("50% reduction", (1, 2))):
        print(label)
        eras = schedule(*ratio)
        for era in (eras[0], eras[-1]):
            budget = allocate(era)
            print(f"  Through year {era.end_year}: {budget.awards:,} full prizes; "
                  f"upper realized rate {float(budget.max_award_rate):.8%}")


if __name__ == "__main__":
    main()
