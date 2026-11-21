"""Estimate the effects of hardening after a first recovery block."""
import math

from single_miner_recovery import eased_block_interval


def rebound(share, initial_ease, harden_factor):
    """Return the expected eased-block count and duration before normal target."""
    if not (0 < share <= 1 and math.isfinite(initial_ease) and initial_ease >= 1
            and math.isfinite(harden_factor) and harden_factor >= 2):
        raise ValueError("invalid rebound parameters")
    ease = initial_ease / harden_factor
    count = 0
    seconds = 0.0
    while ease > 1:
        seconds += eased_block_interval(share, ease)
        count += 1
        ease /= harden_factor
    return count, seconds


def main():
    print("Work share | Hardening/block | Eased blocks | Expected elapsed")
    for share in (0.0001, 0.01, 1):
        for factor in (1000, 10, 2):
            blocks, seconds = rebound(share, 1000, factor)
            print(f"{share:10.2%} | {factor:15,} | {blocks:12} | {seconds:12,.2f} s")


if __name__ == "__main__":
    main()
