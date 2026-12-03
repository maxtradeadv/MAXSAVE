# MAXSAVE decentralized v2 migration

Goal: independently validated desktop peers, Cloudflare optional, mobile via multiple gateways. Existing genesis, RandomX, reward, difficulty, fairness and supply remain unchanged.

Phase A: bounded peer client, explicit peer URLs, independent cursors, validation through existing journal, multiple-source package retrieval and publish acknowledgements. Not yet a listener or automatic discovery. HTTP allowed only on loopback; HTTPS for configured remote endpoints. No untrusted advertised URL auto-dialing (SSRF/privacy risk). Acknowledgement is not confirmation.

Phase B: full node service exposing validated raw history, bounded request admission, independent peer synchronization and transaction gossip; bootstrap seeds plus peer exchange with address policy, diversity and eclipse resistance; no wallet/private-key API exposed. Integrate miner and wallet with optional relay and offline recovery. Mobile gateway failover with existing browser proof validator. Do not announce pruned history as complete.

Phase C: disk-backed branch state, authenticated local incremental resume, metadata indexes, safe pruning and archival peers. First installation requires independent verification unless separately specified cryptographic proof exists. HMAC is local trust only. No fixed block-count target: eight million was an illustration, not a benchmark requirement. Test normal restart work proportional to new blocks, bounded resident storage and growth over representative sizes. Preserve existing safety limits until replacements are validated.

Five release gates: Security (independent review, bounded peer protocol and malicious peers); Instant Resume (wallet/miner/mobile recovery and reorg); Scalability (incremental startup and resource growth, no arbitrary history target); Transaction E2E (signed payment between independent nodes, actual RandomX and wallet receipt); Stability (real devices, relay outage, reconnection). Existing regressions remain mandatory. No deployment until gates pass. 

## Mandatory Cloudflare shutdown gate

Run isolated tests without any Cloudflare endpoint configured; do not shut down the live service. Loopback peer service now exposes bounded raw journal pages and accepts candidates through existing validator; signed package admission uses existing ledger validation. Synthetic proof fixture verifies bidirectional HTTP block exchange only. Real RandomX independent peer payment, mining integration, wallet basket confirmation, discovery with no centralized dependency, remote HTTPS peers, mobile alternative gateways, network partition/rejoin and archive recovery remain mandatory before release. Public listener is not enabled; loopback only until security review. No automatic dialing or peer advertisements yet.

## Progressive delivery

CI PASS alone is not production security approval. Isolated staging packages may be distributed after component CI and targeted security checks; public preview requires integration, migration, rollback and security review. Mainnet requires all five gates. Never expose the research loopback listener publicly or point an isolated fixture at live Coin storage. Existing live preview unchanged.

Opt-in desktop miner integration: --peer URL (repeat), --no-cloudflare requires at least one configured peer; legacy defaults remain unchanged. No configured peer mode full-history re-upload at startup. Blocks are durably accepted locally; delivery acknowledgements are not confirmation. If all peers fail, pause new mining jobs until a bounded sync reports caught up. Remaining: durable outgoing block retry, independent serving node CLI and miner journal concurrency, peer identity / history reconciliation, automatic discovery, wallet/mobile integration. No claim of operational public P2P yet.

## Compromised relay and software integrity gates

A relay compromise must never authorize invalid proof, modified payload, altered reward, fake signatures or supply. Test against actual journal and native RandomX before release; synthetic tests only cover transport and validator paths. Relay can still withhold or censor. PWA origin compromise is distinct: same-origin JavaScript checks and server-provided hashes cannot authenticate hostile code. Require independently verified signed distribution with trust anchor outside Cloudflare, independent mining payload/receipt verification, and separation of app delivery from relay. No developer key with ledger privilege. 

Local daemon: engine-v2/peer_daemon.py --native PATH --data-dir SEPARATE_STAGING_DIR --port 18444. Loopback only, independently verifies native proofs; no automatic discovery or outbound synchronization yet. Use only isolated data. Staging packaging moved into existing general CI after both Python and PWA jobs; standalone failed workflow disabled. No public deploy.

