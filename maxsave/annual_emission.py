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
