# Preview releases and operator-controlled upgrades

## Implemented test protocol

See [the consensus draft](CONSENSUS_DRAFT_v0.1.md) for future proposals.
The current isolated testnet begins with zero balances. Its genesis
payload is the ASCII string `MAXSAVE isolated testnet v1`. Block bytes
are the header followed by the payload. The header fields in order are
the eight ASCII bytes `MSVLOCAL`, a 32-byte parent ID, a 32-byte double
SHA-256 payload digest, a 32-byte unsigned big-endian target, and an
eight-byte unsigned big-endian nonce. The block ID is the double
SHA-256 of the header. Genesis uses a zero parent and nonce and a target
of 2^256−1. Later blocks use the fixed target 2^252−1. A node checks that
the block ID as a big-endian integer is at most the target, credits
floor(2^256 / (target + 1)) work and retains its current tip on equal work.

The payload is compact ASCII JSON `[miner, tier, transactions]` with
no whitespace added by the encoder. The miner is a lowercase 64-character
hex address and the tier is an integer from zero through four. Rewards
use the integer formula in the consensus draft. A block settles the
preceding miner's reward, limited by the 99-million-MSV cap. The output
unlocks two heights after settlement. Genesis and the first block create
no outputs. Each spend signature covers the bytes
`MSVLOCAL-SIGNED-SPEND-v1` followed by a zero byte, the 32-byte genesis
ID, and compact ASCII JSON `[inputs, outputs]`. Each previous owner signs
the same message for a multi-input transfer. Output values must sum
exactly to the inputs.

[The wire fixture](../tests/fixtures/isolated-testnet-v1.json) supplies two
serialized blocks, their expected IDs, the expected balance and total
work. Run `python3 -B -m unittest discover -s tests -p test_protocol_vector.py`
after installing the local dependencies. This fixture uses no signing
keys and encodes mining only. The signed and fork cases are covered by the
regular acceptance suite.

## Package and verify a source preview

Run this from the repository. Select a specific commit and use a new
directory each time.

```sh
./scripts/package-preview.sh COMMIT /path/to/new-output
cd /path/to/new-output
shasum -a 256 -c SHA256SUMS
```

To sign a preview, pass the private key as the optional third argument.
The verifier takes the full expected commit ID and a trusted public key.
It verifies the manifest signature and then checks that the archive for
that commit matches the manifest.

```sh
./scripts/package-preview.sh COMMIT /path/to/new-output /path/to/release-private.pem
./scripts/verify-preview.sh FULL_COMMIT /path/to/new-output /path/to/trusted-release-public.pem
```

Obtain the public key fingerprint through an independent trusted
channel. Keep the release private key outside the repository.
A release signature authenticates the artifact publisher. Nodes still
apply their local consensus rules. The rehearsal uses a disposable key.
A permanent release key and key succession procedure remain open.

## Sign and verify native engine packages offline

Use the existing Python `cryptography` dependency. From a fresh release
directory containing the three native engine ZIPs produced by the packaging
workflow, sign with a local RSA release key of at least 2048 bits. Distribute
the two manifest files alongside the ZIPs. Operators need the full commit ID,
a trusted public key, and only the ZIP for their platform.

```sh
python3 scripts/native-release-manifest.py sign FULL_COMMIT RELEASE_DIR RELEASE_PRIVATE_PEM
python3 scripts/native-release-manifest.py verify FULL_COMMIT RELEASE_DIR TRUSTED_PUBLIC_PEM linux-x64
```

Use `macos-x64` or `windows-x64` for those packages. The verifier checks the
signature, the expected full commit, and the selected ZIP's SHA-256 without
extracting or running it. The online wallet and miner also verify the bundled
manifest against the pinned official public key before accepting the selected
ZIP. A verified archive in the checkout, shared cache, or Downloads works
offline. On a network outage, a locally available archive from the previous
pinned release can still be used during an upgrade. A download that fails
the new release checksum cannot trigger this fallback.

## Run, compare, and recover without the founder account

1. Install a specific source commit on each operator's machine. Updates
   require an operator action. Use the same test profile where genesis
   and consensus rules are intended to match.
2. For a compatibility check, run `maxsave.node` from each revision on
   a separate database. Relay the same signed chain in both directions
   and compare the persisted tip and balance. Exercise differing chain
   identities separately. Future changes to consensus require a real
   old/new rule comparison and a documented activation plan before release.
3. Make independently hosted copies of the source and its provenance.
   A maintainer can create `git bundle create maxsave.bundle --all` and
   another operator can clone it with `git clone maxsave.bundle MAXSAVE`.
   Keep trusted release keys, checksums and platform-compatible dependency
   wheels separately. Use `pip install --no-index --find-links WHEELHOUSE
   -r requirements-local.txt` for an offline install from a prepared wheelhouse.
4. Run `./scripts/check-local-testnet.sh` from the recovered checkout.
   Recreate the source archive from the same commit and compare checksums.
   Mirrors may distribute it from any host. Public-network continuity
   still depends on independent operators running compatible nodes.

## Rehearsal results

On 22 November 2026, Linux x86-64 with Python 3.12 produced these results:

- The fixture reproduced both block IDs, 32 units of cumulative work,
  and 19,205,296 atoms issued to the first miner.
- Source commit `aec36fc` produced byte-identical archives from the
  working repo and a local Git bundle clone. A disposable RSA signature
  verified the original manifest. Changing the manifest invalidated the
  signature, and changing the archive invalidated the checksum.
- Commits `f8dcd36` and `aec36fc` relayed six blocks containing three
  signed payments in each direction. Each receiving node replayed the
  correct tip and recipient balance and rejected blocks from the other
  genesis profile. Both versions share the same consensus rules.
- The bundled clone ran all 119 tests and demos after installing
  dependencies with `--no-index` from a local Linux wheelhouse. The clone
  had no Git remote during the test. Catalina-specific wheels, recovery
  with independent operators, and a future consensus activation were
  outside this rehearsal.
