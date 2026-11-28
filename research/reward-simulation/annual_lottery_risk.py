"""Annual lottery sensitivity: delayed source withholding remains possible.

Research only; uses independent synthetic valid discoveries, no PoW or forks.
"""
from fractions import Fraction
from annual_emission_candidate import PROBABILITIES, schedule

def best_of(draws):
    if type(draws) is not int or draws < 1:
        raise ValueError("positive integer candidate count required")
    cumulative = 0
    lower = Fraction(0)
    result = []
    for p in PROBABILITIES:
        cumulative += p
        upper = Fraction(cumulative, 100)
        result.append(upper ** draws - lower ** draws)
        lower = upper
    return tuple(result)

def expected_best(draws, year=1):
    if type(year) is not int or not 1 <= year <= 99:
        raise ValueError("invalid year")
    return sum(p * t for p, t in zip(best_of(draws), schedule()[year-1].tiers))

def delayed_rare_only(share):
    """One-tip model: attacker discards non-rare sources paying itself.

    Stationary probabilities for owner of preceding published block.
    Returns publication rate, rare share among attacker payouts, and
    attacker payout per raw discovery relative to honest publication.
    No costs for network, forks, or collusion are modeled.
    """
    q = Fraction(share)
    if not 0 < q < 1:
        raise ValueError("share outside (0,1)")
    p = Fraction(PROBABILITIES[-1],100)
    # Transitions per discovery: H->A q, A->H 1-q; rejected A stays A.
    owner = q
    publication = 1 - owner*q*(1-p)
    rare_share = p / (1-q+q*p)
    tiers = schedule()[0].tiers
    mean = sum(Fraction(w,100)*t for w,t in zip(PROBABILITIES,tiers))
    relative = ((1-q)*mean + q*p*tiers[-1]) / mean
    return publication, rare_share, relative

def main():
    for k in (1,2,10,100):
        print(k, "rare chance", float(best_of(k)[-1]),
              "expected reward MSV", float(expected_best(k)/100_000_000))
    for q in (Fraction(1,10),Fraction(3,10),Fraction(1,2)):
        print("share",float(q),"publication, rare fraction, reward ratio",
              *(float(x) for x in delayed_rare_only(q)))

if __name__ == "__main__":
    main()
