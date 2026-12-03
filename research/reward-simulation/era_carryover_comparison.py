"""Compare expiry and bounded carry-over using identical tier streams."""
import argparse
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
    boundary_atoms: int


def measure(tiers, eras, carry_bps, *, boundary_window=1000):
    paid = carried = jackpots = clipped = boundary_paid = 0
    start = eras[1].start_height if len(eras) > 1 else eras[-1].end_height
    stop = min(start + boundary_window, eras[1].end_height) if len(eras) > 1 else start
    for tier, reward in zip(tiers[1:], iter_settlements(tiers, eras, carry_bps=carry_bps)):
        paid += reward.atoms
        if start < reward.commitment_height <= stop:
            boundary_paid += reward.atoms
        carried += reward.carried_atoms
        if tier == RARE:
            jackpots += 1
            clipped += reward.atoms < reward.nominal_atoms
    return Metrics(clipped, jackpots, carried, sum(era.budget_atoms for era in eras) - paid,
                   boundary_paid)


def sample_eras(blocks=10_000):
    """Shorten each era while approximately retaining its per-block budget."""
    return tuple(Era(era.end_year, i * blocks, (i + 1) * blocks,
                     era.budget_atoms * blocks // era.blocks)
                 for i, era in enumerate(schedule(3, 4)[:4]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-eras", action="store_true",
                        help="simulate the first two eras at their scheduled lengths")
    parser.add_argument("--seeds", type=int, default=20)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    eras = schedule(3, 4)[:2] if args.full_eras else sample_eras()
    limits = (0, 100, 500)
    results = {limit: [] for limit in limits}
    for seed in range(args.seeds):
        rng = Random(seed)
        tiers = bytes(tier_index(rng.random()) for _ in range(eras[-1].end_height + 1))
        for limit in limits:
            results[limit].append(measure(tiers, eras, limit))
    budget = sum(era.budget_atoms for era in eras)
    boundary_budget = 1000 * eras[1].budget_atoms // eras[1].blocks
    print(f"{len(eras)} eras, {eras[-1].end_height:,} commitments per seed, {args.seeds} seeds")
    for limit, rows in results.items():
        print(f"Carry limit {limit / 100:.0f}%: "
              f"median clipped Rare {median(row.clipped / row.jackpots for row in rows):.2%}; "
              f"median unissued {median(row.unissued_atoms for row in rows) / budget:.2%}; "
              f"median cumulative carry {median(row.carried_atoms for row in rows) / budget:.2%}; "
              f"median first 1,000 payouts in era 2 "f"{median(row.boundary_atoms for row in rows) / boundary_budget:.2%} of newly unlocked budget")


if __name__ == "__main__":
    main()
