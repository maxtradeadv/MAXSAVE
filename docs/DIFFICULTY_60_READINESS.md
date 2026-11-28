# Readiness gate: 60-second difficulty and annual budget

Continues historical PRs #20–24 and #26–28, rather than replacing the
existing Discovery consensus. The selected 60-second, 2%-annual,
5/46/30/16/3 candidate is recorded in ANNUAL_EMISSION_CANDIDATE.md.
Its previous CI passed on all four Python environments and PWA CI.

New experiments:
- deterministic 60-block retarget, 60-second target, bounded 4x change,
  previous timestamps only, normal target distinct from emergency target;
- staged single-miner recovery candidate from historical PRs, work accounting
  and separation of local clock deferral from branch-derived target;
- randomized annual budget prefix invariants, delayed settlement and replay
  across replacement suffixes.

These are research rules, not approved mainnet parameters. Discovery headers
lack timestamps. The retarget experiment does not yet model timestamp
manipulation, full dynamic hash-rate recovery, or real-world latency.
The annual budget candidate may clip nominal jackpots and leave unused
subsidy. An exact supply exhaustion guarantee has not been established.
Reward source grinding, CPU PoW integration, header versioning, compatibility,
network activation, distributed mempool and global relay remain open.
No production merge, genesis change or wallet migration.

Run:
    cd research/reward-simulation
    python -B -m unittest test_difficulty_60_candidate test_annual_budget_stress -v
