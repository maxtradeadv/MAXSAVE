"""Compare expiry and bounded carry-over using identical tier streams."""
from dataclasses import dataclass
from random import Random
from statistics import median

from era_reward_budget import iter_settlements
from four_year_emission import Era, schedule
from randomness_architecture_comparison import tier_index
from reward_withholding_simulation import RARE


@dataclass(frozen=True)
class Metrics:
    clipped: int
    jackpots: int
    carried_atoms: int
    unissued_atoms: int


def measure(tiers, eras, carry_bps):
    paid = carried = jackpots = clipped = 0
    for tier, reward in zip(tiers[1:], iter_settlements(tiers, eras, carry_bps=carry_bps)):
        paid += reward.atoms
        carried += reward.carried_atoms
        if tier == RARE:
            jackpots += 1
            clipped += reward.atoms < reward.nominal_atoms
    return Metrics(clipped, jackpots, carried, sum(era.budget_atoms for era in eras) - paid)


def sample_eras(blocks=10_000):
    """Shorten each era while approximately retaining its per-block budget."""
    return tuple(Era(era.end_year, i * blocks, (i + 1) * blocks,
                     era.budget_atoms * blocks // era.blocks)
                 for i, era in enumerate(schedule(3, 4)[:4]))


def main():
    eras = sample_eras()
    limits = (0, 100, 500)
    results = {limit: [] for limit in limits}
    for seed in range(20):
        rng = Random(seed)
        tiers = tuple(tier_index(rng.random()) for _ in range(eras[-1].end_height + 1))
        for limit in limits:
            results[limit].append(measure(tiers, eras, limit))
    budget = sum(era.budget_atoms for era in eras)
    for limit, rows in results.items():
        print(f"Carry limit {limit / 100:.0f}%: "
              f"median clipped Rare {median(row.clipped / row.jackpots for row in rows):.2%}; "
              f"median unissued {median(row.unissued_atoms for row in rows) / budget:.2%}; "
              f"median cumulative carry {median(row.carried_atoms for row in rows) / budget:.2%}")


if __name__ == "__main__":
    main()
