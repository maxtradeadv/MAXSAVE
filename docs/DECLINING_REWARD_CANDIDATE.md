# Declining reward candidate (research only)

Keep 99,000,000 MSV maximum supply, 26,034,485 commitments, 120-second
nominal target and the existing 40/30/20/7/3 probabilities. A fixed 7 MSV
nugget and a 40% empty rate cap expected subsidy at less than 4.2 MSV/block.
The previously studied 25% and 50% reductions cannot meet these constraints.

An illustrative 0.5% reduction in expected subsidy each four-year era
(199/200) keeps the nugget fixed and scales Dust, Small and Large together
in the ratio 650:690:699. This changes common tier amounts, not probabilities.
The 25 budgets sum to the exact cap, but floored nominal tiers only target
the budget in expectation. Lottery variance, expiry, clipping and final
settlement can change actual issuance. Exact exhaustion is not guaranteed.
No rule has been selected for era balance carry-over or final leftovers.
The candidate is not active consensus, and it is not Bitcoin-style halving.

Run from research/reward-simulation:
    python -B declining_reward_candidate.py
    python -B -m unittest test_declining_reward_candidate -v

Before activation, decide whether the fixed nugget, decline magnitude, or
block interval may change; review manipulation incentives and specify
versioned activation, branch replay and test balance treatment.
