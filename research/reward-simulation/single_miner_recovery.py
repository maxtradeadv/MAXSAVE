"""Research model for first-block recovery after a decrease in hash rate."""
import math


BLOCK_SECONDS = 120


def recovery_quantile(share, probability, delay, ease):
    """Quantile of waiting time with a rate change after a fixed delay."""
    if not (0 < share <= 1 and 0 < probability < 1
            and math.isfinite(delay) and delay >= 0
            and math.isfinite(ease) and ease >= 1):
        raise ValueError("invalid hash share, probability, delay or ease")
    old_rate = share / BLOCK_SECONDS
    hazard = -math.log1p(-probability)
    before = delay * old_rate
    if hazard <= before:
        return hazard / old_rate
    return delay + (hazard - before) / (old_rate * ease)


def blocks_to_match(old_blocks, ease):
    """Idealized work equivalent when each recovery block has 1/ease work."""
    return old_blocks * ease


def eased_block_interval(share, ease):
    return BLOCK_SECONDS / (share * ease)


def main():
    print("Surviving work share | Baseline P95 hours | Recovery P95 hours")
    for share in (0.01, 0.001, 0.0001, 0.00001):
        baseline = recovery_quantile(share, 0.95, 0, 1)
        recovery = recovery_quantile(share, 0.95, 1800, 1000)
        print(f"{share:20.3%} | {baseline / 3600:18.2f} | {recovery / 3600:18.2f}")
    for share in (0.0001, 0.01, 1):
        interval = eased_block_interval(share, 1000)
        print(f"Work share {share:.2%}: expected eased interval {interval:g} seconds.")
    print(f"At 1000x ease, {blocks_to_match(1, 1000):,} recovery blocks match one old block.")


if __name__ == "__main__":
    main()
