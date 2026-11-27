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

## Mobile integration progress — 2026-11-26 (supersedes earlier pending labels where noted)

- Adaptive dual-worker and memory/fallback policy: experimental commit a696e78a116ce641a0fc35d5f2ad8d2ef1e5610b; general CI 45850330708 and mobile CI 45850330653 PASS. Native parity 8/8; Chromium four-hash single/dual 1515.2/763.3 ms, WebKit 1646/833 ms. These are short CI measurements, not physical iPhone measurements. Missing RAM hints deliberately disable dual mode. Actual worker OOM/thermal tests remain pending.
- Bounded parallel replay frame preparation (four frames) PASS CI; RandomX proof and ledger acceptance still sequential. Full parallel proof replay and dedicated state-equivalence benchmark remain pending.
- Mobile mempool commit 2e84fcca36bb43de68d0dd3c83a9b29bfab077e6 on research/mobile-dual-experiment: GET-only proxy to existing Coin Worker, bounded package retrieval and SHA-256 ID verification, atomic package selection via existing ledger validation, candidate payload inclusion, signed Python reference regression vectors. General CI 45856977886 5/5 PASS; mobile CI 45856977903 not yet final at this snapshot.
- Follow-up 08dc1c28686342273fe6bbb6a0695f642add091e: native RandomX mined reward funding, Ed25519 signed payment and independent Python journal replay, browser WASM replay and package selection, block ID and receiver balance parity; bounded laboratory target, no live transaction submission. Added mempool fetch timeout. COMMITTED, not yet verified.
- Coin deployment remains unchanged. Mobile production still last verified 8484600; do not promote experimental changes before CI and source review. Actual public-chain mobile-mined payment plus independent Wallet Online confirmation and physical iPhone/Android tests remain PENDING.
- No changes to genesis, reward, difficulty, existing consensus validation rules, or Wallet Online implementation; no merge or deployment in this update. Mainnet HOLD remains.

## Parallel replay and browser regression follow-up — 2026-11-26

- Mobile mempool 2e84fcc: general run 45856977886 and mobile feasibility 45856977903 SUCCESS; skip reimplementation.
- Signed payment 08dc1c2: native exact parity PASS 8/8; browser CI 45857353689 failed payment selection mismatch. Browser Ed25519 capability is a suspected cause, not yet confirmed.
- c0d163a: upgraded pinned Playwright to 1.55.0, added direct ledger diagnostic, bounded mempool polling to three seconds total and cached selected payload per parent for ten seconds. Verification pending (45858098000, 45858098029).
- c8875f1417b921400c94c7108cabd31b11927af5: implemented opt-in bounded two-worker RandomX replay, exact key/header binding with serial validation and fallback, cache and incremental sync integration, worker postMessage cleanup. Added real WASM serial/parallel ledger state parity, timing and injected worker failure regression tests. COMMITTED, CI not yet verified. No consensus rule or constant modifications.
- Mobile preview deployment remains gated on successful CI and security review; live Coin Worker unchanged. Actual public-chain payment and physical device tests remain pending.

## Mobile integration and preview promotion — 2026-11-27

- c0d163abcb888bc352dc0b4b0ab51893edd64709: general CI 45858098029 and Mobile feasibility 45858098000 SUCCESS; signed payment regression resolved. Chromium and WebKit both report paymentConfirmed:true, paymentHeight:4. Exact native/WASM parity 8/8.
- c8875f1417b921400c94c7108cabd31b11927af5: general CI 45858620751 5/5 PASS and mobile CI 45858620660 3/3 PASS, experimental deployment skipped. Job 140043458102 confirms both browsers paymentConfirmed:true, replayParity:true, accepted 4/4 offline test blocks, receiver balance and block ID parity with independent native Python journal. Actual public-chain payment and Wallet Online basket confirmation remain pending.
- Warm four-block serial/parallel replay: Chromium 1418.3/716.2 ms (1.98x); WebKit 1649/833 ms (1.98x). Four-hash single/dual: Chromium 1427.3/725.6 ms (2.80/5.51 H/s); WebKit 1656/832 ms (2.42/4.81 H/s). CI microbenchmarks only, not device benchmarks.
- Release source review: 6 commits ahead, 0 behind mobile baseline f1aa989; 11 changed paths. Existing consensus, genesis, difficulty and reward rules untouched; ledger addition invokes existing validator. GET-only mempool proxy, bounded fetch/selection, exact header/key proof binding and serial acceptance, worker failure fallback, explicit opt-in/memory gate; internal payment fixtures removed from deployed assets. Residual risks: real-device thermal/OOM behavior, epoch-boundary/fork coverage beyond short fixture, untrusted relay availability and admission abuse, older browser Ed25519 support. No claim of exhaustive security audit.
- Authorized fast-forward of research/mobile-miner from f1aa9894b969b4d343efbab48a72d6cb2cb38b24 to c8875f1417b921400c94c7108cabd31b11927af5 succeeded using expected-head CAS, force:false. Existing mobile workflow triggers staged preview deployment. Deployment and live verification PENDING at snapshot; no Coin redeployment, no Wallet branch merge, no mainnet launch.

## Combined Mobile Preview — DEPLOYED AND VERIFIED — 2026-11-27

- Production mobile branch research/mobile-miner c8875f1417b921400c94c7108cabd31b11927af5: general CI 45903809504 5/5 PASS; mobile workflow 45903809358 4/4 PASS, including publish and live verification. Cloudflare Mobile Worker version 7e5121a0-4f98-4eb4-91e4-55f48d21bf96 deployed 2026-11-26 22:22:46 UTC (2026-11-27 05:22:46 WIB), job 140197383784.
- Deployment smoke checks passed: mobile status and coin genesis identity match, database_ok=true, emission_version=4; blocks endpoint returns blocks array; mempool GET returns matching genesis, validated_ledger=false and at most eight advisory packages per page. No Coin Worker redeployment or consensus changes.
- Production CI job 140195658069: native/WASM exact hash parity 8/8; Chromium and WebKit both paymentConfirmed:true, paymentHeight:4, replayParity:true, accepted 4 offline blocks. Independent Python journal and WASM ledger agree in isolated signed payment fixture. This is not public-chain payment confirmation.
- Production four-block replay serial/parallel: Chromium 1875/943.5 ms (1.99x); WebKit 1922/969 ms (1.98x). Four-hash single/dual: Chromium 1892.3/944.1 ms (2.11/4.24 H/s), WebKit 1906/968 ms (2.10/4.13 H/s). CI warm microbenchmarks, not physical device results.
- **Software integration, CI, public preview deployment and deployment-time live API verification complete.** Remaining gates: physical iPhone/Android and desktop interoperability; real signed public-chain transfer mined by mobile, independently confirmed by Wallet Online with recipient balance and basket receipt; long-duration stability and memory/thermal tests; residual security coverage (epoch/fork edge cases, admission abuse, older browser Ed25519). Dual worker remains opt-in with RAM/CPU gate and single-worker fallback; missing deviceMemory hint disables dual mode. Mainnet production HOLD.

