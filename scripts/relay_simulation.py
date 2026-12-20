"""Offline, bounded synthetic inventory propagation. No sockets or real peer data."""
from array import array
import argparse
import json
import random


def simulate(nodes, seed=230, online=100, rounds=24, spread=60, attempts=8):
    if not (10 <= nodes <= 1000000 and 1 <= online <= 100 and 1 <= spread <= 86400 and 8 <= attempts <= 80):
        raise ValueError("invalid simulation size")
    rng = random.Random(seed)
    live = bytearray(rng.randrange(100) < online for _ in range(nodes))
    live[0] = 1
    count = sum(live)
    seen = bytearray(nodes)
    seen[0] = 1
    wave = array("I", [0])
    startup = [0]*spread
    for _ in range(count):
        startup[rng.randrange(spread)] += 1
    traffic = duplicates = 0
    history = [1]
    for _ in range(rounds):
        if not wave:
            break
        following = array("I")
        for source in wave:
            # Eight distinct random contacts per newly informed miner.
            contacts = set()
            delivered = 0
            while delivered < 8 and len(contacts) < min(attempts, nodes-1):
                target = rng.randrange(nodes)
                if target == source or target in contacts:
                    continue
                contacts.add(target)
                traffic += 1
                if not live[target]:
                    continue
                delivered += 1
                if seen[target]:
                    duplicates += 1
                    continue
                seen[target] = 1
                following.append(target)
        history.append(history[-1]+len(following))
        wave = following
    return dict(nodes=nodes, online=count, informed=history[-1], rounds=history,
                duplicate_announcements=duplicates, announcements=traffic,
                startup_peak_per_second=max(startup), seed=seed)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", type=int, default=100)
    p.add_argument("--spread", type=int, default=60)
    p.add_argument("--attempts", type=int, default=8)
    p.add_argument("--seed", type=int, default=230)
    args = p.parse_args()
    for n in (10000, 100000, 1000000):
        print(json.dumps(simulate(n, seed=args.seed, online=args.online, spread=args.spread, attempts=args.attempts)))
