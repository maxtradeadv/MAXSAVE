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

If an older wallet tab is still open, stop its wallet server with Ctrl+C
and run the updated wallet from this checkout:

```sh
.venv/bin/python -m maxsave.wallet_ui --network discovery --port 0 --open-browser
```

Port 0 selects a free HTTP port and the browser opens the exact URL
printed by that wallet process. Keep any existing `--data-dir` and peer
arguments. The current wallet shows **Riwayat transaksi**. The heading
**Riwayat transaksi masuk** identifies the earlier interface.

## Signed transfer queue

The wallet checks the available balance on a validated snapshot and
signs the payment. If needed, it first signs self-consolidations to fit
the existing input limit. It stores only the signed transactions in a
SQLite queue, without taking the miner's directory writer lock. A
continuous miner takes the next queued transaction when building a
block. The block and queue progress commit together. The wallet shows
success only after the final payment block commits. Earlier blocks in a
large payment may consolidate funds back to the sender. If inputs are
no longer valid when the miner checks them, the wallet reports a failure.

There is one queued payment package per data directory. Once signed and
saved, it survives restarting the browser, wallet, or miner. The
password is never stored in the queue. The sending wallet resumes a saved
signed package when it starts. If a continuous miner holds the miner lock,
that miner can include the next transaction. When the lock is free, the
wallet mines the blocks needed for the package in the local test profile.
Recovery uses the saved signatures and continues from the saved position
in the package. A receive-only wallet does not start recovery.

This is a local signed queue shared by the wallet and miner on the same
testnet database. Existing peer connections relay validated blocks.
Broadcasting pending transactions to independent miners and handling
replacement, queue limits and reorg reconciliation are future public
network work.

After a signed package is saved, the wallet reserves its payment amount
in the available-balance display. It keeps the on-chain balance separate.
The transfer notice starts with the original submission date and time in
the browser's time zone. Reloading the page preserves the submission
time recorded with the signed package. An older pending transfer without
a saved timestamp shows that its submission time is unavailable.
On failure, the reservation is released. On success, the payment block
determines the balance and the wallet removes the reservation without
deducting twice. The submission date, amount, destination and block
hash are saved in outgoing receipts. The wallet shows receipts for the
active branch. Older queued transactions may lack a saved date.

Incoming history shows third-party payments. A wallet's own change and
reward consolidations stay in the chain and remain inspectable by block
hash. They do not appear as new incoming payments in the wallet. If the
wallet's in-memory result disagrees with the stored result for the same
submission, status uses the durable result.

The wallet lists incoming payments, confirmed outgoing payments and
failed attempts in one transaction table. Outgoing dates show when the
transfer was submitted. Incoming dates show when this node first saved
the block. Records without a saved date display a dash. A failed attempt
has no payment block or hash and produces no refund transaction.