## Scalable State & Instant Resume — phase 1 research

- Audit: mobile IndexedDB stores raw frames only; cold startup replays all proofs. Mobile and Python chain entry limits 10,000; Coin Worker block cache capacity 1,024 entries (HTTP 507 on new block when full). Desktop SQLite journal also replays all proofs; both implementations copy UTXO maps per block. Epoch ancestor lookup linear. These are storage/availability/scaling constraints, not consensus limits.
- Research branch research/scalable-state cb9917caba4033bda4409edfaf60f17845684935 adds local authenticated verified checkpoints with non-extractable browser HMAC key, IndexedDB v1-to-v2 migration preserving raw frames, version/network-bound delta serialization, restore of branch state and cursor, periodic durable checkpoint writes, incremental proof replay and fallback on missing/corrupt/incompatible state. Regression uses actual offline RandomX payment fixture, IndexedDB reopen, altered data and foreign key rejection, independent incremental payment parity. COMMITTED; CI pending. No deployment or consensus changes.
- Security boundary: locally generated HMAC authenticates data under same-origin application/browser trust, not a consensus state commitment. It does not protect against malicious same-origin code, browser compromise, whole-database rollback or relay withholding. No remote snapshot imports. First install/storage eviction requires genesis replay or a separately specified bootstrap trust/proof model. Never treat relay balance as authoritative.
- Remaining scale work: disk-backed header/branch indexes and UTXO deltas/undo journal, bounded resident working set, indexed epoch ancestry, atomic checkpoint+cursor generation and multi-tab/rollback tests, deep reorg recovery and archive retrieval; desktop parity and migration; Coin archive/multi-node durable storage to replace 1024-entry bottleneck with bounded admission, fork retention and verifiable raw history. Do not merely lift bounds or prune ancestors without a recovery path. Phase 1 retains existing 10000-entry/16 MiB checkpoint bounds and rebuilds historical UTXO maps on restore; not yet millions-of-block capable. Benchmark normal restart on iPhone after CI. Existing public preview remains live and unchanged.

## Secure Instant Resume hardening — release HOLD

- Phase 1 cb9917c general CI 45906058990 PASS; mobile CI 45906058978 not confirmed final at initial inspection.
- Research commit 96a9c212214a3cea4ce7206ff8d5cb8c150af113 adds checkpoint schema v2, authenticated cursor binding, recomputation of header ID/expected target and structural issuance/UTXO/work checks, atomic IndexedDB record+cursor floor, consistent bundle read and stale lower-cursor writer rejection. Added tampering tests for work, reward issuance, UTXO, header, network and cursor with invalid MAC and selected structurally invalid re-signed data, competing database handles and incremental real-RandomX payment parity. COMMITTED, CI pending.
- Threat model, proof research and audit gates documented in research/mobile-miner/SECURE-RESUME.md. No external independent security audit or certification completed. HMAC is only a local trust-boundary control, not a proof of consensus state. Full database rollback, malicious same-origin code, equal-cursor conflicting writers, explicit crash/abort fault injection, fork/epoch reorg regression, archive availability and disk-backed scaling remain open. No remote snapshot trust or developer master key. Deployment HOLD until security gates PASS; live preview unchanged. Consensus/genesis/reward/difficulty unchanged.

## Five consolidated release gates — 2026-11-27

- Phase 1 cb9917c general and mobile CI 45906058990/45906058978 PASS. Hardening 96a9c21 general CI 45906483766 PASS; mobile 45906483725 initially running.
- Research commit 460b1d5469c780b31f1ce53c03f1c232faea4547 adds equal-cursor conflict rejection, idempotent checkpoint writes and explicit IndexedDB transaction-abort regression. Existing tests retained. Pending CI; no deployment.
- Report only five primary gates: Security (tampering/rollback within stated threat model, crash atomicity, independent review); Instant Resume (mobile and desktop restart, reorg); Scalability (bounded disk-backed state and representative storage-growth and incremental-resume workload, archive); Transaction E2E (actual public-chain mobile payment and independent wallet basket confirmation); Stability (physical iPhone/Android/desktop). All must be evidenced before release; existing offline payment and deployed preview regression successes retained but do not close these gates.
- Remaining blockers: complete-database rollback and hostile same-origin trust boundary, fork/epoch regression, independent review, disk-backed chain/UTXO, 1024 relay and 10000 client caps, desktop resume, network archive availability, physical tests. No claim of unlimited scale or full security. Consensus/genesis/reward/difficulty/fairness/supply unchanged. Release HOLD.

## Network archive research — 2026-11-27

- Secure hardening 96a9c21 general/mobile CI 45906483766/45906483725 SUCCESS. Atomic abort/equal-cursor 460b1d5 general CI 45906700095 PASS; mobile 45906700015 pending at inspection.
- Created isolated research/network-archive at 239c68dd8551b503692ef2b7679f76b3a0108e16 from wallet branch 6327567. Online relay replaces 1024-row admission ceiling with bounded 128 MiB encoded-payload quota and secondary 1,000,000-row ceiling, persistent transactional accounting, idempotent writes, global 64/minute new-block admission, indexed GET /api/v2/block?id= retrieval. Legacy Discovery cap unchanged. Advisory unvalidated history only; no consensus authority. Integration test added for indexed retrieval, idempotence and byte accounting. CI pending; not deployed.
- This is interim bounded archive research, not scalability without a fixed block-count target. Global admission can still be exhausted by adversaries; actual proof-aware admission, multi-node archive availability, storage sharding/retention, migration stress test and recovery clients remain open. Mobile proxy currently does not forward the new lookup endpoint. Desktop journal still replays all proofs and 10,000-entry limits remain. No release gate closed solely on this work. Five consolidated gates and deployment HOLD remain in force; consensus unchanged.

## Desktop disk-backed state prototype

- Network archive 239c68d CI 45907177951 SUCCESS; secure resume 460b1d5 general/mobile CI 45906700095/45906700015 SUCCESS. Retain release HOLD.
- New isolated research/desktop-disk-state commit 14bdd3d57fc0ff4d43b596e6683f10c7cfd95de2 adds SQLite-backed branch entry and UTXO delta mapping with bounded LRU of materialized states. Test compares existing ConsensusChain with disk mapping across 24 linear and 20 competing branch blocks, cache eviction, complete entry equality and active path parity. Uses synthetic proof backend solely for storage test. No consensus file edits, no production integration, no bypass of proof validation on restart.
- Remaining: replace long ancestor walks with indexed metadata; avoid reconstructing state for metadata-only lookup; integrate scratch index safely with journal transaction rollback; disk temp configuration, bounded historical reconstruction, persistent authenticated desktop resume, mobile equivalent, scale benchmark, archive availability and security/physical gates. This prototype does not remove 10000-entry limits or prove scalability without a fixed block-count target. No deployment.

## Indexed desktop journal research — 2026-11-27

