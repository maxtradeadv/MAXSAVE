"""Budget the proportional reward table and a literal 7 MSV prize without defining how winners are selected."""
from dataclasses import dataclass
from fractions import Fraction

from capped_issuance import ATOMS_PER_MSV, TARGET_BLOCKS
from four_year_emission import schedule


# Historical raw tiers 0, 0.2, 1, 10, 100, scaled to 7%.
TIERS = (("Empty", 0), ("Dust", 1_400_000), ("Small", 7_000_000),
         ("Large", 70_000_000), ("Unique Nugget", 7 * ATOMS_PER_MSV))
NUGGET_ATOMS = TIERS[-1][1]
OLD_WEIGHTS = (40, 30, 20, 7, 3)
OLD_PROBABILITY = Fraction(OLD_WEIGHTS[-1], sum(OLD_WEIGHTS))


def historical_mean_atoms():
    return Fraction(sum(atoms * weight for (_, atoms), weight in zip(TIERS, OLD_WEIGHTS)),
                    sum(OLD_WEIGHTS))


@dataclass(frozen=True)
class NuggetBudget:
    blocks: int
    awards: int
    other_atoms: int

    @property
    def max_award_rate(self):
        return min(Fraction(1), Fraction(self.awards, self.blocks))


def allocate(era, fraction=Fraction(1, 4)):
    """Reserve whole prizes from up to the given share of the era budget."""
    if not 0 <= fraction <= 1:
        raise ValueError("invalid budget share")
    awards = int(era.budget_atoms * fraction // NUGGET_ATOMS)
    return NuggetBudget(era.blocks, awards, era.budget_atoms - awards * NUGGET_ATOMS)


def main():
    old_cost_msv = OLD_PROBABILITY * TARGET_BLOCKS * NUGGET_ATOMS / ATOMS_PER_MSV
    for name, atoms in TIERS:
        print(f"{name}: {atoms / ATOMS_PER_MSV:g} MSV")
    print(f"Old 3% rate, expected nugget cost alone: {float(old_cost_msv):,.2f} MSV")
    print(f"Old tier weights, expected total: "
          f"{float(historical_mean_atoms() * TARGET_BLOCKS / ATOMS_PER_MSV):,.2f} MSV")
    for label, ratio in (("25% reduction", (3, 4)), ("50% reduction", (1, 2))):
        print(label)
        eras = schedule(*ratio)
        for era in (eras[0], eras[-1]):
            budget = allocate(era)
            print(f"  Through year {era.end_year}: {budget.awards:,} prizes funded; "
                  f"upper realized rate {float(budget.max_award_rate):.8%}")


if __name__ == "__main__":
    main()
