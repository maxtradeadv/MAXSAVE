"""Local recovery-time model: branch work and reception time are separate."""
from staged_difficulty_recovery import STAGED


FUTURE_TOLERANCE = 60
MAX_TARGET = (1 << 256) - 1


def recovery_target(parent_time, candidate_time, normal_target):
    """Select a modeled target from branch timestamps alone."""
    if not 1 <= normal_target <= MAX_TARGET:
        raise ValueError("invalid normal target")
    gap = candidate_time - parent_time
    if gap <= 0:
        raise ValueError("timestamp must follow parent")
    ease = max(ease for wait, ease in STAGED if wait <= gap)
    return min(MAX_TARGET, (normal_target + 1) * ease - 1)


def eligible_now(candidate_time, local_time):
    """Future headers can be reconsidered as the receiver's clock advances."""
    return candidate_time <= local_time + FUTURE_TOLERANCE


def block_work(target):
    return (1 << 256) // (target + 1)
