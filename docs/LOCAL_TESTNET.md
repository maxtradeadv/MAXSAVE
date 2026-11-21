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
store path in an existing directory.

```bash
python3 -B -m maxsave.node --store /tmp/maxsave-node-a.sqlite3 --port 0
```

The node binds to loopback and emits a JSON ready event with its port, tip
and height. Port zero lets the OS choose a port. The SQLite store commits
one row per accepted block before acknowledging it. Restart validates and
replays rows in admission order, including side branches. A failed write
rejects the block without changing the in-memory tip. Each store belongs
to one running node process.

The legacy `--checkpoint` option still supports version-1 and version-2
checkpoints and rewrites the file on each new block. SQLite stores and
legacy checkpoints use separate paths. There is no automatic migration.
On POSIX, Ctrl-C and SIGTERM stop the listener and emit a stopped event.

Before sending an active branch, the sender probes block IDs over
loopback and binary-searches for the last block known to the receiver.
It sends only the remaining suffix in parent-first order. Known side
branches count as known blocks. Repeating sync at an unchanged tip sends
no block bodies. Older listeners reject the new query marker, causing a
full relay through the original submission protocol.

Tests cover forced process termination, side-branch replay, failed SQLite
writes and successful retries. Storage is incremental, while restart
still replays the complete block history. Power-loss behavior and
independent machines have not been tested.

For repeatable timing across longer chains and multiple forced restarts, see
[the reconnect benchmark](TESTNET_RECONNECT_BENCHMARK.md).
