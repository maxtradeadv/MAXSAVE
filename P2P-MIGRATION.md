# MAXSAVE decentralized v2 migration

Goal: independently validated desktop peers, Cloudflare optional, mobile via multiple gateways. Existing genesis, RandomX, reward, difficulty, fairness and supply remain unchanged.

Phase A: bounded peer client, explicit peer URLs, independent cursors, validation through existing journal, multiple-source package retrieval and publish acknowledgements. Not yet a listener or automatic discovery. HTTP allowed only on loopback; HTTPS for configured remote endpoints. No untrusted advertised URL auto-dialing (SSRF/privacy risk). Acknowledgement is not confirmation.

Phase B: full node service exposing validated raw history, bounded request admission, independent peer synchronization and transaction gossip; bootstrap seeds plus peer exchange with address policy, diversity and eclipse resistance; no wallet/private-key API exposed. Integrate miner and wallet with optional relay and offline recovery. Mobile gateway failover with existing browser proof validator. Do not announce pruned history as complete.

Phase C: disk-backed branch state, authenticated local incremental resume, metadata indexes, safe pruning and archival peers. First installation requires independent verification unless separately specified cryptographic proof exists. HMAC is local trust only. No fixed block-count target: eight million was an illustration, not a benchmark requirement. Test normal restart work proportional to new blocks, bounded resident storage and growth over representative sizes. Preserve existing safety limits until replacements are validated.

Five release gates: Security (independent review, bounded peer protocol and malicious peers); Instant Resume (wallet/miner/mobile recovery and reorg); Scalability (incremental startup and resource growth, no arbitrary history target); Transaction E2E (signed payment between independent nodes, actual RandomX and wallet receipt); Stability (real devices, relay outage, reconnection). Existing regressions remain mandatory. No deployment until gates pass. 
