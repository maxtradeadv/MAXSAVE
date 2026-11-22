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
a separate terminal tab. Each settled block prints `settled_reward` with
the tier and amount in atoms. One MSV equals 100,000,000 atoms. Press
Ctrl+C to stop. To view the original trial in parallel, use
`--network testnet --port 8766` in another terminal.
