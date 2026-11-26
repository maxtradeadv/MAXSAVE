# Discovery to Online wallet regression checklist

Implemented, pending CI and real device validation: exact overdraw rejection before queue; full balance including zero remainder; signed consolidation package (bounded by 65536-byte block payload); password validation; persistent local basket; request idempotency; reservation and verified active-chain reconciliation; local desktop miner job refresh while mining. Existing encrypted wallet and blockchain unchanged.

Still required: relay mempool for remote and mobile miners, miner-independent delivery when local miner stops, incoming history excluding change, receipts and failure/reorg integration tests, offline cached reservation validation, password/session regression tests, full physical end-to-end payment. A signed transaction cannot be safely cancelled merely because a connection times out. Do not advertise a complete online transfer feature until all required tests pass.
