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