## CI recovery and peer archive lookup

Restore the last working general CI workflow verbatim; remove reliance on failed artifact workflow. For local staging source use the immutable GitHub commit ZIP only after general CI passes, verify commit identity through Git, and run CLI smoke tests and targeted security review before physical use. This is not a signed release or a hosted deployment. Daemon can periodically pull explicit peers with bounded page counts using its single journal owner; indexed block lookup by ID exposes locally accepted history. No automatic peer discovery yet; reciprocal polling may time out and recover, not a production scheduler. Public Internet listener remains disabled.

## Operator seed discovery foundation

Daemon reloads a bounded local JSON seed file during polling; desktop miner loads it at startup. Configured HTTPS endpoints and loopback HTTP only, no redirects or remote advertised addresses. Last valid daemon configuration retained on malformed reload. This is operator-controlled bootstrap, not autonomous public peer exchange, DNS discovery, NAT traversal or eclipse resistance. Those remain open. No consensus or deployment change.

## Wallet peer mode

Opt-in launcher accepts --peer, --peer-seeds and --no-cloudflare for wallet or miner. Wallet sync uses existing independently validated journal, invalidates readiness before peer sync, retains existing password-bound signing and basket reservation/reconciliation. Signed packages published to configured peers; acknowledgement never confirms payment. Legacy default unchanged. Peer-mode cursors are in memory and replay on worker reopen; authenticated persistent state and remote withholding protection remain open. Real payment E2E not yet verified. Native engine distribution may still use GitHub, not Cloudflare. No live deployment.

## Persistent peer transport resume

Store accepted per-URL sequence and block ID only after durable journal acceptance. On client restart, reload only a boundary present in locally replayed verified state; request the exact remote boundary and compare full bytes, ID and parent. If missing or mismatched, restart that source at sequence zero. Network failure leaves retry possible. This saves redundant network history downloads but does NOT skip local proof replay; a malicious peer may withhold history or misrepresent completeness, and replacing/reordering earlier rows with unchanged boundary cannot be detected by this check. Persistent authenticated chainstate and robust peer generation/locator reconciliation remain open. No consensus edits.

## Genchi Genbutsu: real native device run

Run `python engine-v2/genchi_real.py --threads 2` from an isolated checkout with dependencies installed. Uses pinned native executable, real MAXSAVE genesis/target/reward rules, actual RandomX mining, independent receiver process over loopback, ephemeral generated wallets, real signed one-atom payment via remote mempool and basket, receiver shutdown/restart and durable delivery. No Cloudflare calls or live wallet directories; initial engine download may contact GitHub. Temporary data removed on exit, JSON GENCHI REPORT printed even on run failure. Optional --fast requires sufficient free memory. Default proof budget 12 blocks and cooperative 1800 seconds; random reward/PoW may exhaust budget, not evidence of a consensus failure. This is a real local device integration run, not proof of cross-network NAT, iPhone behavior, public-chain payment, or full security certification. Do not expose the loopback peer publicly. Preserve existing consensus. No automatic execution in CI or deployment.

## Physical trial countermeasures

MacBook initial run reached verified engine preparation, independent loopback service and active native process (154.6% CPU, 1.6% memory, elapsed 5m40s reported by user). No mined block or payment evidence yet. Added native job preparation/ready indicators, bounded 32-hash progress slices, actual average H/s and total attempts, probabilistic mean block time (not ETA), proof verification, publication and outage recovery stage logs. Peer status now advertises local journal sequence; a smaller advertised sequence resets in-memory transport cursor, and empty pages below advertised count are not treated as caught up. Metadata is untrusted and cannot authorize a block; malicious withholding or same-length replacement remains unresolved. Existing trial can continue on its immutable checkout. No consensus or live deployment changes.

## Shared verified engine cache

