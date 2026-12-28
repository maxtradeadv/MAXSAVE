# Community peer resilience

Scope is the Python research client and archive follower. The native engine,
block format, consensus, wallet, browser UI and Cloudflare routes are unchanged.
No keyholders, voting system or minimum peer count are introduced.

## Routing and recovery

1. Automatic discovery groups the actual HTTPS status socket by IPv4 /16 or
   IPv6 /32. IPv4-mapped addresses use IPv4 grouping. Diversity is a preference.
   CDN edges can hide common ownership or group independent nodes together.
2. The existing local hints file can retain two recently verified endpoints
   for seven days. Other hints expire after 15 minutes. Restart requires fresh
   status and local verification before promotion. A URL never authenticates a chain.
3. A healthy status gets a trial slot. Only a locally checked tip earns preference.
   The bounded in-memory history expires after two hours. Manual seeds remain explicit.
4. Compare locally accepted entries by cumulative work. A peer's reported work
   and the number of peers agreeing with it have no authority. Normal journal
   validation and fork choice remain in charge.
5. A checked tip more than two heights behind the local head loses preference.
   This is a routing heuristic. A slow block interval alone proves nothing.
6. On archive startup compare authenticated progress against the local candidate
   and segment boundary. Prefer greater verified work and require the staging
   rows needed for recovery. A full disk rollback including all records and the
   secret cannot be detected by this comparison.
7. Keep three automatic slots, with up to two preferred. Rotate the trial order
   every ten minutes. Interleave directories, offers and peer lists under the
   existing eight-status budget. A healthy primary still allows one synchronous
   community locator page every 30 minutes when peers exist. A timeout may delay
   that sync. No extra periodic Coin or iMac backup polling is scheduled.
8. Two wrong-network or inconsistent frame/link responses trigger a local
   15-minute cooldown, doubling to a day. A subsequent verified response clears
   the penalty. Timeouts alone do not trigger it. Penalties are memory-only.
9. Fewer than two observed subnet groups signals limited diversity.
10. Under concentration the locator probe interval drops to ten minutes.
    Rediscovery and rotation continue. An isolated miner can continue with one
    reachable peer. If every reachable source withholds data, the miner cannot
    guarantee discovery of a better branch.
11. For successive 10,000-block archive segments rotate the initial download
    source. Retry other peers with the same trusted parent and tip. This does
    not establish the validity of a catalog supplied by a stranger.

Browser JavaScript cannot identify the TCP peer subnet. The current browser
uses the existing Coin and backup paths with local branch validation and
separate cursors. Both paths can share an origin. The existing four-base
configuration limit does not imply four independent sources. No new public
URLs are provisioned here.

## Archive upgrade from ed2816c

Stop the old writer before switching versions and keep a private backup of the
archive root including its chainstate key. Restart with the same native binary.
The service and direct follower check the exact changed source files against
the transition manifest, reconstruct the old fingerprint and authenticate each
old slot and receipt before resealing in one SQLite transaction. Unrelated
source, configuration or native changes invalidate old MACs. Never delete the
root to work around an authentication failure. Downgrading requires the backup.
This transition covers archive records only. Ordinary miner caches may need
revalidation after a rules fingerprint change.

## 12. State commitment study

Today a local receipt identifies a previously audited state. It cannot prove a
new peer's snapshot to a first-time miner. Retain release checkpoints and
independent historical replay. A future consensus proposal could commit to
post-block state in a versioned header or mandatory authenticated block field.
Specify a canonical account order, fixed encodings of balances and nonces,
issuance, all other consensus state, network, height and schema. Define empty
state, deletion, reorg undo, version transitions and snapshot size bounds.
A miner would verify the commitment against a locally validated header chain,
check the snapshot, then replay history independently. A matching commitment
alone cannot establish that every transition was valid or that no stronger
chain is hidden.

Before activation require matching Python and browser vectors across reorgs,
malformed and oversized snapshot rejection, CPU/RAM measurements on low-end
devices, migration and rollback plans, and separate consensus review. No
commitment or activation height is introduced in this change.


### Study decision

Retain the off-chain comparison for reconciliation of locally validated
states. The Python rolling audit and browser validator agree on the height
60 fixture. The check includes the network anchor, tip and serialized
ledger state. Keep the signed release checkpoints and historical replay as
the release workflow. Header or block changes belong in a separate proposal
with the compatibility and review criteria above.
