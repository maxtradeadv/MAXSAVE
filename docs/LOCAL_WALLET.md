# Local test wallet

The wallet generates an ephemeral Ed25519 key. Its address is the raw
public key as 64 lowercase hex characters. It reads ledger snapshots to
report integer atoms spendable in the next block and atoms still immature.
A pending miner commitment has no issued output and is excluded.

A transfer selects the smallest eligible output covering the amount,
breaking ties by output ID. If no single output is sufficient, it selects
spendable outputs largest-first, up to 128 per transfer. It signs the ledger's canonical message and
returns the transaction for block inclusion. Any change goes back to the
sender. The local transaction format has no fees.
A transaction built against a snapshot may need to be recreated if the
selected output is consumed or disappears in a reorg.

Run from the repository root.

```bash
python3 -m pip install --only-binary=:all: -r requirements-local.txt
python3 -B -m maxsave.wallet
python3 -B -m unittest discover -s tests -p 'test_wallet.py' -v
```

The demo uses two in-memory loopback peers. It mines a test reward,
waits until the target inclusion height, signs a transfer of one atom,
and checks that both peers agree. It prints the recipient's balance.
Private keys are kept in memory for the duration of the demo. Persistent
keys, account recovery, and public network integration remain out of scope
for this prototype.
