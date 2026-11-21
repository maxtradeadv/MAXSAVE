#!/usr/bin/env python3
"""Experiment 9: one-block delayed reward accounting on competing branches."""
from dataclasses import dataclass
from typing import Optional

from reward_withholding_simulation import REWARD_TENTHS


@dataclass(frozen=True)
class Block:
    block_id: str
    parent_id: Optional[str]
    miner: str
    source_tier: int


@dataclass(frozen=True)
class Payout:
    source_id: str
    recipient: str
    amount_tenths: int


class RewardLedger:
    """Track the active branch. Tip selection is supplied by the caller."""

    def __init__(self):
        self._branch = ()
        self._known_blocks = {}
        self._payouts = {}

    @property
    def payouts(self):
        """Snapshot keyed by the commitment block ID, including zero payouts."""
        return self._payouts.copy()

    @property
    def balances(self):
        balances = {}
        for payout in self._payouts.values():
            if payout.amount_tenths:
                balances[payout.recipient] = (
                    balances.get(payout.recipient, 0) + payout.amount_tenths
                )
        return balances

    @property
    def pending(self):
        return self._branch[-1] if self._branch else None

    def activate(self, branch):
        """Validate a full path, undo the old suffix and apply the new suffix."""
        branch = tuple(branch)
        seen = set()
        parent = None
        for block in branch:
            if block.parent_id != parent or block.block_id in seen:
                raise ValueError("branch must link from root and have unique IDs")
            if self._known_blocks.get(block.block_id, block) != block:
                raise ValueError("block ID already binds different contents")
            tier = block.source_tier
            if type(tier) is not int or not 0 <= tier < len(REWARD_TENTHS):
                raise ValueError("invalid reward tier")
            parent = block.block_id
            seen.add(parent)

        shared = 0
        for old, new in zip(self._branch, branch):
            if old != new:
                break
            shared += 1

        # The source being removed paid its parent, even at the fork boundary.
        for height in range(len(self._branch) - 1, max(shared, 1) - 1, -1):
            del self._payouts[self._branch[height - 1].block_id]
        for height in range(max(shared, 1), len(branch)):
            commitment = branch[height - 1]
            source = branch[height]
            self._payouts[commitment.block_id] = Payout(
                source.block_id, commitment.miner, REWARD_TENTHS[source.source_tier],
            )
        self._branch = branch
        self._known_blocks.update((block.block_id, block) for block in branch)


def example_branches():
    root = Block("root", None, "Alice", 0)
    old = (root, Block("old-1", "root", "Bob", 4), Block("old-2", "old-1", "Dan", 3))
    new = (root, Block("new-1", "root", "Carol", 1), Block("new-2", "new-1", "Eve", 4))
    return old, new


def main():
    old, new = example_branches()
    ledger = RewardLedger()
    for label, branch in [("Before reorg", old), ("After reorg", new)]:
        ledger.activate(branch)
        print(f"{label}, pending commitment {ledger.pending.block_id}")
        for commitment, payout in ledger.payouts.items():
            print(f"  {commitment} via {payout.source_id}: "
                  f"{payout.recipient} {payout.amount_tenths / 10:g} raw units")
    replay = RewardLedger()
    replay.activate(new)
    print(f"Matches clean replay: {ledger.payouts == replay.payouts}")


if __name__ == "__main__":
    main()
