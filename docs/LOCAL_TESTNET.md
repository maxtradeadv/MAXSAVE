# MAXSAVE local integration testnet

Run from the repository root with Python 3.8+.

```bash
python3 -m pip install --only-binary=:all: -r requirements-local.txt
python3 -B -m maxsave.testnet
python3 -B -m unittest discover -s tests -v
```

The demo creates three independent in-memory peers in one process.
The peers exchange blocks over IPv4 loopback TCP.

1. All peers share a height-one block. Two peers then mine competing
   height-two blocks while their branches are isolated.
2. At equal work the receiving peer retains its current tip.
3. The winning branch reaches height four and includes a signed transfer
   of one test atom from a matured reward. The rejoining peer switches
   to that branch and drops the orphaned reward.
4. The rejoining peer saves the active branch and is recreated by replaying
   the saved blocks through the ledger. The restored peer syncs the third
   peer, which verifies the same active state and recipient balance.

A checkpoint contains a version marker, the local genesis ID, a block
count and length-prefixed active blocks. Saving synchronizes the temporary
file and replaces the destination in the same directory. Failed replacement
preserves the previous file. Replay rejects invalid block proofs,
corrupted framing, truncation and trailing bytes.

This scenario models a restart by creating a fresh peer instance from disk.
Checkpoints require explicit saves and omit side branches and wallet keys.
Power-loss durability, concurrent saves to one path, independent machines,
and public network operation remain outside this suite.
The testnet uses SHA-256d test PoW and fixture tiers.

## Standalone node process

Run the listener in a terminal. Give each running process a separate
checkpoint path in an existing directory.

```bash
python3 -B -m maxsave.node --checkpoint /tmp/maxsave-node-a.dat --port 0
```

The node binds to loopback and emits a JSON ready event with its port, tip
and height. Port zero lets the OS choose a port. Before acknowledging each
new valid block, it writes an updated version-2 checkpoint to a temporary
file, synchronizes the file, and replaces the destination. A failed write
rejects the block without changing in-memory state. An empty node has no
checkpoint until it receives a new block.

Version 2 stores all accepted blocks in admission order, including side
branches. Replay preserves the equal-work tip and allows a side branch
to be extended after restart. Version-1 active-branch checkpoints still
load. A valid incoming block upgrades the format. If replay fails, the node
exits and preserves the file. On POSIX, Ctrl-C and SIGTERM stop the
listener and emit a stopped event.

Tests exercise two concurrent standalone processes. They kill one after
its block acknowledgments, restart it from its own checkpoint, and submit
only the next block on an existing side branch. Both processes then have
the same tip and ledger. The test controller relays the blocks explicitly.

The node rewrites the full checkpoint on each new block, so this scheme
is for small local runs. Tests cover process termination. The containing
directory is not synchronized, and power-loss durability remains untested.
