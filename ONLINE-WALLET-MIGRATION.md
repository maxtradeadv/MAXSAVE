# Discovery to Online wallet regression checklist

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