- Desktop disk state 14bdd3d general CI 45907416392 SUCCESS. Archive 239c68d and mobile secure resume 460b1d5 remain green.
- Research/desktop-disk-state commit 489598fa3dc483cb8d0d01cd0b372f9a2583d2ce implements branch-bound binary-lifting SQLite ancestor index (logarithmic ancestor jumps), opt-in disk_index journal mode with file-backed SQLite temporary tables and existing validator, journal reopen and ancestor parity tests, injected raw-journal insertion failure and rollback regression. Existing journal remains default; no production integration, no consensus rule changes. CI pending.
- Remaining blockers: metadata-only lookups and bounded state reconstruction, desktop authenticated persistent resume (currently replays raw proof journal), mobile disk-backed state, entry caps, archive distribution, fork/epoch and representative scale tests, security review and real-device/public payment gates. Preserve all five release gates; deployment HOLD. Wallet PWA copy-only changes preserved.

## Wallet PC startup scope clarification

- Secure Instant Resume and scalable storage explicitly cover standalone Wallet Online PC (wallet-only startup, balance display, transfers, not just native miner), desktop mining and mobile. First installation still requires independently verified history or a separately validated cryptographic bootstrap; reopening a locally verified wallet should incrementally sync from authenticated local state, not replay genesis. Wallet UI must label stale balances and prevent spending based on unverified state. Preserve basket reservations, transfer during mining, full-balance transfer and overdraw rejection; coordinate wallet/miner writers and reorg reconciliation. Include wallet-only cold/warm restart and transfer parity in existing Instant Resume and Transaction E2E release gates, not additional top-level gates. No consensus changes. Implementation and verification pending.

## PC wallet signing hardening

- Isolated research/wallet-secure-resume commit 24c631f20bffb3a175f7a55a6d94afc276b62c51: fail closed for stale verified state (20-second monotonic freshness policy), bind unlocked signing key to displayed address, coordinate wallet key operations across processes, lock synchronization invalidation against signing, strict network identity and bounded contiguous relay page checks. Preserve full-balance transfer, basket reservation, existing independent validation and encrypted wallet keys. Added stale/wrong-key rejection and full-balance regression. CI pending; no deployment.
- Remaining: authenticated persistent desktop checkpoint, shared miner/wallet verified storage, independent audit, freshness usability under slow sync, relay withholding and whole-local-database rollback limitations, physical E2E. Audit existing native binary provenance on reopen (existing local executable is not re-hashed), wallet public metadata trust for receive addresses, key/password handling and multi-process synchronization. No claim of complete wallet security. Five release gates unchanged; release HOLD. No consensus changes.

## Wallet native engine integrity

- Wallet security 24c631f CI 45910910154 SUCCESS. Research commit cca1d57978d2a80178b4dbbfcd721f467d98f195 verifies pinned release ZIP SHA-256 on every ensure_native call, compares extracted executable bytes against the pinned archive, repairs altered cached executable from verified archive, rejects invalid download. Existing archive pins match GitHub release asset digests. Regression tests cover pre-existing untrusted executable and cached archive repair. CI pending. Local compromised OS, repository, runtime executable replacement race and software distribution trust remain outside this control; independent review required. No consensus change or deployment. Remaining desktop/mobile persistent scalable state, archive, bootstrap, and five release gates remain open.

## Track 2 — Wallet PC Online security and storage integration

- Native engine integrity cca1d57 CI 45911351051 SUCCESS. Retain prior signing/basket and indexed journal regressions.
- Research/wallet-secure-resume commit 5dd8c07a0e2843f6ef6b8947219aefe40314994b integrates previously passing disk_entries and indexed pow_journal modules into wallet-only sync (disk_index=True), with a cross-process chain writer lock. Existing raw journal retained; index rebuilt from independently validated raw blocks, no untrusted snapshot import. Receive address requires password-derived identity each wallet server session; cached public metadata alone cannot authorize receive display or signing. Existing encrypted keys retained. Added unauthenticated receive-address rejection and adjusted signing tests. CI pending, not deployed.
- Usability decision: require password on each wallet server restart; no private key retained for display. Review lock order, concurrent wallet/miner behavior and password-change recovery in CI/security review. Shared miner state not implemented yet; persistent authenticated resume still pending, raw proof replay remains. First install still requires independent full history; no remote balance authority. Five gates remain open; Track 1 Mobile untouched. No consensus changes. Release HOLD.

## Bitcoin-style decentralized v2 architecture — approved direction

- Isolated research/decentralized-v2 commit e7c360a0a98db26b8deb8468829fd06d51e04232 based on wallet-secure-resume 5dd8c07 (CI 45912040750 PASS). Adds bounded configured multi-peer v2 client, per-peer cursors, existing journal acceptance, multi-source signed package retrieval, multi-peer block publishing and failure isolation; no automatic dialing of advertised endpoints; no redirect or plaintext remote transport. Regression tests for failover and invalid proof propagation. CI pending. This is an unintegrated client foundation, not a working decentralized production network.
- Cloudflare optional relay is the target, not yet achieved. Remaining listener, automatic peer discovery with address safety and diversity, independent node-to-node block exchange, distributed transaction gossip, miner/wallet/mobile integration, archival peers, safe pruning, persistent authenticated state and independent security review. Existing live preview and wallet improvements unchanged. Preserve consensus/genesis/RandomX/reward/difficulty/fairness/supply. No deployment.
- User clarification: 8 million blocks is illustrative only, not a capacity target or mandatory benchmark. Scalability means bounded resources, incremental normal startup proportional to new history rather than full chain length, and safe growth beyond current software caps. Historical mentions of 8M do not impose a requirement.
- Five release gates only: Security; Instant Resume (wallet-only, desktop miner and mobile); Scalability (representative resource growth and incremental work); Transaction E2E (actual RandomX, independent peers and wallet basket); Stability (physical devices, peer/relay outage and recovery). Existing automated regressions retained. Release HOLD until all applicable gates pass. See P2P-MIGRATION.md on research/decentralized-v2.

## Mandatory Cloudflare Shutdown Test

- P2P client foundation e7c360a CI 45929835241 SUCCESS. New research/decentralized-v2 commit cf55ffe81280af814d310ffafb0f5e494410c4b8 adds loopback-only peer HTTP service serving validated journal raw history, bounded block submission via existing validator, signed package admission with existing ledger rules, bounded pages/TTL/rate and network identity checks. Added bidirectional independent HTTP block exchange test using isolated synthetic proof backend; invalid payload rejected. CI pending. Not public Internet hardened, no automatic discovery, no integration into running miner/wallet yet.
- Mandatory release test: without any Cloudflare endpoint, independent peers must discover/connect, mine and independently validate actual RandomX blocks and reward, exchange signed payments and confirm wallet basket, sync and recover history, reconnect after outage, and support mobile via independent gateways. Fold into existing Security, Transaction E2E and Stability gates; not a sixth gate. No shutdown of live Cloudflare. No deployment until PASS. Keep consensus/genesis/RandomX/reward/difficulty/fairness/supply unchanged. Latest lottery probabilities verified in desktop and mobile source: 5/46/30/16/3 (Empty/Dust/Small/Large/Unique Nugget), not original 40% Empty design. No reward changes.

