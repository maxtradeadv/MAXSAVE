# Consensus readiness — historical PR audit

Baseline 643f924bc65068c34bd3ab5211667233d1d13322. Discovery remains a test profile. No live consensus activation.
The historical PRs #20, #21, #23, #26, #28, #61, #72, #73, #87 and #96
were checked by Git comparison: baseline is ahead with zero behind for each.
Open PR status alone is not a reason to merge an old branch.

## Decision gates
- #20: integer 25-era budget, exact cap; production lottery allocation undecided.
- #21–24: recovery experiments; timestamp encoding, target validation and retarget
  rules must be specified and tested before activation.
- #26–28: delayed settlement and carry-over candidates; no policy selected.
- #69–72: fixed 7 MSV maximum conflicts with 25% and 50% geometric
  reduction under current probabilities and 120-second interval.
- #73: retain current Discovery genesis and historical validation.
- #80–96: preserve signed transfer queue, reservations and restart recovery.
- #1–7: reward manipulation and CPU PoW require independent review.

## First repair
Add exact arithmetic feasibility checks in research only, plus CI for the
existing reward research suite. Do not modify ledger, headers, network identity,
wallet, or mining interval. No automatic activation or test balance migration.

A future consensus change needs an explicit version/activation rule that
preserves historical validation and rejects incompatible peers. No new
genesis is selected here. Discovery test rewards are not official MSV.
