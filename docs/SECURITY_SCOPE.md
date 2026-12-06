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

## Balance integrity and wallet authorization review

A block that changes a signed recipient or increases its outputs without
matching inputs is rejected even when it meets the test work target.
The regression reopens the SQLite store after rejection and checks that
the tip and ledger are unchanged. The original signed payment is then
accepted. The loopback wallet also rejects transfers with an invalid
password, missing session token or foreign browser origin. The wallet
test compares status before and after these rejected requests.

### Remaining exposure

- **Wallet files and passwords.** New and re-encrypted wallets use
  Argon2id with 64 MiB of memory, three iterations, four lanes, and a
  fresh salt to derive an AES-256-GCM key. Legacy PEM wallets retain their
  original password protection until re-encrypted through a password
  change. A copied `wallet.pem` can still be used for offline password
  guessing, so use a strong password. An old backup remains usable
  with its original password after a password change. Treat backup
  protection and key rotation after suspected exposure as separate work.
- **Local device integrity.** The local wallet trusts address metadata
  and software on the host. A fingerprint in `wallet-public.json`
  identifies the encrypted file but does not authenticate the address
  stored beside it. If local files or the wallet app are untrusted, the
  browser can show a misleading address or balance. Verify a reward
  address against a trusted copy before mining. A node with a clean
  checkout and verified chain can independently check the on-chain state.
- **Proof of Work and reorgs.** The current work target is a test fixture
  and the miner supplies a reward tier. A branch replacement can undo
  a formerly confirmed transfer. Independent review of reward selection,
  fork handling, and the production target remains open.