Physical MacBook download failed at hostname resolution, then succeeded via browser ZIP. Reuse release-digest-scoped per-user cache or official named ZIP in Downloads, with existing pinned SHA-256 checked before extraction and comparison of executable bytes on every ensure_native call. Atomic cache writes; best-effort shared cache; never accept a bare existing executable or mutable checksum sidecar as trust anchor. Offline bootstrap still requires at least one authentic archive. No consensus changes. Existing trial remains on prior checkout.

## Desktop replay groundwork

Verified disk index exposes header-only metadata for active path enumeration and median emission timestamps, avoiding unnecessary UTXO reconstruction on those walks. Full Entry/state API and existing ancestor behavior remain unchanged. Peer-mode desktop miner uses existing scratch disk index (legacy online mode unchanged). All proofs are still replayed on restart; this is not persistent authenticated chainstate or instant resume. No consensus rule changes intended; CI parity required. MacBook Fast Mode physical log showed 325.56–329.73 H/s, versus about 3 H/s light; no independently accepted block yet reported.

## Experimental authenticated proof replay cache

Opt-in --verified-proof-cache on desktop miner and peer daemon. Uses local randomly generated secret, HMAC over executable digest, exact RandomX key and header bound result. Invalid entries fall back to native hashing; changing native executable changes cache namespace. Full journal replay still validates header, target, branch, reward and transactions. No network checkpoint or developer key. Threat model limited to cache database tampering without access to key; same-user compromise, executable replacement, whole-directory rollback and cache storage growth remain open. Default off; not yet an authenticated persistent UTXO chainstate or instant startup. No live deployment.

## Cross-device physical trial via private SSH transport

The loopback E2E passed on MacBook (six blocks, payment, outage recovery). Remote mode of genchi_real.py accepts --remote-peer, checks that the receiver reports the correct genesis/emission and an empty journal, mines with the same consensus, independently validates remote block acknowledgements and tip/height/issuance, tests signed payment, and reports PASS_REMOTE_PAYMENT_ONLY. Remote restart is deliberately not automated; the operator controls the other host. Use dedicated disposable directories, never point at production or an existing wallet. Remote endpoint metadata is not a cryptographic proof of isolation; operator must ensure isolation. Keep peer daemon bound to 127.0.0.1. For two physically separate machines already connected through a trusted private network (e.g. existing Tailscale), enable Remote Login on receiver only for authorized user and use standard SSH host verification. On receiver run from checkout after ensure_native(): python engine-v2/peer_daemon.py --native ./maxsave-rx-light --data-dir ./genchi-remote-empty --port 18444. On source establish ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18445:127.0.0.1:18444 USER@RECEIVER_PRIVATE_HOST (verify host key). In another terminal run python engine-v2/genchi_real.py --remote-peer http://127.0.0.1:18445/api/v2/ --threads 2 --fast --seconds 7200. No public listener, no Cloudflare, no consensus changes. SSH is a temporary authenticated transport for physical testing, not the final decentralized discovery/NAT solution. Daemon logs sync tip changes. Cross-device trial not yet performed.

## Native WiFi phase 2 (experimental)

No VPN or SSH required on trusted private LAN. Receiver binds only explicit RFC1918 IPv4 interface, accepts only explicitly configured client IPv4, no upstream peers in LAN mode. Source harness --lan --remote-peer http://RECEIVER_IP:18444/api/v2/ enables literal RFC1918 HTTP endpoint only. Default loopback/HTTPS policy unchanged. Use disposable research directories, trusted home WiFi, no router forwarding, no production wallet. IP filtering is not cryptographic authentication; traffic is plaintext and local adversaries can spoof/withhold. All block proofs/transactions independently validated. Automatic discovery, public transport hardening and NAT traversal remain open. Remote outage not automated. Actual WiFi trial pending.

## Historical migration: survivor continuity (#60/#62, #41/#48)

