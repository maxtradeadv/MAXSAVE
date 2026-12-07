# MAXSAVE hashed addresses and ML-DSA-65

This experiment specifies a candidate address and tests ownership proofs with
disposable keys. The active MAXSAVE ledger uses the 32-byte Ed25519 public key
as the owner of each output. Keep funds on the existing address format until
a reviewed activation makes the new format spendable.

## Candidate address and proof

The lower-case Bech32m string starts with `msv1`. Its first data word is the
key type (1 for Ed25519, 2 for ML-DSA-65). The remaining data words encode the
full SHA-256 digest of `b"MAXSAVE-ADDRESS\x00" || key_type || raw_public_key`.
The binary key type is one byte. A checksum catches transcription errors.
When spending, the verifier checks the disclosed public key against the
address digest before verifying the signature. The signed transcript binds
the genesis, key type and unsigned spend bytes under a new domain.

An Ed25519 address hash hides its public key until disclosure. Spending reveals
the key. Future outputs using the same key then share that exposure. Existing
legacy addresses already disclose their public keys. Hashing cannot undo that
disclosure. ML-DSA-65 protects signature authorization under a different
cryptographic assumption and needs its own keys.

A 32-byte ML-DSA-65 seed has 64 hexadecimal characters. The prototype verifies
that restoring that seed regenerates its public key. Keep wallet storage as a
separate design step. The released Argon2id wallet format identifies Ed25519
keys and needs a new version before it can store both key types.

## Run locally

Use Python with a `cryptography` build that exposes
`cryptography.hazmat.primitives.asymmetric.mldsa` and supports ML-DSA-65.
This experiment was run with Python 3.12 and `cryptography` 48.0.1.

```sh
python -B -m unittest discover -s research/wallet-security -v
python -B research/wallet-security/measure_witness.py
```

ML-DSA-65 has a 1,952-byte public key and a 3,309-byte signature. With an
independent witness per example transaction, one input and two outputs,
the script measured 10,756 bytes with hex or 7,250 with Base64 inside JSON.
The current 65,536-byte block payload can fit six or nine of these example
transactions respectively. These are layout measurements. Actual capacity
depends on the final encoding, inputs, outputs and witness reuse. The current
relay also validates the legacy signature shape, so it needs a versioned
admission rule alongside the ledger change. The 4,096-frame limit counts
stored frames independently of this per-block byte budget.

## Isolated migration test

The test applies an existing-format spend, moves that output to an ML-DSA-65
address with a candidate version 2 transaction, then spends it with change.
Both formats exercise the existing ledger checks for spendable inputs, duplicate
inputs, output amounts and conservation. The test also checks that the legacy
validator rejects version 2, a different genesis fails signature verification,
and a second spend of the same input cannot change the balances. The candidate
entry point is only called by the research test.

## Test with two devices over HTTPS

Use the same revision on both machines, Python 3.12 or newer, and an x64
platform supported by the pinned RandomX engine. Prepare a separate Python
environment on each machine:

```sh
python3 -m venv .venv-security
.venv-security/bin/python -m pip install --only-binary=:all: 'cryptography==48.0.1'
```

On the receiver, start with a new staging directory:

```sh
MAXSAVE_STAGE="$(mktemp -d "${TMPDIR:-/tmp}/maxsave-security.XXXXXX")"
.venv-security/bin/python research/wallet-security/staging.py serve --data-dir "$MAXSAVE_STAGE"
```

Serve its loopback port 18447 to the two test machines through an existing
private HTTPS proxy, for example Tailscale Serve on an unused HTTPS port:

```sh
tailscale serve --bg --https=10000 18447
```

On the sending machine, substitute the peer's reachable HTTPS hostname:

```sh
.venv-security/bin/python research/wallet-security/staging.py exercise   https://PEER.tailnet.ts.net:10000/api/v2/
```

Expect `result: PASS`, `pre_activation_rejected_at: 15`,
`migration_height: 16`, `altered_signature_rejected: true`, and
`verified_height: 17`. The exercise requires an
empty receiver on the hard-coded staging genesis and generates disposable
keys. The peers use native RandomX and an easy proof target to exercise
validation without waiting for normal mining. The receiver journal can be
reopened with the same directory to replay the accepted blocks. Use a fresh
directory to run another exercise. Keep the HTTPS proxy limited to the
test participants.

## Encrypted staging wallet and relay queue

Create a disposable wallet on the sending machine, then reopen it to verify
the same public address. Use a new dedicated directory for the staging key:

```sh
MAXSAVE_STAGE_WALLET="$(mktemp -d "${TMPDIR:-/tmp}/maxsave-pq-wallet.XXXXXX")"
.venv-security/bin/python research/wallet-security/staging_wallet.py create --data-dir "$MAXSAVE_STAGE_WALLET"
.venv-security/bin/python research/wallet-security/staging_wallet.py open --data-dir "$MAXSAVE_STAGE_WALLET"
```

Copy `wallet-security-staging.key` to another directory to test backup
recovery. The file uses an authenticated staging header and the Argon2id /
AES-256-GCM profile from the existing wallet. The CLI only prints the
public address. Use a dedicated test password and disposable funds.

Add `--wallet-dir "$MAXSAVE_STAGE_WALLET"` to `staging.py exercise` to fund and
spend an output from the recovered key. Both peers must be running the
same revision, with a fresh receiver journal. The report's
`migrated_address` matches the opened address and `staging_mempool: PASS`
confirms the relay admitted valid transactions, rejected pre-activation
and altered proofs, and removed confirmed transactions from the queue.

