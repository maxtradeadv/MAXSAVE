# Security scope for the local prototype

MAXSAVE currently tests block validation, branch-local transaction
authorization, conservation, capped issuance, and checkpoint recovery.
A valid signature authorizes a spend of its specified output. A reorg can
replace that spend with a conflicting valid one. The cumulative-work
rule accepts a competing valid chain with more work, so transaction
confirmation depends on control and distribution of available hash power.

The loopback profile uses SHA-256d test work and caller-chosen reward
tiers. Production PoW, difficulty adjustment, reward randomness, and
public peer rules remain open. CPU benchmark results measure particular
implementations on one class of host. They do not bound future specialized
hardware, outsourced capacity, or the concentration of mining power.
An attacker with sustained majority work can reorganize or censor valid
transactions under a cumulative-work rule. Validating nodes still enforce
signatures and issuance constraints against every candidate branch.

Before a public network, measure relative mining and verification costs
on multiple hardware classes, specify delayed reward randomness and its
fork behavior, and independently review consensus and key handling.
Ed25519 is not a post-quantum signature scheme. If cryptographically
relevant quantum hardware is within the threat model, treat signature
migration and the separate effects on PoW as explicit design work.

The local signed-workload benchmark covers restart, replay and state
conservation under one bounded load. Its reorg regression checks competing
signed spends. Neither test establishes public-network security.

## Founder privileges and issuance

The local and isolated testnet genesis profiles start with no spendable
outputs. The first block names a miner and leaves issuance at zero. Later
blocks settle capped rewards to the miner named by the preceding block,
regardless of which wallet that is. Validation has no separate founder
address, administrative signing key, or path to override a spend signature.
Test cases check both genesis profiles, swap ordinary reward recipients,
reject a spend signed by a non-owner, and enforce zero new issuance once
the cap is reached.

A wallet operator still decides which software to run. A future mainnet
specification must preserve these properties and receive independent review.
In the prototype, the caller can select the reward tier. The cap tests
verify the issuance limit, while fair distribution and production reward
selection remain separate research work.
