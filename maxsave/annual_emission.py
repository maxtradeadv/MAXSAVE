"""Integer annual emission rules for a versioned Discovery upgrade.
Activation is an explicit consensus parameter, not local wall time.
"""
from bisect import bisect_left
from functools import lru_cache
from dataclasses import dataclass

CAP=99_000_000*100_000_000
YEARS=99
INTERVAL_SECONDS=60
PROBABILITIES=(5,46,30,16,3)
NAMES=("Empty","Dust","Small","Large","Unique Nugget")
RELATIVE_TIERS=(0,1,2,3,6)
BOUNDARIES=tuple(y*3652425*86400//(10000*INTERVAL_SECONDS) for y in range(YEARS+1))
COMMITMENTS=BOUNDARIES[-1]

@dataclass(frozen=True)
class Era:
    start:int
    end:int
    budget:int
    before:int
    tiers:tuple

@lru_cache(maxsize=16)
def schedule(remaining):
    if type(remaining) is not int or not 0<=remaining<=CAP:
        raise ValueError("invalid remaining supply")
    rates=tuple(49**i*50**(YEARS-1-i) for i in range(YEARS))
    weights=tuple((BOUNDARIES[i+1]-BOUNDARIES[i])*rate for i,rate in enumerate(rates))
    total=sum(weights)
    mean=sum(p*t for p,t in zip(PROBABILITIES,RELATIVE_TIERS))
    rows=[]
    cumulative=prior=0
    for i,(rate,weight) in enumerate(zip(rates,weights)):
        cumulative+=weight
        allocated=remaining*cumulative//total
        tiers=tuple(remaining*100*rate*t//(total*mean) for t in RELATIVE_TIERS)
        rows.append(Era(BOUNDARIES[i],BOUNDARIES[i+1],allocated-prior,prior,tiers))
        prior=allocated
    return tuple(rows)

def reward(remaining,offset,bucket,issued_since):
    """Return label, nominal, paid; carry unused budget, no final sweep."""
    if not 0<=bucket<100 or not 0<=issued_since<=remaining:
        raise ValueError("invalid emission state")
    if not 1<=offset<=COMMITMENTS:
        return "Empty",0,0
    era=schedule(remaining)[bisect_left(BOUNDARIES[1:],offset)]
    index=bisect_left((4,50,80,96,99),bucket)
    nominal=era.tiers[index]
    unlocked=era.before+(offset-era.start)*era.budget//(era.end-era.start)
    return NAMES[index],nominal,min(nominal,max(0,unlocked-issued_since),remaining-issued_since)


# Calendar-relative issuance clock, in consensus seconds since genesis.
# Use an exact integer schedule; a Gregorian mean year is 31,556,952 seconds.
YEAR_SECONDS=31556952
HORIZON_SECONDS=YEARS*YEAR_SECONDS

def calendar_budget(remaining,elapsed):
    """Cumulative unlocked budget; never advances due to block height."""
    if type(elapsed) is not int or elapsed<0:
        raise ValueError("invalid elapsed time")
    rows=schedule(remaining)
    if elapsed>=HORIZON_SECONDS:
        return remaining
    year,passed=divmod(elapsed,YEAR_SECONDS)
    era=rows[year]
    return era.before+era.budget*passed//YEAR_SECONDS

def calendar_reward(remaining,elapsed,bucket,issued_since,*,height=None):
    """Annual nominal tiers with continuous time-based issuance ceiling.
    Unspent unlocked budget carries forward; no automatic final sweep.
    """
    if type(elapsed) is not int or elapsed<0 or not 0<=bucket<100 or not 0<=issued_since<=remaining:
        raise ValueError("invalid calendar emission state")
    if elapsed>=HORIZON_SECONDS:
        return "Empty",0,0
    era=schedule(remaining)[elapsed//YEAR_SECONDS]
    index=bisect_left((4,50,80,96,99),bucket)
    nominal=era.tiers[index]
    unlocked=calendar_budget(remaining,elapsed)
    adjusted=nominal
    if height is not None:
        if type(height) is not int or height<0:raise ValueError("invalid height")
        # Budget remaining through year end, divided by a conservative number
        # of remaining slots. Never inflate a nominal tier to catch up.
        end=(elapsed//YEAR_SECONDS+1)*YEAR_SECONDS
        slots=max(1,end//INTERVAL_SECONDS-height,(end-elapsed+INTERVAL_SECONDS-1)//INTERVAL_SECONDS)
        budget=max(0,era.before+era.budget-issued_since)
        mean=sum(p*t for p,t in zip(PROBABILITIES,era.tiers))
        if mean:
            adjusted=min(nominal,nominal*budget*100//(slots*mean))
    return NAMES[index],nominal,min(adjusted,max(0,unlocked-issued_since),remaining-issued_since)

def annual_progress(remaining,elapsed,issued,height):
    """Read-only pacing statistics; do not trust them as a PoW target."""
    if not 0<=elapsed<HORIZON_SECONDS or not 0<=issued<=remaining or height<0:
        raise ValueError("invalid pacing state")
    year,passed=divmod(elapsed,YEAR_SECONDS)
    era=schedule(remaining)[year]
    end=(year+1)*YEAR_SECONDS
    remaining_atoms=max(0,era.before+era.budget-issued)
    remaining_blocks=max(0,end//INTERVAL_SECONDS-height)
    return {"year":year+1,"annual_budget_atoms":era.budget,
            "cumulative_budget_atoms":era.before+era.budget,
            "unlocked_atoms":calendar_budget(remaining,elapsed),
            "remaining_to_year_end_atoms":remaining_atoms,
            "target_blocks_to_year_end":remaining_blocks,
            "average_atoms_per_remaining_target_block":remaining_atoms//remaining_blocks if remaining_blocks else None,
            "seconds_to_year_end":end-elapsed}
