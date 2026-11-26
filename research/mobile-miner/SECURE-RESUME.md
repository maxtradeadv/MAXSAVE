# Secure Instant Resume threat model and release gates

## Trust boundary

Consensus validation is unchanged. Local checkpoints are an optimization for a previously independently validated chain, not a remotely verifiable state proof. The HMAC key is generated per browser database and non-extractable. Same-origin scripts can still use that key; compromised browser/OS/origin or a malicious software update can forge state. A complete rollback of the browser database (including key and high-water mark) cannot be detected reliably without an independent trusted monotonic store. No developer master key, remote snapshot import, or relay balance authority is allowed.

## Controls and evidence

- HMAC covers version, genesis, cursor, tip, header metadata and UTXO deltas. Restore also reconstructs header IDs, checks expected target via existing context, cumulative work, timestamp, issuance conservation and coin bounds. These structural checks do not replace proof/signature verification against hostile local code with access to the key.
- IndexedDB transaction commits record and cursor high-water mark together; lower-cursor writes from another tab are rejected. Key and record read in one snapshot. Equal cursor concurrent writes remain a residual concern; relay cursors are availability hints, not finality proofs.
- Restart after invalid/missing checkpoint falls back to independent raw-block replay. A legitimate reorg is determined by existing cumulative-work comparison, not monotonic height. A higher delivery cursor may correspond to a shorter heavier branch. Keep branch states for now; no pruning/deep-reorg shortcut.
- Test altered UTXO, issuance, work, header, genesis and cursor bytes; test structural corruption even with recomputed MAC; IndexedDB reopen and competing stale writer; independent RandomX payment parity. Need explicit transaction-abort/crash fault injection, fork/reorg fixture, epoch boundary, equal cursor competing histories, real-device storage eviction, full-database rollback limitation, and independent external review.
- Release HOLD: no deployment until CI and remaining security gates reviewed. Existing public preview untouched.

## Cryptographic proof research

A Merkle root or accumulator alone authenticates data relative to a root; the existing header does not commit to UTXO state. A server-provided root therefore cannot establish correct balances. A recursive validity proof could in principle prove deterministic transitions from genesis, including proof-of-work, signatures, fork selection over supplied history, and emission; RandomX proof circuits and proof generation costs require feasibility research. Even a validity proof cannot establish that a relay has disclosed the highest-work chain. Alternative authenticated state commitments would require separately approved consensus changes and activation design; not authorized here. New installations currently require independent full replay and a reliable raw-block archive.

## Independent audit

This is a first-party source review and test plan, not an independent external audit or certification. External review must evaluate the actual commit, trust assumptions, browser origin integrity, storage rollback and denial of service before production approval.

## Five release gates (simplified reporting)

1. Security: authenticated checkpoint tampering, stale/equal-cursor competing writers, abort atomicity, network identity, independent review and explicit local trust boundary. No remote state authority.
2. Instant Resume: physical reload without genesis proof replay after a verified local checkpoint, crash/reorg recovery and independent state parity, on mobile and desktop.
3. Scalability: disk-backed bounded resident state and durable raw history; measured synthetic eight-million-entry workload (not eight million real mined proofs), archive retrieval and fork recovery. Current 1,024/10,000 limits remain blockers.
4. Transaction E2E: real public-chain signed transfer, mobile-mined proof, independently verified recipient balance and sender basket confirmation. Existing offline fixture is necessary but insufficient.
5. Stability: physical iPhone, Android and desktop, memory/thermal and network interruption recovery.

Retain all existing automated regressions. Deployment HOLD until the applicable gates are evidenced. No consensus changes. This commit adds equal-cursor conflict rejection, idempotent writes and explicit transaction-abort injection; not full-database rollback protection.
