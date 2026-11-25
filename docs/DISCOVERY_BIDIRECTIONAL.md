# G03 — Discovery bidirectional private trial

Experimental, not public mainnet. No genesis, reward or issuance change.
Both wallets use the existing Discovery profile and default data directory.
Back up encrypted wallet.pem and the block database with wallet and miner stopped
before testing. Preserve any existing custom data directory on every command.

Use two trusted devices connected to the same authenticated private VPN.
Do not expose the wallet HTTP port or block listener on the public internet.
Each device needs TCP 18765 reachable from the other VPN address only.

From the checkout on device A (substitute its VPN IP and B's VPN IP):

    .venv/bin/python -m maxsave.wallet_ui --network discovery --vpn --mesh-bind IP_A --mesh-peer IP_B --port 0 --open-browser

On B exchange IP_A and IP_B. On Windows use .\.venv\Scripts\python.exe.
Copy the miner command from each wallet. Stop old wallet processes first.
Start one miner, verify convergence, then stop it and mine on the other device.
Compare block hashes on both devices. Test offline/reconnect before simultaneous
mining. Reorganizations can change test balances; no balance migration is promised.
Never copy private keys between nodes for synchronization.

The prototype uses one explicit trusted peer, existing block validation,
and a writer lock shared with local mining. No public peer discovery,
unauthenticated internet exposure, or mainnet readiness is claimed.
Signed pending payments are not broadcast independently of blocks.
