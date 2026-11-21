"""Compare bounded hypothetical recovery schedules without consensus clocks."""
import math

from single_miner_recovery import BLOCK_SECONDS, recovery_quantile


FIXED = ((0, 1), (1800, 1000))
STAGED = ((0, 1), (1800, 10), (3600, 100), (7200, 1000))


def quantile(share, probability, stages):
    if not 0 < share <= 1 or not 0 < probability < 1:
        raise ValueError("invalid share or probability")
    if not stages or stages[0] != (0, 1):
        raise ValueError("schedule must begin at the normal target")
    for (start, ease), (following, next_ease) in zip(stages, stages[1:]):
        if not (math.isfinite(following) and math.isfinite(next_ease)
                and start < following and ease <= next_ease):
            raise ValueError("stages must increase in time and never harden")
    remaining = -math.log1p(-probability)
    for (start, ease), (following, _) in zip(stages, stages[1:]):
        rate = share * ease / BLOCK_SECONDS
        capacity = (following - start) * rate
        if remaining <= capacity:
            return start + remaining / rate, ease
        remaining -= capacity
    start, ease = stages[-1]
    return start + remaining * BLOCK_SECONDS / (share * ease), ease


def main():
    print("Surviving share | Old P95 h | Fixed P95 h | Staged P95 h | Staged ease at P95")
    for share in (0.01, 0.001, 0.0001, 0.00001):
        old = recovery_quantile(share, 0.95, 0, 1)
        fixed, _ = quantile(share, 0.95, FIXED)
        staged, ease = quantile(share, 0.95, STAGED)
        print(f"{share:15.3%} | {old / 3600:9.2f} | {fixed / 3600:11.2f} | "
              f"{staged / 3600:12.2f} | {ease:18,}")


if __name__ == "__main__":
    main()
