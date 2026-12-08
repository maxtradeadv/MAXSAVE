# Discovery to Online wallet regression checklist

Current Online status and release evidence are in [MASTER-TRACKER.md](MASTER-TRACKER.md). The checkpoints below record the original migration as it happened.

Implemented, pending CI and real device validation: exact overdraw rejection before queue; full balance including zero remainder; signed consolidation package (bounded by 65536-byte block payload); password validation; persistent local basket; request idempotency; reservation and verified active-chain reconciliation; local desktop miner job refresh while mining. Existing encrypted wallet and blockchain unchanged.

Still required: relay mempool for remote and mobile miners, miner-independent delivery when local miner stops, incoming history excluding change, receipts and failure/reorg integration tests, offline cached reservation validation, password/session regression tests, full physical end-to-end payment. A signed transaction cannot be safely cancelled merely because a connection times out. Do not advertise a complete online transfer feature until all required tests pass.

## Public mempool implementation tracker

- SQLite Windows fix d80ebea: CI passed on all five jobs (run 45846966401).
- Local bounded package validator b924c89: implemented, CI passed (45851296901); uses existing ledger verification without consensus changes.
- Regression coverage 30a9922: added for fragmented full balance, conflicts, duplicates, wrong genesis, atomicity and bounds; CI passed (45851325328).
- Public relay endpoint and persistent bounded storage: implemented in c76aee3; advisory only, 64 packages, one hour expiry; CI/deployment pending.
- Wallet broadcast/retry independent of local mining: implemented in 6f82af2 and d1ccb21; CI and live verification pending.
- Desktop miner integration: implemented in 0ab6d69; CI pending. iPhone integration pending coordinated merge with research/mobile-miner; do not edit that branch concurrently.
- Transport regression tests 1dc3621: added; CI pending.
- Deployment and physical cross-device payment: pending. Do not release or advertise public transfer until verified.

## Wallet completion checkpoint

- Reorg recovery cfdefc2: signed package requeued if inputs remain valid; stale confirmation removed.
- Incoming history 50fdf5e / 972de23: active chain net credits, excludes own change and mining rewards; uses block timestamp (not local receipt time).
- Relay regression 7f78cc0: simulated SQL capacity, deduplication, expiry and pagination.
- Remote transfer and reorg regression fd89fc6: simulated transport and verified ledger application, not a physical device or production relay test.
- Mobile branch untouched; production deployment blocked until combined CI and live end-to-end checks. Public relay remains advisory and susceptible to capacity exhaustion; abuse resistance and real Durable Object integration tests are still required.

CI snapshot:
- 7f78cc0: queued (run 45852767507)
- 972de23: in_progress (run 45852734401)
- 50fdf5e: in_progress (run 45852720142)
- cfdefc2: in_progress (run 45852677806)
- 0530cfd: success (run 45852549589)
- 1dc3621: in_progress (run 45852515732)
- 0ab6d69: success (run 45852459569)
- d1ccb21: success (run 45852434043)
- 6f82af2: success (run 45852411110)
- c76aee3: success (run 45852381977)
- eae89b6: success (run 45851344618)
- 30a9922: success (run 45851325328)
- b924c89: success (run 45851296901)
- d80ebea: success (run 45846966401)

## Local runtime and reservation security checkpoint

- a72c3e5 and 1a055bf: shared spend view and aggregate reservation, CI PASS (45852928882, 45852943293).
- 8c12d1a: bounded admission and shape checks; original relay fixture failed; 28232a1 updated fixture and CI passed (45853239660).
- 4b87381: conflicting revived payment regression; CI pending until verified.
- a7bfb7f: Miniflare/Workerd SQLite Durable Object persistence/restart integration test added.
- 6282ce1: local runtime integration added to CI; execution not yet verified. No deployment.
- Global admission cap is partial abuse mitigation, not complete DoS resistance; relay does not verify UTXOs or signatures.
- Production release remains blocked by local runtime CI, cross-device transfer validation and coordinated mobile integration. No consensus or mobile branch changes.

