# MAXSAVE master roadmap — G01–G07 / C01–C05

Status snapshot: 2026-11-25. This is a coordination document, not a consensus specification or release authorization. G is the master delivery sequence; C is the parallel consensus workstream. C04 numbering below preserves the progress labels agreed in chat. No automatic activation, reset, migration, merge, or deployment is authorized by this file.

## Status convention

- VERIFIED: evidence exists for the stated scope only.
- RESEARCH PASS: model or prototype tests passed; not production readiness.
- IMPLEMENTED: code exists; named verification remains open.
- OPEN: acceptance evidence is missing.
- BLOCKED: named dependency or failed check requires resolution.

Do not mark a stage complete merely because a PR is open, merged, or green. Record the commit, test environment, result, and outstanding gate. Keep historical evidence; do not repeat proven work except for regression after relevant changes.

## G — Master delivery sequence

| ID | Scope | Status and evidence | Remaining acceptance gate |
|---|---|---|---|
| G01 | Discovery | VERIFIED for local prototype; production baseline `643f924`, [Discovery guide](DISCOVERY_TESTNET.md), [public preview evidence](PUBLIC_PREVIEW.md) | Preserve historical validation, wallet and signed transfer queue in future changes |
| G02 | Cross-network connectivity | VERIFIED for earlier private Tailscale testnet: 0.01 MSV at height 5, hash `0bc5e2160114a166f5247a08494bea40f50956771ba22bbea70ddb67272bc58a` | Missing post-reconnect 0.03 MSV evidence belongs to G05; no claim of public internet P2P |
| G03 | Bidirectional P2P | IMPLEMENTED, [branch](https://github.com/maxtradeadv/MAXSAVE/tree/feat/discovery-bidirectional) `aad643d`, 5/5 CI | Two real independent nodes alternate mining, converge on tip hash, and retain correct balances with active wallet/miner |
| G04 | Global discovery/bootstrap | IMPLEMENTED, [branch and relay instructions](https://github.com/maxtradeadv/MAXSAVE/blob/feat/discovery-global-bootstrap/docs/G04_CLOUDFLARE_RELAY.md) `254911c`, 5/5 CI | Separate maxsave-relay Worker + SQLite Durable Object, private token, real WAN runtime trial; bootstrap loss/recovery; no public anonymous endpoint yet |
| G05 | Network resilience | OPEN; prior local reconnect and SQLite/reorg tests are partial evidence | Deep divergence, concurrent miners, restart and offline catch-up, bounded peer load, relay failure, signed distributed mempool and end-to-end transfers |
| G06 | Public Testnet | OPEN; current public PWA is a prototype, not this release | G03–G05 and C01–C05 acceptance; published network/version identity, resource limits, independent operators, security review and explicit release authorization |
| G07 | Mainnet readiness | OPEN | G06 evidence, independent audit, reproducible release, consensus and activation specification, operational recovery and explicit authorization |

G01/G02 verified scope does not imply a public node. G03/G04 branches are independent of PR #97; integrate deliberately, never bulk merge historical PRs. Production PWA `coin` remains separate from the relay; legacy Worker `maxsave` previously failed because Wrangler preview configuration was missing; operator reports correction, pending verification on subsequent commits. Non-production preview builds for coin were disabled by operator; prior failed checks remain historical.

## C — Parallel consensus workstream

All candidates are research only in [draft PR #97](https://github.com/maxtradeadv/MAXSAVE/pull/97), branch `research/consensus-readiness`.

| ID | Scope | Current state | Acceptance |
|---|---|---|---|
| C01 | 99 million MSV, 99 years, 2% annual decline | RESEARCH PASS: [annual candidate](ANNUAL_EMISSION_CANDIDATE.md) | Integrated exact integer cap, settlement, reorg, and explicit terminal unspent-budget policy; stochastic payouts do not guarantee exact exhaustion |
| C02 | 5/46/30/16/3 lottery | OPEN: [risk model](ANNUAL_LOTTERY_POW_READINESS.md) demonstrates bias | Adversarial review of grinding, withholding, collusion, Sybil and reorg; bound residual bias and document fairness limits; PoW probability is still work-proportional |
| C03 | 60-second average difficulty | RESEARCH PASS: [candidate](DIFFICULTY_60_READINESS.md) | Validated timestamps, difficulty/recovery safety, hash-rate changes and cumulative work under reorg |
| C04 | CPU-friendly RandomX | See numbered gates below | Native correctness, resource limits, household benchmarks, mining engine and ledger validation; no absolute ASIC-proof claim |
| C05 | Integrated consensus and activation | OPEN | All prior gates, versioned activation preserving historical Discovery validation, reject incompatible peers, regression wallet/queue/balances and end-to-end multi-node test; no new genesis or silent balance migration |

### C04 — RandomX sub-roadmap

| ID | Gate | State / evidence |
|---|---|---|
| C04.1 | Benchmark | RESEARCH PASS: [native baseline](RANDOMX_BENCHMARK.md), not Catalina |
| C04.2 | Native builds Linux / macOS Intel / Windows | VERIFIED for pinned upstream v2.0.1 in run 45587104905 |
| C04.3 | Versioned header | RESEARCH PASS: [header candidate](RANDOMX_HEADER_CANDIDATE.md) |
| C04.4 | Branch-bound key schedule | RESEARCH PASS: 2048-block epoch and 64-block lookback are provisional; key grinding open |
| C04.5 | Native light verification | VERIFIED in adapter CI at `c156e9a` |
| C04.6 | Bounded batch cache reuse | VERIFIED in native CI run 45592448872; up to 64 same-key headers, not persistent across calls |
| C04.7 | Full-memory fast mode | VERIFIED for tested scope at `389fa32`: main CI 5/5, native 3/3 run 45595040260; full-memory parity tested on Linux |
| C04.8 | Continuous mining engine | PARTIAL VERIFIED: single-key persistent native session, native CI 3/3 at `a52d1ff` (run 45598211053). Wallet regression failure on one macOS main CI run remains open (job 139149825257; another run passed). Bounded scheduler and key rotation main CI 5/5 at `8ed92ed`; native scheduler smoke and explicit secure JIT session added, CI pending. Native bounded shared-dataset parallel batch (1–4 VMs) implemented; CI pending. Persistent parallel session and scheduler batch integration implemented (new bounded binary pipe protocol); CI pending. Process-local estimated memory admission and bounded adapter benchmark implemented; main CI 5/5 at `01f02ac`, native CI pending. OS-wide memory enforcement, measured adapter performance and wallet intermittent investigation remain open |
| C04.9 | Household hardware benchmark | PARTIAL VERIFIED: [MacBookPro9,2 upstream benchmark](HARDWARE_TRIAL_C04_9.md), non-AVX2 native 106 pass / 1 skip, measured throughput and RSS; extended 50000 nonce run 379.351 H/s, sensor samples up to 67.25 C (timing not aligned). MAXSAVE adapter, confirmed loaded thermal, key rotation, Catalina iMac and Windows still open |
| C04.10 | PoW ledger integration | IMPLEMENTED LAB MODEL: branch-derived target/key, payload/time/proof checks, cumulative work and in-memory fork selection; main CI 5/5 at `3f9689f`. Native proof acceptance/rejection smoke and single-writer SQLite replay journal implemented; CI pending. Pinned digest, concurrent persistence, balances and C05 integration open |

## Next action order and dependencies

1. C04.7 native parity verified on Linux; C04.8 single-key native session CI passed; finish scheduler, key transition, memory admission and investigate intermittent wallet regression.
2. Continue C04.8–10 in isolated research and keep C02/C03 security gates open.
3. In parallel close G03 actual-node test, then G04 private relay deployment and G05 resilience. Never confuse mocked relay CI with live WAN proof.
4. Bring C01–C05 and G03–G05 together before G06. G07 follows verified G06 and audit, not merely green CI.

## Historical PR traceability

See [historical audit](CONSENSUS_READINESS.md). PR #1–4 -> C02; #5 -> C01; #6–7 -> C04; #20 and #26–28, #69–72 -> C01/C02; #21–24 -> C03; #61 -> C01/C05 no founder privilege; #73 -> G01/C05; #80–96 -> wallet and transfer regression G03/G05/C05. Old four-year emission models are superseded research, not live consensus changes. Existing signed queue is local, not distributed mempool.

## Progress reporting rule

Every update must identify G and C IDs, branch/commit, evidence level, unresolved gates, and next action. Keep pending CI distinct from PASS. Before changing scope, check this file and prior evidence. Update this document when a gate changes; do not silently renumber or skip a gate.