## Progressive delivery and P2P miner integration

- User approved progressive delivery: HOLD applies to unsafe/unverified components, not all development. Isolated local staging packages after component CI and targeted security checks; public preview after integration/security/migration/rollback verification; final production after five release gates. Do not expose research listener publicly or touch live storage in staging.
- Peer service cf55ffe CI 45930992004 SUCCESS. Research/decentralized-v2 commit 6a14458b8f6384c4f3201983672eea8f1c5d5bbb adds opt-in desktop miner --peer and --no-cloudflare, peer sync/mempool/publish integration, bounded catch-up readiness and no startup full-history republish in peer mode. Legacy default unchanged. Adds p2p-staging.yml to build source ZIP artifact after regression tests, no cloud credentials or deploy. CI pending.
- Block delivery retry, serving node CLI, peer discovery, wallet and mobile integration, independent review, real RandomX inter-node test, persistent desktop resume, distributed archive and pruning remain open. No final release or live deployment. All consensus and reward parameters unchanged.
- Five priority workstreams: P0 Network & P2P, P0 Security & Verification, P0 Local Storage & Chainstate, P1 Server Infrastructure, P1 Wallet & Transaction. Track actual CI evidence separately from subjective progress estimates; five release gates retained.

## Durable peer delivery and staging repair

- Desktop P2P 6a14458 general CI 45931590656 SUCCESS; staging 45931588912 FAILED before jobs. Exact validation diagnostic unavailable. Candidate 1a42a0c5278a9ea7e47d424e3dbd90f3adb8c450 normalizes workflow event/condition syntax, adds atomic raw-journal+peer outbox transaction, bounded ordered retry after peer sync, restart persistence regression. CI pending. One peer acknowledgement clears delivery intent, not consensus confirmation; per-peer dissemination and unacknowledged ancestor repair remain open. No live deployment.
- Automatic discovery, independent public listener security, desktop authenticated persistent resume, wallet/mobile P2P integration and distributed archive remain open. Five gates and progressive delivery retained. No consensus/genesis/reward/difficulty/fairness/supply edits.

## Independent daemon, compromised relay and progressive staging

- Durable outbox 1a42a0c CI 45932675097 SUCCESS; standalone staging retry 45932673588 FAILED before jobs. New candidate aa72166f2c0d20e680ace0d5b32b7a4bcb4b5087 moves staging artifact to existing General CI after Python/PWA checks and removes standalone workflow; adds loopback-only native-verifying peer daemon CLI with separate staging journal, strict contiguous cursor and compromised-relay tests for modified miner payload and skipped sequence. Synthetic proof tests only; CI pending. No public listener, automatic discovery or independent remote deployment.
- Security gate expanded: Cloudflare compromised relay test with real proof/reward/transaction rejection; independent mining receipt and address verification; signed software distribution anchored outside Cloudflare; PWA origin compromise cannot be fixed by same-origin checks alone. Requirements documented, software signing and PWA trust implementation pending. No consensus or developer ledger privilege. Keep five release gates, progressive delivery, existing wallet features. No live deployment.

## CI recovery, peer synchronization and historical lookup

- aa72166 general workflow 45935191111 failed before execution. Candidate b2455a8bfa38efcfdcef83b22b28604df6a78c08 restores exact known-good general CI from 1a42a0c, removes dependence on failed staging artifact workflow, adds daemon periodic bounded sync from explicit peers and indexed raw block lookup by ID with HTTP regression. CI pending. Immutable source commit ZIP is not a signed release or hosted staging; local testing only after CI and targeted security checks. Daemon remains loopback, reciprocal blocking sync and automatic discovery remain unresolved. No production deploy. Five gates and progressive delivery retained, no consensus changes.

## Operator seed discovery foundation

- CI recovery b2455a8 general run 45936810449 SUCCESS, tracker 05e8b92 run 45936826598 SUCCESS. Candidate 9ae4b4a13a8d56e7ce258d9cbf084928915ff0d2 adds bounded operator-managed JSON seed discovery, periodic daemon reload retaining last valid configuration, seed deduplication/self-loopback exclusion, URL validation and cursor preservation for unchanged endpoints; miner loads seeds at startup. Regression tests added; CI pending. Not autonomous public peer exchange, DNS discovery, NAT traversal or eclipse resistance. Remaining persistent authenticated resume, peer identity and history reconciliation, wallet/mobile P2P integration, independent audit and physical tests. No live deployment or consensus edits. Progressive delivery and five release gates retained.

## Opt-in Wallet PC peer integration

- Seed discovery 9ae4b4a CI 45937815133 SUCCESS; tracker 6468a85 CI 45937833115 SUCCESS. Candidate 99987ac7fdd9f4eddf69dfc8cd1632a260e4e5b2 integrates optional peer transport into OnlineSession and launcher for wallet/miner, independent journal validation, readiness invalidation before sync, multi-peer signed package broadcast with existing basket reconciliation and signing controls. Regression tests for transport failover and unverified wallet readiness; CI pending. Default legacy mode unchanged. Peer cursors remain memory-only; replay on reopen, remote withholding, real cross-device payment, persistent authenticated resume, shared miner/wallet state, public discovery, mobile and security audit remain open. No deployment or consensus changes. Five gates retained.

## Persistent peer transport progress

- Wallet P2P 99987ac CI 45959976802 SUCCESS; tracker 3ef8656 CI 45959997135 SUCCESS. Candidate 7579a04b107f959ffd37547a072ff0554ec40c8b adds durable per-URL accepted sequence/block ID after journal acceptance; resume rechecks full remote boundary bytes against independently replayed local journal, falls back to zero for mismatch or absent boundary. Regression tests for reopening and missing boundary. CI pending. This avoids redundant network downloads only, not local proof replay. Remote withholding, reordered earlier history with matching boundary, peer generation and locator reconciliation, authenticated persistent chainstate, physical tests, mobile and audit still open. No consensus changes or deployment. Five release gates and progressive delivery unchanged.

## Genchi Genbutsu — physical native run

- Persistent transport progress 7579a04 CI 45960603666 SUCCESS; tracker 99c7ac2 CI 45960619897 SUCCESS. User directs emphasis on actual device validation over additional synthetic tests. Candidate aed61f157384fba4013079f5935f365a857fe1a7 adds engine-v2/genchi_real.py: pinned native RandomX executable, isolated actual-rule mining, two independent local processes and journals, signed payment via peer mempool/basket, receiver restart and durable outbox recovery; JSON evidence and diagnostic receiver tip/emission. No public endpoints or live wallet access; no changes to consensus. Not executed on physical device yet; assistant environment cannot resolve GitHub release host to obtain native binary. CI is baseline only, physical result remains pending. Separate checkout and temporary storage required. Real cross-device/network and mobile tests, authenticated chainstate, public discovery, independent audit and production gates remain open. No deployment.

## Genchi physical observations and countermeasures

