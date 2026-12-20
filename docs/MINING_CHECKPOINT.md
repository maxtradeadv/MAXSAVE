# Mining resume and release checkpoint

The default Online desktop miner and the mobile dashboard prefer a newer
authenticated local checkpoint for each relay. They check the boundary at
`blocks?after=N-1` before requesting the suffix. Sequence N counts relay
records, including side branches. It is independent of the best chain height
and of the local SQLite sequence.

The bundled checkpoint covers the Online network through height 3,240.
Coin sequence 3,383 and backup sequence 3,386 end at block
`7a37956458bf74fca034fcbafbd14e0de327e2ae1cac780f09843b40537fb466`.
The backup includes three extra verified side-branch entries. Each gateway
uses its own order and boundary. The pinned SHA-256 of the exact file is
`8db9c2ba2f8ab61680ece12a31f7f02441f6d8049028ea1d7def57394b59e514`.

## Trust and recovery

This is a release trust assumption for the covered history. A new miner
checks the file hash against the installed code and checks the relay boundary.
It loads the verified state and checks new proofs and transactions locally.
The relay cannot supply a new pin. Protect distribution of the application
itself. Anyone who replaces both the code and the pin can change the snapshot.
Matching the final record alone cannot prove an entire relay archive.
Alternate branches still compete by locally computed work.

Desktop miners share one writer-locked data directory across sequential
runs and mining addresses. Mobile sessions share IndexedDB in the same
origin and browser profile. Private profiles, cleared storage and separate
applications may have independent caches. The public release contains no
wallet secrets. Local signing keys and authentication secrets are never
copied from one application to another.

A timeout does not establish a relay reset. An inconsistent cursor may
require replay. Missing or corrupt release data cannot authorize a skip.
When the local checkpoint cannot be authenticated, the Online desktop miner
checks the journal in local order against the pinned release. It reuses the
longest contiguous prefix with matching block IDs, header bytes, payloads
and previously matched parents. At the first mismatch it resumes normal
validation for that record and all later records. This also works for
partial journals and journals missing backup-only side branches.
Desktop operators can request independent historical validation with
`--no-secure-resume` and a fresh miner directory. Keep the existing data
directory intact. The release optimization applies only to the default
Online gateways.

## Release audit

Run this offline from the repository root with a verified native RandomX v2
engine. Supply a new output path. The command recomputes proofs, branch
work and ledger deltas from raw frames, ignoring the supplied state.

```sh
python scripts/build-mining-checkpoint.py --native ./maxsave-rx-light --secure-jit maxsave/mining-checkpoint-v1.json rebuilt.json
cmp maxsave/mining-checkpoint-v1.json rebuilt.json
```

Omit `--secure-jit` for the portable verifier. Independently compare the
published ordering to each public relay before updating release pins.
For the next snapshot, use Coin frames in sequence order followed by any
additional backup frames. Store zero-based frame indexes in backup order.
Update both clients' pins, gateway sequences, tests and the packaged file
together. Re-audit the checkpoint on consensus or validation changes.

This is a bounded research snapshot. The current release transfers under
4 MiB uncompressed and reconstructs historical state in memory or SQLite.
It does not implement pruning or constant-size sync. A new release is needed
to move the trusted boundary. The 4,096-entry Coin archive, 10,000-entry
legacy in-memory chain and 4 MiB release file limits need separate work before long-term use.

## Preparing the next aligned candidate

Run this on a release workstation with a trusted native executable and access
to both Online gateways. This is an explicit release operation. It does not run
on every miner or publish a pin.

```sh
python scripts/advance_mining_release.py --native ./maxsave-rx-light candidate.json
```

The command authenticates the existing release, rechecks each relay cursor,
and requests up to the next multiple of 60 in **chain height**. The two
ordered suffixes must be identical direct descendants. The tool preserves
backup-only frames, moves their indexes, and rebuilds the complete candidate
from genesis with native proof verification and local ledger transitions.
A short history, fork, disagreement, missing frame, or exhausted Coin or
release capacity stops preparation. Use the manual ordering procedure above
when side branches appear. A relay outage delays preparation only.

Review the candidate independently and compare its digest with an offline
rebuild before updating both pins. Preserve the old browser pin as
`PREVIOUS_AUDIT_PIN` only for a compatible extension with the same verifier.
Remove migration support for a revoked release. A previous audit MAC can
resume progress on the same active path. It cannot load the old release as
current or attest completion of the new one. The terminal's local rules
fingerprint may require a fresh background audit after a code change.

## Waiting for the latest common boundary

Use a release workstation. Running a watcher on every miner would add
unnecessary relay traffic. The first command checks readiness without
creating a native session. The second waits between status checks, then
builds one candidate and exits. Use a fresh output filename.

```sh
python scripts/advance_mining_release.py --check
python scripts/advance_mining_release.py --watch 600 --native ./maxsave-rx-light candidate.json
```

The interval is in seconds, minimum 60. An idle poll reads only Coin until
it has enough records. Status errors from transport are retried during
polling. Invalid status, forks, transfer failures during the build and proof
failures stop preparation. Check the error before restarting the command.
Add `--via-mobile` to use the two fixed HTTPS routes on the Mobile gateway
when direct connectivity is unavailable. They share one gateway.

If more than one interval has passed, the watcher selects the highest
multiple of 60 allowed by both cursor deltas and the backup height.
This is only a proposed target. Both suffixes and the full native replay
must still pass. The candidate is written in the output directory, flushed
and hard-linked into place on a filesystem that supports hard links.
Existing files are never replaced. The command does not publish the file,
change installed pins or start a scheduled service.

## Preparing both clients together

For a reviewable update to the latest available 60-block boundary, run

```sh
python scripts/prepare_release_bundle.py --native ./maxsave-rx-light ./review-next
```

Use an unused directory. The command reads both statuses, requests up to
60 frames per page when advertised and validates both ordered extensions.
It recomputes the entire release from raw frames with the local native
verifier before writing the snapshot, desktop and browser pin files, release
test expectations and this document under the review directory. An idle
check does not launch RandomX. The local archive publisher also uses the
advertised page size while preparing candidates.

Review the changed boundaries and issued amount, reproduce the snapshot
independently, and run the release, rolling audit and browser tests before
merging the five files together. The previous browser pin authenticates only
prior local audit progress on the same branch. It never authorizes a snapshot.
No operator key, remote update, automated PR or deploy is involved.
A release can lag the local archive by more than 60 blocks.
