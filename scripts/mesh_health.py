"""Local observations only. Never count identities as votes for a branch."""


def select_routes(policy, order, groups, limit, rng):
    """Keep one validated anchor and explore a distinct observed group.

    Sample groups before URLs so aliases within one network cannot buy more
    exploration slots. Missing group evidence is never counted as diversity.
    """
    ranked = policy.choose(order, groups, len(order))
    if not ranked or not limit:
        return []
    with policy.lock:
        good = {u for u in ranked if u in policy.good and policy.good[u][2] <= 2}
        stale = {u for u in ranked if u in policy.good and policy.good[u][2] > 2}
    buckets = {}
    for url in ranked:
        if groups.get(url) is not None and url not in stale:
            buckets.setdefault(groups[url], []).append(url)
    if good:
        first = next(u for u in ranked if u in good)
    elif buckets:
        first = rng.choice(rng.choice(list(buckets.values())))
    else:
        first = ranked[0]
    buckets.pop(groups.get(first), None)
    selected = [first]
    while buckets and len(selected) < limit:
        group = rng.choice(list(buckets))
        selected.append(rng.choice(buckets.pop(group)))
    # Preserve a single usable route under concentration. Do not fill a
    # second automatic slot with another alias of the same network.
    policy.concentrated = len({groups[u] for u in selected if groups.get(u) is not None}) < 2
    return selected


def condition(chain, verified, groups, stalled):
    if not verified:
        return "isolated"
    for tip in set(verified.values()):
        header = chain._header_entry(tip)
        if (header.height > chain._header_entry(chain.tip).height or
                chain.ancestor_header(chain.tip, header.height).block_id != tip):
            return "fork"
    if stalled or chain.tip not in verified.values():
        return "stalled"
    same = {groups.get(u) for u, tip in verified.items() if tip == chain.tip}
    return "diverse" if len(same - {None}) >= 2 else "limited"