- Genchi candidate aed61f1 General CI 45961071536 SUCCESS; tracker 61a2f8c CI 45961091637 SUCCESS. User MacBook installed dependencies, initially hit native engine DNS/proxy resolution failure; recovered using official pinned release ZIP downloaded through browser. Peer service started at loopback port 49982. Native process observed at 154.6% CPU, 1.6% memory, elapsed 5m40s. Engine active, first mined block/independent acceptance/payment/restart evidence still pending. No public chain test yet.
- Candidate 6cd7a20f0d32ae59023aba48e0cb7e1c206141ec adds real mining progress logs (native init, actual H/s, hashes, elapsed, probabilistic mean rather than ETA), local verification and delivery stages, receiver recovery logs; peer journal sequence metadata enables cursor reset on smaller archive and rejects premature empty page below advertised count. CI pending. Sequence is untrusted; same-length replacement/withholding remain open. Existing physical trial need not restart. No consensus changes, no deployment. Shared verified engine cache, authenticated chainstate, cross-device discovery and PWA integrity remain open.

## Shared verified native engine cache

- Mining telemetry and archive reset 6cd7a20 General CI 45969671384 SUCCESS; tracker 22b38bf CI 45969703474 SUCCESS. Candidate a3fd504d190f3f587f62084091fb0b140fdf6ea4 adds release-digest-scoped per-user ZIP cache and Downloads fallback, pinned SHA-256 verification for every source, atomic cache writes and actionable download failure. Existing binary verification retained. CI pending. Physical MacBook trial remains on prior checkout; no new block/payment evidence received. No consensus changes or live deployment. Persistent authenticated chainstate, autonomous public discovery, mobile peers, independent software trust and cross-device tests remain open.

## Desktop chainstate replay groundwork

- Shared cache a3fd504 General CI 45971551893 SUCCESS; tracker bdc15bd CI 45971581574 SUCCESS. Physical MacBook Fast Mode measured 325.56–329.73 H/s vs Light Mode 2.99–3.00 H/s (~109x). Initial target mean ~50s/block. Actual discovery, independent acceptance, payment and restart evidence pending.
- Candidate 9d8d617d3d47b5c1bfcea7f39af086f66a64947f implements header-only verified metadata for active history and emission median walks and uses scratch disk index for peer-mode miner. Full state and proof replay retained. CI pending; no persistent authenticated checkpoint, no instant resume yet. No live deployment or intended consensus rule changes. Existing physical run unaffected.

## Physical Genchi milestone: independent first block

User MacBook on candidate a3fd504, two-thread fast mode, isolated loopback: native block 1 ID 52e23bb3596f11fe186ad141f1326b3e460cfef9a57b2f6b91e7f8591238da59 after 55,868 hashes. Harness printed REAL RandomX block after local acceptance, peer acknowledgment and independent tip/height/issued parity. First-block native proof and independent delivery PASS on one physical host; no production chain or Cloudflare calls. Height 2 mining ongoing; reward/payment/restart and cross-device communication still pending. Hashrate fell from 283.90 H/s at last height-1 sample to 152.97 H/s at height 2; resource contention, memory pressure and thermal effects are hypotheses only. No consensus change, no live deployment.

## Authenticated local proof replay cache

- Desktop metadata optimization 9d8d617 General CI 45972932532 SUCCESS; tracker 68cad41 CI 45972955777 SUCCESS. First physical block evidence recorded c2e4a73; payment/restart/cross-device evidence still pending.
- Candidate 7d532145ccf6be1a83517de069c693487f1f447c adds opt-in --verified-proof-cache for peer daemon and desktop miner. Local HMAC authenticates exact header/epoch/native executable-bound digest; tamper fallback to native hashing. All consensus checks and ledger reconstruction still run. Default off; test included for reopen, tamper, key and binary binding. CI pending. Same-user compromise, full rollback, key custody, cache size and persistent authenticated UTXO state remain open. No live deployment or changes to consensus rules. Existing physical run unaffected.

## GENCHI physical isolated loopback E2E: PASS (2026-11-27)

User MacBook, candidate a3fd504, native RandomX fast, 2 threads, separate source and receiver databases, no Cloudflare or production wallet. Final user-provided GENCHI REPORT result PASS, checks native_reward_and_peer_validation PASS, signed_payment_basket PASS, receiver_restart_and_delivery PASS. Six mined blocks, attempts 55868/11410/38138/6822/1066/7496 = 120800; issued atoms 0/0/253128235/506256470/1265641176/2025025882. Block 5 contains signed one-atom basket payment, source recipient spendable balance and basket success checked; independent receiver tip/height/issuance matched. Block 6 ffdd13dc6cafad158ef016342a4c86b32e7aace3917c79d6f8a78df4a3f0bbfd initially delivered=false while receiver stopped; durable outbox sent after receiver restart, parity and empty queue checked. Peak reported cumulative hashrate 335.14 H/s; variation unresolved. This passes isolated single-host outage and signed payment scenario only, not public cross-device/NAT, mobile, actual Cloudflare production shutdown, independent recipient balance query, full production gates or authenticated instant resume. No consensus changes or deployment. Next physical milestone: isolated multi-host peer communication with secure transport and explicit peers.

## Cross-device Genchi phase 2

- Completed loopback report tracker bdcabe3 CI 45973867202 SUCCESS. Candidate b4ff92bbf91134844e81e1e6fa5cb60bd26c9146 adds isolated remote receiver mode to physical harness and daemon sync telemetry. Explicit remote endpoint must report genesis, emission version, empty height and sequence. Operator must ensure disposable isolated journal; remote metadata is not proof. Signed payment and remote tip/height/issuance parity exercised by harness; remote outage/restart not automated. Private SSH forwarding over existing trusted network keeps receiver loopback-only; no public listener or Cloudflare requirement. Not autonomous public P2P, NAT traversal or mobile. CI pending, real cross-device run pending. No production deployment or consensus rule changes.

## Native WiFi cross-device trial

Cross-device candidate b4ff92b CI 45974354622 SUCCESS and tracker cf01377 CI 45974395021 SUCCESS. User requires normal WiFi/internet without mandatory SSH or VPN. Candidate 08766dedd960532f7cb576cfa7da57e2136b9b16 adds explicit RFC1918 LAN bind, single allowed client IPv4, opt-in harness --lan, receiver acceptance logging; default loopback/HTTPS retained. LAN mode no upstream peers, disposable journal only; plaintext/IP filtering does not authenticate peers. No port forwarding, no production wallets. CI and physical cross-device result pending; automatic LAN discovery, public authenticated transport, NAT and mobile remain open. No consensus changes or deployment.

## Historical PR migration audit — avoid redundant physical trials

