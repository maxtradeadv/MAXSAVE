#!/usr/bin/env python3
"""Experiment 10: integer issuance for branch-local reward settlements."""
from dataclasses import dataclass

from reward_reorg_simulation import RewardLedger, example_branches


ATOMS_PER_MSV = 100_000_000
MAX_SUPPLY = 99_000_000 * ATOMS_PER_MSV
TARGET_BLOCKS = 99 * 3652425 * 86400 // (10000 * 120)
# The illustrative lottery's expected raw reward is 3.96 = 198/50.
RAW_MEAN_NUMERATOR = 198
RAW_MEAN_DENOMINATOR = 50


@dataclass(frozen=True)
class Issuance:
    source_id: str
    recipient: str
    atoms: int


def calibrated_atoms(raw_tenths):
    """Floor the unrounded target-budget-scaled tier in one division."""
    if type(raw_tenths) is not int or raw_tenths < 0:
        raise ValueError("raw reward must be nonnegative integer tenths")
    return (MAX_SUPPLY * raw_tenths * RAW_MEAN_DENOMINATOR
            // (TARGET_BLOCKS * 10 * RAW_MEAN_NUMERATOR))


def settle(payouts, opening_issued=0):
    """Apply dated payouts in ascending source height on one branch."""
    if type(opening_issued) is not int or not 0 <= opening_issued <= MAX_SUPPLY:
        raise ValueError("opening issuance must be integer atoms within the cap")
    issued = opening_issued
    settlements = {}
    for commitment, payout in payouts.items():
        nominal = calibrated_atoms(payout.amount_tenths)
        amount = min(nominal, MAX_SUPPLY - issued)
        settlements[commitment] = Issuance(payout.source_id, payout.recipient, amount)
        issued += amount
    return issued, settlements


def main():
    ledger = RewardLedger()
    opening = MAX_SUPPLY - 10 * ATOMS_PER_MSV
    print(f"Cap: {MAX_SUPPLY:,} atoms; target: {TARGET_BLOCKS:,} blocks")
    for label, branch in zip(("Before reorg", "After reorg"), example_branches()):
        ledger.activate(branch)
        issued, settlements = settle(ledger.payouts, opening)
        print(f"{label}: remaining {MAX_SUPPLY - issued:,} atoms")
        for commitment, settlement in settlements.items():
            print(f"  {commitment} / {settlement.source_id}: "
                  f"{settlement.recipient} received {settlement.atoms:,} atoms")


if __name__ == "__main__":
    main()
