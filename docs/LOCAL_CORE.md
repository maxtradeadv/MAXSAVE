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
python3 -B -m unittest discover -s tests -v
```

This milestone handles block structure and fork choice in memory.
Transactions, reward and UTXO state, durability, networking and
production PoW remain separate milestones. The reward simulations
remain research code. Next, add branch-local transaction and reward
validation and verify that switching branches matches clean replay.