Reviewed PR list #1–98 and exact historical files on PR #41, #48, #50, #68 branches. PR #50 docs/PUBLIC_PREVIEW.md records 2026-11-22 physical iMac/MacBook WiFi transfer 0.60 MSV at height 16; separate internet Tailscale testnet 0.01 MSV at height 5 hash 0bc5e2160114a166f5247a08494bea40f50956771ba22bbea70ddb67272bc58a; both Macs reportedly resynced height 7, but 0.03 MSV recovery output proof missing. Old prototype SHA-256d fixed target caller-selected tiers; current native RandomX annual emission ResearchJournal and HTTP transport differ. PR #36 private LAN; #41 configured-once automatic sync/retry, NOT autonomous discovery; #42 isolated genesis; #43 private VPN; #44 proof parity; #48 automatic catch-up; #60 seedless continuity; #62 surviving miner restart; #63 release/recovery; #17 incremental storage; #18 6000 block benchmark; #68 cached append replay (in-memory, full rows read, not persistent authenticated checkpoint). Preserve historical PASS evidence with scope; do not reset to pending or require repeated physical trials for unchanged capabilities. Current Genchi native six-block payment/outage PASS. New physical checks only for changed interfaces and behavior: native RandomX cross-host transport, automatic public discovery/continuity, persistent authenticated resume, mobile and independent distribution security. Before requesting new trial, compare old implementation and regression evidence with current candidate. Names Prikitiw/Semelekete not established in inspected PR documents. No code or consensus changes in this audit.

## Survivor continuity migration

Native WiFi 08766de CI 45978474235 SUCCESS; historical audit 4642d06 CI 45983402024 SUCCESS. Candidate 680ecd0f4bc5000de72d327fde4963c296d7f05b closes online miner partition gap against historical PR #60/#62 and #41/#48: initial successful bounded sync required, subsequently mine verified local tip during disconnect, retry every five seconds and flush durable outbox on recovery. Provisional rewards and possible reorg. Offline process restart still open. Existing isolated Genchi PASS retained; test only changed online miner behavior, not repeated LAN connectivity. CI pending. No deployment or consensus rule changes.

## Bitcoin-style architecture alignment audit

Survivor continuity 680ecd0 CI 45983905368 SUCCESS; tracker ff9ddfe CI 45983935815 SUCCESS. Reviewed actual peer daemon, discovery, journal, miner and migration plan. Core independent consensus and local storage retained, but do not declare decentralized production readiness: default miner still Cloudflare-only absent explicit peers; peer daemon separate from miner journal and LAN research mode explicit client/no upstream; no autonomous discovery or public hardened native listener; one-peer acknowledgement clears outbox, not network-wide dissemination; sequence pages not robust locator-based fork/history reconciliation; 10,000 entry research guard; startup still replays history even with optional authenticated proof cache; no persistent UTXO state, pruning/archive availability, mobile independent gateways or external software trust. Prioritize integrated independent serving/mining node and default peer-first discovery/failover, offline restart after independently verified local history, multi-peer dissemination/ancestor recovery, safe persistent chainstate and capacity migration, mobile, distribution/security. Cloudflare must remain optional, not an authority or mandatory bootstrap. NAT traversal helpful but not mandatory for all nodes (outbound-only peers acceptable). No consensus changes or deployment. Do not repeat historical LAN/payment trials; targeted changed-functionality evidence only. Prior 81% estimate is implementation heuristic, not release readiness; use explicit gap gates rather than increasing percentage on audit alone.

## Integrated full-node groundwork

Candidate f285715087777918306bc07e1bc12829554a99e6 on research/decentralized-v2 adds opt-in --serve-peer PORT requiring --no-cloudflare and explicit upstream peers; loopback service shares single mining journal owner/verifier, handles requests between shorter mining slices and initial sync waits, includes incoming signed packages via existing validated_packages. Listener closed before journal. No public listener, no independent discovery or complete gossip; synchronous network/verification can stall mining, initial sync still required and offline restart open. Targeted regression of integrated serving and mining needed; no repeat historical WiFi/payment trial. CI pending, no consensus or live changes. Do not count as production full-node readiness.

## Offline restart migration

Integrated node f285715 CI 45984581629 SUCCESS; tracker 90a8c12 CI 45984632730 SUCCESS. Candidate 7d2fb20b0408f5457a3aa46de9098b83a477ec4b adds opt-in --resume-offline in peer-only miner after independently replayed nonempty journal, rejects genesis-only state, preserves initial sync by default, provisional rewards and normal cumulative-work reconciliation. Launcher forwards offline resume, integrated listener port and miner journal directory. Existing verified engine required for offline operation. Full replay remains; not instant resume. Targeted actual online miner offline restart verification and peer-first default/discovery still open. CI pending. No consensus changes, no deployment or merge.

## Configured peer-first routing

Candidate fc17a2c3348c19fcafd53ebe1542357a211395eb removes implicit Cloudflare append when operator peers are configured in desktop wallet/miner; explicit --cloud-gateway adds legacy endpoint. Unconfigured preview still uses old cloud path; autonomous bootstrap, endpoint diversity and public listener remain gaps. Offline restart candidate 7d2fb20 CI was still running at initial check. No consensus or deployment changes. Targeted routing regression needed, no repeat physical connectivity trial. CI pending.

## Persistent local bootstrap configuration

Configured peer-first fc17a2c CI 45985279270 SUCCESS; tracker e5c66df CI 45985313656 SUCCESS. Candidate a6f3e61857db1eac1d76d0a581315c0289116395 automatically loads operator-managed peer-seeds-v2.json from wallet data directory when no explicit override supplied, rejects present empty/malformed default seed file rather than silently falling back, preserves explicit optional gateway and legacy unconfigured preview. Targeted unit regression added; CI pending. Not autonomous discovery, no learned peer address persistence or independent public seed infrastructure. No consensus changes, deployment or merge. No manual trial needed for this configuration-only change.

## Missing ancestor recovery

Bootstrap a6f3e61 CI 45988252428 SUCCESS; tracker b4ddb7d CI 45988289866 FAILURE (investigation required, not counted as pass). Candidate 560c0aad51bbcc372e01ed150ea7bf33571347ae implements bounded hash-addressed ancestor backfill from configured peers, max eight ancestors and sixteen lookup requests per sync, exact identity/payload checks and parent-first independent journal validation. Child cursor advances only after acceptance; accepted ancestors may remain if child fails. Deep history, locator-based reconciliation and multi-peer gossip still open. Targeted synthetic regression added; CI pending. No physical retest required for existing connectivity. No consensus changes or deployment.

## Historical migration acceptance matrix (second audit)

# MAXSAVE historical migration acceptance matrix

2026-11-27. Reviewed all 98 PR titles and bodies, plus exact historical code/docs for #17, #41, #46, #48, #50, #63, #68, #96 and current decentralized-v2 at 560c0aa. PR reports are scoped historical evidence, not proof of merged or current production functionality. Do not repeat unchanged physical tests. No consensus modifications.

