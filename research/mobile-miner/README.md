# MAXSAVE Mobile Miner — research tracker

Goal: opt-in foreground CPU mining on mobile using the same RandomX v2 proof and Online network as desktop. [Mobile Miner](https://mobile.maxsave.workers.dev/) and [Monitor](https://mobile.maxsave.workers.dev/monitor/) are public previews. Builds use `main`.

| ID | Activity | Status | Acceptance |
|---|---|---|---|
| M01 | Inspect native engine, header, key and PWA policy | DONE | RandomX V2, 120-byte header, 32-byte epoch key, big-endian digest comparison; pinned upstream aaafe71322df6602c21a5c72937ac284724ae561 |
| M02 | Isolate mobile experiment | DONE | Experiment began on `research/mobile-miner`. [PR #125](https://github.com/maxtradeadv/MAXSAVE/pull/125) consolidated the release source on `main`. |
| M03 | WASM light-mode build feasibility | DONE | Compile pinned upstream without native JIT or assembly; report unsupported floating-point semantics rather than alter proof |
| M04 | Native/WASM parity | INITIAL 8/8 PASS | Identical hashes for native vectors and varied headers, keys, nonces; include floating-point rounding edge cases |
| M05 | Safari worker benchmark | BROWSER CI PASS | Explicit user start/stop, one worker, memory and responsiveness; no hidden/background mining |
| M06 | Browser consensus verifier | PASS CI | Header, ledger, reward, difficulty, work, and signed transaction parity. |
| M07 | Mobile job and submission | PASS CI | Candidate construction, local validation, submission and offline outbox exercised in browser fixtures. An accepted public-chain block originating on a physical phone remains open. |
| M08 | Wallet address and verified balance | IMPLEMENTED | Miner accepts a public 64-character hex reward address. Monitor accepts legacy hex and valid `msv1…` transfer addresses. Signing stays in Wallet Online. |
| M09 | Real iPhone 12 test | PARTIAL | Operator reports online and cached offline hashing in Safari and Home Screen. Sustained thermal and memory testing remains open. |
| M10 | Android and desktop interop | PENDING PHYSICAL TEST | Android device evidence and a transfer independently verified across both clients remain open. |
| M11 | Public preview deployment | LIVE | Static assets and relay verified. Formal release gates tracked in [MASTER-TRACKER.md](../../MASTER-TRACKER.md). |

RandomX uses dynamic floating-point rounding modes. The current build uses SoftFloat for exact parity with native vectors. Light mode needs roughly 256 MiB for the cache plus VM/runtime overhead. Use the [physical iPhone baseline](OPTIMIZATION.md) for device measurements.

Initial scope: isolated research only. No changes to genesis, rewards, existing wallet, relay, production PWA or difficulty.

## Early feasibility evidence
SoftFloat-backed WASM matched all eight native RandomX V2 diagnostic hashes in run 45760127465. Browser smoke tests and a bounded opt-in benchmark package went to CI at this stage.

Browser CI passed Chromium (2.44 H/s) and WebKit (2.31 H/s) on GitHub runners in run 45767013080. Header parity passed 2,100 Python reference vectors in run 45779380165 using mock proof to isolate header rules. Integrated proof and ledger coverage followed in [later CI](https://github.com/maxtradeadv/MAXSAVE/actions/runs/47935732065).

## Integrasi pihak ketiga

Lihat [Mining Mobile Kit](KIT.md) untuk build mandiri, kontrak gateway, dan verifikasi penerimaan blok.

## Independent gateway failover

Configure the preview package's `GATEWAY_BASES` in `gateways.mjs` with one
to four endpoint bases. Use `/api/v2/` and `/backup/api/v2/` when a private
same-origin proxy serves both routes, or specify independent HTTPS bases
ending in `/api/v2/`. An
independent gateway must allow the PWA origin through CORS on status, block,
and mempool reads and on JSON block submission.
The miner validates the network identity before using a gateway, omits
credentials, and rejects redirects. On a retryable failure it tries the
next configured gateway. A block submission that receives HTTP 507 also
switches when there is an alternate gateway. Block pagination restarts at zero, and the
session stops writing to the original gateway's frame cache after failover.
Every accepted frame still passes existing local proof and ledger checks.
After an uncertain block submission the miner resynchronizes before
attempting another candidate.

The shipped configuration uses the existing same-origin route. Failover
requires the operator to configure reachable independent endpoints with
compatible block history. This change covers miner transport while the PWA
is open. Installation or recovery during an origin outage and cross-host
gateway acceptance require separate verification.

### Activating the iMac gateway for the public Worker

The Mobile Worker can advertise `/backup/api/v2/` when its
`IMAC_RELAY_URL` and `IMAC_RELAY_TOKEN` variables are configured. It
attaches the token server-side. The browser keeps using same-origin requests
and independently checks the alternate's genesis and block proofs.

Run `python3 imac-relay-bridge.py install` on the relay iMac. The installer
checks the Online journal on loopback port 18444 and starts a separate
LaunchAgent. Tailscale Funnel on port 8443 exposes the authenticated bridge.
The existing private Tailscale Serve route continues to serve desktop peers.
Before publishing an updated Worker, run the installer with the Python
interpreter already recorded in the LaunchAgent. It updates the script and
restarts the existing job only if the script changed.

Use the reported HTTPS origin for `IMAC_RELAY_URL`. Set
`IMAC_RELAY_TOKEN` as a Worker secret from
`~/.maxsave-mobile-relay-bridge/relay-token`. Verify the HTTPS backup status
and confirm that its genesis and verified height match the expected archive.
The backup gateway also serves branch and block lookups and forwards signed
transaction packages. The iMac validates and persists submitted blocks using
the same RandomX and ledger checks as desktop. The desktop launcher uses this
public fallback when Coin is unavailable. Explicit peer lists still use the
operator's endpoints. The packaged Coin guide is also available at
`https://mobile.maxsave.workers.dev/guide/` after the Mobile deployment.

### Opening the installed dashboard during an origin outage

The mobile package registers a service worker that caches the dashboard,
JavaScript modules and RandomX WASM as one versioned set. The worker checks
packaged asset digests during cache installation. Open the PWA
online first so the cache can finish installing. Until its cache is evicted,
the dashboard can reopen even if its origin cannot serve files. API
requests continue over the network, so mining still needs a reachable
configured gateway. New installations on a different device still need
a reachable distribution origin. Configure alternative gateways before
packaging, so the service worker's asset revision covers the actual settings.

The browser acceptance test serves the package and the backup API on
different loopback origins. After the package origin returns HTTP 503,
it reloads the dashboard, completes a CORS-enabled HTTPS handshake and
reads the backup journal from cursor zero. CI also compares a hash from the
cached RandomX worker against a native test vector. The loopback gateway
fixture has an empty journal and uses a temporary test certificate.

### Mining on the verified local branch during a disconnect

After the dashboard has verified a nonempty chain, a temporary relay outage
can leave foreground mining running on the local branch. The browser
persists candidates in a bounded IndexedDB outbox. On reload it revalidates
the cached relay frames and candidates with the existing RandomX and ledger
rules. A fresh install still needs an online sync before it can mine offline.

When connectivity returns, the miner verifies new relay blocks, sends saved
candidates in parent-first order, and clears each pending entry only after
its echoed block is accepted and cached locally. The existing cumulative-work
rule picks the active branch. Local rewards remain provisional and the relay's
cache acknowledgement is not finality. Offline mining pauses if the durable
queue reaches its cap. Background mining remains disabled. The public
`mobile.maxsave.workers.dev` origin and its existing same-origin relay remain
the default. This feature does not change relay history capacity.

### Faster replay with locally authenticated proofs

After the installed dashboard has verified a block, it can store the
locally computed RandomX digest in IndexedDB. The record is authenticated
with a non-extractable Web Crypto HMAC key generated in that browser.
The tag binds the digest, exact header, RandomX key, genesis, and the build
fingerprint of the bundled proof engine and consensus files. The installed
service worker keeps those assets on a consistent integrity-checked version.

On reload, the miner still replays ledger rules and cumulative work. It skips
RandomX recomputation only for authentic cache hits. Missing, invalid, or
incompatible records use the normal proof worker. The first run after adding
this feature still needs to populate the cache. Clearing browser storage
removes the benefit. This cache is an optimization within the trusted PWA
origin; it cannot protect against code executing with that origin's privileges.

The browser regression now checks offline outbox recovery and zero startup
proof computations on a subsequent cached reload. Its proof worker is a test
fixture. Native/WASM digest parity is exercised separately.

### Resume from authenticated local chainstate

After synchronization, the dashboard saves a bounded authenticated checkpoint
of the verified branches, ledger and relay cursor. Reopening the installed
PWA can restore this state and process only newer cached and relay blocks.
It does not need to replay the cached prefix or recompute its RandomX proofs.
Pending offline candidates still run through the usual local validation.

The checkpoint authentication binds the network, proof/consensus build and
relay identity. Its format has an independent version, so installing this
change keeps compatible proof records from the previous release. Missing,
altered, incompatible or oversized checkpoints fall back to the existing
replay path. The first session after installation still needs to build and
save a checkpoint. As with the proof cache, this is local to the trusted PWA
origin, not remote chainstate or a substitute for first-time full validation.
