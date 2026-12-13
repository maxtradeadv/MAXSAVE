# MAXSAVE public Mining Monitor

## User experience

- `/monitor/` is a lightweight public dashboard.
- A public mining address is an optional read-only filter; no READ token, account, or manual worker registration is requested.
- It does not replay blocks or run RandomX verification in the browser.
- Chain height, issued atoms, and sampled network hashrate come from the node monitor snapshot. The browser labels this `node-reported` and does not claim independent ledger authority.
- Miner hashrate is a signed report, not proof of work, block acceptance, or balance.

## Device identity and reporting

- Desktop miners create a dedicated Ed25519 telemetry key in their node data directory as `public-telemetry-ed25519.key` (mode 0600).
- Browser miners create a separate non-extractable Ed25519 identity in IndexedDB.
- These identities are pseudonymous and are not derived from wallet keys or wallet addresses. Wallet-linked reports reveal a public address/device association; do not use private keys to look up statistics. Explicit peer-only desktop mode does not contact Cloudflare for telemetry.
- Updated desktop and browser miners submit a signed hashrate observation approximately once per hour.
- Reports include a bounded device-family label, rate, timestamp, network genesis, and a signature.
- Schema 2 reports include the public mining payout address and link that address to the pseudonymous device identity. This public association is self-reported, not wallet ownership proof. Schema 1 reports remain accepted. No private wallet key, hostname, IP address, or account identifier is included. The relay provider can still observe the connecting IP at the network edge; this application does not persist it in telemetry records.
- Reports are admitted with a small bounded challenge, signature verification, and one-report-per-hour identity limit.
- Each public relay retains up to 72 hourly samples (three days) and expires older worker records. A shared per-hour snapshot serves both global and wallet-filtered reads without rescanning the index for each visitor. Browser loads a fresh hashrate snapshot at most once per hour for the current wallet; chain statistics refresh separately every minute.
- Desktop and browser clients attempt delivery to both `mobile.maxsave.workers.dev` and `coin.maxsave.workers.dev`, continuing if one relay fails. The public monitor merges and deduplicates reports from both available relays; delivery is best-effort, not a consensus guarantee.

## Limits and rollout

- No per-device registration is required, but a device must run a miner build that includes this reporter before it can appear. Older miners cannot be discovered magically.
- Device labels are self-reported platform families; they are not hardware attestation.
- Public hashrate is miner-reported and may be inaccurate or fabricated. It must never be used for consensus, difficulty, reward, wallet balance, or block acceptance.
- Per-device block/reward attribution is separate and must be based on signed device claims reconciled against the active chain. The public hashrate list alone does not establish who earned a block.
- The public telemetry relays are optional monitor infrastructure. Their availability does not affect mining, block validation, wallet state, or consensus.
- Deploy neither Worker until the mobile and coin Worker CI, browser smoke, Python tests, and physical-device failover checks pass.