Gap found: current online peer miner blocked indefinitely whenever all configured peers were unavailable, despite historical surviving miner recovery and passing Genchi harness. After one successful initial bounded sync, continue mining the independently validated local branch during partition, label rewards provisional, keep durable outbox and retry peers every five seconds. Initial bootstrap still fail closed, including after process restart; offline restart from validated local state remains open. On reconnect existing cumulative-work validation selects branch, outbox flush remains bounded, legacy cloud-only path unchanged. A partition may create losing branches and reorgs; no finality guarantee. No consensus rule changes. Targeted check: online miner partition/rejoin behavior (not repeat old WiFi connectivity or standalone harness). CI pending.

## Integrated full-node groundwork

Opt-in desktop miner --serve-peer PORT with --no-cloudflare and explicit upstream peers. Same journal owner and verifier serve bounded peer requests between mining slices, including during initial bootstrap waits. Local incoming signed packages participate in candidate assembly through existing validated_packages; no wallet keys exposed. Listener loopback-only; public listener hardening, peer-first default, autonomous discovery and full gossip remain open. Initial sync still required, offline restart not addressed. Synchronous inbound requests and upstream I/O can stall mining; bounded request concurrency and fairness needed before internet exposure. Shorter 32-hash slices only in integrated mode. No consensus change, no live deployment. CI and targeted integration verification pending.

## Offline restart migration (#62)

Opt-in --resume-offline with --no-cloudflare and explicit peers allows desktop miner restart from nonempty independently replayed local journal even if all peers unreachable. Empty genesis-only journal fails closed; corrupt block replay fails before mining. No remote ledger state or marker used. Default initial sync retained. Reconciliation uses existing cumulative-work rule, rewards provisional. Launcher forwards --resume-offline, --serve-peer and --miner-data-dir for miner mode. Native engine must already be installed or verified archive available; no claim of instant startup (full replay remains), default peer-first discovery or physical offline restart verification. No consensus change or deployment. CI pending.

## Peer-first configured routing

Desktop launcher and miner use configured operator peers only by default when present. Cloudflare is no longer automatically appended; --cloud-gateway explicitly adds the legacy gateway. --no-cloudflare conflicts with that flag. Unconfigured legacy preview retains its existing cloud-only path until independent bootstrap infrastructure exists. Explicit user-supplied endpoints remain operator responsibility; this is not automatic discovery or failover prioritization. Offline resume and integrated listener reject the known legacy gateway. No consensus, deployment or merge changes. CI pending.

## Persistent local bootstrap configuration

Desktop wallet and miner automatically read operator-managed peer-seeds-v2.json in wallet data directory if no explicit --peer/--peer-seeds override. Existing bounded seed validation, configured peer-first policy and optional gateway preserved. A present empty or malformed default list fails closed, not silent Cloudflare fallback; absent file retains legacy preview compatibility. No fabricated public seeds, remote address auto-dialing or learned peer persistence. This is configuration-based bootstrap, not autonomous discovery. Independent public seed operators and secure peer exchange remain required. Targeted unit coverage for default loading, explicit override, missing/empty/malformed list and gateway opt-in. No consensus or deployment changes.

## Bounded missing ancestor recovery

Peer sync can request missing ancestors by exact block ID from existing configured sources, max 8 missing ancestors and 16 total lookup requests per sync, reconstruct parent-first, independently validate every accepted block using existing journal and consensus. No automatic remote URL dialing, no cursor advancement for rejected child. A valid ancestor may remain accepted if a later child fails; no atomic batch promise. Deep gaps still require normal sequence sync; full locator reconciliation, multi-peer propagation and public hardening remain open. Synthetic targeted regression only; no consensus changes or deployment.

## Per-peer durable block delivery

Configured miner peer mode records acknowledgements separately by endpoint in SQLite. Bounded oldest-first retries per endpoint, independent failure handling, retained across restart; remove pending outbox row only after all currently configured endpoints acknowledge. Configuration changes discard obsolete pending ack records; previously completed deliveries are not automatically re-enqueued for newly added peers, which require history pull. Ack is not finality or proof of persistent remote storage. Offline endpoints can retain outbox entries; bounded storage/expiry policy, transaction gossip, branch locator and public discovery remain open. Targeted synthetic two-peer restart test, no repeat physical connectivity trial. No consensus changes or deployment.

