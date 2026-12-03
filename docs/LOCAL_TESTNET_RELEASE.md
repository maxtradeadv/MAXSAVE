# Local testnet acceptance

This profile exercises the complete local flow with synthetic rewards,
ephemeral keys, fixed SHA-256d test work, and IPv4 loopback. Separate
node processes require a POSIX host. Use a clean checkout and run:

```bash
python3 -m venv /tmp/maxsave-testnet-venv
/tmp/maxsave-testnet-venv/bin/python -m pip install --only-binary=:all: -r requirements-local.txt
PYTHON=/tmp/maxsave-testnet-venv/bin/python ./scripts/check-local-testnet.sh
```

A passing run requires all three unit-test suites and all runnable demos
to complete. Coverage includes canonical block encoding, cumulative work,
signed spends, cap arithmetic, reward maturity, reorg and clean replay,
incremental sync, forced restart and persistence of acknowledged blocks.
The signed multi-process benchmark checks final state and conservation
after repeated restarts. The single-node continuity test verifies that
a saved history alone suffices to resume mining at the fixed local target.

The acceptance command does not deploy anything. Difficulty recovery
after a collapse in hash rate remains a research model. This milestone
also leaves production randomness, difficulty, public peer operation,
power-loss testing, and production wallet key storage open. Production
security and the 99-year calendar outcome cannot be inferred from this
testnet.

## Continuity after the initial node stops

`test_surviving_node_can_bootstrap_new_peer_after_seed_stops` exercises the
isolated testnet genesis with three logical nodes on one machine. The
initial node sends three blocks. After its listener closes, the second node
restores its own SQLite history, mines a block with a signed transfer, and
restarts while it is the only surviving miner. It mines three more
blocks before relaying all seven blocks to a fresh third node. The new
node replays its store and verifies the same tip and recipient balance.

The test uses a manually selected loopback peer and the fixed test target.
Public peer discovery, independent operators on separate networks, and
recovery of a release from mirrors remain separate acceptance checks.
