"""Branch-local budget accounting for delayed illustrative reward tiers."""
from bisect import bisect_left
from dataclasses import dataclass
from typing import Tuple

from capped_issuance import RAW_MEAN_DENOMINATOR, RAW_MEAN_NUMERATOR
from four_year_emission import Era
from reward_withholding_simulation import REWARD_TENTHS


@dataclass(frozen=True)
class Settlement:
    source_height: int
    commitment_height: int
    era_end_year: int
    atoms: int
    unlocked_unspent: int
    nominal_atoms: int
    carried_atoms: int


def settle_branch(source_tiers, eras: Tuple[Era, ...], *, carry_bps=0):
    return tuple(iter_settlements(source_tiers, eras, carry_bps=carry_bps))


def iter_settlements(source_tiers, eras: Tuple[Era, ...], *, carry_bps=0):
    """Replay supplied source tiers, treating genesis as having no commitment."""
    if type(carry_bps) is not int or not 0 <= carry_bps <= 10_000:
        raise ValueError("carry limit must be integer basis points")
    boundaries = tuple(era.end_height for era in eras)
    available = 0
    previous_index = None
    for source_height, tier in enumerate(source_tiers, 1):
        if type(tier) is not int or not 0 <= tier < len(REWARD_TENTHS):
            raise ValueError("invalid source tier")
        commitment_height = source_height - 1
        if commitment_height == 0:
            continue
        index = bisect_left(boundaries, commitment_height)
        if index == len(eras):
            continue
        era = eras[index]
        carried = 0
        if index != previous_index:
            carried = min(available, era.budget_atoms * carry_bps // 10_000)
            available = carried
        available += era.scheduled_atoms(commitment_height)
        nominal = (era.budget_atoms * REWARD_TENTHS[tier] * RAW_MEAN_DENOMINATOR
                   // (era.blocks * 10 * RAW_MEAN_NUMERATOR))
        paid = min(nominal, available)
        available -= paid
        yield Settlement(source_height, commitment_height, era.end_year,
                         paid, available, nominal, carried)
        previous_index = index