## Validated pull mempool gossip

Reuse existing public mempool canonical encoding and independent transaction validator. Integrated miner and standalone peer daemon import signed packages from configured peers into their local served mempool; integrated miner also exposes its own durable basket packages. Each imported package independently validated against current tip, deduplicated by package ID, bounded 64 packages/one-hour expiry, pruned when spent or invalid on current branch. No remote signing, no new consensus rules. Pull propagation depends on configured graph and polling; no autonomous discovery, no persistent remote mempool, no durable per-peer transaction acknowledgements. Synchronous validation/network polling and repeated package validation may be expensive; public listener remains restricted. Targeted synthetic package regression added. No deployment.

## Branch locator foundation (historical PR #17)

Independent service advertises branch_locator and serves bounded active suffix pages from a common sparse hash locator (max 12 IDs, 8 blocks). Client optionally fetches one page before regular journal sequence synchronization; independently verifies parent linkage, block ID and existing consensus. Never advances journal sequence based on a locator. Legacy endpoint remains compatible. Current sequence sync still transfers overlapping data and is needed for side branches, so this is NOT complete bandwidth optimization or replacement of archive sync. Deep competing branches may require sequence replay; no trusted remote tip, no consensus changes. Targeted HTTP synthetic proof regression added, public hardening and release pending.

## Authenticated UTXO snapshot codec foundation

Local-only bounded canonical snapshot codec binds UTXO state to genesis, exact block tip, caller-supplied validation rules digest and 32-byte local secret; checks height, integer amounts, owner encoding, maturity bounds, duplicate coins and conservation. Explicit local secret trust model, not proof against hostile same-user process or whole-store rollback. Not integrated into journal startup; no bypass of full independent replay. Snapshot cap 16 MiB is research safety limit, not production scalability target. Persistent storage, atomic commit, trusted rules fingerprint, authenticated branch metadata and incremental recovery remain open. Targeted synthetic codec test added, no consensus changes or deployment.

## Atomic local snapshot store foundation

Separate local SQLite snapshot store with synchronous FULL, atomic replacement, random local key, context-bound HMAC and conservative source/native executable fingerprint for cache invalidation. Save from independently validated journal only; load requires caller-provided expected genesis, tip and height. Failure returns no usable state for malformed rows; store initialization/key failures are explicit. Tests cover reopen, interrupted replacement, fingerprint mismatch and tampering. Not integrated into startup or block commits; no authenticated branch metadata, journal-prefix authentication, rollback defense or incremental replay bypass. Fingerprint is not signed binary authenticity. Full replay remains mandatory. No consensus or deployment changes.

## Authenticated journal binding groundwork

Bound snapshot mode atomically saves a HMAC commitment to exact ordered raw journal bytes, local chain identity, verified branch metadata including cumulative work, all side branches, entry count and active tip. Audit load requires an already independently replayed journal; alteration of a side-branch payload invalidates the binding. Unbound saves clear binding. Targeted regression added. Streaming digest still reads full journal; authenticated branch index restoration, incremental prefix extension, startup integration and rollback protection remain open. No replay bypass, consensus change or deployment.

## Experimental integrated branch checkpoint

Opt-in ResearchJournal(checkpoint=(local_secret, rules_digest), disk_index=True) saves an authenticated copy of the verified branch metadata, UTXO deltas and jump index plus active UTXO snapshot in the same SQLite journal. Explicit save_checkpoint() required. Restore authenticates ordered raw prefix and every copied index row before installing temporary index, then independently validates suffix. Invalid tag falls back to full replay. No CLI integration, automatic saves, public release, rollback defense or protection against same-user compromise. Still reads full saved prefix and index at startup, duplicates index storage and uses 16 MiB active snapshot cap; not constant-time instant resume. Caller is responsible for trusted local key and rules fingerprint and exclusive writer. Targeted synthetic regression only; no consensus change.

## Opt-in runtime secure resume