The browser-compatible verifier in `browser/verify.mjs` checks a Python
ML-DSA-65 witness for the same address and signing transcript, using
Web Crypto for SHA-256. Run its interoperability test with Node 24 and the
staging Python environment:

```sh
npm --prefix research/wallet-security/browser ci --ignore-scripts
MAXSAVE_PYTHON="$PWD/.venv-security/bin/python" npm --prefix research/wallet-security/browser test
```

## Safari staging probe

The probe checks the header and payload commitments in the 17-block
staging archive, links the payment to the migration output, and verifies
the ML-DSA-65 signature in the browser. The staging peer independently
checks RandomX and the ledger. The probe has no signing actions and needs
no password or wallet file.

On the MacBook staging receiver, build the probe using Node 24:

```sh
npm --prefix research/wallet-security/browser ci --ignore-scripts
npm --prefix research/wallet-security/browser run build
```

The pull request's Linux Python 3.13 CI job also uploads a
`maxsave-wallet-security-safari` artifact. Extract it to a local directory
as an alternative to building on the MacBook. Point `--browser-dir` at
the directory containing `index.html` and `probe.js`.

Restart the receiver with the **same** completed staging journal from the
wallet and mempool test. Keep Tailscale Serve running on HTTPS port 10000.

```sh
.venv-security/bin/python research/wallet-security/staging.py serve   --data-dir "$MAXSAVE_STAGE"   --browser-dir research/wallet-security/browser/dist
```

From Safari on an approved device on the tailnet, open
`https://PEER.tailnet.ts.net:10000/staging/` and select **Jalankan
verifikasi**. Expect `result: PASS`, `height: 17`, and
`altered_signature_rejected: true`. Compare the tip with the completed
desktop exercise.

## Read-only compatibility check against online history

Use an archive already synchronized to the MAXSAVE online chain. The
comparison tool opens the source SQLite file read-only and replays frames
into two disposable journals. The baseline and the inactive candidate
compare block identity, tip, cumulative work, supply and all UTXOs after
every frame. Both independently derive proof parameters and share a
cached native RandomX digest when those parameters match.

On a MacBook with an existing community archive, run:

```sh
.venv-security/bin/python research/wallet-security/replay_online.py   --journal "$HOME/.maxsave-community-relay/v2.sqlite3" --min-height 750
```

The CLI also accepts `--endpoint` for a live HTTPS archive or `--frames`
with a JSON array of existing `/api/v2/blocks` rows. Each mode is read-only. The
candidate keeps version 2 disabled for online history. The test of an
actual Ed25519-to-ML-DSA-65 transition remains on the isolated staging
genesis.

## Desktop preparation and client compatibility

The desktop entry point can prepare and reopen a candidate ML-DSA-65
wallet without contacting a relay. The new key file is
`wallet-mldsa65.key`; the legacy `wallet.pem` stays in place. The
command prints the public address and `online_receive_enabled: false`.

```sh
MAXSAVE_PQ_TEST="$(mktemp -d "${TMPDIR:-/tmp}/maxsave-pq-client.XXXXXX")"
.venv-security/bin/python -m maxsave.online --prepare-pq-wallet create --data-dir "$MAXSAVE_PQ_TEST"
.venv-security/bin/python -m maxsave.online --prepare-pq-wallet open --data-dir "$MAXSAVE_PQ_TEST"
```

To test recovery, copy only `wallet-mldsa65.key` into a new private
directory and run the open command against that directory. A fresh
staging peer can then run the normal exercise with
`--prepared-wallet-dir "$MAXSAVE_PQ_TEST"` (or the recovery directory).
Use a disposable test key for the staging exercise.

The compatibility test sends Python-generated version 2 data through
the relay's bounded shape check and the mobile ledger's transaction
validator. It compares destination and change UTXOs, and checks that
version 2 cannot enter the regular public relay or mobile ledger with
their default settings. Mobile support is explicit and scoped to the
genesis and activation height in a supplied policy. The public wallet
and mobile dashboard have no activation configured.

## Shared desktop activation gate

The online block validator and independent peer and miner mempools use
the same height gate. Its public activation height is unset. Desktop
spend builders and verified history support candidate transactions in
staging. ML-DSA spends select at most eight inputs per transaction to
leave room for repeated witnesses within the block limit.

Wallet Online can also open, rotate the password of, and sign with a
prepared ML-DSA-65 wallet. Use an explicit profile on an ML-DSA-capable
Python environment:

```sh
.venv-security/bin/python -m maxsave.online --pq-wallet --open --data-dir "$MAXSAVE_PQ_TEST"
```

The wallet shows the address while public activation is pending and
enables address copying and spending only after its verified history
reaches the configured boundary. The optional profile uses a separate
key file and public address metadata. Mining reward addresses still use
the legacy format.

Desktop, Coin and the PWA build share the network and activation
parameters in `maxsave/online-wallet-upgrade.mjs`. Its public activation
height is null. The relay validates package shapes once an activation
height is configured. The desktop and PWA use verified block height to
enforce eligibility and validate signatures. The Mobile build includes
the configured policy in its checkpoint revision.

Before assigning a public height, stage the exact release builds across
Wallet Online, Coin and Mobile. Verify replay, conversion of balances,
receipt history and payment with change at the same boundary. Make the
ML-DSA-capable desktop runtime available to miners and validating nodes
before the first version 2 transaction reaches the public chain.