| Historical PR | Existing baseline | Current candidate disposition |
| --- | --- | --- |
| #1–7, #20–28, #69–73, #97–98 | reward, PoW, issuance, recovery research | Preserve current consensus; historical variants superseded, not migration requirements |
| #8–13, #19, #61 | branch work, signatures, maturity, no founder privilege | Retain current validators; historical SHA fixtures not RandomX evidence |
| #14–18, #35–36, #41–43, #48–50, #60–62 | peer, persistence, known-block probes, reconnect, physical WiFi, seedless survival | Genchi isolated native PASS; current offline restart/integrated service CI PASS; cross-host native and new bootstrap still open |
| #17 | binary known-block prefix probes then parent-first suffix | Adapt to current hash-addressed history/locator protocol; avoid full resend; no new baseline trial |
| #46 | monotonic absolute receive deadline, source filter | Current HTTP per-socket idle timeout not total deadline; migrate bounded resource protection before public listener |
| #25, #29–33, #52–53 | fresh installation, encrypted wallet, Catalina, miner CLI | Preserve installation/identity; verify changed platform interfaces only |
| #34, #38–40, #66–67, #80–91, #95–96 | mature spend, full balance, multi-input, concurrent mining, durable queue, reservation, receipt, retry, timestamp | Online Basket already persists signed packages, request IDs, one queued payment, exact amount/overdraw checks and consolidation; gap: one-block package limit vs historical multi-block payment, failed jobs may revive automatically; preserve authorized intent and clarify reorg policy |
| #44–45, #47, #92–93 | proof receipt, incoming/outgoing/failed history | Current incoming_history excludes change via net ownership; outgoing/failed fields exist; independent receipt proof and incremental history remain |
| #54–59, #74–79, #94 | cache, locale, UI, banner, current URL | Preserve UX, check compatibility not redesign |
| #63 | wire fixture, deterministic packaging, signing/operator guide, release recovery | Reuse historical approach for actual current native artifacts; no claim signed current release |
| #64–65, #68 | authorization, SQLite lock, append-only validated snapshot | Current journal uses temporary disk index, full restart replay; persistent authenticated state remains new work; historical cache was in-process only |

## Evidence and blockers

- Historical physical WiFi 0.60 MSV height 16; Tailscale 0.01 MSV height 5; recovery height 7 operator reported, 0.03 MSV output proof missing. No repeat generic connectivity trials.
- Native isolated Genchi six blocks, signed payment, receiver outage/restart PASS. Current ancestor recovery 560c0aa CI 45988661022 SUCCESS; tracker 76bb49b CI 45988704674 SUCCESS. Prior macOS wallet_ui failed-payments assertion 2 != 1 on 45988289866 not reproduced in later tracker run; root cause unresolved. Do not conflate legacy wallet test with Online Basket lifecycle.
- Current gaps requiring new code: full-node multi-peer dissemination/known-block recovery, public resource deadline/transport, independent bootstrap/discovery, authenticated persistent chainstate/instant resume, bounded history and pruning, mobile independent gateways, external software trust. Actual independent operators/public network and current cross-device RandomX payment not established.
- Before each change inspect relevant historical PR and current implementation; reuse compatible logic; mark retained, migrated, partial, superseded, or genuinely new. Target regression only for changed behavior, preserve all historical tests. No physical trial unless new capability cannot be evidenced automatically. No production deployment or branch merge authorized by this audit.

## Multi-peer durable delivery

Candidate 38a4d43ddeb8f8fe9f0ad599d8eb6c84f98f729a migrates historical PR #17/#48 retry and persistence principles to current RandomX miner: per-endpoint durable acknowledgements, bounded oldest-first delivery, independent retries, outbox cleared only after current configured peers acknowledge. Targeted synthetic two-peer restart regression added. Previously completed blocks for new peers require history pull; endpoint acknowledgements do not prove remote storage or finality, offline peers can retain pending rows. Transaction gossip and propagation of third-party received blocks via push remain open; existing pull history available. CI pending. No consensus changes, production deployment or merge; no repeat physical trial.

## Validated transaction pull gossip

Candidate fbd3dcc620b6a4621ea27084d251c2235e4e9ea7 reuses public mempool canonical package encoding and existing signature/ledger validation, imports remote signed packages into miner/daemon served mempool, exposes local durable basket packages, deduplicates and prunes spent/invalid packages. Bounded 64 packages and one-hour expiry, configured graph only. Synthetic targeted regression added; current CI status [{"id":45989758847,"s":"fbd3dcc620b6a4621ea27084d251c2235e4e9ea7","status":"in_progress","c":null},{"id":45989490486,"s":"38a4d43ddeb8f8fe9f0ad599d8eb6c84f98f729a","status":"completed","c":"success"}]. No persistent remote mempool, durable transaction per-peer acknowledgements or autonomous discovery. Repeated validation and synchronous network cost remain open. No consensus changes, deployment or merge; no manual trial required now.

## Branch locator foundation

Transaction gossip fbd3dcc CI 45989758847 SUCCESS; tracker 44d7bff CI 45989795410 SUCCESS. Candidate 9350c14e67b759fe1a87272ac36ec53092cfb247 adapts historical PR #17 known-block sync: sparse hash locator up to 12 IDs, active suffix page up to 8 blocks, independent linkage and consensus validation. Does not advance sequence cursor on locator response; normal journal sync retained for alternate branches. Overlapping transfers remain; deep fork pagination and complete bandwidth optimization pending. Targeted synthetic HTTP regression added, CI pending. No consensus change, merge, deployment or repeated physical trial.

## Authenticated chainstate codec groundwork

Candidate 3cef3efdbab61b9182714b680a98e18ca78068f8 adds bounded local authenticated UTXO snapshot codec with genesis/tip/rules digest binding, conservation, duplicate and maturity checks. Synthetic codec test added. This is not persistent chainstate or instant resume: no journal integration, atomic storage, local key management or replay bypass. HMAC does not protect against same-user compromise or entire-store rollback. 16 MiB research frame limit. Current CI observations [{"id":45991591321,"s":"3cef3efdbab61b9182714b680a98e18ca78068f8","status":"in_progress","c":null},{"id":45991344272,"s":"3837097dc74d8c424299108492ace7b86ef64353","status":"completed","c":"success"},{"id":45991305340,"s":"9350c14e67b759fe1a87272ac36ec53092cfb247","status":"completed","c":"success"},{"id":45989795410,"s":"44d7bff8bea8e3a8dcec2d5304fdf0c0c30bd00d","status":"completed","c":"success"},{"id":45989758847,"s":"fbd3dcc620b6a4621ea27084d251c2235e4e9ea7","status":"completed","c":"success"},{"id":45989527194,"s":"e2c9bbf04b904642bd05e311caaf26c1793a7a3c","status":"completed","c":"success"}]. No consensus changes, deployment or merge. Next: trusted rules fingerprint and atomic local persistence; retain full replay until safe incremental recovery is validated.

## Atomic authenticated snapshot store

