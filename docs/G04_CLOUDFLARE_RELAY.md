# G04 Cloudflare relay pilot (private, experimental)

Separate Worker maxsave-relay; production coin configuration unchanged.
SQLite Durable Objects and WebSocket hibernation; eight trusted connections,
240 incoming messages/minute per connection; no blockchain storage in Worker.
Only signed/validated blocks are used by nodes. The relay is not consensus.
Shared pilot token is admission control, not individual peer identity.
Do not publish the token or deploy an anonymous endpoint. Free limits apply.

From repository root:
    node --test relay/worker.test.mjs
    python -B -m unittest discover -s tests -p 'test_global_relay.py' -v
    npx --yes wrangler@4.166.0 deploy --config wrangler.relay.jsonc --dry-run

Authorized operator must separately set PILOT_TOKEN as a Cloudflare secret
(minimum 32 random characters) and deploy the separate config. No secrets
are in Git. Install requirements-relay.txt in the existing virtualenv.
Set MAXSAVE_RELAY_TOKEN privately to the same value. Run:
    .venv/bin/python -m maxsave.global_relay --url wss://maxsave-relay.maxsave.workers.dev/v1/discovery

Use existing Discovery data directory (pass --data-dir if customized).
Keep wallet and miner running separately. Back up stopped wallet/database
before trials. Test alternating mining and reconnect across two internet
connections. Compare tip hashes after mining pauses. Reorgs can change
test balances. Do not treat this as a public mainnet.

Limitations: static single relay room, small batches, no independent peer
authentication, no public abuse review, no mempool broadcasting, no
direct P2P fallback. Locator uses recent 63 blocks and genesis; deep
divergent forks may not catch up with this basic protocol. Real WAN tests
and Worker runtime integration still required.
