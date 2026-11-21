#!/usr/bin/env python3
"""Experiment 8: publication and reward accounting in a one-tip race."""
from dataclasses import dataclass
import random

from randomness_architecture_comparison import tier_index
from simulate import CLASSES


SEED = 20261121
DISCOVERIES = 200_000
SHARES = (0.10, 0.30, 0.50)
REWARD_TENTHS = tuple(round(reward * 10) for _, _, reward in CLASSES)
RARE = len(CLASSES) - 1


@dataclass
class Result:
    discoveries: int = 0
    attacker_discoveries: int = 0
    publications: int = 0
    payouts: int = 0
    rare_payouts: int = 0
    attacker_rare_payouts: int = 0
    attacker_reward_tenths: int = 0

    def metrics(self):
        """Return publication rate, reward/work proxy, and Rare payout shares."""
        return (
            self.publications / max(1, self.discoveries),
            self.attacker_reward_tenths / (10 * max(1, self.attacker_discoveries)),
            self.rare_payouts / max(1, self.payouts),
            self.attacker_rare_payouts / max(1, self.rare_payouts),
        )


def evaluate(discoveries, delayed=False, withhold=False):
    """Consume (attacker found candidate, candidate tier index) pairs."""
    result = Result()
    pending_owner = None
    for attacker, tier in discoveries:
        result.discoveries += 1
        result.attacker_discoveries += attacker
        recipient = pending_owner if delayed else attacker
        if withhold and attacker and recipient and tier != RARE:
            continue
        result.publications += 1
        if recipient is not None:
            result.payouts += 1
            if tier == RARE:
                result.rare_payouts += 1
                result.attacker_rare_payouts += bool(recipient)
            if recipient:
                result.attacker_reward_tenths += REWARD_TENTHS[tier]
        pending_owner = attacker
    return result


def simulate(share, delayed=False, withhold=False, trials=DISCOVERIES, seed=SEED):
    if not 0 < share < 1 or trials < 1:
        raise ValueError("share must be between zero and one, and trials positive")
    rng = random.Random(seed)
    discoveries = ((rng.random() < share, tier_index(rng.random()))
                   for _ in range(trials))
    return evaluate(discoveries, delayed=delayed, withhold=withhold)


def main():
    print(f"MAXSAVE Experiment 8 — {DISCOVERIES:,} discoveries, seed {SEED}")
    print("Work   Model     Policy       Published  Reward/work  Rare/payout  Attacker/Rare")
    for share in SHARES:
        for delayed, name in [(False, "Header"), (True, "Delayed")]:
            for withhold, policy in [(False, "Publish"), (True, "Rare-only")]:
                result = simulate(share, delayed=delayed, withhold=withhold)
                publication, reward, rare, attacker_rare = result.metrics()
                print(f"{share:4.0%}   {name:8}  {policy:10}  "
                      f"{publication:8.2%}  {reward:11.4f}  {rare:11.2%}  "
                      f"{attacker_rare:13.2%}")


if __name__ == "__main__":
    main()