--secure-resume in online launcher, miner, daemon and wallet connects local random key/fingerprint to authenticated branch checkpoint under writer lock. Save after 32 newly journaled entries and clean context exit (including KeyboardInterrupt), fallback full replay on invalid checkpoint. Cache write errors do not undo a durable block; failed attempts rate-limited by sequence. Existing defaults unchanged. Wallet shutdown worker join remains one second and may not finish saving; periodic checkpoint bounds normal crash loss, not full crash guarantees. Snapshot still reads entire prefix and copies index; no constant-time startup or unbounded scaling claim. No deployment/consensus changes. Targeted automatic checkpoint regression added.

### Default authenticated resume for desktop miners

Desktop miners using the default Cloudflare relay or configured independent
peers enable the authenticated local checkpoint by default. A first run with
an existing journal creates a checkpoint after verifying the journal. On a
later run, the miner authenticates the saved prefix and verifies the blocks
added after it. A missing or invalid checkpoint triggers a full local replay.
The miner still checks the relay or peer for newer blocks. The default relay
mode can start offline with a nonempty verified local journal. To start
offline with independent peers, use `--resume-offline`.

Use `--no-secure-resume` to compare full replay. The existing explicit
`--secure-resume` still requires a usable local cache context. Use it to enable
checkpoints when combining configured peers with `--cloud-gateway`.

## Incremental wallet history (historical PR #68/#92/#93)

Session-local incoming history and receipt index caches bound to live chain identity, genesis and tip (incoming also address/limit). Unchanged tip avoids payload reads, append processes suffix only; reorg/reopen rebuild from verified active history. Incoming skips empty payloads before materializing parent UTXO. No persisted history trust or consensus changes. Receipt index still grows with transaction count, first load/reorg can read full history, and per-job reconciliation still runs. Targeted synthetic query-count regression added; no runtime benchmark or deployment.

## Failed payment lifecycle and history compatibility

Incremental history CI 45999087126 failed on four Python jobs because existing lightweight chain adapters lack _header_entry; retain full rebuild for those adapters rather than weakening existing regression. Failed local jobs no longer revive automatically when inputs reappear. Previously confirmed payments retain explicit confirmation provenance through reorg retries; actual on-chain inclusion overrides failed display state. Signed transactions already propagated cannot be revoked by a local failed flag; late inclusion remains possible, and failure is not network-wide cancellation. No consensus changes or deployment. Targeted regression covers restart and late inclusion. Legacy wallet race remains separate.

## Multi-block payment migration (PR #96)

Persist complete signed consolidation plan; select next bounded ordered package against independently validated active history, skipping only included transaction IDs. Wallet relay sends next package; miner derives read-only local branch projection (does not persist job transitions), final recipient transaction alone confirms payment. Existing reservation and failed-job behavior retained. Single transaction and per-plan 4096-step limits retained. Targeted fragmented full-balance/restart regression added. Reorg and cross-device lifecycle require integration review; prior signed relay bytes cannot be revoked. No consensus change or production deployment.

## Inbound absolute receive deadline (PR #46 migration)

Reuse historical PR #46 monotonic whole-frame deadline for current HTTP service. One five-second read budget covers request line, headers and body; each raw socket read uses remaining time, truncated POST rejected, aggregate request byte budget 106384. Validation and durable storage outside receive deadline. Deterministic partial-read and incomplete-request recovery regression added. Existing serial listener, loopback/private LAN restrictions and POST rate limits retained. Outbound HTTP total deadlines, public per-source resource quotas, validation CPU budgets, identity and independent public deployment remain open. Not public Internet readiness; no consensus change or deployment.

### Outbound transport deadline

The existing peer client applies one caller deadline per HTTP request across
connection setup, response headers, and body reads. The client interrupts a
connected socket when that deadline expires. System DNS and connection setup
may continue in a daemon thread, with at most one outstanding request per
configured endpoint in each client. Network failures trigger per-endpoint
backoff from one to 32 seconds. Requests still visit peers sequentially.
HTTPS retains system certificate verification, redirects are rejected, and
the response body remains capped at 800,000 bytes.