Latest CI snapshot:
- 6282ce1: in_progress (run 45854185479)
- a7bfb7f: in_progress (run 45854129329)
- 4b87381: in_progress (run 45854103321)
- 28232a1: success (run 45853239660)
- 8c12d1a: failure (run 45853206245)
- 1a055bf: success (run 45852943293)
- a72c3e5: success (run 45852928882)
- 30aeae6: success (run 45852818650)
- fd89fc6: success (run 45852796855)
- 7f78cc0: success (run 45852767507)

## Local HTTP integration checkpoint

- 4b87381: conflicting reorg reservation regression PASS (45854103321).
- 6282ce1: local Workerd test failed at runtime startup; binary supports compatibility date through 2026-08-06, not 2026-11-23. Four Python jobs passed.
- 420b80d: compatibility date corrected only in local integration test; production config unchanged.
- 3ccdd7a / fc4608d / a1ed183: signed disposable wallet basket through actual local HTTP Workerd relay to independent ledger validation; full balance, duplicate and replay assertions; CI pending verification. Synthetic funding and no actual RandomX block mining or confirmation in this harness.
- Release remains HOLD until latest CI, actual block confirmation and cross-device/mobile integration verified. No production deployment, no consensus edits, no mobile branch edits.

Latest CI snapshot:
- a1ed183: failure (run 45854533987)
- fc4608d: in_progress (run 45854518845)
- 3ccdd7a: in_progress (run 45854493541)
- 420b80d: in_progress (run 45854465857)
- ce1ed2a: failure (run 45854273504)
- 6282ce1: failure (run 45854185479)
- a7bfb7f: success (run 45854129329)
- 4b87381: success (run 45854103321)
- 28232a1: success (run 45853239660)
- 8c12d1a: failure (run 45853206245)
- 1a055bf: success (run 45852943293)
- a72c3e5: success (run 45852928882)

## Verified local integration and workflow recovery

- fc4608d: all five CI jobs PASS (45854518845). Actual PWA job 140029294833 log confirms 2/2 local integration tests passed: SQLite Durable Object runtime restart (389.260294 ms) and signed HTTP payment (2865.470252 ms). No actual RandomX block confirmation or production transaction in harness.
- a1ed183 and 309ddc8: failed before jobs were exposed; exact workflow diagnostic unavailable through connector. YAML structure inspected; no definitive parser error established.
- 6b4966f: restored previously successful workflow structure with explicit payment dependencies installation using runner Python; CI must be verified before release.
- Release remains HOLD; no production deployment, no consensus edits or mobile branch changes. Physical cross-device confirmation and coordinated integration still pending.

Latest CI snapshot:
- 6b4966f: failure (run 45854960784)
- 309ddc8: failure (run 45854571802)
- a1ed183: failure (run 45854533987)
- fc4608d: success (run 45854518845)
- 3ccdd7a: success (run 45854493541)
- 420b80d: success (run 45854465857)
- ce1ed2a: failure (run 45854273504)

## CI exact baseline restoration

- 6b4966f (45854960784) and fde732f (45854980077): failure; jobs endpoint returned empty for both. Startup diagnostic unavailable; no definitive YAML parser error established.
- afd41a1: restored exact ci.yml blob 4d95f27c0d63313366d24ae80992db5bcf79df2e from green fc4608d. Both local integration tests unchanged. Extra dependency step removed; relies on same runner environment as verified baseline.
- afd41a1 run 45855073200: queued at check time. Do not claim latest CI green until all five jobs complete.
- Verified baseline fc4608d remains 5/5 jobs and 2/2 Workerd integration tests PASS. Release HOLD; no production deployment or changes to consensus/mobile branch.

## READY FOR MOBILE INTEGRATION

- Release gate for entering mobile integration testing: PASS. Both recovery runs afd41a1 (45855073200) and b19b7c5 (45855110455) completed successfully, five jobs each (10/10).
- Local Workerd/SQLite persistence and signed HTTP payment integration tests retained and passed in CI.
- Wallet Online is READY FOR MOBILE INTEGRATION (testing only). Actual RandomX block confirmation and cross-device/mobile payment remain to be verified.
- No merge or production deployment authorized. Consensus and research/mobile-miner remain unchanged. Production release remains HOLD.
