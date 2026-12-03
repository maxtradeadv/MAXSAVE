"""Synthetic hash-rate cycles, chain work, and scheduled subsidy."""
from dataclasses import dataclass
from random import Random
from statistics import median

from capped_issuance import ATOMS_PER_MSV
from four_year_emission import schedule
from recovery_clock import block_work
from single_miner_recovery import BLOCK_SECONDS
from staged_difficulty_recovery import FIXED, STAGED


NORMAL_TARGET = (1 << 240) - 1
NORMAL_WORK = block_work(NORMAL_TARGET)
HOUR = 3600
CYCLES = ((6 * HOUR, 1), (12 * HOUR, 0.0001), (6 * HOUR, 1)) * 3
POLICIES = (("Constant target", ((0, 1),), 1000),
            ("Fixed, harden 10x", FIXED, 10),
            ("Staged, harden 10x", STAGED, 10),
            ("Staged, harden 2x", STAGED, 2))


@dataclass(frozen=True)
class Result:
    blocks: int
    work: int
    low_power_blocks: int
    longest_gap: float


def simulate(phases, stages, harden, seed):
    rng = Random(seed)
    now = last_block = 0.0
    next_stage = 1
    carried_ease = 1
    scheduled_ease = 1
    remaining = rng.expovariate(1)
    blocks = work = low_power_blocks = 0
    longest_gap = 0.0
    phase_end = 0.0

    for duration, share in phases:
        phase_end += duration
        while now < phase_end:
            deadline = (last_block + stages[next_stage][0]
                        if next_stage < len(stages) else float("inf"))
            end = min(phase_end, deadline)
            ease = max(scheduled_ease, carried_ease)
            target = (NORMAL_TARGET + 1) * ease - 1
            rate = share * ease / BLOCK_SECONDS
            hazard = (end - now) * rate
            if rate and remaining <= hazard:
                now += remaining / rate
                blocks += 1
                work += block_work(target)
                low_power_blocks += share < 1
                longest_gap = max(longest_gap, now - last_block)
                last_block = now
                carried_ease = max(1, ease // harden)
                scheduled_ease, next_stage = 1, 1
                remaining = rng.expovariate(1)
            else:
                remaining -= hazard
                now = end
                if end == deadline:
                    scheduled_ease = stages[next_stage][1]
                    next_stage += 1
    return Result(blocks, work, low_power_blocks, max(longest_gap, now - last_block))


def scheduled_issuance(height, eras):
    return sum(max(0, min(height, era.end_height) - era.start_height)
               * era.budget_atoms // era.blocks for era in eras)


def main():
    eras = schedule(3, 4)
    blackout = tuple((duration, 0 if share < 1 else share) for duration, share in CYCLES)
    for scenario, phases in (("One surviving miner", CYCLES), ("No surviving miner", blackout)):
        print(scenario)
        for name, stages, harden in POLICIES:
            runs = [simulate(phases, stages, harden, seed) for seed in range(200)]
            subsidy = median(scheduled_issuance(run.blocks, eras) for run in runs)
            print(f"{name:20} blocks={median(r.blocks for r in runs):.1f}, "
                  f"work={median(r.work for r in runs) / NORMAL_WORK:.1f}, "
                  f"low power blocks={median(r.low_power_blocks for r in runs):.1f}, "
                  f"longest gap={median(r.longest_gap for r in runs) / HOUR:.2f} h, "
                  f"scheduled MSV={subsidy / ATOMS_PER_MSV:.2f}")


if __name__ == "__main__":
    main()
