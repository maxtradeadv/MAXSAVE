# MAXSAVE community relays

Desktop starts with Coin and the iMac backup. It prepares community endpoints in
the background from the GitHub directory and its Mobile mirror. A warmed client
can also use recently verified addresses when both directories are unreachable.
A brand-new client needs at least one reachable directory or an explicit peer
URL. The directory is an address list, and every node validates blocks locally.
An explicit `--peer`, `--peer-seeds` or local `peer-seeds-v2.json` retains the
operator's chosen connections.

## Run a community relay

Install Tailscale and connect it to an account with Funnel enabled. Verify or
install the usual MAXSAVE engine from the checkout first.

```bash
.venv/bin/python -c 'from maxsave.online_wallet import ensure_native; ensure_native()'
.venv/bin/python engine-v2/peer_daemon.py --native ./maxsave-rx-light --data-dir ./community-relay-data --port 18445 --publish-funnel
```

On Windows use `.\.venv\Scripts\python.exe` and `.\maxsave-rx-light.exe` in
place of the Python and engine paths. The daemon opens its native API on
loopback. The foreground Funnel exposes only that API and closes when the
daemon stops. The default public port is 8443. Choose `--funnel-port 10000`
if that port already belongs to another Tailscale service.

Once synchronized, the daemon announces its public URL and exchanges peer
lists. Discovery checks public DNS addresses, TLS, network identity and
capabilities, with short-lived cached hints and bounded admission. These
checks cannot guarantee that a peer is current. Verified blockchain history
and fork choice remain the basis for the local ledger.

Peers on the same tailnet whose names resolve to private Tailscale addresses
can still be configured explicitly with `--peer`. The automatic directory
only uses addresses that resolve to publicly routable IPs.

## Enable exchange on the existing iMac

Keep the existing HTTPS route and archive directory. Add `--discover-peers`
to the existing daemon command while retaining its configured upstreams. Run
the updated bridge installer using the interpreter already set in its
LaunchAgent. The existing relay token remains in use. Publish the Mobile
Worker after the iMac serves `GET /api/v2/peers`.

Before rollout, verify the public /peers route and test between two separate
tailnets. Start a community node B, wait for its local chain to synchronize,
and verify that iMac lists B. Let desktop C learn B while iMac is reachable.
With Coin and iMac disabled only in staging, restart C and check that it
revalidates the cached address for B, then verify block and payment delivery.
To test a brand-new C during the same outage, add B to a reachable seed
directory before the test.
