# MAXSAVE local core prototype

The in-memory core accepts blocks, validates their test proof of work and
selects the tip with the most cumulative work. It stores side branches so
a later block can make a competing tip win. On equal work it retains the
current tip.

The prototype format is a 112-byte header followed by up to 64 KiB of
opaque payload. The header fields are the 8-byte domain `MSVLOCAL`, the
32-byte parent ID, the 32-byte double-SHA-256 payload digest, the
32-byte unsigned target and the 8-byte unsigned nonce. Numeric fields
are big-endian. The block ID and test proof digest are both double
SHA-256 of the header. The genesis ID is derived from the fixed empty
genesis block, which contributes zero work.

For each non-genesis block, the node checks the payload commitment,
known parent, parent-derived target and inclusive proof threshold.
A valid block contributes `floor(2^256 / (target + 1))` units of work.
Each local chain instance uses its configured target rule. The default
target yields 16 units of work per block. A fixture with a deliberately
harder target confirms that a 144-work branch at height 2 beats a
48-work branch at height 3. That fixture is a fork-choice test and has
no production difficulty implications.

Run from the repository root using Python 3.8 or later.

```bash
python3 -m pip install --only-binary=:all: -r requirements-local.txt
python3 -B -m unittest discover -s tests -v
```

## Local branch ledger

`LedgerChain` adds branch-local validation to the opaque block layer.
Its payload is the compact canonical JSON array
`[miner,source_tier,transactions]`. A transaction has one input ID and
one or more `[owner,atoms]` outputs and an Ed25519 signature, encoded as
`[input_id,outputs,signature]`. Owners, including the miner field, are
32-byte raw public keys encoded as lowercase hex. Signatures are 64 bytes
encoded as lowercase hex. The signed bytes are the literal ASCII
`MSVLOCAL-SIGNED-SPEND-v1`, one zero byte, the 32-byte local genesis ID
and the compact ASCII JSON encoding of `[input_id,outputs]`. The verifier
uses the public key stored on the spent coin. The transaction ID is the
double SHA-256 of the signed message bytes, excluding the signature. The
output IDs append a colon and the zero-based output index.
A multi-input transfer uses `[[input_id, ...], outputs, [signature, ...]]`
with 2 to 128 distinct inputs. Each input owner authorizes the same ordered
input list and outputs. Every input must be unspent and mature. Older
single-input blocks keep their original encoding and can still be replayed.
Nodes running the older software must upgrade before accepting multi-input
blocks. Amounts are integer atoms, and outputs must sum exactly to the
total of the consumed inputs. Earlier transactions in the same block can create inputs for
later ones. Missing, spent or immature inputs invalidate the entire block.

Each block settles its parent's pending reward, except at height one.
The source tier is supplied in the payload for testing. Reward arithmetic
uses the consensus draft's integer scaling and clips at the remaining cap.
Positive rewards unlock two blocks after their source. The source block ID
identifies the reward output, so replacing the source invalidates spends
of its old output. Zero rewards create no coin. The current tip retains
its pending miner for the next block.

A valid branch stores an immutable snapshot at each block. Fork choice
activates the winning snapshot. Invalid transitions publish no snapshot
and contribute no work. Tests compare reorg state and clean replay and
cover maturity, double-spend rejection, and one-atom cap clipping.
Snapshots copy the UTXO set and are suitable only for small local runs.

Signatures bind the input and ordered outputs. Spending the same signed
transaction twice on one branch fails once its input has been consumed.
A transaction may still be valid on a competing branch where that same
input exists and remains unspent. Signatures from other domains fail.

This profile changes the previous unsigned fixture format. Existing
unsigned payloads are rejected. The miner still chooses the test tier.
Durable storage, production reward randomness and network-specific
identity for future independent networks are open. The next step is a
locally scoped P2P prototype that uses the signed ledger for validation.
