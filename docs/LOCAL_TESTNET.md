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
and height. Port zero lets the OS choose a port. On POSIX, Ctrl-C or SIGTERM
stops the listener, saves the active branch, and emits a stopped event.
Restart with the same checkpoint to replay it before accepting connections.
If replay fails, the process exits with an error and preserves the file.

The subprocess integration test sends blocks from a live peer, stops the
node, restarts it, and sends the next block. It verifies the restored tip and
the final checkpoint after the second shutdown. This covers graceful POSIX
shutdown. A forced kill can lose blocks received after the last completed
checkpoint.