A loopback regression verifies that a response which sends bytes before each
socket idle timeout still reaches the overall deadline and that the next
configured peer completes synchronization. This test covers transport failover.
Public bootstrap, multi-operator operation, and mobile gateway failover require
separate integration evidence.

### Inbound request admission

The peer listener counts reads and writes separately in 60-second windows.
Each socket source can submit up to 192 reads and 24 writes per window. The
listener-wide limits are 512 reads and 32 writes. Requests exceeding either
limit receive HTTP 429. The bounded counters expire together at rollover.
The source is the socket peer address. When requests arrive through a reverse
proxy or a shared NAT, they can share that address and quota. This service
still serializes journal access. Public-facing connection concurrency and
proof-validation scheduling require separate work.

### Fresh journal bootstrap over multiple hops

The branch locator now reserves entries for older history on long chains while
keeping recent ancestors, genesis, and the existing 12-ID wire limit. This
gives a peer with an older shared tip more possible matches before falling
back to genesis. Sequence pagination and local block validation still apply.

The local integration regression creates an 18-block history containing a
signed payment, synchronizes an intermediate peer, then bootstraps a fresh
journal using only that intermediate peer. It compares tip, cumulative
work, issuance and spendable recipient balance, and counts verification
calls on the receiver. It uses a synthetic proof backend and loopback HTTP.

On 28 November 2026, the native Genchi harness also passed on one Linux x64
host with two separate loopback processes and no Cloudflare traffic. The
engine came from the release ZIP pinned by the wallet loader and its SHA-256
matched that pin. The harness mined six RandomX blocks, confirmed a signed
one-atom payment in block five, and delivered block six after restarting the
receiver. The final receiver tip was
`283748b2fd0af651da02bc52a3f19e70f91699ca04bc862886cfa88d584655fc`.
This complements the synthetic fresh-journal test. It does not verify
public-network discovery, remote HTTPS, or mobile fallback.

### Default bootstrap for the standalone peer daemon

The daemon reads and reloads the operator-managed `peer-seeds-v2.json` in
its data directory when neither `--peer` nor `--peer-seeds` is supplied.
Loopback endpoints that point to the daemon's own port are filtered. A
present default file with no usable endpoints is an error at startup.
The daemon retains its previous peers when a reload fails. Explicit
configuration still takes precedence and the restricted LAN trial does
not load upstream seeds.

### Native fresh-journal acceptance

The Genchi harness now performs a second check after the payment and, in
loopback mode, after the receiver recovers its outstanding block. It opens
an empty journal, pulls blocks over the peer API and verifies them with a
fresh native RandomX verifier. It compares the tip, height, cumulative
work, total issuance, and the recipient's spendable balance with the
source. It releases the source mining and verification sessions first so
the fresh verifier can run within the process's RandomX memory budget.

In remote mode the same check pulls from the explicitly configured
isolated receiver. Receiver restart remains a loopback-only test in this
harness. A remote receiver must be an empty staging journal at launch.

### Remote receiver restart and queued block recovery

Use a fresh staging receiver and start the existing remote test with
`--remote-outage` in addition to `--remote-peer`. Once the signed payment
is confirmed, the harness prints when to stop the remote staging receiver.
Keep the SSH tunnel open. The harness checks that the peer is unreachable,
mines one block locally and checks that the outbox has a pending block.
Restart the receiver with the same staging data directory only after
the harness reports that the offline block is queued. The harness checks
the pre-outage tip and issuance, delivers the pending block, compares the
recovered tip and issuance, and bootstraps a fresh journal from the peer.

The two-Mac field run without this flag accepted five blocks, confirmed
the signed payment and bootstrapped the fresh journal. After a separate
manual restart, the receiver returned height 5, sequence 5, and the same
tip `c39c269ca8dccdac0ea71848e1068839b293ade187f1b03e01a6a3adc293e9c5`.
That restart checked persistence of previously received blocks. The
remote-outage run adds delivery of a block discovered while disconnected.