Candidate 7fdeea1151b7e315ff9a1eed764f243d8db5019e adds separate SQLite atomic snapshot storage, local random key and conservative Python source/native binary fingerprint. Load requires independently supplied expected genesis/tip/height; targeted interrupted write, reopen and corruption regression. Not integrated with startup or journal commits; full replay remains. Fingerprint invalidates cache but is not signed software verification. Same-user compromise and whole-store rollback remain outside protection. CI observations [{"id":45991822511,"s":"7fdeea1151b7e315ff9a1eed764f243d8db5019e","status":"in_progress","c":null},{"id":45991638476,"s":"cf406298d0ce293b3b6c12317a177fb081caeaf1","status":"completed","c":"success"},{"id":45991591321,"s":"3cef3efdbab61b9182714b680a98e18ca78068f8","status":"completed","c":"success"},{"id":45991344272,"s":"3837097dc74d8c424299108492ace7b86ef64353","status":"completed","c":"success"},{"id":45991305340,"s":"9350c14e67b759fe1a87272ac36ec53092cfb247","status":"completed","c":"success"}]. No consensus changes, merge or deployment. Next authenticated branch metadata and journal binding before incremental startup.

## Authenticated journal and branch binding

Atomic snapshot 7fdeea1 CI 45991822511 SUCCESS; tracker 46fa8b8 CI 45991856717 SUCCESS. Candidate 2b290b8d356bf684c18fe5ddaf2f778002261990 adds atomic HMAC binding of snapshot to ordered journal bytes, local identity, all verified branch metadata, cumulative work, side branches, count and active tip. Synthetic side-branch tamper regression added; CI pending. Load requires already independently verified journal and reads full journal; branch restoration and startup integration not yet implemented. Same-user compromise and whole-store rollback remain outside protection. No consensus changes, merge or deployment. No repeated physical trial.

## Integrated authenticated branch checkpoint

Journal binding 2b290b8 CI 45993913502 SUCCESS; tracker 57b164f CI 45993944100 SUCCESS. Candidate 0456a48c5a2463c00c4c154598739cbb6adb0807 integrates opt-in ResearchJournal disk-index checkpoint save/restore with HMAC over raw journal prefix, complete branch index/deltas/jumps and active UTXO. Explicit checkpoint save, suffix-only consensus replay after successful authentication, fallback full replay on invalid checkpoint. Synthetic proof-count and tamper regression added; CI observations [{"id":45996249919,"s":"0456a48c5a2463c00c4c154598739cbb6adb0807","status":"in_progress","c":null},{"id":45993944100,"s":"57b164f7b885609b054aef297bafdf610af69e40","status":"completed","c":"success"},{"id":45993913502,"s":"2b290b8d356bf684c18fe5ddaf2f778002261990","status":"completed","c":"success"},{"id":45991856717,"s":"46fa8b85d3ed5370c9ce03301f91eba2d1f3d080","status":"completed","c":"success"},{"id":45991822511,"s":"7fdeea1151b7e315ff9a1eed764f243d8db5019e","status":"completed","c":"success"}]. Not enabled in miner/wallet/daemon CLI, no automated persistence or performance evidence; full prefix/index I/O, duplicate storage, 16 MiB snapshot bound, same-user compromise and rollback limitations remain. No consensus changes, production deployment or merge. Next: CI review, local key/fingerprint wiring, bounded periodic checkpoint policy and real runtime performance measurement on changed startup path.

## Runtime secure resume integration

Branch restoration 0456a48 CI 45996249919 SUCCESS; tracker d9e4b2b CI 45996274673 SUCCESS. Candidate 99c911758b226f85a0d10599348ff4619e105ec9 wires experimental --secure-resume into launcher/miner/wallet/daemon, local context under writer lock, checkpoint every 32 journal entries and normal context exit, cache-only save failure handling. Targeted periodic checkpoint regression added. CI observations [{"id":45998734380,"s":"99c911758b226f85a0d10599348ff4619e105ec9","status":"in_progress","c":null},{"id":45996274673,"s":"d9e4b2baff7d6486927d1f9503922a7126e23b46","status":"completed","c":"success"},{"id":45996249919,"s":"0456a48c5a2463c00c4c154598739cbb6adb0807","status":"completed","c":"success"},{"id":45993944100,"s":"57b164f7b885609b054aef297bafdf610af69e40","status":"completed","c":"success"},{"id":45993913502,"s":"2b290b8d356bf684c18fe5ddaf2f778002261990","status":"completed","c":"success"}]. Defaults unchanged. Full prefix and index authentication I/O, duplicate index storage, 16 MiB cap, wallet worker shutdown timing, actual runtime benchmark, same-user compromise and rollback remain open. No consensus change, deployment or merge. Next: CI review, startup performance validation and remaining wallet history lifecycle improvements.

## Incremental wallet history and receipts

Secure resume 99c9117 CI 45998734380 SUCCESS; tracker 08e2319 CI 45998772540 SUCCESS. Candidate 2eb93fb2e090311bc3aeed9d84de469783e05c77 reuses historical PR #68/#92/#93 principles: session-bound incoming history and receipt index caches, unchanged tip avoids payload reads, append scans suffix, reorg/reopen rebuilds, empty transaction blocks skip parent UTXO materialization. Targeted synthetic query-count regression added. CI observations [{"id":45999087126,"s":"2eb93fb2e090311bc3aeed9d84de469783e05c77","status":"in_progress","c":null},{"id":45998772540,"s":"08e2319db7e4fe272b74ba1ebe7391476e682db6","status":"completed","c":"success"},{"id":45998734380,"s":"99c911758b226f85a0d10599348ff4619e105ec9","status":"completed","c":"success"},{"id":45996274673,"s":"d9e4b2baff7d6486927d1f9503922a7126e23b46","status":"completed","c":"success"},{"id":45996249919,"s":"0456a48c5a2463c00c4c154598739cbb6adb0807","status":"completed","c":"success"}]. First load and reorg still require history traversal, receipt index grows with transactions, per-payment reconciliation remains; no persistent history or performance measurement claim. No consensus changes, production deployment or merge. Next: failed payment lifecycle and large multi-block payment migration.

## Payment lifecycle and incremental history regression fix

Incremental history 2eb93fb CI 45999087126 FAILED four Python jobs: existing chain adapter lacks _header_entry (Ubuntu log 140505860639). Candidate 533ddab1294229048f4473e7519d346117b94334 retains full history rebuild for legacy adapters and indexed incremental path for real journals; prevents failed local jobs from automatically requeueing, preserves previously confirmed provenance and recognizes actual late inclusion. Signed transactions already distributed are not revoked by local failure. Targeted regression added; CI observations [{"id":46003607920,"s":"533ddab1294229048f4473e7519d346117b94334","status":"in_progress","c":null},{"id":45999125994,"s":"9743322fcc89ff13ea453f20d43c6e97c1ac22cf","status":"completed","c":"success"},{"id":45999087126,"s":"2eb93fb2e090311bc3aeed9d84de469783e05c77","status":"completed","c":"failure"},{"id":45998772540,"s":"08e2319db7e4fe272b74ba1ebe7391476e682db6","status":"completed","c":"success"},{"id":45998734380,"s":"99c911758b226f85a0d10599348ff4619e105ec9","status":"completed","c":"success"}]. No consensus changes, merge or deployment. Prior legacy wallet race remains separate. Next verify CI and migrate multi-block payments safely.
