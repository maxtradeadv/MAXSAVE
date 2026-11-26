# MAXSAVE combined master tracker — 2026-11-26

Status: **Wallet READY FOR MOBILE INTEGRATION; mobile baseline green; production HOLD.**
This is a documentation-only snapshot, not authorization to merge or deploy.

## Verified baselines
- Wallet: fix/online-readiness b21294bbdb7c212b299ce696f8c568c7fd75c1c5; CI 45855397599 5/5 PASS; recovery runs 45855073200 and 45855110455 10/10 PASS.
- Mobile: research/mobile-miner f1aa9894b969b4d343efbab48a72d6cb2cb38b24; CI 45849462568 5/5 PASS.
- Mobile feasibility 8484600816191148189db8cff5102d63ae7497ec: run 45848533188 4/4 PASS including historical mobile preview deployment; general CI 45848533275 failed Python 3.13 Ubuntu, subsequent head general CI passed.
- Last observed successful mobile deployment: run 45848533188, version c56fd28d-a62d-44c7-b2a3-181d1482994e. No new deployment in this task.
- Common ancestor 8640c0de37b69ba725cf370ca1ffb80bd85fa850; wallet 51 and mobile 70 commits ahead of base at snapshot. Shared changed file tests/test_local.py; review semantic compatibility of mobile wallet_ui/block_store changes with online wallet and payments.
- Mobile workflow currently auto-deploys on qualifying pushes to research/mobile-miner. Do not trigger it during integration. Use a separate non-deploying integration branch/workflow only after authorization.

## Wallet checklist
| Gate | Status |
|---|---|
| Overdraw, exact full balance, fragmented consolidation, durable basket, idempotency | PASS CI |
| Transfer during mining and remote miner delivery | PASS CI / local simulation |
| Reorg recovery and conflicting reservation | PASS CI |
| Incoming history excluding change | PASS CI |
| Bounded public mempool and basic spam protection | PASS CI; DoS risk remains |
| Workerd SQLite persistence and signed HTTP transfer | PASS CI; synthetic funding, no actual PoW confirmation |
| Latest wallet baseline | 5/5 PASS |
| Physical cross-device payment and actual block confirmation | PENDING |

## Mobile checklist
| Gate | Status |
|---|---|
| SoftFloat, WASM O3/LTO, native hash parity | PASS feasibility CI |
| Browser header/emission/ledger/transaction reference vectors | PASS feasibility CI |
| IndexedDB, warm restart, fast startup overlap, binary transport and instrumentation | IMPLEMENTED; latest head general CI PASS |
| Updated real-device performance and thermal benchmark | PENDING |
| Adaptive dual-worker, memory gate and fallback | NOT VERIFIED / absent at inspected head |
| Parallel replay with identical validated state | NOT VERIFIED / absent at inspected head |
| Public mempool mobile proxy and selection | PENDING; proxy only allows status and blocks |
| Acknowledged mobile-mined block and independent chain confirmation | PENDING |
| Android/iPhone/Desktop interoperability | PENDING |

Historical phone baseline from OPTIMIZATION.md: iPhone 12 active 2.65 H/s, peak 2.86 H/s, height 320 verified, zero retries, no acknowledged mined block in that session. Do not label as post-optimization benchmark.

## Remaining release gates (ordered)
1. Freeze baseline and coordinate owners; finish or explicitly defer experimental dual-worker and parallel replay. Benchmark single vs dual, memory/thermal gate, fallback, cancellation, no weakening proof checks.
2. Prepare isolated non-deploying integration environment and inspect shared/semantic conflicts; preserve wallet recovery, storage, UI and all tests. No merge in this task.
3. Implement mobile mempool forwarding and bounded retrieval; independently validate signed packages against verified UTXOs, canonical payload, atomic selection and stale/reorg handling. No private keys sent to relay.
4. Test local end-to-end signed payment with actual RandomX proof/block acceptance, independent replay and matching balances; distinguish relay acknowledgement from active-chain confirmation.
5. Physical desktop/iPhone/Android tests: transfer with sender miner off, full balance, incoming history, restart, reorg, retries, foreground stop and cache eviction, device memory/thermal behavior.
6. Combined CI: Python 3.8/3.13 Linux, macOS Intel, Windows, PWA/Workerd, native/WASM hash parity, browser ledger and transaction parity, packaging and all historical regressions. Verify consensus files/constants/genesis/reward/difficulty unchanged.
7. Final security/reliability review: relay admission abuse and capacity exhaustion, block cache limit and recovery, reservation conflicts, signed retry, session/password/offline cache, deployment guard, rollback and monitoring. No claims of full DoS protection.
8. Explicit approval for merge and staged deployment; smoke tests and rollback plan. Production HOLD until gates verified.

Sources: GitHub Actions run IDs above, branch source and trackers ONLINE-WALLET-MIGRATION.md, research/mobile-miner/README.md and OPTIMIZATION.md. Mobile README is older than code/CI; prefer verified logs and source. No consensus changes, no merge, no deployment, no mobile branch modifications in this documentation task.

## Public preview deployment — DEPLOYED AND VERIFIED

- Wallet/Coin preview baseline fd5c325b1de506ad6ca37c2468b6fe3c8d6587ea: deployment run 45856262194 SUCCESS; general CI run 45856262127 5/5 PASS.
- Cloudflare Coin Worker version: ffd04683-a72d-4d14-82e9-ec4d426c7916, published 2026-11-26 16:11:23 UTC. Live checks passed at 16:11:25 UTC in job 140035326420.
- Live checks: existing genesis and emission version preserved, database available, block cache count did not decrease, Coin public mempool GET responds with matching genesis and advisory packages, Mobile status and block proxy respond with same network identity.
- Mobile PWA remains on previously verified deployment c56fd28d-a62d-44c7-b2a3-181d1482994e (8484600); f1aa989 changes desktop wallet recovery only. No new mobile deployment needed for unchanged frontend.
- **DEPLOYED AND VERIFIED — public preview infrastructure only.** Live mobile mempool forwarding, actual signed transaction inclusion in RandomX block, physical cross-device tests and mobile optimization remain pending. Wallet Python runs locally and must be updated separately. No merge, consensus edits, or mainnet launch.
- Deployment workflow path-triggered on its own file; this documentation update does not trigger deployment. Previous HOLD applies to production/mainnet release, not the explicitly authorized public preview.
