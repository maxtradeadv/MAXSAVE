"""60-second branch-derived difficulty experiment; not active consensus.

Target units and work follow the existing consensus draft. Timestamps are
hypothetical inputs; the current Discovery header does not commit to time.
"""
MAX_TARGET = (1 << 256) - 1
BLOCK_SECONDS = 60
WINDOW = 60
FUTURE_TOLERANCE = 60
RECOVERY = ((1800, 10), (3600, 100), (7200, 1000))


def work(target):
    if type(target) is not int or not 1 <= target <= MAX_TARGET:
        raise ValueError("invalid target")
    return (1 << 256) // (target + 1)


def next_normal_target(history, normal_target, pow_limit=MAX_TARGET):
    """Retarget at fixed 60-block boundaries from validated timestamps.

    history contains the previous interval's 61 timestamps at a boundary.
    Do not include the new candidate time. Clamp change to 4x each way.
    Caller must enforce height boundaries and track normal target separately
    from emergency targets.
    """
    work(normal_target)
    work(pow_limit)
    if normal_target > pow_limit or len(history) != WINDOW + 1:
        raise ValueError("invalid retarget context")
    if any(type(t) is not int or t < 0 for t in history):
        raise ValueError("invalid timestamp")
    if any(b <= a for a, b in zip(history, history[1:])):
        raise ValueError("non-increasing timestamps")
    expected = WINDOW * BLOCK_SECONDS
    elapsed = min(4 * expected, max(expected // 4, history[-1] - history[0]))
    return min(pow_limit, max(1, (normal_target + 1) * elapsed // expected - 1))


def recovery_target(parent_time, candidate_time, normal_target, pow_limit=MAX_TARGET):
    """Optional staged recovery candidate from PRs #21–24; not approved.

    Timestamp manipulation can bias this rule; local future-time checks
    alone do not establish security. Normal retarget and recovery must be
    tested jointly before deployment.
    """
    work(normal_target)
    work(pow_limit)
    if normal_target > pow_limit:
        raise ValueError("normal target exceeds limit")
    if (type(parent_time) is not int or type(candidate_time) is not int
            or parent_time < 0 or candidate_time <= parent_time):
        raise ValueError("timestamp must increase")
    gap = candidate_time - parent_time
    ease = max([1] + [factor for wait, factor in RECOVERY if wait <= gap])
    return min(pow_limit, (normal_target + 1) * ease - 1)


def eligible_now(candidate_time, local_time):
    """Reception deferral, not branch consensus or permanent invalidity."""
    if type(candidate_time) is not int or type(local_time) is not int:
        raise ValueError("integer timestamps required")
    return candidate_time <= local_time + FUTURE_TOLERANCE


ADAPTIVE_WINDOW=10
MAX_GAP=180

def adaptive_target(history,old_target,pow_limit=MAX_TARGET,desired=60):
    """Ten validated intervals, clipped gaps, asymmetric work adjustment."""
    work(old_target)
    work(pow_limit)
    if old_target>pow_limit or len(history)!=ADAPTIVE_WINDOW+1 or not 60<=desired<=240:
        raise ValueError("invalid adaptive context")
    if any(type(t) is not int or t<0 for t in history) or any(b<=a for a,b in zip(history,history[1:])):
        raise ValueError("invalid adaptive timestamps")
    gaps=sorted(min(MAX_GAP,b-a) for a,b in zip(history,history[1:]))
    # Winsorize extremes to reduce isolated restart and timestamp outliers.
    elapsed=sum([gaps[1]]+gaps[1:-1]+[gaps[-2]])
    old=old_target+1
    proposed=old*elapsed//(ADAPTIVE_WINDOW*desired)
    # Exact integer bounds: difficulty can double or fall by at most 10%.
    return min(pow_limit,max(1,max((old+1)//2,min(old*10//9,proposed))-1))
