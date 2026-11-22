# Local P2P block exchange

Two independent `LocalPeer` instances can exchange blocks over IPv4
loopback TCP. Each maintains its own signed ledger. A received block goes
through the same proof-of-work and ledger checks as a locally added block.

A connection carries one request. The request begins with ASCII
`MSVBLOCK`, a version byte set to 1, and the 32-byte local genesis ID.
A four-byte big-endian length precedes the encoded block. The receiver
bounds the length before reading the body, then returns one byte, 1 for
accepted or already known and 0 for rejected. A rejected block contributes
no work. The receiver gives the whole request one two-second read deadline,
including the marker, length, and body. Partial reads do not extend it.
The deadline covers reception and excludes block validation and durable
storage. The serial listener rejects an incomplete request and continues
serving subsequent connections.

`LocalPeer.listen()` starts the receiver on an ephemeral loopback port by
default. `send_active_branch(port)` checks which active blocks the receiver knows and offers the missing suffix
in parent-first order, excluding genesis. Blocks are accepted individually,
so a failed transfer can leave an accepted prefix and can be retried.
Already-known blocks are accepted without applying them twice.

Run the two-peer integration tests from the repository root.

```bash
python3 -m pip install --only-binary=:all: -r requirements-local.txt
python3 -B -m unittest discover -s tests -p 'test_peer.py' -v
```

The integration tests verify convergence from a competing tip, equal-work
tip retention, duplicate submission, invalid block rejection, and recovery
after malformed or truncated frames. The current exchange is explicitly
triggered. The sender queries known block IDs before sending block bodies. Discovery, inventory-based
sync, peer identity, gossip, and durable state remain future work. The
listener is designed for local integration tests.
