# Discovery Testnet

Discovery is an experimental MAXSAVE profile. Its genesis is different
from the existing local and isolated testnet profiles. The default data
directory is `~/.maxsave-discovery`. Existing testnet blocks, balances,
and wallets remain under `~/.maxsave-testnet` and still use the original
rules. Block stores and spend signatures are scoped to their genesis.

| Tier | Bucket | Reward in MSV |
| --- | --- | ---: |
| Empty | 0–39 | 0 |
| Dust | 40–69 | 5.74449559 |
| Small | 70–89 | 6.90 |
| Large | 90–96 | 6.99 |
| Unique Nugget | 97–99 | 7 |

The legacy payload's tier field is reserved and must be zero. To select
a bucket, double-SHA256 the fixed domain bytes
`MSV-DISCOVERY-REWARD-v1`, a zero byte, and the 32-byte ID of the
settlement block. Interpret the digest as an unsigned big-endian integer,
multiply by 100, and shift right by 256 bits. Apply this tier to the
miner named in the preceding block on the same branch. The first block
does not settle a reward. A payout cannot exceed the remaining global
cap. The last eligible commitment is at height 26,034,485 and may
settle one block later. A reward unlocks two heights after settlement.

The source block's producer can influence which valid header is
published, and a competing branch may change the payout. This rule
allows testing deterministic validation and variable balances. Use the
[research threat model](RANDOMNESS_THREAT_MODEL.md) for the security
questions still open. Discovery remains a private test profile with
easy SHA-256d work. Its nominal two-minute target is an emission model
input. The demo miner still pauses about a second between saved blocks.

From the project root, start the Discovery wallet:

```sh
.venv/bin/python -m maxsave.wallet_ui --network discovery --port 8767
```

Open `http://127.0.0.1:8767/`. Create the Discovery test wallet if
requested and copy the miner command displayed in the wallet. Run it in
a separate terminal tab. An interactive terminal starts with the MAXSAVE coin silhouette and a short
summary of the project, philosophy and 2.5% pledge. It then shows one row per
block, starting with the local date and time to the second, followed by
height, short hash, failed hash attempts, settled reward tier,
and available balance. Each continuous search starts at nonce zero, so the
winning nonce is the number of failed attempts for that block. JSON includes
`failed_hashes` and `hash_attempts`; the total includes the winning hash. Color-capable terminals highlight blocks in green and Unique
Nuggets in gold. Set `NO_COLOR=1` for plain text. The reward shown in
the row belongs to the preceding block's miner and still follows the
maturity rules. Use `mine-cpu --format json` to see the full hash and
`settled_reward` in atoms. Redirected output keeps the legacy format.
Press Ctrl+C to stop. To view the original trial in parallel, use
`--network testnet --port 8766` in another terminal.

The interactive wallet can send from the same directory while the CPU
miner is running. Both processes take turns writing to SQLite. After a
transfer commits, the miner reads the new tip before starting its next
block. Update and restart both processes together when upgrading from a
miner version that held the write lock for its whole lifetime.

The browser queues one authorized transfer in the running wallet server.
It displays the queued status immediately and updates it with the saved
block or a failure reason. The worker waits up to 60 seconds for the
writer and checks the latest spendable balance before signing. The
unlocked key stays only in process memory while the request waits and
the password is neither queued nor written to disk. Reloading the page
keeps the status available while the server stays running. Restarting
the server clears its in-memory queue. Check the chain if the server
stops unexpectedly during a transfer.

Queue acceptance and result checks are independent of the wallet's
balance and history reads. The browser checks the queued job every
400 milliseconds and displays its result beside the send form. On a
Linux Chromium test with an intentionally blocked status read, the
queued notice appeared after 78 ms and the success notice appeared
700 ms after the SQLite writer lock was released. Those values measure
one local rehearsal.
