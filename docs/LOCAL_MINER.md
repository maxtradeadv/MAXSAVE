# Local CPU miner

The local miner searches an explicit window of unsigned 64-bit nonces
using the core's SHA-256d test proof and configured fixed local target.
The default window starts at zero and covers 4,096 attempts. The search
returns the first matching block or reports exhaustion. A caller can
continue from the next nonce without repeating completed work.

Run a one-block mining and relay demo from the repository root.

```bash
python3 -m pip install --only-binary=:all: -r requirements-local.txt
python3 -B -m maxsave.miner
python3 -B -m unittest discover -s tests -p 'test_miner.py' -v
```

The demo prints the receiver's height, nonce and block ID. It generates
an ephemeral key, runs two in-memory peers on loopback, and exits.
Submission checks the parent under the peer lock, so a tip change
during the search rejects the stale job. Every submitted block still
passes the usual proof and ledger checks.

The integration test mines a test reward at height 2, rejects a spend
before maturity, and confirms that both peers accept the signed spend
at height 4. The selected tier in that test is a fixture. Production
PoW, tier randomness, pool support and continuous mining remain open.
